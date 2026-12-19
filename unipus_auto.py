# -*- coding: utf-8 -*-
"""U校园（旧版）自动登录、资料/课程同步与 AI 自动答题。"""

from __future__ import annotations

import argparse
import base64
import html as html_lib
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlparse

from playwright.sync_api import Page, sync_playwright

import zjy_auto_next as core

log = logging.getLogger("unipus")

LOGIN_URL = "https://sso.unipus.cn/sso/login"
HOME_URL = "https://u.unipus.cn/user/student"
SITE_ORIGIN = "https://u.unipus.cn"

WEB_AI_SITES = {}


def _stage(log_sink, message: str, level: str = "info") -> None:
    text = str(message)
    if level == "error":
        log.error("%s", text)
    elif level == "warning":
        log.warning("%s", text)
    elif level == "debug":
        log.debug("%s", text)
    else:
        log.info("%s", text)
    if log_sink is not None:
        try:
            log_sink(text)
        except Exception:
            pass


def _stop_requested(stop_flag) -> bool:
    try:
        return bool(stop_flag is not None and stop_flag.is_set())
    except Exception:
        return False


def _check_stop(stop_flag) -> None:
    if _stop_requested(stop_flag):
        raise core.StopRequested()


def _pause(page: Optional[Page], seconds: float, stop_flag=None) -> None:
    end = time.time() + max(0.0, float(seconds))
    while True:
        _check_stop(stop_flag)
        remain = end - time.time()
        if remain <= 0:
            break
        step = min(0.25, remain)
        if page is not None:
            try:
                page.wait_for_timeout(int(step * 1000))
                continue
            except Exception:
                pass
        time.sleep(step)


_RATE_LIMIT_RE = re.compile(r"(操作[^。！!\n]{0,6}频繁|太频繁|过于频繁|频繁操作|请求被?限流|请求过于频繁|访问过于频繁)")


def _human_pause(page: Optional[Page], seconds: float, stop_flag=None) -> None:
    """带轻微随机抖动的停顿，模拟真人操作节奏，降低触发平台频率限制的概率。"""
    base = max(0.0, float(seconds))
    if base <= 0:
        return
    try:
        delay = base * random.uniform(0.85, 1.25)
    except Exception:
        delay = base
    _pause(page, delay, stop_flag)


def _detect_rate_limit(page: Page) -> str:
    """检测页面是否出现平台操作频率提示（如“您操作的太频繁了，请稍后再试”）。"""
    try:
        text = page.evaluate(r"""() => {
          const vis = el => {
            if (!el || !el.getBoundingClientRect) return false;
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.05;
          };
          const re = /(操作[^。！!\n]{0,6}频繁|太频繁|过于频繁|频繁操作|请求被?限流|请求过于频繁|访问过于频繁)/;
          const selectors = '.ant-message-notice, .ant-message, .ant-notification, .ant-modal-wrap, .ant-modal, .el-message, .layui-layer, [role=alert], .toast, .toast-message, .ant-alert';
          const nodes = Array.from(document.querySelectorAll(selectors)).filter(vis);
          for (const el of nodes) {
            const t = String(el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
            const m = t.match(re);
            if (m) return m[0].slice(0, 60);
          }
          const body = document.body ? String(document.body.innerText || '') : '';
          const m2 = body.match(re);
          return m2 ? m2[0].slice(0, 60) : '';
        }""")
        return str(text or "").strip()
    except Exception:
        return ""


def _wait_if_rate_limited(page: Page, stop_flag=None, log_sink=None, notice: str = "", min_wait: float = 5.0, max_wait: float = 45.0) -> bool:
    """出现平台频率提示时暂停并等待，避免继续操作导致更长时间限制。"""
    detected = str(notice or "").strip() or _detect_rate_limit(page)
    if not detected:
        return False
    _stage(log_sink, f"检测到平台操作频率提示「{detected}」，暂停并等待限流解除…", "warning")
    started = time.time()
    total = max(0.0, min(float(max_wait), float(min_wait)))
    quiet = 0
    while time.time() - started < max_wait:
        _check_stop(stop_flag)
        _pause(page, 1.0, stop_flag)
        if time.time() - started < total:
            continue
        if not _detect_rate_limit(page):
            quiet += 1
            if quiet >= 2:
                break
        else:
            quiet = 0
            total = min(float(max_wait), (time.time() - started) + 5.0)
    waited = time.time() - started
    _stage(log_sink, f"已等待约 {waited:.0f} 秒，继续操作")
    return True


def _normalize_text(value) -> str:
    text = html_lib.unescape(str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


# --------------------------------------------------------------------------- #
# AI 扩展调用
# --------------------------------------------------------------------------- #

def _read_json(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def _custom_prompt_from_raw(raw: dict) -> str:
    if not isinstance(raw, dict):
        return str(getattr(core, "DEFAULT_AI_CUSTOM_PROMPT", "") or "")
    value = raw.get("custom_prompt")
    if value is None:
        return str(getattr(core, "DEFAULT_AI_CUSTOM_PROMPT", "") or "")
    return str(value).strip()


def load_ai_extension(ext_dir, ext_id: str = "") -> dict:
    directory = Path(ext_dir) if ext_dir else None
    if directory is None or not directory.is_dir():
        raise RuntimeError("未找到 AI 扩展目录，请先在「扩展 → AI 扩展」配置 API 和 KEY")
    wanted = str(ext_id or "").strip()
    wanted_found = False
    complete: list[tuple[int, dict]] = []
    for path in sorted(directory.glob("*.json")):
        raw = _read_json(path)
        if not raw:
            continue
        vendor = str(raw.get("vendor") or "").strip().lower()
        is_web = vendor in WEB_AI_SITES
        site = WEB_AI_SITES.get(vendor) or {}
        kind = str(raw.get("kind") or "chat").strip().lower()
        if kind not in ("chat", "tts"):
            kind = "chat"
        item = {
            "id": str(raw.get("id") or path.stem).strip(),
            "name": str(raw.get("name") or path.stem).strip() or site.get("label") or "自定义模型",
            "vendor": vendor,
            "kind": kind,
            "provider_type": "web" if is_web else "api",
            "api_base": str(raw.get("api_base") or "").strip() or (site.get("url") if is_web else ""),
            "api_key": str(raw.get("api_key") or "").strip(),
            "model": str(raw.get("model") or "").strip() or (site.get("label") if is_web else ""),
            "voice": str(raw.get("voice") or "").strip(),
            "reasoning_effort": str(raw.get("reasoning_effort") or "medium").strip().lower(),
            "custom_prompt": _custom_prompt_from_raw(raw),
        }
        is_complete = bool(is_web or (item["api_base"] and item["api_key"] and item["model"]))
        if wanted and item["id"] == wanted:
            wanted_found = True
            if kind == "chat" and is_complete:
                return item
            continue
        if kind != "chat" or not is_complete:
            continue
        try:
            created = int(raw.get("created_at") or 0)
        except Exception:
            created = 0
        complete.append((created, item))
    if wanted:
        if wanted_found:
            raise RuntimeError(f"所选 AI 扩展「{wanted}」未配置完整，请填写 API 地址、API Key 和模型")
        raise RuntimeError(f"未找到所选 AI 扩展「{wanted}」，请在「扩展 → AI 扩展」重新选择")
    if complete:
        complete.sort(key=lambda pair: (pair[0], pair[1]["id"]))
        return complete[0][1]
    raise RuntimeError("没有可用的 AI 扩展，请先在「扩展 → AI 扩展」填写 API 地址、API Key 和模型")


def _ai_request(url: str, headers: dict, payload: dict, timeout: float = 75.0) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        message = detail
        try:
            parsed = json.loads(detail)
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict):
                    message = str(err.get("message") or detail)
                elif isinstance(err, str):
                    message = err
                elif parsed.get("message"):
                    message = str(parsed["message"])
        except Exception:
            pass
        message = re.sub(r"\s+", " ", str(message or "")).strip()[:200]
        raise RuntimeError(f"AI 接口返回 HTTP {exc.code}：{message or '请求失败'}")
    except Exception as exc:
        raise RuntimeError(f"AI 接口连接失败：{type(exc).__name__}: {str(exc)[:160]}")
    try:
        parsed = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        raise RuntimeError("AI 接口返回内容无法解析为 JSON")
    if not isinstance(parsed, dict):
        raise RuntimeError("AI 接口返回格式异常")
    return parsed


def _message_text_from_openai(data: dict) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("AI 返回中没有 choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise RuntimeError("AI 返回中没有 message")
    content = message.get("content")
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("text"):
                parts.append(str(item.get("text")))
            elif isinstance(item, str):
                parts.append(item)
        content = "\n".join(parts)
    text = str(content or "").strip()
    if not text:
        text = str(message.get("reasoning_content") or "").strip()
    if not text:
        raise RuntimeError("AI 返回了空答案")
    return text


def _compose_system_prompt(ai_cfg: dict, system_prompt: str) -> str:
    base = str(system_prompt or "")
    extra = str(ai_cfg.get("custom_prompt") or "").strip()
    if not extra:
        return base
    return (base + "\n\n补充要求（仍必须只返回约定 JSON）：\n" + extra).strip()


def _default_web_profile_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data"
    return Path(__file__).resolve().parent / "data"


def _web_profile_dir(ai_cfg: dict, vendor: str) -> Path:
    root = Path(str(ai_cfg.get("web_profile_dir") or _default_web_profile_root()))
    return root / f"browser-profile-ai-{vendor}"


def _web_sidecar_command(*args: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, str(Path(__file__).resolve()), *args]


def _web_find_input(page: Page, selectors: list[str]):
    for selector in selectors:
        try:
            loc = page.locator(selector)
            count = loc.count()
            for idx in range(min(count, 6)):
                item = loc.nth(idx)
                if item.is_visible():
                    return item
        except Exception:
            continue
    return None


def _web_verification_blocked(page: Page) -> bool:
    try:
        return bool(page.evaluate(r"""() => {
          const text = String(document.body ? document.body.innerText : '');
          return /请完成真人验证|完成真人验证后继续|点击图中最小|拖动滑块|请完成安全验证|人机验证/.test(text);
        }"""))
    except Exception:
        return False


def _web_login_blocked(page: Page, site: dict) -> bool:
    try:
        current_url = (page.url or "").lower()
        if any(str(marker).lower() in current_url for marker in (site.get("login_url_markers") or ())):
            return True
    except Exception:
        pass
    try:
        return bool(page.evaluate(r"""() => {
          const vis = el => {
            if (!el) return false;
            const r = el.getBoundingClientRect();
            if (r.width < 160 || r.height < 100) return false;
            const s = getComputedStyle(el);
            return s.display !== 'none' && s.visibility !== 'hidden';
          };
          const nodes = Array.from(document.querySelectorAll('[role=dialog], [class*=modal], [class*=login]'));
          for (const el of nodes) {
            if (!vis(el)) continue;
            const text = String(el.innerText || '');
            if (/登录|扫码/.test(text) && /手机号|验证码|微信|密码|扫码|登录/.test(text)) return true;
          }
          return false;
        }"""))
    except Exception:
        return False


def _web_collect_replies(page: Page, selectors: list[str]) -> list[str]:
    try:
        data = page.evaluate(r"""(selectors) => {
          const vis = el => {
            if (!el || !el.getBoundingClientRect) return false;
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden';
          };
          const seen = new Set();
          const out = [];
          for (const selector of selectors) {
            let nodes = [];
            try { nodes = Array.from(document.querySelectorAll(selector)); } catch (e) { continue; }
            for (const el of nodes) {
              if (seen.has(el) || !vis(el)) continue;
              if (el.closest('textarea, input, [contenteditable="true"]')) continue;
              if (el.querySelector('textarea, input, [contenteditable="true"]')) continue;
              const text = String(el.innerText || '').trim();
              if (!text) continue;
              seen.add(el);
              out.push(text);
            }
          }
          return out;
        }""", selectors)
        if isinstance(data, list):
            return [str(item).strip() for item in data if isinstance(item, str) and str(item).strip()]
    except Exception:
        pass
    return []


def _web_input_filled(page: Page, selectors: list[str]) -> bool:
    try:
        return bool(page.evaluate(r"""(selectors) => {
          for (const selector of selectors) {
            for (const el of document.querySelectorAll(selector)) {
              const r = el.getBoundingClientRect();
              if (r.width <= 1 || r.height <= 1) continue;
              const value = el.tagName === 'TEXTAREA' || el.tagName === 'INPUT' ? String(el.value || '') : String(el.innerText || '');
              if (value.trim()) return true;
            }
          }
          return false;
        }""", selectors))
    except Exception:
        return False


def _web_try_click_send(page: Page) -> bool:
    try:
        return bool(page.evaluate(r"""() => {
          const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(el).display !== 'none'; };
          const nodes = Array.from(document.querySelectorAll('button, [role=button], [class*=send], [data-testid*=send]'));
          for (const el of nodes.reverse()) {
            if (!vis(el) || el.disabled) continue;
            const tip = [el.getAttribute('aria-label'), el.getAttribute('data-testid'), el.className, el.textContent].join(' ');
            if (/send|发送|提交/.test(String(tip)) && !/验证码|手机号/.test(String(tip))) {
              el.click();
              return true;
            }
          }
          return false;
        }"""))
    except Exception:
        return False


def _web_new_replies(before: list[str], after: list[str], prompt: str) -> list[str]:
    remaining = Counter(before)
    head = prompt[:40]
    fresh = []
    for text in after:
        if remaining.get(text, 0) > 0:
            remaining[text] -= 1
            continue
        if head and head in text:
            continue
        fresh.append(text)
    return fresh


def _prepare_web_images(raw_images) -> tuple[Optional[Path], list[str]]:
    if not isinstance(raw_images, list) or not raw_images:
        return None, []
    media_dir = Path(tempfile.mkdtemp(prefix="maomao-web-ai-img-"))
    files = []
    for idx, item in enumerate(raw_images[:6]):
        if not isinstance(item, dict):
            continue
        try:
            raw = base64.b64decode(str(item.get("data") or ""))
        except Exception:
            continue
        if not raw or len(raw) > 6 * 1024 * 1024:
            continue
        mime = str(item.get("mime") or "image/png").lower()
        if "jpeg" in mime or "jpg" in mime:
            ext = ".jpg"
        elif "webp" in mime:
            ext = ".webp"
        elif "gif" in mime:
            ext = ".gif"
        else:
            ext = ".png"
        path = media_dir / f"courseware_{idx + 1}{ext}"
        try:
            path.write_bytes(raw)
            files.append(str(path))
        except Exception:
            continue
    return media_dir, files


def _web_upload_images(page: Page, files: list[str]) -> int:
    if not files:
        return 0
    try:
        inputs = page.locator("input[type=file]")
        count = inputs.count()
        if count <= 0:
            return 0
        target = None
        for idx in range(min(count, 6)):
            loc = inputs.nth(idx)
            try:
                accept = str(loc.get_attribute("accept") or "").lower()
            except Exception:
                accept = ""
            if accept and ("image" in accept or ".png" in accept or ".jpg" in accept or ".jpeg" in accept or ".webp" in accept or ".gif" in accept or ".bmp" in accept):
                target = loc
                break
        if target is None:
            target = inputs.first
        try:
            multiple = bool(target.evaluate("(el) => !!el.multiple"))
        except Exception:
            multiple = False
        if multiple:
            target.set_input_files(files, timeout=15000)
            return len(files)
        uploaded = 0
        for path in files[:4]:
            try:
                target.set_input_files(path, timeout=15000)
                uploaded += 1
                page.wait_for_timeout(900)
            except Exception:
                break
        return uploaded
    except Exception:
        return 0


def _web_ai_run(payload: dict) -> str:
    vendor = str(payload.get("vendor") or "").strip().lower()
    site = WEB_AI_SITES.get(vendor)
    if not site:
        raise RuntimeError("不支持的网页版模型")
    prompt = str(payload.get("prompt") or "").strip()
    if not prompt:
        raise RuntimeError("提示词为空")
    raw_profile = str(payload.get("profile_dir") or "").strip()
    if not raw_profile:
        raise RuntimeError("缺少网页版浏览器登录态目录")
    profile = Path(raw_profile).expanduser().resolve()
    profile.mkdir(parents=True, exist_ok=True)
    url = str(payload.get("url") or site["url"]).strip()
    input_selectors = list(site.get("input_selectors") or [])
    reply_selectors = list(site.get("reply_selectors") or [])
    with sync_playwright() as playwright:
        try:
            context = playwright.chromium.launch_persistent_context(
                str(profile), channel="msedge", headless=True,
                viewport={"width": 1366, "height": 900},
                locale="zh-CN",
                args=["--disable-blink-features=AutomationControlled", "--mute-audio"],
                ignore_default_args=["--enable-automation"],
            )
        except Exception as exc:
            message = str(exc)
            if "user data directory is already in use" in message.lower() or "ProcessSingleton" in message or "SingletonLock" in message:
                raise RuntimeError(f"{site['label']}的登录窗口或另一个网页版任务正在使用浏览器配置，请先关闭后再试")
            raise RuntimeError(f"启动网页版浏览器失败：{message[:140]}")
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
        page = context.pages[0] if context.pages else context.new_page()
        media_dir = None
        try:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
            except Exception as exc:
                raise RuntimeError(f"打开{site['label']}失败：{type(exc).__name__}")
            input_locator = None
            deadline = time.time() + 22.0
            while time.time() < deadline:
                if _web_login_blocked(page, site) and _web_find_input(page, input_selectors) is None:
                    break
                input_locator = _web_find_input(page, input_selectors)
                if input_locator is not None:
                    break
                page.wait_for_timeout(400)
            if input_locator is None or _web_login_blocked(page, site):
                raise RuntimeError(f"{site['label']}需要先登录：请在 AI 扩展编辑页点击「打开网页版登录」，登录后关闭登录窗口再重试")
            if isinstance(payload.get("images"), list) and payload.get("images"):
                media_dir, image_files = _prepare_web_images(payload.get("images"))
                uploaded = _web_upload_images(page, image_files) if image_files else 0
                if uploaded:
                    page.wait_for_timeout(1800)
            before_replies = _web_collect_replies(page, reply_selectors)
            sent = False
            try:
                input_locator.click(force=True, timeout=4000)
            except Exception:
                try:
                    page.evaluate(
                        r"""(selectors) => {
                          for (const selector of selectors) {
                            for (const el of document.querySelectorAll(selector)) {
                              if (el.getBoundingClientRect().width > 1) { el.focus(); return true; }
                            }
                          }
                          return false;
                        }""",
                        input_selectors,
                    )
                except Exception:
                    pass
            try:
                input_locator.fill(prompt, timeout=5000)
                sent = True
            except Exception:
                sent = False
            if not sent:
                try:
                    page.keyboard.insert_text(prompt)
                    sent = True
                except Exception:
                    sent = False
            if not sent:
                raise RuntimeError(f"无法在{site['label']}输入题目")
            page.wait_for_timeout(350)
            try:
                input_locator.press("Enter")
            except Exception:
                try:
                    page.keyboard.press("Enter")
                except Exception:
                    pass
            page.wait_for_timeout(900)
            if _web_input_filled(page, input_selectors):
                _web_try_click_send(page)
            started = time.time()
            last_text = ""
            stable_since = 0.0
            best = ""
            clicked_send = False
            while time.time() - started < 95.0:
                if _web_verification_blocked(page):
                    raise RuntimeError(f"{site['label']}触发真人验证，无法自动完成")
                if _web_login_blocked(page, site) and _web_find_input(page, input_selectors) is None:
                    raise RuntimeError(f"{site['label']}登录状态已失效，请重新打开网页版登录")
                replies = _web_collect_replies(page, reply_selectors)
                fresh = _web_new_replies(before_replies, replies, prompt)
                candidate = max(fresh, key=len) if fresh else ""
                if candidate:
                    if candidate != last_text:
                        last_text = candidate
                        stable_since = time.time()
                    elif time.time() - stable_since >= 1.8:
                        best = candidate
                        break
                elif not clicked_send and time.time() - started > 5.0:
                    clicked_send = True
                    _web_try_click_send(page)
                page.wait_for_timeout(500)
            if not best:
                best = last_text
            if not best:
                raise RuntimeError(f"等待{site['label']}回答超时，可能未登录或页面已改版")
            return best
        finally:
            if media_dir is not None:
                try:
                    shutil.rmtree(media_dir, ignore_errors=True)
                except Exception:
                    pass
            try:
                core.fast_close_browser(context)
            except Exception:
                try:
                    context.close()
                except Exception:
                    pass


def _normalize_images_for_ai(images) -> list[dict]:
    clean = []
    for item in images or []:
        if not isinstance(item, dict):
            continue
        data = str(item.get("data") or "").strip()
        mime = str(item.get("mime") or "image/png").strip().lower()
        if not data or not mime.startswith("image/"):
            continue
        clean.append({
            "name": str(item.get("name") or f"courseware_{len(clean) + 1}.png"),
            "mime": mime,
            "data": data,
            "alt": str(item.get("alt") or ""),
            "width": item.get("width"),
            "height": item.get("height"),
        })
        if len(clean) >= 6:
            break
    return clean


def _call_web_ai(ai_cfg: dict, system_prompt: str, user_prompt: str, images=None) -> str:
    vendor = str(ai_cfg.get("vendor") or "").strip().lower()
    if vendor not in WEB_AI_SITES:
        raise RuntimeError("不支持的网页版模型")
    combined_prompt = system_prompt + "\n\n题目数据：\n" + user_prompt
    payload = {
        "vendor": vendor,
        "profile_dir": str(_web_profile_dir(ai_cfg, vendor)),
        "prompt": combined_prompt,
    }
    clean_images = _normalize_images_for_ai(images)
    if clean_images:
        payload["images"] = [
            {"name": item["name"], "mime": item["mime"], "data": item["data"]}
            for item in clean_images
        ]
    tmp = Path(tempfile.mkdtemp(prefix="maomao-web-ai-"))
    request_file = tmp / "request.json"
    result_file = tmp / "result.json"
    try:
        request_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        command = _web_sidecar_command("--web-ai-call", str(request_file), str(result_file))
        try:
            subprocess.run(
                command, timeout=170,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError("网页版回答超时，请稍后重试")
        except Exception as exc:
            raise RuntimeError(f"无法启动网页版模型：{type(exc).__name__}: {str(exc)[:120]}")
        if not result_file.is_file():
            raise RuntimeError("网页版模型进程异常退出，请重试")
        try:
            result = json.loads(result_file.read_text(encoding="utf-8"))
        except Exception:
            raise RuntimeError("网页版模型返回数据无法解析")
        if not isinstance(result, dict):
            raise RuntimeError("网页版模型返回数据异常")
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error") or "网页版模型调用失败")[:240])
        text = str(result.get("text") or "").strip()
        if not text:
            raise RuntimeError("网页版模型返回了空答案")
        return text
    finally:
        for path in (request_file, result_file):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            tmp.rmdir()
        except OSError:
            pass


def web_ai_call_cli(argv: Optional[list[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        return 2
    request_file = Path(args[0])
    result_file = Path(args[1])
    result = {"ok": False, "error": "网页版模型调用失败"}
    try:
        payload = json.loads(request_file.read_text(encoding="utf-8"))
        text = _web_ai_run(payload if isinstance(payload, dict) else {})
        result = {"ok": True, "text": text}
    except Exception as exc:
        result = {"ok": False, "error": str(exc)[:260]}
    try:
        result_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return 0


def web_ai_login_cli(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vendor", required=True)
    parser.add_argument("--profile", required=True)
    opts = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    site = WEB_AI_SITES.get(str(opts.vendor or "").strip().lower())
    if not site:
        return 2
    profile = Path(opts.profile).expanduser().resolve()
    profile.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(profile), channel="msedge", headless=False, no_viewport=True,
            args=["--start-maximized", "--disable-blink-features=AutomationControlled", "--mute-audio"],
            ignore_default_args=["--enable-automation"],
        )
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
        page = context.pages[0] if context.pages else context.new_page()
        try:
            try:
                page.goto(site["url"], wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            while True:
                time.sleep(0.5)
                try:
                    if not context.pages or all(item.is_closed() for item in context.pages):
                        break
                except Exception:
                    break
        finally:
            try:
                core.fast_close_browser(context)
            except Exception:
                try:
                    context.close()
                except Exception:
                    pass
    return 0


def call_ai(ai_cfg: dict, system_prompt: str, user_prompt: str, images=None) -> str:
    system_prompt = _compose_system_prompt(ai_cfg, system_prompt)
    vendor = str(ai_cfg.get("vendor") or "").strip().lower()
    provider_type = str(ai_cfg.get("provider_type") or "").strip().lower()
    clean_images = _normalize_images_for_ai(images)
    if provider_type == "web" or vendor in WEB_AI_SITES:
        if clean_images:
            try:
                return _call_web_ai(ai_cfg, system_prompt, user_prompt, images=clean_images)
            except RuntimeError as exc:
                if "真人验证" in str(exc) or "验证" in str(exc):
                    log.warning("网页版模型上传图片时触发真人验证，已改用纯文字课件资料重试")
                else:
                    log.warning("网页版模型未能处理图片输入，已改用纯文字课件资料重试：%s", str(exc)[:120])
        return _call_web_ai(ai_cfg, system_prompt, user_prompt)
    base = str(ai_cfg.get("api_base") or "").strip().rstrip("/")
    api_key = str(ai_cfg.get("api_key") or "").strip()
    model = str(ai_cfg.get("model") or "").strip()
    if not (base and api_key and model):
        raise RuntimeError("AI 扩展配置不完整")

    def _run_with_fallback(send, parse):
        if not clean_images:
            return parse(send(False))
        try:
            return parse(send(True))
        except RuntimeError as exc:
            log.warning("AI 接口未能处理图片输入，已改用纯文字课件资料重试：%s", str(exc)[:140])
            return parse(send(False))

    if vendor == "anthropic" or "api.anthropic.com" in base:
        url = base if base.endswith("/messages") else (base + "/messages" if base.endswith("/v1") else base + "/v1/messages")
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }

        def send(with_images: bool):
            content = user_prompt
            if with_images and clean_images:
                content = [
                    {"type": "image", "source": {"type": "base64", "media_type": img["mime"], "data": img["data"]}}
                    for img in clean_images
                ]
                content.append({"type": "text", "text": user_prompt})
            payload = {
                "model": model,
                "max_tokens": 3000,
                "system": system_prompt,
                "messages": [{"role": "user", "content": content}],
            }
            return _ai_request(url, headers, payload)

        def parse(data):
            blocks = data.get("content")
            if not isinstance(blocks, list):
                raise RuntimeError("Anthropic 返回格式异常")
            text = "\n".join(str(block.get("text") or "") for block in blocks if isinstance(block, dict)).strip()
            if not text:
                raise RuntimeError("AI 返回了空答案")
            return text

        return _run_with_fallback(send, parse)
    if vendor == "gemini" or "generativelanguage.googleapis.com" in base:
        url = f"{base}/v1beta/models/{model}:generateContent?key={api_key}"
        headers = {"Content-Type": "application/json"}

        def send(with_images: bool):
            parts = [{"text": user_prompt}]
            if with_images and clean_images:
                parts = [
                    {"inline_data": {"mime_type": img["mime"], "data": img["data"]}}
                    for img in clean_images
                ] + parts
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0.1},
            }
            return _ai_request(url, headers, payload)

        def parse(data):
            candidates = data.get("candidates")
            if not isinstance(candidates, list) or not candidates:
                raise RuntimeError("Gemini 返回中没有 candidates")
            parts = (((candidates[0] or {}).get("content") or {}).get("parts") or [])
            text = "\n".join(str(part.get("text") or "") for part in parts if isinstance(part, dict)).strip()
            if not text:
                raise RuntimeError("AI 返回了空答案")
            return text

        return _run_with_fallback(send, parse)
    # OpenAI 兼容接口（OpenAI / DeepSeek / 通义 / 豆包 / Kimi / GLM 等）
    if base.endswith("/chat/completions"):
        url = base
    else:
        parsed = urlparse(base)
        path = parsed.path.rstrip("/")
        if not path:
            url = base + "/v1/chat/completions"
        else:
            url = base + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + api_key}
    if vendor == "azure" or ".openai.azure.com" in base:
        headers["api-key"] = api_key
        headers.pop("Authorization", None)

    def send(with_images: bool):
        content = user_prompt
        if with_images and clean_images:
            content = [{"type": "text", "text": user_prompt}]
            for img in clean_images:
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{img['mime']};base64,{img['data']}"},
                })
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content},
            ],
        }
        effort = str(ai_cfg.get("reasoning_effort") or "").strip().lower()
        if effort in ("low", "medium", "high") and vendor in ("openai", "azure", "xai"):
            payload["reasoning_effort"] = effort
        try:
            return _ai_request(url, headers, payload)
        except RuntimeError as exc:
            if "reasoning_effort" in str(exc):
                payload.pop("reasoning_effort", None)
                return _ai_request(url, headers, payload)
            raise

    return _run_with_fallback(send, _message_text_from_openai)


def _parse_ai_json(text: str):
    raw = str(text or "").strip()
    tick = chr(96)
    raw = re.sub("^" + tick * 3 + r"(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*" + tick * 3 + "$", "", raw)
    candidates = [raw]
    first = raw.find("{")
    last = raw.rfind("}")
    if first >= 0 and last > first:
        candidates.append(raw[first:last + 1])
    for item in candidates:
        try:
            data = json.loads(item)
        except Exception:
            continue
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return {"answers": data}
    return None


def _normalize_ai_answer(raw: dict, question: dict) -> dict:
    choices = raw.get("choices") if isinstance(raw, dict) else None
    texts = raw.get("texts") if isinstance(raw, dict) else None
    if choices is None and texts is None and isinstance(raw, dict) and raw.get("answer") is not None:
        answer = raw.get("answer")
        if isinstance(answer, list):
            if question.get("kind") == "choice":
                choices = answer
            else:
                texts = answer
        elif question.get("kind") == "choice":
            choices = [answer]
        else:
            texts = [answer]
    if isinstance(choices, str):
        choices = [item.strip() for item in re.split(r"[,，\s]+", choices) if item.strip()]
    if isinstance(choices, list):
        clean_choices = []
        seen_choices = set()
        for item in choices:
            letter = str(item or "").strip().upper()
            letter = re.sub(r"[^A-Z]", "", letter)
            if letter and letter not in seen_choices:
                seen_choices.add(letter)
                clean_choices.append(letter)
        choices = clean_choices
    else:
        choices = []
    if isinstance(texts, str):
        texts = [texts]
    if not isinstance(texts, list):
        texts = []
    clean_texts = []
    for item in texts:
        clean_texts.append(str(item if item is not None else "").strip())
    return {"choices": choices, "texts": clean_texts}


# --------------------------------------------------------------------------- #
# 语音合成（口语/跟读题注入）
# --------------------------------------------------------------------------- #

def _default_tts_config() -> dict:
    return {
        "engine": "local",
        "local_voice": "",
        "api_base": "https://api.openai.com/v1",
        "api_key": "",
        "model": "tts-1",
        "voice": "alloy",
    }


def load_tts_config(path_value: str = "", extensions_dir: str = "") -> dict:
    cfg = _default_tts_config()
    cfg["extension_id"] = ""
    cfg["vendor"] = ""
    raw = {}
    if path_value:
        try:
            raw = json.loads(Path(str(path_value)).read_text(encoding="utf-8-sig"))
        except Exception:
            raw = {}
    if isinstance(raw, dict):
        engine = str(raw.get("engine") or "local").strip().lower()
        cfg["engine"] = engine if engine in ("local", "ai") else "local"
        cfg["local_voice"] = str(raw.get("local_voice") or "").strip()
        cfg["api_base"] = str(raw.get("api_base") or cfg["api_base"]).strip() or cfg["api_base"]
        cfg["api_key"] = str(raw.get("api_key") or "").strip()
        cfg["model"] = str(raw.get("model") or "tts-1").strip() or "tts-1"
        cfg["voice"] = str(raw.get("voice") or "alloy").strip() or "alloy"
        extension_id = str(raw.get("extension_id") or "").strip()
        if cfg["engine"] == "ai" and extension_id:
            cfg["extension_id"] = extension_id
            ext = {}
            if extensions_dir and re.match(r"^[A-Za-z0-9_-]{1,48}$", extension_id):
                try:
                    ext = json.loads((Path(extensions_dir) / f"{extension_id}.json").read_text(encoding="utf-8-sig"))
                except Exception:
                    ext = {}
            if not isinstance(ext, dict) or not ext:
                cfg["engine"] = "local"
                cfg["_fallback_reason"] = "所选语音模型不存在，已改用本地语音"
            elif str(ext.get("kind") or "chat").strip().lower() != "tts":
                cfg["engine"] = "local"
                cfg["_fallback_reason"] = "所选扩展不是语音模型，已改用本地语音"
            else:
                cfg["vendor"] = str(ext.get("vendor") or "").strip().lower()
                cfg["api_base"] = str(ext.get("api_base") or "").strip()
                cfg["api_key"] = str(ext.get("api_key") or "").strip()
                cfg["model"] = str(ext.get("model") or "").strip()
                cfg["voice"] = str(ext.get("voice") or "").strip() or "alloy"
                if not (cfg["api_base"] and cfg["api_key"] and cfg["model"]):
                    cfg["engine"] = "local"
                    cfg["_fallback_reason"] = "语音模型配置不完整，已改用本地语音"
    elif not path_value:
        cfg["engine"] = "local"
    if cfg["engine"] == "ai" and not (cfg["api_base"] and cfg["api_key"] and cfg["model"]):
        cfg["engine"] = "local"
        cfg["_fallback_reason"] = "AI 语音合成配置不完整"
    return cfg


def _tts_label(cfg: dict) -> str:
    if str(cfg.get("engine") or "local") == "ai":
        return f"AI 语音合成（{cfg.get('model') or 'tts'}）"
    return "本地语音"


def _tts_local_synthesize(text: str, voice: str = "") -> bytes:
    tmp = Path(tempfile.mkdtemp(prefix="maomao-tts-"))
    try:
        txt = tmp / "text.txt"
        wav = tmp / "speech.wav"
        ps1 = tmp / "tts.ps1"
        txt.write_text(str(text), encoding="utf-8")
        txt_path = str(txt).replace("'", "''")
        wav_path = str(wav).replace("'", "''")
        voice_literal = str(voice or "").replace("'", "''")
        script = "\n".join([
            "Add-Type -AssemblyName System.Speech",
            f"$text = Get-Content -LiteralPath '{txt_path}' -Raw -Encoding UTF8",
            "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer",
            f"$voiceName = '{voice_literal}'",
            "if (-not $voiceName) {",
            "  $en = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } | Where-Object { $_.Culture.Name -like 'en*' } | Select-Object -First 1",
            "  if ($en) { $voiceName = $en.Name }",
            "}",
            "if ($voiceName) { try { $synth.SelectVoice($voiceName) } catch { } }",
            "$synth.Rate = 0",
            "$synth.Volume = 100",
            f"$synth.SetOutputToWaveFile('{wav_path}')",
            "$synth.Speak($text)",
            "$synth.Dispose()",
        ])
        ps1.write_text(script, encoding="utf-8-sig")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
                capture_output=True, timeout=45, creationflags=creationflags,
            )
        except Exception as exc:
            raise RuntimeError(f"调用本地语音合成失败：{type(exc).__name__}")
        data = wav.read_bytes() if wav.is_file() else b""
        if not data or data[:4] != b"RIFF":
            detail = ""
            try:
                detail = (completed.stderr or b"").decode("utf-8", "ignore").strip()[:160]
            except Exception:
                pass
            raise RuntimeError("Windows 本地语音合成失败" + (f"：{detail}" if detail else ""))
        return data
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _tts_ai_endpoint(base: str) -> str:
    base = str(base or "").strip().rstrip("/")
    if not base:
        raise RuntimeError("未配置 AI 语音合成 API 地址")
    if base.endswith("/audio/speech"):
        return base
    parsed = urlparse(base)
    path = parsed.path.rstrip("/")
    if not path:
        return base + "/v1/audio/speech"
    if path.endswith("/v1"):
        return base + "/audio/speech"
    return base + "/audio/speech"


def _http_audio_request(url: str, data, headers: dict, method: str = "POST", timeout: float = 60.0, max_bytes: int = 8 * 1024 * 1024) -> tuple[bytes, str]:
    body = None
    if data is not None:
        body = data if isinstance(data, (bytes, bytearray)) else json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            raw = resp.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        detail = re.sub(r"\s+", " ", detail).strip()[:180]
        raise RuntimeError(f"语音接口返回 HTTP {exc.code}：{detail or '请求失败'}")
    except Exception as exc:
        raise RuntimeError(f"语音接口连接失败：{type(exc).__name__}: {str(exc)[:140]}")
    if len(raw) > max_bytes:
        raise RuntimeError("语音合成音频文件过大")
    if not raw:
        raise RuntimeError("语音接口返回空音频")
    return raw, ctype


def _pack_pcm_wav(pcm: bytes, sample_rate: int = 24000, channels: int = 1, bits: int = 16) -> bytes:
    byte_rate = sample_rate * channels * bits // 8
    block_align = channels * bits // 8
    header = (
        b"RIFF" + (36 + len(pcm)).to_bytes(4, "little") + b"WAVE"
        + b"fmt " + (16).to_bytes(4, "little")
        + (1).to_bytes(2, "little")
        + channels.to_bytes(2, "little")
        + sample_rate.to_bytes(4, "little")
        + byte_rate.to_bytes(4, "little")
        + block_align.to_bytes(2, "little")
        + bits.to_bytes(2, "little")
        + b"data" + len(pcm).to_bytes(4, "little")
    )
    return header + pcm


def _tts_gemini_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    base = str(cfg.get("api_base") or "https://generativelanguage.googleapis.com").strip().rstrip("/")
    root = base if base.endswith("/v1beta") else base + "/v1beta"
    model = str(cfg.get("model") or "gemini-2.5-flash-preview-tts").strip()
    key = str(cfg.get("api_key") or "").strip()
    url = f"{root}/models/{quote(model, safe='')}:generateContent?key={quote(key, safe='')}"
    voice = str(cfg.get("voice") or "Puck").strip() or "Puck"
    payload = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }
    raw, _ = _http_audio_request(url, payload, {"Content-Type": "application/json"}, timeout=60)
    data = json.loads(raw.decode("utf-8", "replace"))
    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not isinstance(candidates, list) or not candidates:
        raise RuntimeError("Gemini TTS 未返回音频")
    parts = (((candidates[0] or {}).get("content") or {}).get("parts") or [])
    for part in parts:
        if not isinstance(part, dict):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if not isinstance(inline, dict):
            continue
        b64 = str(inline.get("data") or "")
        if not b64:
            continue
        mime = str(inline.get("mimeType") or inline.get("mime_type") or "").lower()
        pcm = base64.b64decode(b64)
        if pcm[:4] == b"RIFF":
            return pcm, "wav"
        rate = 24000
        match = re.search(r"rate=(\d+)", mime)
        if match:
            rate = int(match.group(1))
        return _pack_pcm_wav(pcm, rate), "wav"
    raise RuntimeError("Gemini TTS 返回中没有音频数据")


def _tts_qwen_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    base = str(cfg.get("api_base") or "https://dashscope.aliyuncs.com").strip().rstrip("/")
    if base.endswith("/api/v1"):
        url = base + "/services/aigc/multimodal-generation/generation"
    elif base.endswith("/services/aigc/multimodal-generation/generation"):
        url = base
    else:
        url = base + "/api/v1/services/aigc/multimodal-generation/generation"
    model = str(cfg.get("model") or "qwen-tts").strip()
    voice = str(cfg.get("voice") or "Cherry").strip() or "Cherry"
    lang = "English" if re.search(r"[A-Za-z]", text) and not re.search(r"[\u4e00-\u9fff]", text) else "Auto"
    payload = {"model": model, "input": {"text": text, "voice": voice, "language_type": lang}}
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + str(cfg.get("api_key") or "")}
    raw, _ = _http_audio_request(url, payload, headers, timeout=60)
    data = json.loads(raw.decode("utf-8", "replace"))
    audio_url = ""
    if isinstance(data, dict):
        output = data.get("output") if isinstance(data.get("output"), dict) else {}
        audio = output.get("audio") if isinstance(output.get("audio"), dict) else {}
        audio_url = str(audio.get("url") or output.get("audio_url") or "")
        if not audio_url:
            message = data.get("message") or data.get("code") or data.get("error")
            if isinstance(message, dict):
                message = message.get("message") or message
            raise RuntimeError("Qwen TTS 返回中没有音频链接" + (f"：{str(message)[:120]}" if message else ""))
    if not audio_url:
        raise RuntimeError("Qwen TTS 返回中没有音频链接")
    audio_bytes, _ = _http_audio_request(audio_url, None, {"User-Agent": "MaoMaoCourseHelper"}, method="GET", timeout=60)
    if audio_bytes[:4] == b"RIFF":
        return audio_bytes, "wav"
    if audio_bytes[:3] == b"ID3" or audio_bytes[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return audio_bytes, "mp3"
    return audio_bytes, "wav"


def _tts_elevenlabs_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    base = str(cfg.get("api_base") or "https://api.elevenlabs.io/v1").strip().rstrip("/")
    if not base:
        base = "https://api.elevenlabs.io/v1"
    if "api.elevenlabs.io" in base and not re.search(r"/v\d+$", base):
        base += "/v1"
    voice_id = str(cfg.get("voice") or "21m00Tcm4TlvDq8ikWAM").strip() or "21m00Tcm4TlvDq8ikWAM"
    url = base + "/text-to-speech/" + quote(voice_id, safe="") + "?output_format=mp3_44100_128"
    headers = {"xi-api-key": str(cfg.get("api_key") or ""), "Content-Type": "application/json", "Accept": "audio/mpeg"}
    payload = {"text": text, "model_id": str(cfg.get("model") or "eleven_multilingual_v2")}
    raw, _ = _http_audio_request(url, payload, headers, timeout=60)
    return raw, ("wav" if raw[:4] == b"RIFF" else "mp3")


def _tts_azure_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    base = str(cfg.get("api_base") or "https://eastasia.tts.speech.microsoft.com/cognitiveservices/v1").strip()
    if not base:
        base = "https://eastasia.tts.speech.microsoft.com/cognitiveservices/v1"
    if not re.match(r"^https?://", base, re.I):
        base = "https://" + base
    url = base if "/cognitiveservices/v1" in base else base.rstrip("/") + "/cognitiveservices/v1"
    voice_name = str(cfg.get("voice") or cfg.get("model") or "en-US-JennyNeural").strip()
    if not re.search(r"^[a-z]{2}-[A-Z]{2}-", voice_name):
        voice_name = "en-US-JennyNeural"
    lang = "-".join(voice_name.split("-")[:2])
    ssml = f'<speak version="1.0" xml:lang="{lang}"><voice name="{voice_name}">{html_lib.escape(text)}</voice></speak>'
    headers = {
        "Ocp-Apim-Subscription-Key": str(cfg.get("api_key") or ""),
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
        "User-Agent": "MaoMaoCourseHelper",
    }
    raw, _ = _http_audio_request(url, ssml.encode("utf-8"), headers, timeout=60)
    return raw, "mp3"


def _tts_deepgram_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    base = str(cfg.get("api_base") or "https://api.deepgram.com/v1/speak").strip().rstrip("/")
    if not base.endswith("/speak"):
        base += "/speak"
    model = str(cfg.get("model") or cfg.get("voice") or "aura-asteria-en").strip() or "aura-asteria-en"
    url = base + "?model=" + quote(model, safe="")
    headers = {"Authorization": "Token " + str(cfg.get("api_key") or ""), "Content-Type": "application/json"}
    raw, _ = _http_audio_request(url, {"text": text}, headers, timeout=60)
    return raw, ("wav" if raw[:4] == b"RIFF" else "mp3")


def _tts_minimax_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    base = str(cfg.get("api_base") or "https://api.minimaxi.com/v1").strip()
    query = ""
    if "?" in base:
        base, query = base.split("?", 1)
        query = "?" + query
    base = base.rstrip("/")
    url = base if base.endswith("/t2a_v2") else base + "/t2a_v2"
    url += query
    payload = {
        "model": str(cfg.get("model") or "speech-02-turbo").strip(),
        "text": text,
        "stream": False,
        "voice_setting": {
            "voice_id": str(cfg.get("voice") or "English_Graceful_Lady").strip() or "English_Graceful_Lady",
            "speed": 1, "vol": 1, "pitch": 0,
        },
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3", "channel": 1},
    }
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + str(cfg.get("api_key") or "")}
    raw, _ = _http_audio_request(url, payload, headers, timeout=60)
    data = json.loads(raw.decode("utf-8", "replace"))
    hex_audio = ""
    if isinstance(data, dict):
        audio = data.get("data") if isinstance(data.get("data"), dict) else {}
        hex_audio = str(audio.get("audio") or "")
        if not hex_audio:
            base_resp = data.get("base_resp") if isinstance(data.get("base_resp"), dict) else {}
            message = base_resp.get("status_msg") or data.get("message") or ""
            if message:
                raise RuntimeError("MiniMax TTS 返回错误：" + str(message)[:140])
    if not hex_audio:
        raise RuntimeError("MiniMax TTS 未返回音频数据")
    if re.fullmatch(r"[0-9a-fA-F]+", hex_audio) and len(hex_audio) % 2 == 0:
        audio_bytes = bytes.fromhex(hex_audio)
    else:
        audio_bytes = base64.b64decode(hex_audio)
    return audio_bytes, ("wav" if audio_bytes[:4] == b"RIFF" else "mp3")


def _tts_ai_synthesize(text: str, cfg: dict) -> tuple[bytes, str]:
    vendor = str(cfg.get("vendor") or "").strip().lower()
    base = str(cfg.get("api_base") or "").strip()
    host = ""
    try:
        host = (urlparse(base).hostname or "").lower()
    except Exception:
        host = ""
    if vendor == "gemini" or "generativelanguage.googleapis.com" in host:
        return _tts_gemini_synthesize(text, cfg)
    if vendor == "elevenlabs" or "elevenlabs.io" in host:
        return _tts_elevenlabs_synthesize(text, cfg)
    if vendor == "azure_tts" or "tts.speech.microsoft.com" in host or "speech.platform.bing.com" in host:
        return _tts_azure_synthesize(text, cfg)
    if vendor == "deepgram" or "api.deepgram.com" in host:
        return _tts_deepgram_synthesize(text, cfg)
    if vendor == "qwen" and "compatible-mode" not in base:
        return _tts_qwen_synthesize(text, cfg)
    if vendor == "minimax" or "minimaxi.com" in host or "minimax.chat" in host:
        return _tts_minimax_synthesize(text, cfg)
    url = _tts_ai_endpoint(base)
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + str(cfg.get("api_key") or "")}
    last_error = ""
    for fmt in ("wav", "mp3"):
        payload = {
            "model": str(cfg.get("model") or "tts-1"),
            "input": str(text),
            "voice": str(cfg.get("voice") or "alloy"),
            "response_format": fmt,
        }
        try:
            body, ctype = _http_audio_request(url, payload, headers, timeout=60)
        except RuntimeError as exc:
            last_error = str(exc)
            if "HTTP 400" in last_error or "HTTP 415" in last_error or "HTTP 422" in last_error:
                if fmt == "wav":
                    continue
            raise
        if ctype.startswith("audio/") or body[:4] == b"RIFF" or body[:3] == b"ID3" or body[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
            return body, fmt
        try:
            parsed = json.loads(body.decode("utf-8", "replace"))
            b64 = ""
            if isinstance(parsed, dict):
                b64 = str(parsed.get("audio") or parsed.get("data") or "")
                if b64.startswith("data:") and "," in b64:
                    b64 = b64.split(",", 1)[1]
            if b64:
                raw = base64.b64decode(b64)
                if raw:
                    return raw, fmt
        except Exception:
            pass
        last_error = "AI 语音合成接口未返回有效音频"
    raise RuntimeError(last_error or "AI 语音合成失败")


def _tts_synthesize(text: str, cfg: dict, log_sink=None) -> dict:
    text = str(text or "").strip()
    if not text:
        raise RuntimeError("语音合成文本为空")
    if str(cfg.get("engine") or "local") == "ai":
        try:
            raw, fmt = _tts_ai_synthesize(text, cfg)
            mime = "audio/wav" if fmt == "wav" else "audio/mpeg"
            _stage(log_sink, f"AI 语音合成完成（{len(raw) // 1024} KB）", "debug")
            return {"bytes": raw, "mime": mime, "fmt": fmt, "engine": "ai"}
        except Exception as exc:
            _stage(log_sink, f"AI 语音合成失败，已改用本地语音：{str(exc)[:160]}", "warning")
    raw = _tts_local_synthesize(text, str(cfg.get("local_voice") or ""))
    return {"bytes": raw, "mime": "audio/wav", "fmt": "wav", "engine": "local"}


_ORIGINAL_AUDIO_CACHE: dict = {}


def _find_page_original_audio_url(page: Page, scope: str = "question") -> str:
    """在页面中查找跟读原音频地址（优先当前词汇卡/题目原音播放器）。"""
    try:
        url = page.evaluate(r""" (scope) => {
          const clean = u => String(u || '').trim();
          const ok = u => /^https?:\/\//i.test(u) && !/^blob:/i.test(u);
          const pick = (els) => {
            for (const el of els) {
              const src = clean(el.currentSrc || el.src || el.getAttribute('src') || '');
              if (ok(src)) return src.split('#')[0];
            }
            return '';
          };
          const roots = [];
          if (scope === 'vocab') {
            const slide = document.querySelector('.swiper-slide-active');
            if (slide) roots.push(slide);
          }
          const wrap = document.querySelector('.question-wrap');
          if (wrap) roots.push(wrap);
          roots.push(document);
          for (const root of roots) {
            const a1 = pick(Array.from(root.querySelectorAll('.audio-origin audio, audio.audio-origin, .vocWrap .question-audio audio, .vocWrap .soundWrap audio, .soundWrap .question-audio audio, .soundWrap audio')));
            if (a1) return a1;
            const a2 = pick(Array.from(root.querySelectorAll('.question-audio audio')).filter(a => !a.closest('.practice-recorder, .audio-replay, .ucomp-recorder')));
            if (a2) return a2;
            const a3 = pick(Array.from(root.querySelectorAll('.oral-study-sentence audio, .sentence-container audio, .sentence-html-container audio, .question-common-abs-material audio')).filter(a => !a.closest('.practice-recorder, .audio-replay, .ucomp-recorder')));
            if (a3) return a3;
          }
          return '';
        }""", scope)
        return str(url or "").strip()
    except Exception:
        return ""


def _download_original_audio(url: str, log_sink=None) -> dict:
    url = str(url or "").strip()
    if not url:
        raise RuntimeError("未找到页面原音频地址")
    cached = _ORIGINAL_AUDIO_CACHE.get(url)
    if cached:
        return cached
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise RuntimeError("不支持的原音频地址")
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://ucontent.unipus.cn/",
    })
    with urllib.request.urlopen(req, timeout=12) as resp:
        raw = resp.read(8 * 1024 * 1024 + 1)
        ctype = str(resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if len(raw) > 8 * 1024 * 1024:
        raise RuntimeError("原音频文件过大")
    if not raw:
        raise RuntimeError("原音频为空")
    if ctype.startswith("audio/"):
        mime = ctype
    elif parsed.path.lower().endswith(".wav"):
        mime = "audio/wav"
    else:
        mime = "audio/mpeg"
    audio = {
        "bytes": raw,
        "mime": mime,
        "fmt": "wav" if mime == "audio/wav" else "mp3",
        "engine": "original",
        "url": url,
    }
    _ORIGINAL_AUDIO_CACHE[url] = audio
    return audio


def _original_audio_from_page(page: Page, scope: str = "question", log_sink=None) -> Optional[dict]:
    url = _find_page_original_audio_url(page, scope)
    if not url:
        return None
    try:
        audio = _download_original_audio(url, log_sink=log_sink)
        _stage(log_sink, f"已获取页面原音频（{max(1, len(audio.get('bytes') or b'') // 1024)} KB）", "debug")
        return audio
    except Exception as exc:
        _stage(log_sink, f"获取页面原音频失败，将改用语音合成：{str(exc)[:120]}", "warning")
        return None


def _audio_duration_seconds(data: bytes, mime: str = "") -> float:
    try:
        if len(data) >= 44 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
            idx = 12
            byte_rate = 0
            data_len = 0
            while idx + 8 <= len(data):
                cid = data[idx:idx + 4]
                size = int.from_bytes(data[idx + 4:idx + 8], "little")
                body = idx + 8
                if cid == b"fmt " and body + 16 <= len(data):
                    byte_rate = int.from_bytes(data[body + 8:body + 12], "little")
                elif cid == b"data":
                    data_len = min(size, max(0, len(data) - body))
                    break
                idx = body + size + (size & 1)
            if byte_rate > 0 and data_len > 0:
                return max(0.35, min(12.0, data_len / float(byte_rate)))
        return max(0.8, min(8.0, len(data) / 16000.0))
    except Exception:
        return 2.0


def _install_tts_microphone(page: Page, audio: dict) -> float:
    raw = audio.get("bytes") or b""
    if not raw:
        raise RuntimeError("语音合成音频为空")
    b64 = base64.b64encode(raw).decode("ascii")
    mime = str(audio.get("mime") or "audio/wav")
    duration = _audio_duration_seconds(raw, mime)
    page.evaluate(r"""([b64, mime]) => {
      const st = window.__mmTts = window.__mmTts || {
        ctx: null, armed: false, playing: false, finished: false,
        startedAt: 0, endedAt: 0, duration: 0, trigger: '', error: '',
        buffer: null, dest: null, stream: null, src: null, timers: []
      };
      try { (st.timers || []).forEach(clearTimeout); } catch (e) {}
      st.timers = [];
      st.armed = false;
      st.playing = false;
      st.finished = false;
      st.startedAt = 0;
      st.endedAt = 0;
      st.trigger = '';
      st.error = '';
      st.buffer = null;
      st.dest = null;
      st.stream = null;
      if (st.src) { try { st.src.onended = null; st.src.stop(); } catch (e) {} st.src = null; }
      st.pendingB64 = b64;
      st.pendingMime = mime;

      if (!st.play) {
        st.play = function() {
          if (!st.armed || st.playing || st.finished || !st.buffer || !st.dest || !st.ctx) return false;
          try {
            const ctx = st.ctx;
            if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
            if (st.src) { try { st.src.onended = null; st.src.stop(); } catch (e) {} }
            const src = ctx.createBufferSource();
            src.buffer = st.buffer;
            src.connect(st.dest);
            st.src = src;
            st.playing = true;
            st.finished = false;
            st.startedAt = Date.now();
            st.endedAt = 0;
            src.onended = function() {
              st.playing = false;
              st.finished = true;
              st.endedAt = Date.now();
            };
            src.start();
            try { (st.timers || []).forEach(clearTimeout); } catch (e) {}
            st.timers = [];
            return true;
          } catch (e) {
            st.error = String(e).slice(0, 160);
            return false;
          }
        };
        window.__mmTtsPlay = st.play;
      }

      if (!window.__mmWsPatched && window.WebSocket && window.WebSocket.prototype) {
        try {
          const OrigWS = window.WebSocket;
          function PatchedWS(url, protocols) {
            const ws = protocols === undefined ? new OrigWS(url) : new OrigWS(url, protocols);
            try {
              ws.__mmSpeech = /speech/i.test(String(url || ''));
              if (ws.__mmSpeech) {
                window.__mmSpeechSockets = window.__mmSpeechSockets || [];
                window.__mmSpeechSockets.push(ws);
                try {
                  ws.addEventListener('message', function(ev) {
                    try {
                      if (typeof ev.data === 'string' && ev.data.indexOf('finalResult') !== -1) {
                        window.__mmScoreSeq = (Number(window.__mmScoreSeq) || 0) + 1;
                        window.__mmScoreAt = Date.now();
                      }
                    } catch (e) {}
                  });
                } catch (e) {}
              }
            } catch (e) {}
            return ws;
          }
          PatchedWS.prototype = OrigWS.prototype;
          PatchedWS.CONNECTING = OrigWS.CONNECTING;
          PatchedWS.OPEN = OrigWS.OPEN;
          PatchedWS.CLOSING = OrigWS.CLOSING;
          PatchedWS.CLOSED = OrigWS.CLOSED;
          window.WebSocket = PatchedWS;
          const origSend = OrigWS.prototype.send;
          OrigWS.prototype.send = function(data) {
            try {
              const s = window.__mmTts;
              if (s && s.armed && !s.playing && !s.finished) {
                const isBinary = typeof data !== 'string' && data && (data.byteLength !== undefined || data.size !== undefined || data.length !== undefined);
                if (isBinary) {
                  s.trigger = /speech/i.test(String(this.url || '')) ? 'ws-speech' : 'ws-binary';
                  if (s.play) s.play();
                }
              }
            } catch (e) {}
            return origSend.apply(this, arguments);
          };
          window.__mmWsPatched = true;
        } catch (e) {}
      }

      navigator.mediaDevices.getUserMedia = async (constraints) => {
        st.armed = true;
        st.playing = false;
        st.finished = false;
        st.startedAt = 0;
        st.endedAt = 0;
        st.trigger = '';
        st.error = '';
        window.__mmGum = window.__mmGum || [];
        window.__mmGum.push('called');
        try {
          const Ctx = window.AudioContext || window.webkitAudioContext;
          const ctx = st.ctx || (st.ctx = new Ctx());
          if (ctx.state === 'suspended') { try { await ctx.resume(); } catch (e) {} }
          const bin = atob(st.pendingB64);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          const buffer = await ctx.decodeAudioData(bytes.buffer);
          st.buffer = buffer;
          st.duration = buffer.duration;
          if (st.src) { try { st.src.onended = null; st.src.stop(); } catch (e) {} st.src = null; }
          const dest = ctx.createMediaStreamDestination();
          st.dest = dest;
          st.stream = dest.stream;
          st.armed = true;
          let liveSpeech = false;
          try {
            liveSpeech = (window.__mmSpeechSockets || []).some(function(ws) {
              return ws && (ws.readyState === 0 || ws.readyState === 1) && !ws.__mmClosed;
            });
          } catch (e) {}
          st.timers.push(setTimeout(function() {
            if (!st.armed || st.playing || st.finished) return;
            let stillSpeech = false;
            try {
              stillSpeech = (window.__mmSpeechSockets || []).some(function(ws) {
                return ws && (ws.readyState === 0 || ws.readyState === 1) && !ws.__mmClosed;
              });
            } catch (e) {}
            if (!stillSpeech) {
              st.trigger = 'fallback-direct';
              if (st.play) st.play();
            }
          }, liveSpeech ? 650 : 450));
          st.timers.push(setTimeout(function() {
            if (st.armed && !st.playing && !st.finished) {
              st.trigger = 'fallback-timeout';
              if (st.play) st.play();
            }
          }, 6000));
          window.__mmGum.push('ok ' + buffer.duration.toFixed(2));
          return dest.stream;
        } catch (err) {
          window.__mmGum.push('err ' + String(err).slice(0, 120));
          throw err;
        }
      };
    }""", [b64, mime])
    return duration


def _tts_playback_state(page: Page) -> dict:
    try:
        data = page.evaluate(r"""() => {
          const s = window.__mmTts;
          if (!s) return {};
          return {
            armed: !!s.armed,
            playing: !!s.playing,
            finished: !!s.finished,
            started: !!s.startedAt,
            startedAt: s.startedAt || 0,
            endedAt: s.endedAt || 0,
            duration: s.duration || 0,
            trigger: s.trigger || '',
            error: s.error || ''
          };
        }""")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _wait_tts_playback_done(page: Page, stop_flag=None, start_timeout: float = 6.5, record_limit: float = 9.2) -> float:
    """等待注入语音真正开始并播放完成，返回从开始等待（约按下录音后）到返回的秒数。"""
    t0 = time.time()
    started = False
    while time.time() - t0 < start_timeout and time.time() - t0 < record_limit - 0.8:
        _check_stop(stop_flag)
        state = _tts_playback_state(page)
        if state.get("playing") or state.get("finished") or state.get("started"):
            started = True
            break
        _pause(page, 0.12, stop_flag)
    if not started:
        try:
            page.evaluate(r"""() => {
              const s = window.__mmTts;
              if (s && s.armed && !s.playing && !s.finished && s.play) {
                if (!s.trigger) s.trigger = 'manual';
                s.play();
              }
            }""")
        except Exception:
            pass
    finish_pad = 0.45
    while time.time() - t0 < record_limit - finish_pad:
        _check_stop(stop_flag)
        state = _tts_playback_state(page)
        if state.get("finished"):
            break
        started_at = float(state.get("startedAt") or 0)
        dur = float(state.get("duration") or 0)
        if started_at > 0 and dur > 0 and (time.time() * 1000.0 - started_at) / 1000.0 >= dur + 0.05:
            break
        _pause(page, 0.15, stop_flag)
    remain = record_limit - (time.time() - t0)
    if remain > 0:
        _pause(page, min(finish_pad, max(0.25, remain)), stop_flag)
    return time.time() - t0


def _vocabulary_slide_info(page: Page) -> dict:
    try:
        data = page.evaluate(r"""() => {
          const norm = s => (s || '').replace(/\s+/g, ' ').trim();
          const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
          const slide = document.querySelector('.swiper-slide-active');
          const wordEl = slide ? slide.querySelector('.vocWord') : null;
          const scoreEl = slide ? slide.querySelector('.question-vocabulary-practice-score') : null;
          let scoreText = '';
          let done = false;
          if (scoreEl) {
            const hidden = scoreEl.classList.contains('hidden') || !vis(scoreEl);
            scoreText = norm(scoreEl.innerText).slice(0, 30);
            done = !hidden && (!!scoreText || !!scoreEl.querySelector('.practice-score-done'));
          }
          const nextBtn = document.querySelector('.action.next');
          const ratio = norm((document.querySelector('.ratio') || {}).innerText || '');
          return {
            hasVocab: !!document.querySelector('.question-vocabulary'),
            word: wordEl ? norm(wordEl.innerText) : '',
            done: done, score: scoreText, ratio: ratio,
            seq: Number(window.__mmScoreSeq || 0),
            nextVisible: !!nextBtn && vis(nextBtn),
            nextDisabled: !!nextBtn && /disabled/.test(String(nextBtn.className || '')),
          };
        }""")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _click_vocab_record(page: Page) -> bool:
    selectors = (
        ".swiper-slide-active .ucomp-recorder .recordCircle",
        ".swiper-slide-active .ucomp-recorder .button-record",
        ".swiper-slide-active .button-record",
        ".swiper-slide-active .recordCircle",
    )
    for selector in selectors:
        try:
            loc = page.locator(selector).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=3500)
                return True
        except Exception:
            continue
    return False


VOCAB_MIN_ACCEPT_SCORE = 70
VOCAB_MAX_ATTEMPTS = 3


def _score_number(text) -> Optional[int]:
    match = re.search(r"\d+(?:\.\d+)?", str(text or ""))
    if not match:
        return None
    try:
        return int(round(float(match.group(0))))
    except Exception:
        return None


def _solve_vocabulary(page: Page, tts_cfg: dict, stop_flag=None, log_sink=None, max_words: int = 0) -> dict:
    state = _vocabulary_slide_info(page)
    if not state.get("hasVocab"):
        return {"handled": False, "answered": 0, "total": 0}
    total = 0
    match = re.search(r"/\s*(\d+)", str(state.get("ratio") or ""))
    if match:
        try:
            total = int(match.group(1))
        except Exception:
            total = 0
    suffix = f"，共 {total} 个词" if total else ""
    _stage(log_sink, f"检测到语音跟读题（词汇卡{suffix}），优先使用页面原音频注入作答…")
    answered = 0
    for _ in range(120):
        _check_stop(stop_flag)
        _wait_if_rate_limited(page, stop_flag, log_sink)
        info = _vocabulary_slide_info(page)
        if not info.get("hasVocab"):
            break
        word = str(info.get("word") or "").strip()
        if not word:
            break
        if max_words and answered >= max_words:
            break
        existing_score = _score_number(info.get("score"))
        already_done = bool(info.get("done"))
        if already_done and (existing_score is None or existing_score >= VOCAB_MIN_ACCEPT_SCORE):
            _stage(log_sink, f"词汇「{word}」已完成，跳过", "debug")
        else:
            if already_done and existing_score is not None and existing_score < VOCAB_MIN_ACCEPT_SCORE:
                _stage(log_sink, f"词汇「{word}」当前得分 {existing_score} 低于 {VOCAB_MIN_ACCEPT_SCORE}，重新作答…")
            ok = False
            score = ""
            for attempt in range(VOCAB_MAX_ATTEMPTS):
                _check_stop(stop_flag)
                before = _vocabulary_slide_info(page)
                seq_before = int(before.get("seq") or 0)
                done_before = bool(before.get("done"))
                score_before = str(before.get("score") or "").strip()
                attempt_started = time.time()
                try:
                    audio = _original_audio_from_page(page, scope="vocab", log_sink=log_sink)
                    if audio:
                        _stage(log_sink, f"词汇「{word}」使用页面原音频注入", "debug")
                    else:
                        audio = _tts_synthesize(word, tts_cfg, log_sink=log_sink)
                    _install_tts_microphone(page, audio)
                    if not _click_vocab_record(page):
                        raise RuntimeError("未找到录音按钮")
                    elapsed = _wait_tts_playback_done(page, stop_flag=stop_flag, start_timeout=7.0, record_limit=9.2)
                    if elapsed < 9.2:
                        _click_vocab_record(page)
                    deadline = time.time() + 22.0
                    got = False
                    while time.time() < deadline:
                        _check_stop(stop_flag)
                        cur = _vocabulary_slide_info(page)
                        cur_seq = int(cur.get("seq") or 0)
                        cur_score = str(cur.get("score") or "").strip()
                        fresh = cur_seq > seq_before
                        if cur.get("done") and (fresh or (not done_before and cur_score)):
                            if done_before and fresh and cur_score == score_before:
                                _pause(page, 0.45, stop_flag)
                                cur = _vocabulary_slide_info(page)
                                cur_score = str(cur.get("score") or "").strip()
                            got = True
                            score = cur_score
                            break
                        if (cur.get("done") and done_before and cur_score and cur_score != score_before
                                and time.time() - attempt_started > 5.0):
                            got = True
                            score = cur_score
                            break
                        _pause(page, 0.5, stop_flag)
                    if got:
                        ok = True
                        num = _score_number(score)
                        if num is not None and num < VOCAB_MIN_ACCEPT_SCORE and attempt < VOCAB_MAX_ATTEMPTS - 1:
                            _stage(log_sink, f"词汇「{word}」得分 {num} 低于 {VOCAB_MIN_ACCEPT_SCORE}，重新作答（第 {attempt + 2} 次）…")
                            ok = False
                            continue
                        break
                except core.StopRequested:
                    raise
                except Exception as exc:
                    _stage(log_sink, f"词汇「{word}」语音作答失败（第 {attempt + 1} 次）：{str(exc)[:120]}", "warning")
            if ok:
                answered += 1
                num = _score_number(score)
                low_note = f"，重试后仍低于 {VOCAB_MIN_ACCEPT_SCORE}" if num is not None and num < VOCAB_MIN_ACCEPT_SCORE else ""
                _stage(log_sink, f"词汇「{word}」已完成语音作答" + (f"（得分 {score}）" if score else "") + low_note)
            else:
                _stage(log_sink, f"词汇「{word}」未获得评分，继续下一个词", "warning")
        if not info.get("nextVisible") or info.get("nextDisabled"):
            break
        before = word
        try:
            page.locator(".action.next").first.click(timeout=3000)
        except Exception:
            break
        moved = False
        move_deadline = time.time() + 4.5
        while time.time() < move_deadline:
            _check_stop(stop_flag)
            _pause(page, 0.25, stop_flag)
            cur = _vocabulary_slide_info(page)
            if not cur.get("hasVocab") or str(cur.get("word") or "").strip() != before:
                moved = True
                break
        if not moved:
            break
        _human_pause(page, 0.7, stop_flag)
    _stage(log_sink, f"语音跟读题处理完成：新完成 {answered} 个词" + (f"（共 {total} 个）" if total else ""))
    return {"handled": True, "answered": answered, "total": total}


def _click_visible_record(page: Page) -> bool:
    selectors = (
        ".question-wrap .ucomp-recorder .recordCircle",
        ".question-wrap .ucomp-recorder .button-record",
        ".question-wrap .button-record",
        ".question-wrap .recordCircle",
    )
    for selector in selectors:
        try:
            loc = page.locator(selector).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=3000)
                return True
        except Exception:
            continue
    return False


def _try_solve_recording_question(page: Page, tts_cfg: dict, stop_flag=None, log_sink=None) -> bool:
    _wait_if_rate_limited(page, stop_flag, log_sink)
    try:
        info = page.evaluate(r"""() => {
          const norm = s => (s || '').replace(/\s+/g, ' ').trim();
          const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
          const wrap = document.querySelector('.question-wrap');
          if (!wrap) return {has: false};
          const btns = Array.from(wrap.querySelectorAll('.ucomp-recorder .button-record, .button-record, .ucomp-recorder .recordCircle')).filter(vis);
          const t = norm(wrap.innerText);
          const mat = wrap.querySelector('.sentence-html-container, .question-common-abs-material, .abs-direction, .question-title, .ques-title');
          return {has: btns.length > 0, text: norm(mat ? mat.innerText : t).slice(0, 300)};
        }""")
    except Exception:
        info = {}
    if not isinstance(info, dict) or not info.get("has"):
        return False
    text = str(info.get("text") or "").strip()
    if not text:
        return False
    _stage(log_sink, "检测到口语录音题，优先使用页面原音频注入作答…")
    try:
        audio = _original_audio_from_page(page, scope="question", log_sink=log_sink)
        if audio:
            _stage(log_sink, "口语录音题使用页面原音频注入", "debug")
        else:
            audio = _tts_synthesize(text[:220], tts_cfg, log_sink=log_sink)
        _install_tts_microphone(page, audio)
        if not _click_visible_record(page):
            return False
        elapsed = _wait_tts_playback_done(page, stop_flag=stop_flag, start_timeout=7.0, record_limit=9.2)
        if elapsed < 9.2:
            _click_visible_record(page)
        deadline = time.time() + 22.0
        while time.time() < deadline:
            _check_stop(stop_flag)
            try:
                done = bool(page.evaluate(r"""() => {
                  const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
                  const sel = '.p-oral-personal-state-score_layout, .record-score, .oral-study-sentence .score, .score-wrapper';
                  return Array.from(document.querySelectorAll(sel)).some(el => vis(el) && (el.innerText || '').trim());
                }"""))
            except Exception:
                done = False
            if done:
                _stage(log_sink, "口语录音题已注入语音并完成评分")
                return True
            _pause(page, 0.6, stop_flag)
        _stage(log_sink, "口语录音题已注入语音，但未检测到评分结果", "warning")
        return True
    except core.StopRequested:
        raise
    except Exception as exc:
        _stage(log_sink, f"口语录音题自动作答失败：{str(exc)[:140]}", "warning")
        return False


SYSTEM_PROMPT = """你是一个严谨的英语课程答题助手。请只返回一个 JSON 对象，不要输出 Markdown 代码块或任何额外解释。
输入会给出若干题目（id、kind、multiple、prompt、options、blanks 等），并可能附带该小节的课件资料 section_material（文本）以及图片（section_images，按序号对应随请求附带的图片）。
输出格式固定为：
{"answers":[{"id":"题目id","choices":["A"],"texts":["答案1"]}]}
规则：
1. kind 为 choice 的选择题：在 choices 中填正确选项字母；multiple 为 true 时按字母顺序列出所有正确选项。
2. kind 为 fill 的填空题：在 texts 中按题目文本中 [[1]]、[[2]] ... 的顺序给出每个空应填的单词或短语；保持正确的时态、单复数和大小写。若题目带有 word_bank（选词填空/拖动填词），必须从 word_bank 中选择合适的词并按语境变形后填入。
3. kind 为 text 的翻译/改写/写作题：在 texts 中按 [[1]]、[[2]] ... 的顺序给出每个输入框应填的完整英文答案。
4. kind 为 dropdown 的下拉选择题：题目 dropdowns 按空给出可选项（label 为选项字母、text 为选项内容）；在 texts 中按空顺序给出每个空应选的选项字母或选项原文。
5. kind 为 sequence 的拖动匹配/排序题：items 按固定顺序列出各题项，options 是供拖动的候选选项（label 为选项字母、text 为内容）；在 texts 中按 items 的顺序给出每个题项应匹配的选项字母或选项文本，每个选项只使用一次。
6. 必须为每个 id 返回答案，不要遗漏；只输出一个合法 JSON 对象，不要加入注释。
7. 请结合 section_material 中的课件资料和随附图片理解题目、补全语境后再作答；图片仅用于理解题目内容。"""


def ask_ai_questions(ai_cfg: dict, payload: dict, log_sink=None, images=None) -> dict:
    questions = payload.get("questions") if isinstance(payload.get("questions"), list) else []
    if not questions:
        return {}
    batches: list[list[dict]] = []
    current: list[dict] = []
    current_len = 0
    for question in questions:
        size = len(json.dumps(question, ensure_ascii=False)) + 40
        if current and current_len + size > 7000:
            batches.append(current)
            current = []
            current_len = 0
        current.append(question)
        current_len += size
    if current:
        batches.append(current)
    section_material = str(payload.get("section_material") or "").strip()
    clean_images = _normalize_images_for_ai(images)
    all_answers: dict = {}
    for batch_index, batch in enumerate(batches, 1):
        request_payload = {"title": payload.get("title") or payload.get("pageTitle") or "", "questions": batch}
        if section_material:
            request_payload["section_material"] = section_material[:16000]
        if clean_images:
            request_payload["section_images"] = [
                {"index": idx + 1, "alt": str(img.get("alt") or "")[:120]}
                for idx, img in enumerate(clean_images)
            ]
            _stage(log_sink, f"已附带本节课件资料 {len(section_material)} 字、图片 {len(clean_images)} 张")
        elif section_material:
            _stage(log_sink, f"已附带本节课件资料 {len(section_material)} 字")
        user_prompt = json.dumps(request_payload, ensure_ascii=False)
        if batch_index > 1:
            time.sleep(0.4)
        last_error = None
        text = ""
        attempt = 0
        while True:
            attempt += 1
            try:
                _stage(log_sink, f"请求 AI 答题（第 {batch_index}/{len(batches)} 组，{len(batch)} 题）…")
                text = call_ai(ai_cfg, SYSTEM_PROMPT, user_prompt, images=clean_images or None)
                break
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                if any(key in msg for key in ("真人验证", "需要先登录", "登录状态已失效")):
                    raise
                lowered = msg.lower()
                rate_limited = any(key in lowered for key in ("429", "too many", "rate limit", "rate_limit", "频繁", "限流", "请稍后", "try again later"))
                max_attempts = 3 if rate_limited else 2
                if attempt >= max_attempts:
                    raise RuntimeError(msg)
                wait = 2.5 * attempt if rate_limited else 0.8
                _stage(log_sink, f"AI 请求失败，准备重试：{msg[:120]}", "warning")
                time.sleep(wait)
        parsed = _parse_ai_json(text)
        if not isinstance(parsed, dict) or not isinstance(parsed.get("answers"), list):
            raise RuntimeError("AI 返回的答案不是约定的 JSON 格式")
        found = {}
        for item in parsed.get("answers") or []:
            if not isinstance(item, dict):
                continue
            qid = str(item.get("id") or "").strip()
            if qid:
                found[qid] = item
        for question in batch:
            qid = str(question.get("id") or "")
            raw = found.get(qid)
            if raw is None:
                index = batch.index(question)
                if index < len(parsed.get("answers") or []) and isinstance(parsed["answers"][index], dict):
                    raw = parsed["answers"][index]
            if isinstance(raw, dict):
                all_answers[qid] = _normalize_ai_answer(raw, question)
        missing = [str(q.get("id")) for q in batch if str(q.get("id")) not in all_answers]
        if missing:
            _stage(log_sink, f"AI 答案缺少题目：{', '.join(missing)}", "warning")
    _stage(log_sink, f"AI 已返回 {len(all_answers)} 道题答案")
    return all_answers


# --------------------------------------------------------------------------- #
# 浏览器登录与主页抓取
# --------------------------------------------------------------------------- #

def _dismiss_unipus_dialogs(page: Page, log_sink=None) -> None:
    try:
        notice = _detect_rate_limit(page)
        if notice:
            _stage(log_sink, f"检测到平台频率提示「{notice}」，暂不自动关闭，稍后重试", "warning")
            return
    except Exception:
        pass
    try:
        clicked = page.evaluate(r"""() => {
          const norm = s => (s || '').replace(/\s+/g, '').trim();
          const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 2 && r.height > 2 && s.display !== 'none' && s.visibility !== 'hidden'; };
          const targets = ['确定', '知道了', '我知道了', '继续', '关闭', '同意'];
          const layers = Array.from(document.querySelectorAll('.ant-modal-wrap, .ant-modal, .layui-layer, .ant-message, [role=dialog]')).filter(vis);
          for (const layer of layers) {
            const buttons = Array.from(layer.querySelectorAll('button, .ant-btn, a')).filter(vis);
            for (const btn of buttons) {
              const t = norm(btn.innerText || btn.textContent);
              if (targets.includes(t)) { btn.click(); return t; }
            }
          }
          const modalBtn = document.querySelector('.ant-modal-confirm-btns .ant-btn-primary');
          if (modalBtn && vis(modalBtn)) { modalBtn.click(); return norm(modalBtn.innerText) || '确定'; }
          return '';
        }""")
        if clicked:
            _stage(log_sink, f"已处理页面提示「{clicked}」")
            _pause(page, 0.3)
    except Exception:
        pass


def _has_login_form(page: Page) -> bool:
    try:
        if "sso.unipus.cn" in (page.url or ""):
            return True
        return bool(page.locator('input[name="username"]').count() and page.locator('input[name="password"]').count())
    except Exception:
        return False


def _unipus_login_success_url(url: str) -> bool:
    """判断登录后的 URL：U校园业务域，或 SSO 登录成功后的 user-center 跳转页。"""
    try:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
    except Exception:
        return False
    if host == "u.unipus.cn" or (host.endswith(".unipus.cn") and not host.startswith(("sso.", "ucontent."))):
        return True
    if host == "sso.unipus.cn" and "/user-center" in path:
        return True
    return False


def _unipus_login(page: Page, context, creds: dict, log_sink=None) -> bool:
    started = time.time()
    _stage(log_sink, "打开 U校园登录页…")
    try:
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    except Exception as exc:
        log.debug("打开 U校园登录页失败：%s", exc)
        raise RuntimeError("无法打开 U校园登录页，请检查网络")
    _stage(log_sink, f"登录页加载完成（{time.time() - started:.1f}s）")
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            if page.locator('input[name="username"]').count() and page.locator('input[name="password"]').count():
                break
        except Exception:
            pass
        _pause(page, 0.25)
    try:
        username = page.locator('input[name="username"]').first
        password = page.locator('input[name="password"]').first
        if not username.count() or not password.count():
            if "u.unipus.cn" in (page.url or ""):
                return True
            raise RuntimeError("未找到 U校园账号密码输入框")
        username.fill(creds["username"])
        password.fill(creds["password"])
        try:
            boxes = page.locator('input[type="checkbox"]')
            for index in range(boxes.count()):
                box = boxes.nth(index)
                name = box.get_attribute("name") or ""
                if name == "rememberMe":
                    continue
                try:
                    if not box.is_checked():
                        box.check(force=True, timeout=1500)
                except Exception:
                    try:
                        box.click(force=True, timeout=1500)
                    except Exception:
                        pass
        except Exception:
            pass
        _stage(log_sink, f"已填写账号密码（{time.time() - started:.1f}s），正在登录…")
        clicked = False
        for selector in ('#login', 'button.btn-login', 'button[type="submit"]'):
            try:
                loc = page.locator(selector).first
                if loc.count() and loc.is_visible():
                    loc.click(timeout=4000)
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            try:
                page.evaluate("() => { const b = document.querySelector('#login, .btn-login'); if (b) b.click(); }")
            except Exception:
                pass
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"填写 U校园登录信息失败：{str(exc)[:120]}")

    clicked_at = time.time()
    last_note = 0.0
    last_error = ""
    deadline = time.time() + 45.0
    while time.time() < deadline:
        _check_stop(None)
        try:
            current_url = page.url or ""
        except Exception:
            current_url = ""
        if _unipus_login_success_url(current_url):
            _stage(log_sink, f"登录成功（{time.time() - started:.1f}s）")
            _pause(page, 0.6)
            return True
        try:
            mfa_visible = page.locator('#mfa-code').count() and page.locator('#mfa-code').first.is_visible()
        except Exception:
            mfa_visible = False
        if mfa_visible:
            raise RuntimeError("账号启用了动态码验证，无法静默登录，请先在浏览器中完成一次登录")
        body_text = ""
        try:
            body_text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            pass
        m = re.search(r"(用户名或者密码错误|账号或密码错误|密码错误|账号不存在|用户不存在|请输入验证码|验证失败)", body_text)
        if not m:
            m = re.search(r"(登录失败)", body_text)
        if m:
            last_error = m.group(1)
            break
        if page.locator('.ant-modal, .layui-layer, [role=dialog]').count():
            try:
                modal_text = page.evaluate("() => { const m = document.querySelector('.ant-modal, .layui-layer, [role=dialog]'); return m ? (m.innerText || '') : ''; }") or ""
            except Exception:
                modal_text = ""
            if re.search(r"(用户名或者密码错误|密码错误|登录失败|验证码)", modal_text):
                last_error = "用户名或密码错误"
                break
        waited = time.time() - clicked_at
        if waited - last_note >= 5.0:
            last_note = waited
            _stage(log_sink, f"等待登录结果（已等待 {waited:.0f}s）…")
        _pause(page, 0.4)
    if last_error:
        _stage(log_sink, f"登录失败：{last_error}", "error")
        raise RuntimeError(f"登录失败：{last_error}，请检查账号密码")
    try:
        page.goto(HOME_URL, wait_until="domcontentloaded", timeout=30000)
        _pause(page, 1.5)
        if "u.unipus.cn" in (page.url or "") and not _has_login_form(page):
            _stage(log_sink, f"登录成功（{time.time() - started:.1f}s）")
            return True
    except Exception:
        pass
    raise RuntimeError("登录超时，请检查账号密码或网络")


def _wait_home_ready(page: Page, stop_flag=None, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _check_stop(stop_flag)
        try:
            if "u.unipus.cn" in (page.url or "") and page.locator(".my_course_item, .my_course_box").count():
                return True
        except Exception:
            pass
        _pause(page, 0.4)
    return False


HOME_COURSES_JS = r"""() => {
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const clean = u => (u || '').replace(/^http:\/\//, 'https://').replace(/^\/\//, 'https://');
  const abs = u => { try { return new URL(u, location.href).href; } catch (e) { return u || ''; } };
  const items = Array.from(document.querySelectorAll('.my_course_item.ite'));
  return items.map((el, idx) => {
    const nameEl = el.querySelector('.my_course_name');
    const name = norm(nameEl ? (nameEl.getAttribute('title') || nameEl.textContent) : '');
    const coverEl = el.querySelector('img.my_course_cover, .my_course_cover');
    const coverRaw = coverEl ? (coverEl.getAttribute('src') || coverEl.src || '') : '';
    const cover = coverRaw ? clean(abs(coverRaw)) : '';
    const statusEl = el.querySelector('.my_course_status');
    const status = norm(statusEl ? statusEl.textContent : '');
    const hideEl = el.querySelector('.hideurl');
    const catalogPath = hideEl ? norm(hideEl.textContent) : '';
    const tutorialid = el.getAttribute('tutorialid') || '';
    const classContent = el.closest('.class-content');
    let group = '';
    let className = '';
    let classDate = '';
    if (classContent) {
      group = '校内课程';
      const cn = classContent.querySelector('.class-head .class-name');
      const cd = classContent.querySelector('.class-head .class-date');
      className = norm(cn ? cn.textContent : '');
      classDate = norm(cd ? cd.textContent : '');
    } else {
      const list = el.closest('.my_course_list');
      let prev = list ? list.previousElementSibling : null;
      while (prev && !group) {
        if (prev.classList && prev.classList.contains('my_course_catalog')) {
          const label = prev.querySelector('label') || prev;
          group = norm(label.textContent);
        }
        prev = prev.previousElementSibling;
      }
      if (!group) group = '自主学习';
    }
    let courseId = '';
    let classId = '';
    let eccId = '';
    try {
      const u = new URL(catalogPath, location.origin);
      courseId = u.searchParams.get('courseId') || '';
      classId = u.searchParams.get('classId') || '';
      eccId = u.searchParams.get('eccId') || '';
    } catch (e) {}
    const fallbackId = [courseId, classId].filter(Boolean).join(':') || ('course-' + idx);
    return {
      id: tutorialid || fallbackId,
      tutorialid: tutorialid,
      name: name,
      cover: cover,
      status: status,
      group: group,
      class_name: className || group,
      class_date: classDate,
      catalog_path: catalogPath,
      course_id: courseId,
      class_id: classId,
      ecc_id: eccId,
      teacher: '',
      term: '',
      progress: 0
    };
  }).filter(item => item.name || item.id);
}"""

HOME_PROFILE_JS = r"""() => {
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const nameEl = document.querySelector('.content_left_top_info_welcome label, .barLi.user-inf span, .user-info .name, .user-name');
  let name = nameEl ? norm(nameEl.innerText || nameEl.textContent) : '';
  if (!name) {
    const m = norm(document.body ? document.body.innerText : '').match(/Welcome\s+([^\s，,]+)/);
    if (m) name = m[1];
  }
  const imgEl = document.querySelector('.content_left_top_info_head_img, .barLi.user-inf img, .user-avatar img');
  let avatar = imgEl ? (imgEl.src || imgEl.getAttribute('src') || '') : '';
  try { if (avatar) avatar = new URL(avatar, location.href).href; } catch (e) {}
  return { name: name, avatar: avatar, org: '' };
}"""


def capture_unipus_snapshot(profile_dir, credentials_file, log_sink=None) -> dict:
    started_total = time.time()
    creds = core.load_umooc_credentials(credentials_file) if credentials_file else None
    if not creds:
        raise RuntimeError("未找到 U校园账号密码，请先保存账号密码")
    profile = Path(profile_dir).expanduser().resolve()
    profile.mkdir(parents=True, exist_ok=True)

    _stage(log_sink, "启动后台浏览器…")
    with sync_playwright() as playwright:
        launch_started = time.time()
        context = playwright.chromium.launch_persistent_context(
            str(profile),
            channel="msedge",
            headless=True,
            viewport={"width": 1366, "height": 900},
            args=["--disable-blink-features=AutomationControlled", "--mute-audio"],
            ignore_default_args=["--enable-automation"],
        )
        _stage(log_sink, f"后台浏览器已启动（{time.time() - launch_started:.1f}s）")
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
        page = context.pages[0] if context.pages else context.new_page()

        def _accept_dialog(dialog):
            try:
                dialog.accept()
            except Exception:
                pass

        page.on("dialog", _accept_dialog)
        try:
            context.on("page", lambda p: p.on("dialog", _accept_dialog))
        except Exception:
            pass
        close_done = False
        try:
            try:
                context.clear_cookies()
            except Exception:
                pass
            _unipus_login(page, context, creds, log_sink=log_sink)
            _stage(log_sink, "打开 U校园学生主页…")
            home_started = time.time()
            try:
                page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
            except Exception as exc:
                log.debug("打开 U校园主页失败：%s", exc)
            if not _wait_home_ready(page, timeout=25.0):
                raise RuntimeError("登录状态未保持或主页加载超时，请重试")
            _stage(log_sink, f"主页加载完成（{time.time() - home_started:.1f}s）")
            _dismiss_unipus_dialogs(page, log_sink)
            profile_info = page.evaluate(HOME_PROFILE_JS) or {}
            name = _normalize_text(profile_info.get("name")) or creds.get("username", "")
            avatar_src = str(profile_info.get("avatar") or "").strip()
            courses = page.evaluate(HOME_COURSES_JS) or []
            courses = [item for item in courses if isinstance(item, dict)]
            _stage(log_sink, f"已读取个人资料与 {len(courses)} 门课程")
            avatar_bytes = b""
            avatar_mime = ""
            if avatar_src:
                avatar_started = time.time()
                _stage(log_sink, "下载头像…")
                for attempt in range(2):
                    try:
                        resp = context.request.get(avatar_src, timeout=8000,
                                                   headers={"Referer": "https://u.unipus.cn/"})
                        if resp.status == 200:
                            blob = resp.body()
                            if blob and len(blob) <= 2 * 1024 * 1024:
                                avatar_bytes = blob
                                avatar_mime = str(resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                                break
                    except Exception as exc:
                        log.debug("下载 U校园头像失败：%s", type(exc).__name__)
                    if attempt == 0:
                        time.sleep(0.3)
                if avatar_bytes:
                    _stage(log_sink, f"头像已获取（{max(1, len(avatar_bytes) // 1024)} KB，{time.time() - avatar_started:.1f}s）")
                else:
                    _stage(log_sink, f"头像下载失败，将使用远程地址（{time.time() - avatar_started:.1f}s）", "warning")
            close_started = time.time()
            _stage(log_sink, "关闭后台浏览器…")
            core.fast_close_browser(context)
            close_done = True
            _stage(log_sink, f"后台浏览器已关闭（{time.time() - close_started:.2f}s）")
            _stage(log_sink, f"登录数据抓取完成（总用时 {time.time() - started_total:.1f}s）")
            return {
                "profile": {"name": name, "avatar_remote": avatar_src, "org_name": ""},
                "courses": courses,
                "avatar_bytes": avatar_bytes,
                "avatar_mime": avatar_mime,
            }
        finally:
            if not close_done:
                try:
                    core.fast_close_browser(context)
                except Exception:
                    pass


# --------------------------------------------------------------------------- #
# 学习页题目抽取 / 作答 / 下一教程
# --------------------------------------------------------------------------- #

EXTRACT_QUESTIONS_JS = r"""() => {
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const vis = el => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity || '1') > 0.02;
  };
  document.querySelectorAll('[data-mm-q]').forEach(el => {
    el.removeAttribute('data-mm-q');
    el.removeAttribute('data-mm-opt');
    el.removeAttribute('data-mm-index');
    el.removeAttribute('data-mm-input');
  });
  document.querySelectorAll('[data-mm-dd-trigger]').forEach(el => el.removeAttribute('data-mm-dd-trigger'));
  const wrappers = Array.from(document.querySelectorAll('.question-wrap')).filter(vis);
  const questions = [];
  let qIndex = 0;
  const collectRendered = (root, markers) => {
    let out = '';
    const walk = node => {
      if (node.nodeType === 3) { out += node.textContent || ''; return; }
      if (node.nodeType !== 1) return;
      const el = node;
      if (markers.has(el)) { out += ' [[' + markers.get(el) + ']] '; return; }
      if (!vis(el)) return;
      const tag = el.tagName.toUpperCase();
      if (['SCRIPT', 'STYLE', 'SVG', 'NOSCRIPT', 'BUTTON'].includes(tag)) return;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (tag === 'IMG') { out += ' [[图片]] '; return; }
      const block = ['P', 'DIV', 'LI', 'TR', 'H1', 'H2', 'H3', 'H4', 'H5', 'BR', 'SECTION'].includes(tag);
      if (block) out += '\n';
      for (const child of el.childNodes) walk(child);
      if (block) out += '\n';
    };
    walk(root);
    return out.replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n').trim();
  };
  for (const wrap of wrappers) {
    const dirEl = wrap.querySelector('.abs-direction, .layout-direction-container');
    const matEl = wrap.querySelector('.question-common-abs-material');
    const directions = dirEl ? norm(dirEl.innerText).slice(0, 1600) : '';
    const material = matEl ? norm(matEl.innerText).slice(0, 2600) : '';
    const dropdownScoops = Array.from(wrap.querySelectorAll('.fe-scoop')).filter(el => {
      if (!el.querySelector('.scoop-select-wrapper')) return false;
      const parentScoop = el.parentElement ? el.parentElement.closest('.fe-scoop') : null;
      return !parentScoop;
    });
    if (dropdownScoops.length > 0) {
      const qid = 'q' + qIndex;
      const markers = new Map();
      const dropdowns = [];
      dropdownScoops.forEach((scoopEl, idx) => {
        const blank = idx + 1;
        scoopEl.setAttribute('data-mm-q', qid);
        scoopEl.setAttribute('data-mm-input', String(blank));
        markers.set(scoopEl, blank);
        const trigger = scoopEl.querySelector('.ant-dropdown-trigger.user-answer, .ant-dropdown-trigger, .scoop-select-wrapper');
        if (trigger) trigger.setAttribute('data-mm-dd-trigger', qid + ':' + blank);
        let opts = [];
        try {
          const fk = trigger ? Object.keys(trigger).find(k => k.startsWith('__reactFiber')) : null;
          let f = fk ? trigger[fk] : null;
          for (let lvl = 0; f && lvl < 16; lvl++) {
            const mp = f.memoizedProps;
            if (mp && Array.isArray(mp.options) && mp.options.length && typeof mp.onChange === 'function') {
              opts = mp.options.map((o, oi) => ({
                index: oi,
                label: String(o.name || String.fromCharCode(65 + oi)).toUpperCase(),
                value: String(o.value != null ? o.value : (o.name || String.fromCharCode(65 + oi))),
                text: norm(String(o.text || '').replace(/<[^>]+>/g, ' '))
              }));
              break;
            }
            f = f.return;
          }
        } catch (e) {}
        if (!opts.length) {
          const hidden = scoopEl.querySelector('div[style*="visibility"]');
          const items = hidden ? Array.from(hidden.querySelectorAll('i')) : [];
          opts = items.map((it, oi) => ({
            index: oi,
            label: String.fromCharCode(65 + oi),
            value: String.fromCharCode(65 + oi),
            text: norm(it.textContent || it.innerText)
          })).filter(o => o.text);
        }
        dropdowns.push({ blank: blank, options: opts });
      });
      const dropdownPrompt = collectRendered(wrap, markers).slice(0, 8000);
      questions.push({
        id: qid, kind: 'dropdown', multiple: false, title: '', directions: directions,
        material: material, options: [], prompt: dropdownPrompt, blanks: dropdownScoops.length,
        dropdowns: dropdowns
      });
      qIndex++;
    }
    let choiceBlocks = Array.from(wrap.querySelectorAll('.question-common-abs-choice')).filter(vis);
    choiceBlocks = choiceBlocks.filter(block => {
      const parent = block.parentElement;
      const outer = parent ? parent.closest('.question-common-abs-choice') : null;
      return !outer || !wrap.contains(outer);
    });
    for (const block of choiceBlocks) {
      const titleEl = block.querySelector('.ques-title');
      let title = titleEl ? norm(titleEl.innerText) : '';
      if (!title) {
        const cand = block.querySelector('.component-htmlview:not(.content)');
        title = cand ? norm(cand.innerText) : '';
      }
      let optionEls = Array.from(block.querySelectorAll('.option')).filter(vis);
      optionEls = optionEls.filter(el => el.closest('.option') === el);
      if (!optionEls.length) continue;
      const qid = 'q' + qIndex;
      const options = [];
      optionEls.forEach((opt, idx) => {
        const capEl = opt.querySelector('.caption');
        const cap = capEl ? norm(capEl.innerText) : '';
        const contentEl = opt.querySelector('.content');
        const imgEl = opt.querySelector('img');
        const imgSrc = imgEl ? String(imgEl.currentSrc || imgEl.getAttribute('src') || imgEl.getAttribute('data-src') || '') : '';
        let text = contentEl ? norm(contentEl.innerText) : norm((opt.innerText || '').replace(cap, ''));
        if (!text && imgSrc) text = '[图片选项]';
        const label = /^[A-Za-z]$/.test(cap) ? cap.toUpperCase() : String.fromCharCode(65 + idx);
        opt.setAttribute('data-mm-q', qid);
        opt.setAttribute('data-mm-opt', label);
        opt.setAttribute('data-mm-index', String(idx));
        options.push({ label: label, text: text, image: imgSrc.split('#')[0].slice(0, 1600) });
      });
      const multiple = /multiple/i.test(block.className || '') || !!block.querySelector('input[type="checkbox"]');
      const hint = norm(block.innerText || '').slice(0, 40);
      questions.push({
        id: qid, kind: 'choice', multiple: multiple, title: title || hint,
        directions: directions, material: material, options: options,
        prompt: '', blanks: 0
      });
      qIndex++;
    }
    let wordBank = [];
    try {
      const bankRoot = wrap.querySelector('.question-material-banked-cloze-reply, .question-material-banked-cloze, .banked-cloze-reply');
      if (bankRoot) {
        const probe = wrap.querySelector('.question-material-banked-cloze-reply [data-rbd-draggable-id], .question-material-banked-cloze-reply');
        const fk0 = probe ? Object.keys(probe).find(k => k.startsWith('__reactFiber')) : null;
        let f0 = fk0 ? probe[fk0] : null;
        for (let lvl = 0; f0 && lvl < 32; lvl++) {
          const mp = f0.memoizedProps;
          if (mp && Array.isArray(mp.options) && mp.options.length) {
            const cand = mp.options.map(o => norm(String(o && (o.value != null ? o.value : (o.text || o.name || '')) || '').replace(/<[^>]+>/g, ' '))).filter(Boolean);
            if (cand.length >= 2) { wordBank = cand; break; }
          }
          f0 = f0.return;
        }
        if (!wordBank.length) {
          const rawBank = Array.from(wrap.querySelectorAll('.question-material-banked-cloze-reply .option-placeholder')).map(e => norm(e.innerText || e.textContent || '')).filter(Boolean);
          wordBank = rawBank.filter((v, i, a) => a.indexOf(v) === i);
        }
      }
    } catch (e) {}
    const inputEls = Array.from(wrap.querySelectorAll('input, textarea, select, [contenteditable="true"]')).filter(el => {
      if (!vis(el)) return false;
      if (el.closest('.scoop-select-wrapper, .question-material-banked-cloze-reply')) return false;
      const tag = el.tagName.toUpperCase();
      if (tag === 'INPUT') {
        const type = (el.getAttribute('type') || 'text').toLowerCase();
        if (['hidden', 'checkbox', 'radio', 'button', 'submit', 'file', 'search', 'range', 'number'].includes(type)) return false;
        if ((el.getAttribute('placeholder') || '').includes('搜索')) return false;
        return true;
      }
      if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
      return el.getAttribute('contenteditable') === 'true';
    });
    if (inputEls.length > 0) {
      const qid = 'q' + qIndex;
      const markers = new Map();
      inputEls.forEach((el, idx) => {
        const blank = idx + 1;
        el.setAttribute('data-mm-q', qid);
        el.setAttribute('data-mm-input', String(blank));
        markers.set(el, blank);
      });
      const kind = inputEls.some(el => el.tagName.toUpperCase() === 'TEXTAREA' || el.getAttribute('contenteditable') === 'true') ? 'text' : 'fill';
      const prompt = collectRendered(wrap, markers).slice(0, 8000);
      const selects = inputEls.filter(el => el.tagName.toUpperCase() === 'SELECT').map(el =>
        Array.from(el.options || []).map(opt => norm(opt.textContent)));
      const fillQuestion = {
        id: qid, kind: kind, multiple: false, title: '', directions: directions,
        material: material, options: [], prompt: prompt, blanks: inputEls.length,
        selects: selects
      };
      if (wordBank.length) fillQuestion.word_bank = wordBank;
      questions.push(fillQuestion);
      qIndex++;
    }
    if (!dropdownScoops.length && !choiceBlocks.length && inputEls.length === 0) {
      const seq = wrap.querySelector('.question-sequence, .sortable-list-wrapper');
      if (seq) {
        const qid = 'q' + qIndex;
        const listWrap = wrap.querySelector('#sortableListWrapper, .sortable-list-wrapper') || seq;
        const itemEls = Array.from(listWrap.querySelectorAll(':scope > .sortable-list-question-no'));
        const items = itemEls.map(e => norm(e.innerText)).filter(Boolean);
        let seqOpts = [];
        try {
          const probe = listWrap.querySelector('.sequence-reply-view-item-text') || listWrap;
          const fk = Object.keys(probe).find(k => k.startsWith('__reactFiber'));
          let f = fk ? probe[fk] : null;
          for (let lvl = 0; f && lvl < 26; lvl++) {
            const mp = f.memoizedProps;
            if (mp && Array.isArray(mp.options) && mp.type === 'sequence') {
              seqOpts = mp.options.map((o, oi) => ({
                index: oi,
                label: String(o.name || String.fromCharCode(65 + oi)).toUpperCase(),
                value: String(o.value != null ? o.value : (o.name || String.fromCharCode(65 + oi))),
                text: norm(String(o.text || '').replace(/<[^>]+>/g, ' '))
              }));
              break;
            }
            f = f.return;
          }
        } catch (e) {}
        if (!seqOpts.length) {
          const curItems = Array.from(listWrap.querySelectorAll(':scope > .sequence-reply-view-item-text'));
          seqOpts = curItems.map((e, oi) => ({
            index: oi,
            label: String.fromCharCode(65 + oi),
            value: String.fromCharCode(65 + oi),
            text: norm(e.innerText).replace(/^[A-Za-z][\.、:]\s*/, '')
          }));
        }
        seq.setAttribute('data-mm-q', qid);
        const promptLines = items.map((t, i) => t + ' -> [[' + (i + 1) + ']]').join('\n');
        questions.push({
          id: qid, kind: 'sequence', multiple: false, title: '', directions: directions,
          material: material, options: seqOpts, items: items,
          prompt: (promptLines || norm(wrap.innerText)).slice(0, 4000), blanks: items.length
        });
        qIndex++;
      }
    }
  }
  return {
    questions: questions,
    pageTitle: document.title || '',
    hash: location.hash || '',
    pageText: norm(document.body ? document.body.innerText : '').slice(0, 500)
  };
}"""


def _page_signature(page: Page) -> str:
    try:
        return str(page.evaluate(r"""() => {
          const w = Array.from(document.querySelectorAll('.question-wrap')).map(el => (el.innerText || '').slice(0, 120)).join('|');
          const title = document.title || '';
          return location.hash + '::' + title + '::' + w.slice(0, 220);
        }""") or "")
    except Exception:
        return ""


def _extract_questions(page: Page) -> dict:
    try:
        data = page.evaluate(EXTRACT_QUESTIONS_JS)
    except Exception:
        return {"questions": [], "pageTitle": "", "hash": ""}
    return data if isinstance(data, dict) else {"questions": [], "pageTitle": "", "hash": ""}


def _questions_key(questions: list) -> str:
    """题目内容指纹：用于识别提交后的答案回顾页，避免重复作答。"""
    try:
        return json.dumps([
            {k: q.get(k) for k in ("kind", "multiple", "title", "prompt", "options", "blanks")}
            for q in questions
        ], ensure_ascii=False, sort_keys=True)
    except Exception:
        return ""


def _click_option(page: Page, qid: str, label: str) -> bool:
    selector = f'[data-mm-q="{qid}"][data-mm-opt="{label}"]'
    try:
        loc = page.locator(selector).first
        if not loc.count() or not loc.is_visible():
            return False
        cls = str(loc.get_attribute("class") or "")
        tokens = [token for token in re.split(r"\s+", cls.strip()) if token and token.lower() != "isnotreview"]
        if any(re.search(r"selected|checked|active|chosen|is-checked", token, re.I) for token in tokens):
            return True
        loc.scroll_into_view_if_needed(timeout=3000)
        loc.click(timeout=4000)
        return True
    except Exception:
        try:
            return bool(page.evaluate(r"""(sel) => { const el = document.querySelector(sel); if (!el) return false; el.click(); return true; }""", selector))
        except Exception:
            return False


def _fill_input(page: Page, qid: str, blank: int, text: str) -> bool:
    selector = f'[data-mm-q="{qid}"][data-mm-input="{blank}"]'
    value = str(text or "")
    try:
        loc = page.locator(selector).first
        if not loc.count():
            return False
        loc.scroll_into_view_if_needed(timeout=3000)
        tag = str(loc.evaluate("(el) => el.tagName") or "").upper()
        if tag == "SELECT":
            options = loc.locator("option")
            for i in range(options.count()):
                opt = options.nth(i)
                opt_text = _normalize_text(opt.inner_text())
                if opt_text == _normalize_text(value) or (_normalize_text(value) and _normalize_text(value) in opt_text):
                    target = opt.get_attribute("value")
                    if target is None:
                        loc.select_option(index=i)
                    else:
                        loc.select_option(value=target)
                    return True
            return False
        loc.fill(value)
        return True
    except Exception:
        try:
            return bool(page.evaluate(r"""([sel, value]) => {
              const el = document.querySelector(sel);
              if (!el) return false;
              const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : (el.tagName === 'INPUT' ? HTMLInputElement.prototype : null);
              if (proto) {
                const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
                setter.call(el, value);
                el.dispatchEvent(new Event('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));
                return true;
              }
              el.focus();
              el.innerText = value;
              el.dispatchEvent(new InputEvent('input', {bubbles: true, data: value, inputType: 'insertText'}));
              return true;
            }""", [selector, value]))
        except Exception:
            return False


def _match_extracted_option(options: list, text: str) -> Optional[dict]:
    """把 AI 返回的选项字母/文本匹配为抽取出的下拉或拖动选项。"""
    raw = _normalize_text(text)
    if not raw:
        return None
    opts = [opt for opt in (options or []) if isinstance(opt, dict)]
    if not opts:
        return None
    lower = raw.lower()
    for opt in opts:
        if _normalize_text(opt.get("label")).lower() == lower:
            return opt
    for opt in opts:
        if _normalize_text(opt.get("text")).lower() == lower:
            return opt
    for opt in opts:
        if _normalize_text(opt.get("value")).lower() == lower:
            return opt
    match = re.match(r"^([A-Za-z])\s*[\.\)、:]\s*(.+)$", raw)
    if match:
        label = match.group(1).upper()
        rest = match.group(2).strip().lower()
        for opt in opts:
            if _normalize_text(opt.get("label")).upper() == label:
                return opt
        for opt in opts:
            if _normalize_text(opt.get("text")).lower() == rest:
                return opt
    if len(lower) >= 2:
        for opt in opts:
            ot = _normalize_text(opt.get("text")).lower()
            if ot and (lower == ot or lower in ot or ot in lower):
                return opt
    return None


def _select_dropdown(page: Page, qid: str, blank: int, option: dict) -> bool:
    """展开并选择 U校园下拉题指定空的选项（真实点击优先，失败时回退 DOM 点击）。"""
    label = str(option.get("label") or "").strip()
    text = _normalize_text(option.get("text"))
    try:
        opt_index = int(option.get("index"))
    except Exception:
        opt_index = -1
    if opt_index < 0 and label[:1].isalpha():
        opt_index = ord(label[:1].upper()) - 65
    trigger_sel = f'[data-mm-dd-trigger="{qid}:{blank}"]'
    try:
        loc = page.locator(trigger_sel).first
        if not loc.count():
            return False
        loc.scroll_into_view_if_needed(timeout=3000)
        try:
            loc.click(timeout=4000)
        except Exception:
            pass
        picked = False
        for _ in range(14):
            try:
                overlay = page.locator('.ant-dropdown.scoop-select-dropdown:not(.ant-dropdown-hidden)').last
                if overlay.count() and overlay.is_visible():
                    items = overlay.locator('.ant-dropdown-menu-item')
                    count = items.count()
                    if count:
                        target = None
                        for i in range(count):
                            item = items.nth(i)
                            try:
                                if text and _normalize_text(item.inner_text()) == text:
                                    target = item
                                    break
                            except Exception:
                                continue
                        if target is None and 0 <= opt_index < count:
                            target = items.nth(opt_index)
                        if target is not None:
                            try:
                                target.click(timeout=2500)
                                picked = True
                            except Exception:
                                pass
                        break
            except Exception:
                pass
            _pause(page, 0.12)
        if not picked:
            picked = bool(page.evaluate(r"""([sel, text, index]) => new Promise(resolve => {
              const norm = s => (s || '').replace(/\s+/g, ' ').trim();
              const trigger = document.querySelector(sel);
              if (!trigger) { resolve(false); return; }
              const collect = () => {
                const out = [];
                document.querySelectorAll('.ant-dropdown.scoop-select-dropdown').forEach(menu => {
                  if (menu.classList.contains('ant-dropdown-hidden')) return;
                  try { if (getComputedStyle(menu).display === 'none') return; } catch (e) {}
                  menu.querySelectorAll('.ant-dropdown-menu-item').forEach(li => out.push(li));
                });
                return out;
              };
              const choose = () => {
                const items = collect();
                let target = null;
                if (text) target = items.find(li => norm(li.innerText) === text) || items.find(li => text && norm(li.innerText).toLowerCase() === text.toLowerCase());
                if (!target && typeof index === 'number' && index >= 0 && items[index]) target = items[index];
                if (target) { target.click(); return true; }
                return false;
              };
              if (choose()) { resolve(true); return; }
              try { trigger.click(); } catch (e) {}
              let tries = 0;
              const timer = setInterval(() => {
                tries++;
                if (choose()) { clearInterval(timer); resolve(true); return; }
                if (tries >= 25) { clearInterval(timer); resolve(false); }
              }, 80);
            })""", [trigger_sel, text, opt_index]))
        if picked:
            _pause(page, 0.18)
        return picked
    except Exception:
        return False


def _apply_sequence_order(page: Page, qid: str, values: list) -> bool:
    """拖动匹配/排序题：按答案顺序更新排序组件并派发答案（等价于拖拽后的结果）。"""
    try:
        result = page.evaluate(r"""([qid, desired]) => {
          const root = document.querySelector('[data-mm-q="' + qid + '"]');
          if (!root) return { ok: false, err: 'root' };
          const probe = root.querySelector('.sequence-reply-view-item-text') || root.querySelector('.sortable-list-wrapper') || root;
          const fk = Object.keys(probe).find(k => k.startsWith('__reactFiber'));
          let f = fk ? probe[fk] : null;
          let inst = null;
          let lvl = 0;
          while (f && lvl < 60) {
            const sn = f.stateNode;
            if (sn && typeof sn === 'object' && typeof sn.updateAnswer === 'function' && sn.state && Array.isArray(sn.state.options)) {
              inst = sn;
              break;
            }
            f = f.return;
            lvl++;
          }
          if (!inst) return { ok: false, err: 'inst' };
          const current = inst.state.options.slice();
          const byVal = new Map();
          current.forEach(o => byVal.set(String(o.value), o));
          const ordered = [];
          const used = new Set();
          for (const v of desired) {
            const key = String(v);
            if (used.has(key) || !byVal.has(key)) continue;
            used.add(key);
            ordered.push(byVal.get(key));
          }
          if (ordered.length !== current.length) return { ok: false, err: 'len', got: ordered.length, need: current.length };
          inst.setState({ options: ordered });
          inst.updateAnswer(ordered);
          return { ok: true };
        }""", [qid, values])
        return bool(isinstance(result, dict) and result.get("ok"))
    except Exception:
        return False


def _apply_answers(page: Page, questions: list, answers: dict, log_sink=None, stop_flag=None) -> int:
    applied = 0
    _wait_if_rate_limited(page, stop_flag, log_sink)
    for question in questions:
        qid = str(question.get("id") or "")
        kind = str(question.get("kind") or "")
        answer = answers.get(qid) if isinstance(answers, dict) else None
        if not isinstance(answer, dict):
            continue
        if kind == "choice":
            choices = [c for c in answer.get("choices") or [] if c]
            if not choices:
                continue
            multiple = bool(question.get("multiple"))
            if not multiple:
                choices = choices[:1]
            clicked = 0
            for label in choices:
                if _click_option(page, qid, label):
                    clicked += 1
                    _human_pause(page, 0.28, stop_flag)
            if clicked:
                applied += 1
                _stage(log_sink, f"第 {qid[1:]} 题选择：{'、'.join(choices)}")
        elif kind in ("fill", "text"):
            texts = answer.get("texts") or []
            blanks = int(question.get("blanks") or 0)
            filled = 0
            for idx in range(min(blanks, len(texts))):
                if _fill_input(page, qid, idx + 1, texts[idx]):
                    filled += 1
                    _human_pause(page, 0.2, stop_flag)
            if filled:
                applied += 1
                _stage(log_sink, f"第 {qid[1:]} 题已填写 {filled}/{blanks} 个空")
        elif kind == "dropdown":
            texts = [str(item or "").strip() for item in (answer.get("texts") or [])]
            blanks = int(question.get("blanks") or 0)
            dropdowns = question.get("dropdowns") if isinstance(question.get("dropdowns"), list) else []
            selected = 0
            for idx in range(min(blanks, len(texts))):
                if not texts[idx]:
                    continue
                blank_info = dropdowns[idx] if idx < len(dropdowns) and isinstance(dropdowns[idx], dict) else {}
                options = blank_info.get("options") if isinstance(blank_info.get("options"), list) else []
                option = _match_extracted_option(options, texts[idx])
                if not option:
                    continue
                if _select_dropdown(page, qid, idx + 1, option):
                    selected += 1
                    _human_pause(page, 0.32, stop_flag)
            if selected:
                applied += 1
                _stage(log_sink, f"第 {qid[1:]} 题下拉选择已选 {selected}/{blanks} 个空")
            else:
                _stage(log_sink, f"第 {qid[1:]} 题下拉答案未能应用，已跳过", "warning")
        elif kind == "sequence":
            texts = [str(item or "").strip() for item in (answer.get("texts") or [])]
            options = question.get("options") if isinstance(question.get("options"), list) else []
            items = question.get("items") if isinstance(question.get("items"), list) else []
            count = len(items) or len(options)
            desired = []
            used = set()
            for text in texts[:count]:
                option = _match_extracted_option(options, text)
                value = str(option.get("value") if option else "").strip()
                if not value or value in used:
                    continue
                used.add(value)
                desired.append(value)
            if count and len(desired) == count and _apply_sequence_order(page, qid, desired):
                applied += 1
                _stage(log_sink, f"第 {qid[1:]} 题拖动匹配/排序已应用 {count} 项")
                _human_pause(page, 0.35, stop_flag)
            else:
                _stage(log_sink, f"第 {qid[1:]} 题拖动匹配/排序答案未能应用，已跳过", "warning")
    _wait_if_rate_limited(page, stop_flag, log_sink)
    return applied


def _find_action_button(page: Page, targets: list[str]) -> dict:
    result = page.evaluate(r"""(targets) => {
      const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
      const norm = s => (s || '').replace(/\s+/g, '').trim();
      const nodes = Array.from(document.querySelectorAll('button, a.btn, .btn, .ant-btn, [role=button]')).filter(vis);
      for (const target of targets) {
        for (const el of nodes) {
          if (el.closest && el.closest('.ant-modal-wrap, .ant-modal')) continue;
          const t = norm(el.innerText || el.textContent);
          if (t === target) {
            el.setAttribute('data-mm-action', '1');
            return { ok: true, text: t, tag: el.tagName, cls: (el.className || '').toString().slice(0, 80) };
          }
        }
      }
      return { ok: false };
    }""", targets)
    return result if isinstance(result, dict) else {"ok": False}


def _confirm_modal_primary(page: Page) -> bool:
    try:
        if _detect_rate_limit(page):
            return False
    except Exception:
        pass
    try:
        clicked = page.evaluate(r"""() => {
          const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
          const norm = s => (s || '').replace(/\s+/g, '').trim();
          const targets = ['确定', '提交', '继续', '下一题', '好的', '知道了'];
          const roots = Array.from(document.querySelectorAll('.ant-modal-wrap, .ant-modal, .layui-layer, [role=dialog]')).filter(vis);
          for (const root of roots) {
            const buttons = Array.from(root.querySelectorAll('button, .ant-btn, a')).filter(vis);
            for (const target of targets) {
              const btn = buttons.find(b => norm(b.innerText || b.textContent) === target);
              if (btn) { btn.click(); return norm(btn.innerText || btn.textContent); }
            }
          }
          return '';
        }""")
        if clicked:
            _stage(None, f"已确认弹窗「{clicked}」")
            return True
    except Exception:
        pass
    return False


def _click_action_button(page: Page, labels: list[str], stop_flag=None, log_sink=None) -> str:
    _wait_if_rate_limited(page, stop_flag, log_sink)
    found = _find_action_button(page, labels)
    if not found.get("ok"):
        return ""
    label = str(found.get("text") or "")
    try:
        loc = page.locator('[data-mm-action="1"]').first
        if loc.count():
            loc.scroll_into_view_if_needed(timeout=3000)
            loc.click(timeout=4000)
        else:
            page.evaluate("() => { const el = document.querySelector('[data-mm-action=\"1\"]'); if (el) el.click(); }")
    except Exception:
        try:
            page.evaluate("() => { const el = document.querySelector('[data-mm-action=\"1\"]'); if (el) el.click(); }")
        except Exception:
            pass
    try:
        page.evaluate("() => document.querySelectorAll('[data-mm-action]').forEach(el => el.removeAttribute('data-mm-action'))")
    except Exception:
        pass
    _stage(log_sink, f"已点击「{label}」")
    _human_pause(page, 1.0, stop_flag)
    for _ in range(2):
        if _detect_rate_limit(page):
            break
        if _confirm_modal_primary(page):
            _human_pause(page, 0.65, stop_flag)
            _dismiss_unipus_dialogs(page, log_sink)
        else:
            break
    _human_pause(page, 0.55, stop_flag)
    return label


def _submit_and_continue(page: Page, stop_flag=None, log_sink=None) -> None:
    _check_stop(stop_flag)
    _dismiss_unipus_dialogs(page, log_sink)
    _wait_if_rate_limited(page, stop_flag, log_sink)
    before_sig = _page_signature(page)
    _human_pause(page, 0.7, stop_flag)
    submit_labels = ["提交", "提交答案", "完成"]
    next_labels = ["下一题", "下一步"]
    label = _click_action_button(page, submit_labels, stop_flag=stop_flag, log_sink=log_sink)
    if label:
        notice = _detect_rate_limit(page)
        if notice:
            _wait_if_rate_limited(page, stop_flag, log_sink, notice)
            after_sig = _page_signature(page)
            if after_sig == before_sig:
                _human_pause(page, 0.8, stop_flag)
                _click_action_button(page, submit_labels, stop_flag=stop_flag, log_sink=log_sink)
        _dismiss_unipus_dialogs(page, log_sink)
        _wait_if_rate_limited(page, stop_flag, log_sink)
        return
    _wait_if_rate_limited(page, stop_flag, log_sink)
    _click_action_button(page, next_labels, stop_flag=stop_flag, log_sink=log_sink)


def _learning_page_state(page: Page) -> dict:
    try:
        data = page.evaluate(r"""() => {
          const vis = el => {
            if (!el || !el.getBoundingClientRect) return false;
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden';
          };
          const tabs = Array.from(document.querySelectorAll('.pc-header-tabs-container .tab, .pc-tab-row .tab')).filter(vis);
          const tasks = Array.from(document.querySelectorAll('.pc-task')).filter(vis);
          const nodes = Array.from(document.querySelectorAll('.pc-slider-menu-node')).filter(vis);
          const wraps = Array.from(document.querySelectorAll('.question-wrap')).filter(vis);
          const container = document.querySelector('.pc-content-container');
          const containerText = container ? String(container.innerText || '').trim().length : 0;
          const wrapText = wraps.map(w => String(w.innerText || '').trim()).filter(Boolean).join(' ').length;
          const bodyLen = document.body ? String(document.body.innerText || '').trim().length : 0;
          const activeTab = tabs.some(t => /activity|active|selected|current/i.test(t.className || ''));
          const activeTask = tasks.some(t => /activity|active|selected|current/i.test(t.className || ''));
          const activeNode = nodes.some(n => /activity|active|selected|current/i.test(n.className || ''));
          return {
            url: location.href || '',
            tabs: tabs.length, tasks: tasks.length, nodes: nodes.length, wraps: wraps.length,
            wrapText: wrapText, containerText: containerText, bodyLen: bodyLen,
            activeTab: activeTab, activeTask: activeTask, activeNode: activeNode,
          };
        }""")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _advance_tutorial(page: Page, stop_flag=None, log_sink=None) -> bool:
    _wait_if_rate_limited(page, stop_flag, log_sink)
    _human_pause(page, 0.45, stop_flag)
    before = _page_signature(page)
    # 等待 SPA 渲染出顶部标签、二级任务或侧栏目录，避免页面尚未加载完就误判为最后一个教程
    ready_deadline = time.time() + 10.0
    while True:
        state = _learning_page_state(page)
        if int(state.get("tabs") or 0) > 0 or int(state.get("tasks") or 0) > 0 or int(state.get("nodes") or 0) > 0:
            break
        if time.time() >= ready_deadline:
            break
        _check_stop(stop_flag)
        _dismiss_unipus_dialogs(page, log_sink)
        _pause(page, 0.3, stop_flag)
    action = {}
    for _ in range(3):
        action = page.evaluate(r"""() => {
          const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
          const norm = s => (s || '').replace(/\s+/g, ' ').trim();
          document.querySelectorAll('[data-mm-nav]').forEach(el => el.removeAttribute('data-mm-nav'));
          const tasks = Array.from(document.querySelectorAll('.pc-task')).filter(vis);
          let activeTask = -1;
          tasks.forEach((task, idx) => { if (/activity|active|selected|current/i.test(task.className || '')) activeTask = idx; });
          if (activeTask >= 0 && activeTask + 1 < tasks.length) {
            const next = tasks[activeTask + 1];
            next.setAttribute('data-mm-nav', '1');
            try { next.scrollIntoView({block: 'nearest', inline: 'center'}); } catch (e) {}
            return { type: 'task', title: norm(next.innerText || next.textContent).slice(0, 60) };
          }
          const tabs = Array.from(document.querySelectorAll('.pc-header-tabs-container .tab, .pc-tab-row .tab')).filter(vis);
          let activeTab = -1;
          tabs.forEach((tab, idx) => { if (/activity|active|selected|current/i.test(tab.className || '')) activeTab = idx; });
          if (activeTab >= 0 && activeTab + 1 < tabs.length) {
            const next = tabs[activeTab + 1];
            next.setAttribute('data-mm-nav', '1');
            next.scrollIntoView({block: 'center'});
            return { type: 'tab', title: norm(next.innerText || next.textContent) };
          }
          const nodes = Array.from(document.querySelectorAll('.pc-slider-menu-node')).filter(vis);
          let activeNode = -1;
          nodes.forEach((node, idx) => { if (/activity|active|selected|current/i.test(node.className || '')) activeNode = idx; });
          if (activeNode >= 0 && activeNode + 1 < nodes.length) {
            const next = nodes[activeNode + 1];
            next.setAttribute('data-mm-nav', '1');
            next.scrollIntoView({block: 'center'});
            const titleEl = next.querySelector('.pc-menu-node-text');
            return { type: 'node', title: norm(titleEl ? titleEl.innerText : next.innerText).slice(0, 80) };
          }
          return { type: '', title: '' };
        }""")
        if isinstance(action, dict) and action.get("type"):
            break
        if not state.get("tabs") and not state.get("tasks") and not state.get("nodes"):
            _pause(page, 0.4, stop_flag)
            state = _learning_page_state(page)
            continue
        break
    if not isinstance(action, dict) or not action.get("type"):
        return False
    clicked = False
    try:
        loc = page.locator('[data-mm-nav="1"]').first
        if loc.count():
            loc.scroll_into_view_if_needed(timeout=3000)
            loc.click(timeout=4000)
            clicked = True
    except Exception:
        clicked = False
    if not clicked:
        try:
            clicked = bool(page.evaluate(r"""() => {
              const el = document.querySelector('[data-mm-nav="1"]');
              if (!el) return false;
              const inner = el.querySelector('.pc-tab-view-container') || el;
              if (typeof el.click === 'function') el.click();
              if (inner && inner !== el) inner.click();
              return true;
            }"""))
        except Exception:
            clicked = False
    try:
        page.evaluate("() => document.querySelectorAll('[data-mm-nav]').forEach(el => el.removeAttribute('data-mm-nav'))")
    except Exception:
        pass
    if not clicked:
        return False
    _stage(log_sink, f"前往下一个教程：{action.get('title') or action.get('type')}")
    deadline = time.time() + 18.0
    while time.time() < deadline:
        _check_stop(stop_flag)
        notice = _detect_rate_limit(page)
        if notice:
            _wait_if_rate_limited(page, stop_flag, log_sink, notice)
            deadline = max(deadline, time.time() + 10.0)
            continue
        _dismiss_unipus_dialogs(page, log_sink)
        try:
            after = _page_signature(page)
        except Exception:
            after = before
        if after != before:
            _human_pause(page, 0.85, stop_flag)
            return True
        _pause(page, 0.4, stop_flag)
    return False


def _wait_learning_ready(page: Page, stop_flag=None, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _check_stop(stop_flag)
        state = _learning_page_state(page)
        tabs = int(state.get("tabs") or 0)
        nodes = int(state.get("nodes") or 0)
        wraps = int(state.get("wraps") or 0)
        wrap_text = int(state.get("wrapText") or 0)
        container_text = int(state.get("containerText") or 0)
        if (tabs > 0 or nodes > 0) and int(state.get("bodyLen") or 0) > 80:
            if wraps > 0 and wrap_text > 0:
                return True
            if container_text > 30:
                return True
        _pause(page, 0.3, stop_flag)
    return False


def _collect_page_material(page: Page) -> dict:
    try:
        data = page.evaluate(r"""() => {
          const norm = s => (s || '').replace(/\s+/g, ' ').trim();
          const vis = el => { if (!el || !el.getBoundingClientRect) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
          const activeNode = document.querySelector('.pc-slider-menu-node.pc-menu-activity .pc-menu-node-text, .pc-slider-menu-node.pc-menu-activity');
          const activeTab = document.querySelector('.pc-header-tabs-container .tab.pc-header-tab-activity, .pc-tab-row .tab.pc-header-tab-activity');
          const activeTask = document.querySelector('.pc-task.pc-header-task-activity');
          const wraps = Array.from(document.querySelectorAll('.question-wrap')).filter(vis);
          const texts = [];
          for (const wrap of wraps) {
            const t = norm(wrap.innerText);
            if (t) texts.push(t);
          }
          let text = texts.join('\n').trim();
          if (!text) {
            const c = document.querySelector('.pc-content-container');
            text = norm(c ? c.innerText : (document.body ? document.body.innerText : '')).slice(0, 6000);
          }
          const root = document.querySelector('.pc-content-container') || document.body;
          const seen = new Set();
          const images = [];
          const addImage = (el, src, alt) => {
            if (!src || src.startsWith('data:image/gif') || src.slice(0, 5) === 'blob:') return;
            let w = 0, h = 0;
            try { const r = el.getBoundingClientRect(); w = Math.round(r.width); h = Math.round(r.height); } catch (e) {}
            if (el.tagName === 'IMG') { w = w || el.naturalWidth || 0; h = h || el.naturalHeight || 0; }
            if (w < 60 || h < 60 || w * h < 6000) return;
            const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || ''));
            if (/icon|logo|avatar|emoji|spinner|loading|arrow|close|play|sound|audio/i.test(src + ' ' + cls)) return;
            const clean = src.split('#')[0];
            if (seen.has(clean)) return;
            seen.add(clean);
            images.push({url: clean.slice(0, 3000), alt: norm(alt || '').slice(0, 160), width: w, height: h});
          };
          if (root) {
            for (const el of Array.from(root.querySelectorAll('img')).filter(vis)) {
              addImage(el, el.currentSrc || el.getAttribute('src') || el.getAttribute('data-src') || el.getAttribute('data-original') || '', el.getAttribute('alt') || el.getAttribute('title') || '');
            }
            for (const el of Array.from(root.querySelectorAll('*')).filter(vis)) {
              let bg = '';
              try { bg = getComputedStyle(el).backgroundImage || ''; } catch (e) {}
              if (bg && bg !== 'none' && bg.indexOf('url(') >= 0) {
                const m = bg.match(/url\((['"]?)(.*?)\1\)/);
                if (m && m[2]) addImage(el, m[2], '');
              }
            }
          }
          let sectionKey = '';
          const h = location.hash || '';
          const marker = h.indexOf('courseware/');
          if (marker >= 0) sectionKey = h.slice(marker + 11).split('/').slice(0, 2).join('/');
          if (!sectionKey && activeNode) sectionKey = norm(activeNode.innerText);
          return {
            sectionKey: sectionKey,
            nodeTitle: activeNode ? norm(activeNode.innerText) : '',
            tabTitle: activeTab ? norm(activeTab.innerText) : '',
            taskTitle: activeTask ? norm(activeTask.innerText) : '',
            text: text.slice(0, 5000),
            images: images.slice(0, 12),
          };
        }""")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _remember_section_material(section_material: dict, info: dict) -> None:
    if not isinstance(section_material, dict) or not isinstance(info, dict):
        return
    key = str(info.get("sectionKey") or info.get("nodeTitle") or "").strip()
    if key and key != section_material.get("key"):
        section_material.update({"key": key, "entries": [], "images": []})
    parts = [
        str(info.get("nodeTitle") or "").strip(),
        str(info.get("tabTitle") or "").strip(),
        str(info.get("taskTitle") or "").strip(),
    ]
    label = " / ".join([part for part in parts if part])
    text = str(info.get("text") or "").strip()
    entries = section_material.setdefault("entries", [])
    if text:
        excerpt = text[:4000]
        if not any(entry.get("text") == excerpt for entry in entries):
            entries.append({"label": label, "text": excerpt})
        if len(entries) > 14:
            del entries[: len(entries) - 14]
    images = section_material.setdefault("images", [])
    for img in info.get("images") or []:
        if not isinstance(img, dict) or not img.get("url"):
            continue
        if any(existing.get("url") == img["url"] for existing in images):
            continue
        images.append({
            "url": str(img.get("url")),
            "alt": str(img.get("alt") or ""),
            "width": img.get("width"),
            "height": img.get("height"),
        })
        if len(images) >= 10:
            break


def _section_material_prompt(section_material: dict) -> str:
    entries = section_material.get("entries") if isinstance(section_material, dict) else None
    if not isinstance(entries, list) or not entries:
        return ""
    budget = max(1500, 15000 // max(1, len(entries)))
    chunks = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("label") or "").strip()
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        if len(text) > budget:
            text = text[:budget] + "…"
        chunks.append(f"【{label or '课件资料'}】\n{text}")
    return "\n\n".join(chunks)[:16000]


def _load_section_images(page: Page, section_material: dict, log_sink=None, max_images: int = 5) -> list:
    images = section_material.get("images") if isinstance(section_material, dict) else None
    if not isinstance(images, list) or not images:
        return []
    out = []
    total_bytes = 0
    for idx, item in enumerate(images):
        if len(out) >= max_images:
            break
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        cached = item.get("_payload")
        if isinstance(cached, dict) and cached.get("data"):
            out.append(cached)
            continue
        try:
            raw = b""
            mime = ""
            if url.startswith("data:"):
                head, _, rest = url.partition(",")
                if "base64" not in head:
                    continue
                mime = head[5:].split(";")[0].strip().lower() or "image/png"
                raw = base64.b64decode(rest)
            elif url.startswith("http"):
                resp = page.context.request.get(
                    url, timeout=15000,
                    headers={"Referer": "https://ucontent.unipus.cn/"},
                )
                if not resp.ok:
                    continue
                raw = resp.body()
                mime = str(resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            else:
                continue
            if not raw or len(raw) > 6 * 1024 * 1024:
                continue
            if total_bytes + len(raw) > 14 * 1024 * 1024:
                continue
            if raw[:8] == b"\x89PNG\r\n\x1a\n":
                mime = "image/png"
            elif raw[:3] == b"\xff\xd8\xff":
                mime = "image/jpeg"
            elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                mime = "image/webp"
            elif raw[:3] == b"GIF":
                mime = "image/gif"
            if mime == "image/jpg":
                mime = "image/jpeg"
            if mime not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
                continue
            ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}[mime]
            payload = {
                "name": f"courseware_{idx + 1}.{ext}",
                "mime": mime,
                "data": base64.b64encode(raw).decode("ascii"),
                "alt": str(item.get("alt") or ""),
                "width": item.get("width"),
                "height": item.get("height"),
            }
            item["_payload"] = payload
            total_bytes += len(raw)
            out.append(payload)
        except Exception as exc:
            log.debug("读取课件图片失败：%s", str(exc)[:120])
            continue
    if out:
        _stage(log_sink, f"已附带本节课件图片 {len(out)} 张", "debug")
    return out


def _enter_selected_course(page: Page, course: dict, stop_flag=None, log_sink=None):
    name = str(course.get("name") or "")
    catalog_path = str(course.get("catalog_path") or "").strip()
    _stage(log_sink, f"选择课程：{name or course.get('id')}")
    if catalog_path:
        url = catalog_path if catalog_path.startswith("http") else SITE_ORIGIN + catalog_path
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:
            log.debug("打开 U校园课程目录失败：%s", exc)
    else:
        raise RuntimeError("该课程缺少目录入口，无法自动进入")
    try:
        page.evaluate("() => document.querySelectorAll('[data-mm-enter]').forEach(el => el.removeAttribute('data-mm-enter'))")
    except Exception:
        pass
    _pause(page, 1.2, stop_flag)
    _dismiss_unipus_dialogs(page, log_sink)
    _stage(log_sink, "正在进入课程学习页…")
    entry = {}
    deadline = time.time() + 15.0
    while time.time() < deadline:
        _check_stop(stop_flag)
        try:
            entry = page.evaluate(r"""() => {
              const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden'; };
              const norm = s => (s || '').replace(/\s+/g, '');
              document.querySelectorAll('[data-mm-enter]').forEach(el => el.removeAttribute('data-mm-enter'));
              const pick = (el, via) => {
                if (!el) return null;
                el.setAttribute('data-mm-enter', '1');
                try { el.scrollIntoView({block: 'center'}); } catch (e) {}
                return { ok: true, via: via, text: norm(el.innerText || el.textContent).slice(0, 20), tag: el.tagName, href: String(el.getAttribute('href') || '').slice(0, 120) };
              };
              const byHref = Array.from(document.querySelectorAll('a[href], area[href]')).filter(vis).find(el => /ToLean|startLean/i.test(el.getAttribute('href') || ''));
              if (byHref) return pick(byHref, 'href');
              const byText = Array.from(document.querySelectorAll('a, button')).filter(vis).find(el => {
                const t = norm(el.innerText || el.textContent);
                return t === '继续学习' || t === '开始学习';
              });
              if (byText) return pick(byText, 'text');
              const containers = Array.from(document.querySelectorAll('.cc_course_intro_btn_goon, .cc_course_intro_btn')).filter(vis);
              for (const box of containers) {
                const inner = Array.from(box.querySelectorAll('a, button, [onclick], .cc_course_intro_btn_goon')).filter(vis).find(el => el !== box);
                if (inner) {
                  const t = norm(inner.innerText || inner.textContent);
                  if (!t || t === '继续学习' || t === '开始学习') return pick(inner, 'inner');
                }
                if (box.getAttribute('onclick') || /goon/i.test(box.className || '')) return pick(box, 'box');
              }
              if (typeof ToLean === 'function') return { ok: true, via: 'ToLean', text: 'ToLean' };
              return { ok: false };
            }""")
        except Exception:
            entry = {}
        if isinstance(entry, dict) and entry.get("ok"):
            break
        entry = {}
        _dismiss_unipus_dialogs(page, log_sink)
        _pause(page, 0.4, stop_flag)
    if not isinstance(entry, dict) or not entry.get("ok"):
        try:
            has_tolean = bool(page.evaluate("() => typeof ToLean === 'function'"))
        except Exception:
            has_tolean = False
        if has_tolean:
            entry = {"ok": True, "via": "ToLean", "text": "ToLean"}
        else:
            raise RuntimeError("未找到「继续学习」入口，无法进入学习页")

    def _learning_page():
        try:
            pages = list(page.context.pages)
        except Exception:
            pages = [page]
        for probe in pages:
            try:
                u = probe.url or ""
            except Exception:
                continue
            if "ucontent.unipus.cn" in u and "pc.html" in u:
                return probe
        return None

    via = str(entry.get("via") or "")
    if via != "ToLean":
        clicked = False
        try:
            loc = page.locator('[data-mm-enter="1"]').first
            if loc.count():
                loc.scroll_into_view_if_needed(timeout=3000)
                loc.click(timeout=5000)
                clicked = True
        except Exception:
            clicked = False
        if not clicked:
            try:
                clicked = bool(page.evaluate(r"""() => { const el = document.querySelector('[data-mm-enter="1"]'); if (!el) return false; el.click(); return true; }"""))
            except Exception:
                clicked = False
        _stage(log_sink, f"已点击「{entry.get('text') or entry.get('via') or '继续学习'}」，等待学习页加载…")
        wait_until = time.time() + (7.0 if clicked else 0.0)
        while clicked and time.time() < wait_until and _learning_page() is None:
            _check_stop(stop_flag)
            _dismiss_unipus_dialogs(page, log_sink)
            _pause(page, 0.4, stop_flag)
    if _learning_page() is None:
        try:
            called = bool(page.evaluate("() => { if (typeof ToLean === 'function') { ToLean(); return true; } return false; }"))
        except Exception:
            called = False
        if called:
            _stage(log_sink, "已触发「继续学习」入口，等待学习页加载…")
    deadline = time.time() + 40.0
    while time.time() < deadline:
        _check_stop(stop_flag)
        target = _learning_page()
        if target is not None:
            _pause(target, 1.5, stop_flag)
            _dismiss_unipus_dialogs(target, log_sink)
            return target
        _dismiss_unipus_dialogs(page, log_sink)
        _pause(page, 0.5, stop_flag)
    raise RuntimeError("进入 U校园学习页超时（可能需要验证码，请在浏览器中手动完成一次）")


def _start_browser(playwright, args):
    profile = Path(args.profile).expanduser().resolve()
    profile.mkdir(parents=True, exist_ok=True)
    headless = bool(getattr(args, "headless", False))
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--mute-audio",
        "--use-fake-ui-for-media-stream",
        "--autoplay-policy=no-user-gesture-required",
    ]
    if not headless:
        launch_args.append("--start-maximized")
    kwargs = dict(
        user_data_dir=str(profile),
        channel=getattr(args, "browser", "msedge") or "msedge",
        headless=headless,
        args=launch_args,
        ignore_default_args=["--enable-automation"],
    )
    if headless:
        kwargs["viewport"] = {"width": 1366, "height": 900}
    else:
        kwargs["no_viewport"] = True
    return playwright.chromium.launch_persistent_context(**kwargs)


def _run_learning(args, stop_flag=None) -> int:
    creds = core.load_umooc_credentials(getattr(args, "credentials_file", "")) if getattr(args, "credentials_file", "") else None
    if not creds:
        raise RuntimeError("未找到 U校园账号密码，请先在「账号」保存")
    ai_cfg = load_ai_extension(getattr(args, "ai_extensions_dir", ""), getattr(args, "ai_extension_id", ""))
    ai_cfg["web_profile_dir"] = str(getattr(args, "ai_web_profile_dir", "") or _default_web_profile_root())
    log.info("AI 答题模型：%s（%s）", ai_cfg.get("name"), ai_cfg.get("model"))
    tts_cfg = load_tts_config(getattr(args, "tts_config_file", "") or "", getattr(args, "ai_extensions_dir", "") or "")
    if tts_cfg.get("_fallback_reason"):
        log.warning("%s，已自动改用本地语音合成", tts_cfg.get("_fallback_reason"))
    log.info("语音合成模型：%s", _tts_label(tts_cfg))
    with sync_playwright() as playwright:
        context = _start_browser(playwright, args)
        try:
            context.grant_permissions(["microphone"], origin="https://ucontent.unipus.cn")
        except Exception:
            pass
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
        page = context.pages[0] if context.pages else context.new_page()

        def _accept_dialog(dialog):
            try:
                dialog.accept()
            except Exception:
                pass

        page.on("dialog", _accept_dialog)
        try:
            context.on("page", lambda p: p.on("dialog", _accept_dialog))
        except Exception:
            pass
        close_done = False
        try:
            try:
                page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            _pause(page, 1.5, stop_flag)
            if _has_login_form(page):
                _unipus_login(page, context, creds)
                try:
                    page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
                except Exception:
                    pass
            if not _wait_home_ready(page, stop_flag=stop_flag, timeout=25.0):
                raise RuntimeError("U校园主页加载超时或登录状态失效")
            _dismiss_unipus_dialogs(page)
            courses = page.evaluate(HOME_COURSES_JS) or []
            courses = [item for item in courses if isinstance(item, dict)]
            if not courses:
                raise RuntimeError("未读取到 U校园课程列表")
            target_id = str(getattr(args, "selected_course_id", "") or "").strip()
            target_name = str(getattr(args, "selected_course", "") or "").strip()
            target_class = str(getattr(args, "selected_course_class", "") or "").strip()
            course = None
            for item in courses:
                if target_id and (str(item.get("id") or "") == target_id or str(item.get("tutorialid") or "") == target_id):
                    course = item
                    break
            if course is None and target_name:
                for item in courses:
                    if str(item.get("name") or "").strip() == target_name and (not target_class or target_class in str(item.get("class_name") or "")):
                        course = item
                        break
            if course is None:
                activated = [item for item in courses if "已激活" in str(item.get("status") or "")]
                course = activated[0] if activated else courses[0]
                if target_id or target_name:
                    log.warning("未找到已选课程，自动改用：%s", course.get("name"))
            if "未激活" in str(course.get("status") or ""):
                log.warning("所选课程显示为未激活，仍尝试进入：%s", course.get("name"))

            page = _enter_selected_course(page, course, stop_flag=stop_flag) or page
            max_steps = int(getattr(args, "max_steps", 200) or 200)
            answered_pages = 0
            section_material = {"key": "", "entries": [], "images": []}
            for step in range(max_steps):
                _check_stop(stop_flag)
                if not _wait_learning_ready(page, stop_flag=stop_flag, timeout=35.0):
                    log.warning("学习页加载超时，尝试继续下一个教程")
                else:
                    _dismiss_unipus_dialogs(page)
                    _wait_if_rate_limited(page, stop_flag)
                    _human_pause(page, 0.35, stop_flag)
                    material_info = _collect_page_material(page)
                    _remember_section_material(section_material, material_info)
                    slide_info = _vocabulary_slide_info(page)
                    if slide_info.get("hasVocab"):
                        result = _solve_vocabulary(page, tts_cfg, stop_flag=stop_flag)
                        if int(result.get("answered") or 0) > 0:
                            answered_pages += 1
                    else:
                        for inner in range(8):
                            _check_stop(stop_flag)
                            info = _extract_questions(page)
                            questions = info.get("questions") if isinstance(info.get("questions"), list) else []
                            if not questions:
                                if _try_solve_recording_question(page, tts_cfg, stop_flag=stop_flag):
                                    answered_pages += 1
                                else:
                                    log.info("当前教程未检测到题目，继续下一个教程")
                                break
                            kinds = {}
                            for q in questions:
                                kinds[q.get("kind")] = kinds.get(q.get("kind"), 0) + 1
                            log.info("检测到 %d 道题目：%s", len(questions), "、".join(f"{k}×{v}" for k, v in kinds.items()))
                            material_text = _section_material_prompt(section_material)
                            material_images = _load_section_images(page, section_material)
                            ai_payload = dict(info)
                            ai_payload["section_material"] = material_text
                            answers = ask_ai_questions(ai_cfg, ai_payload, images=material_images)
                            applied = _apply_answers(page, questions, answers, stop_flag=stop_flag)
                            if applied <= 0:
                                log.warning("没有可自动作答的题目，跳过当前教程")
                                break
                            answered_pages += 1
                            before_sig = _page_signature(page)
                            before_key = _questions_key(questions)
                            _submit_and_continue(page, stop_flag=stop_flag)
                            after_info = _extract_questions(page)
                            after_questions = after_info.get("questions") if isinstance(after_info.get("questions"), list) else []
                            after_sig = _page_signature(page)
                            if not after_questions or after_sig == before_sig:
                                break
                            if before_key and _questions_key(after_questions) == before_key:
                                break
                            if inner >= 7:
                                break
                if not _advance_tutorial(page, stop_flag=stop_flag):
                    log.info("已到达课程最后一个教程，自动答题结束")
                    break
            log.info("U校园自动答题完成：本次共作答 %d 页", answered_pages)
            if getattr(args, "keep_open", False):
                log.info("浏览器保持打开；点「停止」结束。")
                while not _stop_requested(stop_flag):
                    _pause(page, 0.5, stop_flag)
            else:
                _pause(page, 1.0, stop_flag)
            close_started = time.time()
            core.fast_close_browser(context)
            close_done = True
            log.info("后台浏览器已关闭（%.2fs）", time.time() - close_started)
        finally:
            if not close_done:
                try:
                    core.fast_close_browser(context)
                except Exception:
                    pass
    return 0


def run(args, stop_flag=None) -> int:
    try:
        return _run_learning(args, stop_flag=stop_flag)
    except core.StopRequested:
        log.info("已停止。")
        return 130
    except Exception as exc:
        log.error("U校园自动答题失败：%s", str(exc)[:220])
        log.debug("U校园异常详情", exc_info=True)
        return 1


if __name__ == "__main__":
    if "--web-ai-call" in sys.argv:
        sys.exit(web_ai_call_cli(sys.argv[sys.argv.index("--web-ai-call") + 1:]))
    if "--web-ai-login" in sys.argv:
        sys.exit(web_ai_login_cli(sys.argv[sys.argv.index("--web-ai-login") + 1:]))
    sys.exit(1)
