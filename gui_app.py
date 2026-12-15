#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""猫猫网课助手 · WebUI（pywebview）后台。

- 主页/账号/网址缩放/扩展/更新公告全部在 webui/ 里；
- --cli 运行原有 Playwright 自动化；
- --login 打开 SSO 登录窗口，成功后把会话保存到本机 profile；
- --selftest 用于打包自检。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import webbrowser
import zipfile
from collections import deque
from functools import partial
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, quote, urlparse

import zjy_auto_next as core
import license_core

APP_NAME = "猫猫网课助手"
APP_VERSION = "2.4.0"
GITHUB_OWNER = "MuHuaZiCOD"
GITHUB_REPO = "maomao-course-helper"
GITHUB_LATEST_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
GITHUB_API_LATEST = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"
START_URL = "https://zjy2.icve.com.cn/study/v2/index"
SSO_URL = core.SSO_URL
COURSE_INDEX_URL = core.COURSE_INDEX_URL

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

ANNOUNCEMENTS = [
    {
        "version": "1.6.1",
        "date": "2026-11-25",
        "notes": [
            "登录窗口改为指定 SSO 地址：mode=simple，redirect 到 zjy2 管理页（pedding），source=15。",
            "登录成功检测兼容跳转到 zjy2.icve.com.cn 后的页面。",
        ],
    },
    {
        "version": "1.6.0",
        "date": "2026-11-25",
        "notes": [
            "界面改为 WebUI：圆角、毛玻璃、阴影、发光和宋体字。",
            "登录改成独立按钮：先打开 SSO 登录并保存本机会话，登录成功后才可启动浏览器。",
            "启动浏览器直接进入 study/v2/index，不再自动点「登录」「开始教学」。",
            "新增扩展管理：安装 ZIP 扩展、启用/禁用、删除（内置 SpeedPilot 可禁用）。",
            "新增更新公告页。",
            "网址缩放规则保留：按 URL 包含文字匹配。",
        ],
    },
    {
        "version": "1.5.0",
        "date": "2026-11-24",
        "notes": [
            "移除按页面类型自动切换缩放，改为网址缩放规则。",
            "界面加入渐变光影和宋体。",
        ],
    },
    {
        "version": "1.4.1",
        "date": "2026-11-24",
        "notes": [
            "启动后等 3 秒再检测登录状态。",
        ],
    },
    {
        "version": "1.4.0",
        "date": "2026-11-24",
        "notes": [
            "浏览器大小可自定义。",
            "「下一个课件：暂无」后回到课程首页。",
            "浏览器关闭按未完成处理。",
        ],
    },
]

DEFAULT_CONFIG = {
    "rate": 3.65,
    "non_video_wait": 3.0,
    "post_video_delay": 2.0,
    "zoom": 0.33,
}

DEFAULT_ZOOM_RULES = [
    {"match": "courseware", "zoom": 0.33},
    {"match": "spoccourseIndex", "zoom": 1.0},
    {"match": "coursePreview", "zoom": 1.0},
    {"match": "login", "zoom": 1.0},
    {"match": "passport", "zoom": 1.0},
    {"match": "study/v2/index", "zoom": 1.0},
    {"match": "study", "zoom": 0.33},
    {"match": "zjy2.icve.com.cn", "zoom": 1.0},
]

ULEARNING_ZOOM_RULES = [
    {"match": "login", "zoom": 1.0},
    {"match": "passport", "zoom": 1.0},
    {"match": "ulearning.cn", "zoom": 1.0},
]

DEFAULT_MODULE_CONFIGS = {
    "zjy": {
        "rate": 3.65,
        "non_video_wait": 3.0,
        "post_video_delay": 2.0,
        "zoom": 0.33,
    },
    "ulearning": {
        "rate": 16.0,
        "non_video_wait": 3.0,
        "post_video_delay": 2.0,
        "zoom": 1.0,
    },
}


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", app_dir()))
    return Path(__file__).resolve().parent


def pick_data_dir() -> Path:
    candidates = [app_dir() / "data"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "MaoMaoHelper")
    candidates.append(Path(os.environ.get("TEMP", ".")) / "MaoMaoHelper")
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except OSError:
            continue
    return app_dir()


DATA_DIR = pick_data_dir()
CONFIG_FILE = DATA_DIR / "settings.json"
ZOOM_RULES_FILE = DATA_DIR / "zoom_rules.json"
LOGIN_STATE_FILE = DATA_DIR / "login_state.json"
LOGIN_LOG = DATA_DIR / "login.log"
RUN_LOG = DATA_DIR / "run.log"
STOP_FILE = DATA_DIR / "stop.flag"
BROWSER_PROFILE = DATA_DIR / "browser-profile"
ULEARNING_PROFILE = DATA_DIR / "browser-profile-ulearning"
ULEARNING_LOGIN_STATE = DATA_DIR / "login_state_ulearning.json"
ULEARNING_LOGIN_LOG = DATA_DIR / "login_ulearning.log"
ULEARNING_RUN_LOG = DATA_DIR / "run_ulearning.log"
ULEARNING_STOP_FILE = DATA_DIR / "stop_ulearning.flag"
ULEARNING_ZOOM_RULES_FILE = DATA_DIR / "zoom_rules_ulearning.json"
ULEARNING_CREDENTIALS_FILE = DATA_DIR / "ulearning_credentials.json"
EXTENSIONS_DIR = DATA_DIR / "extensions"
EXTENSIONS_STATE = DATA_DIR / "extensions.json"
DISCLAIMER_STATE_FILE = DATA_DIR / "disclaimer.json"
AI_EXTENSIONS_DIR = DATA_DIR / "AI_Extensions"
AI_EXTENSION_STATE = DATA_DIR / "ai_extension.json"
AI_USED_KEYS_FILE = DATA_DIR / "ai_used_keys.json"
UPDATE_STATE_FILE = DATA_DIR / "update_state.json"
ANNOUNCEMENTS_OVERRIDE_FILE = DATA_DIR / "announcements.json"
WEBUI_DIR = resource_dir() / "webui"
APP_ICON = WEBUI_DIR / "assets" / "app.ico"


def external_webview_dir() -> Path:
    """WebView2 用户数据不能放程序目录：子进程退出时会锁住目录，导致无法删除。"""
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    path = Path(base) / "MaoMaoHelper" / "webview"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = Path(tempfile.gettempdir()) / "MaoMaoHelper" / "webview"
        path.mkdir(parents=True, exist_ok=True)
    return path


WEBVIEW_STORAGE_DIR = external_webview_dir()
_JOB_HANDLE = None


def install_kill_on_close_job() -> bool:
    """把当前进程放进 Job Object；主进程退出时系统会终止 WebView2/Edge 子进程。"""
    global _JOB_HANDLE
    if os.name != "nt" or _JOB_HANDLE is not None:
        return _JOB_HANDLE is not None
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return False
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        # KILL_ON_JOB_CLOSE + BREAKAWAY_OK：自动更新器需要脱离 Job 存活
        info.BasicLimitInformation.LimitFlags = 0x2000 | 0x0800
        if not kernel32.SetInformationJobObject(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            kernel32.CloseHandle(handle)
            return False
        if not kernel32.AssignProcessToJobObject(handle, kernel32.GetCurrentProcess()):
            kernel32.CloseHandle(handle)
            return False
        _JOB_HANDLE = handle
        return True
    except Exception:
        return False


BUNDLED_EXT_DIR = resource_dir() / "extensions" / "speedpilot-extension"
DISCLAIMER_FILE = WEBUI_DIR / "disclaimer.txt"
DATA_DISCLAIMER_FILE = DATA_DIR / "disclaimer.txt"
# 两个模块共用同一份更新公告（2.4.0 起合并）
ANNOUNCEMENTS_FILE = WEBUI_DIR / "announcements.json"
ASSET_LOGO_DIR = WEBUI_DIR / "assets"
DEFAULT_LOGO_FILE = ASSET_LOGO_DIR / "logo.svg"
LOGO_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".svg")
UPLOAD_LOGO_EXTS = (".png", ".jpg", ".jpeg", ".webp")
LOGO_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".webp": "image/webp", ".svg": "image/svg+xml"}

MODULE_SPECS = {
    "zjy": {
        "id": "zjy",
        "name": "智慧职教",
        "start_url": START_URL,
        "login_url": SSO_URL,
        "announcements": ANNOUNCEMENTS_FILE,
        "profile": BROWSER_PROFILE,
        "login_state": LOGIN_STATE_FILE,
        "login_log": LOGIN_LOG,
        "run_log": RUN_LOG,
        "stop_file": STOP_FILE,
        "zoom_rules": ZOOM_RULES_FILE,
        "next_selectors": [],
        "course_index": COURSE_INDEX_URL,
        "login_host": "zjy2.icve.com.cn",
    },
    "ulearning": {
        "id": "ulearning",
        "name": "优学院",
        "start_url": "https://umooc.ulearning.cn/pc.html#/login",
        "login_url": "https://umooc.ulearning.cn/pc.html#/login",
        "announcements": ANNOUNCEMENTS_FILE,
        "profile": ULEARNING_PROFILE,
        "login_state": ULEARNING_LOGIN_STATE,
        "login_log": ULEARNING_LOGIN_LOG,
        "run_log": ULEARNING_RUN_LOG,
        "stop_file": ULEARNING_STOP_FILE,
        # 公告不再按模块拆分：两个模块读同一个 announcements.json
        "zoom_rules": ULEARNING_ZOOM_RULES_FILE,
        "next_selectors": [".next-page-btn", ".next-btn"],
        "course_index": "https://www.ulearning.cn/",
        "login_host": "ulearning.cn",
    },
}


def module_spec(module_id: str) -> dict:
    return MODULE_SPECS.get(module_id, MODULE_SPECS["zjy"])


def load_umooc_credentials() -> dict:
    raw = read_json(ULEARNING_CREDENTIALS_FILE, {})
    if not isinstance(raw, dict):
        return {}
    username = str(raw.get("username", "")).strip()
    password = ""
    if raw.get("password_b64"):
        try:
            password = base64.b64decode(str(raw["password_b64"])).decode("utf-8")
        except Exception:
            password = ""
    if not password:
        password = str(raw.get("password", ""))
    if not username or not password:
        return {}
    return {"username": username, "password": password}


def umooc_credential_state() -> dict:
    creds = load_umooc_credentials()
    return {
        "saved": bool(creds),
        "username": creds.get("username", ""),
        "path": str(ULEARNING_CREDENTIALS_FILE),
    }


def save_umooc_credentials(username: str, password: str) -> dict:
    username = str(username or "").strip()
    password = str(password or "")
    if not username:
        return {"ok": False, "error": "请输入优学院账号"}
    existing = load_umooc_credentials()
    if not password:
        if existing.get("password"):
            password = existing["password"]
        else:
            return {"ok": False, "error": "请输入优学院密码"}
    payload = {
        "username": username,
        "password_b64": base64.b64encode(password.encode("utf-8")).decode("ascii"),
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        write_json_atomic(ULEARNING_CREDENTIALS_FILE, payload)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "credentials_saved": True, "username": username}


def clear_umooc_credentials() -> dict:
    try:
        ULEARNING_CREDENTIALS_FILE.unlink(missing_ok=True)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "credentials_saved": False}


def load_disclaimer() -> str:
    for path in (DATA_DISCLAIMER_FILE, DISCLAIMER_FILE):
        try:
            if path.is_file():
                text = path.read_text(encoding="utf-8-sig").strip()
                if text:
                    return text
        except OSError:
            continue
    return ("免责声明：本程序仅供个人学习和研究使用，严禁用于商业或非法用途。"
            "使用本程序产生的一切后果由用户自行承担。")


def announcement_candidates(path: Optional[Path] = None) -> list[Path]:
    target = Path(path) if path else ANNOUNCEMENTS_FILE
    result = [target] if target.is_file() else []
    if ANNOUNCEMENTS_OVERRIDE_FILE.is_file() and ANNOUNCEMENTS_OVERRIDE_FILE != target:
        result.insert(0, ANNOUNCEMENTS_OVERRIDE_FILE)
    return result


def normalize_announcements(raw) -> list[dict]:
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    clean = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        version = str(item.get("version", "")).strip()
        if not version:
            continue
        notes = item.get("notes", [])
        if not isinstance(notes, list):
            notes = [str(notes)]
        clean.append({
            "version": version,
            "date": str(item.get("date", "")),
            "notes": [str(note) for note in notes],
        })
    return clean


def _read_announcements_file(path: Path) -> tuple[list[dict], str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        return [], f"{path.name}: {exc}"
    clean = normalize_announcements(raw)
    if not clean:
        return [], f"{path.name}: 格式不正确，需要数组或单个对象"
    return clean, ""


def merge_announcements(primary, extra) -> list[dict]:
    merged: list[dict] = []
    seen: set[str] = set()
    for item in list(primary or []) + list(extra or []):
        if not isinstance(item, dict):
            continue
        version = str(item.get("version", "")).strip()
        if not version:
            continue
        key = version.lower()
        if key in seen:
            continue
        seen.add(key)
        merged.append(dict(item))
    merged.sort(key=lambda item: version_tuple(item.get("version", "")), reverse=True)
    return merged


def load_announcements_with_status(path: Optional[Path] = None) -> tuple[list[dict], str, Optional[Path]]:
    target = Path(path) if path else ANNOUNCEMENTS_FILE
    errors: list[str] = []
    bundled: list[dict] = []
    source: Optional[Path] = None
    if target.is_file():
        clean, error = _read_announcements_file(target)
        if clean:
            bundled = clean
            source = target
        else:
            errors.append(error)
    else:
        errors.append("未找到公告文件")
    if not bundled:
        bundled = [dict(item) for item in ANNOUNCEMENTS]
    override: list[dict] = []
    if ANNOUNCEMENTS_OVERRIDE_FILE.is_file() and ANNOUNCEMENTS_OVERRIDE_FILE != target:
        clean, error = _read_announcements_file(ANNOUNCEMENTS_OVERRIDE_FILE)
        if clean:
            override = clean
            source = ANNOUNCEMENTS_OVERRIDE_FILE
        else:
            errors.append(error)
    merged = merge_announcements(bundled, override) if override else bundled
    message = "；".join(errors[:2]) if errors else ""
    return merged, message, source


def load_announcements(path: Optional[Path] = None) -> list[dict]:
    return load_announcements_with_status(path)[0]


def save_announcements(text: str) -> dict:
    try:
        raw = json.loads(text)
    except Exception as exc:
        return {"ok": False, "error": f"JSON 格式错误：{exc}"}
    clean = normalize_announcements(raw)
    if not clean:
        return {"ok": False, "error": "公告需要包含 version 和 notes"}
    try:
        write_json_atomic(ANNOUNCEMENTS_OVERRIDE_FILE, clean)
        return {"ok": True, "count": len(clean)}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def open_announcements_file() -> dict:
    try:
        anns, _error, source = load_announcements_with_status()
        target = source or ANNOUNCEMENTS_FILE
        if not target.is_file():
            write_json_atomic(target, anns)
        os.startfile(str(target))  # type: ignore[attr-defined]
        return {"ok": True}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def load_update_state() -> dict:
    raw = read_json(UPDATE_STATE_FILE, {})
    if not isinstance(raw, dict):
        raw = {}
    return {
        "last_seen_version": str(raw.get("last_seen_version") or "").strip(),
        "last_seen_notice_signature": str(raw.get("last_seen_notice_signature") or "").strip(),
        "seen_announcement_version": str(raw.get("seen_announcement_version") or "").strip(),
        "unread_announcement": bool(raw.get("unread_announcement")),
    }


def save_update_state(state: dict) -> None:
    write_json_atomic(UPDATE_STATE_FILE, {
        "last_seen_version": str(state.get("last_seen_version") or "").strip(),
        "last_seen_notice_signature": str(state.get("last_seen_notice_signature") or "").strip(),
        "seen_announcement_version": str(state.get("seen_announcement_version") or "").strip(),
        "unread_announcement": bool(state.get("unread_announcement")),
        "updated_at": int(time.time()),
    })


def announcement_signature(item: Optional[dict]) -> str:
    if not item:
        return ""
    payload = json.dumps({
        "version": str(item.get("version") or ""),
        "date": str(item.get("date") or ""),
        "notes": list(item.get("notes") or []),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def update_notice_item(announcements: list[dict], version: str = APP_VERSION) -> Optional[dict]:
    wanted = str(version or "").strip().lower().lstrip("v")
    for item in announcements or []:
        if str(item.get("version") or "").strip().lower().lstrip("v") == wanted:
            return dict(item)
    return dict(announcements[0]) if announcements else None


def release_notes_from_body(body: str) -> list[str]:
    """把 GitHub Release 的 Markdown 正文转成公告条目列表。"""
    notes: list[str] = []
    in_code = False
    for raw_line in str(body or "").splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not line or line.startswith("<!--"):
            continue
        if line.startswith("#") or re.match(r"^[-*_]{3,}$", line):
            continue
        line = re.sub(r"^>\s?", "", line)
        line = re.sub(r"^[-*+•]\s+", "", line)
        line = re.sub(r"^\d+[.)、]\s*", "", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line or line.lower().startswith("full changelog"):
            continue
        if line not in notes:
            notes.append(line)
        if len(notes) >= 40:
            break
    return notes


def save_release_announcement(release: dict, path: Optional[Path] = None) -> tuple[list[dict], dict]:
    """把 GitHub 最新 Release 同步进更新公告，写入 data/announcements.json。"""
    latest = str(release.get("latest") or "").strip()
    if not latest:
        raise ValueError("新版本号为空")
    notes = release_notes_from_body(release.get("body") or "")
    if not notes:
        notes = [f"发现新版本 v{latest}（当前 v{APP_VERSION}）。",
                 "更新包来自 GitHub Releases，安装后自动重启，data 目录会保留。"]
    published = str(release.get("published_at") or "").strip()
    date = published[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", published) else time.strftime("%Y-%m-%d")
    entry = {"version": latest, "date": date, "notes": notes}
    override: list[dict] = []
    if ANNOUNCEMENTS_OVERRIDE_FILE.is_file():
        clean, _error = _read_announcements_file(ANNOUNCEMENTS_OVERRIDE_FILE)
        override = clean
    override = [item for item in override
                if str(item.get("version") or "").strip().lower() != latest.lower()]
    override.append(entry)
    override = merge_announcements(override, [])
    write_json_atomic(ANNOUNCEMENTS_OVERRIDE_FILE, override)
    target = Path(path) if path else ANNOUNCEMENTS_FILE
    announcements, _error, _source = load_announcements_with_status(target)
    return announcements, entry


def logo_candidates() -> list[Path]:
    roots = [ASSET_LOGO_DIR]
    result = []
    seen = set()
    for root in roots:
        for ext in LOGO_EXTS:
            path = root / f"logo{ext}"
            if path.is_file():
                key = str(path.resolve())
                if key not in seen:
                    result.append(path)
                    seen.add(key)
    return result


def current_logo_path() -> Path:
    candidates = logo_candidates()
    return candidates[0] if candidates else DEFAULT_LOGO_FILE


def current_logo_version() -> str:
    path = current_logo_path()
    try:
        return str(int(path.stat().st_mtime_ns))
    except OSError:
        return "0"


def current_app_icon() -> Optional[Path]:
    """应用图标跟随 Logo：由当前 Logo 生成 ico，失败时回退打包内置图标。"""
    bundled = APP_ICON if APP_ICON.exists() else None
    logo = current_logo_path()
    if logo.suffix.lower() != ".png" or not logo.is_file():
        return bundled
    cached = DATA_DIR / "app-icon.ico"
    try:
        if not cached.is_file() or cached.stat().st_mtime_ns < logo.stat().st_mtime_ns:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import icon_tool
            icon_tool.build_ico(logo, cached)
        if cached.is_file():
            return cached
    except Exception:
        pass
    return bundled


def restore_default_logo() -> dict:
    removed = False
    for ext in LOGO_EXTS:
        path = ASSET_LOGO_DIR / f"logo{ext}"
        try:
            if path.is_file():
                path.unlink()
                removed = True
        except OSError:
            pass
    return {"ok": True, "removed": removed}


def save_logo(filename: str, b64_data: str) -> dict:
    suffix = Path(filename).suffix.lower()
    if suffix not in UPLOAD_LOGO_EXTS:
        return {"ok": False, "error": "Logo 只支持 PNG / JPG / WebP"}
    try:
        payload = b64_data.split(",", 1)[-1]
        data = base64.b64decode(payload)
    except Exception as exc:
        return {"ok": False, "error": f"图片数据无效：{exc}"}
    if len(data) > 10 * 1024 * 1024:
        return {"ok": False, "error": "Logo 超过 10MB"}
    try:
        for ext in LOGO_EXTS:
            old = ASSET_LOGO_DIR / f"logo{ext}"
            if old.is_file():
                old.unlink()
        target = ASSET_LOGO_DIR / f"logo{suffix}"
        target.write_bytes(data)
        return {"ok": True, "logo_version": current_logo_version()}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def write_json_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        pass
    return default


def kill_tree(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=10,
            )
        else:
            os.kill(pid, 9)
    except Exception:
        pass


def self_command(*args: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, str(Path(__file__).resolve()), *args]


# --------------------------------------------------------------------------- #
# SSO 登录子进程
# --------------------------------------------------------------------------- #

def run_login_helper(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--module", default="zjy")
    parser.add_argument("--login-url", default=SSO_URL)
    parser.add_argument("--profile", default=str(BROWSER_PROFILE))
    parser.add_argument("--login-state", default=str(LOGIN_STATE_FILE))
    parser.add_argument("--login-log", default=str(LOGIN_LOG))
    opts = parser.parse_args(argv or [])

    from playwright.sync_api import sync_playwright

    profile = Path(opts.profile)
    state_file = Path(opts.login_state)
    login_log = Path(opts.login_log)
    login_url = opts.login_url
    module_id = opts.module if opts.module in MODULE_SPECS else "zjy"
    login_host = module_spec(module_id)["login_host"]

    login_log.parent.mkdir(parents=True, exist_ok=True)
    login_log.write_text("", encoding="utf-8")
    log_handle = login_log.open("a", encoding="utf-8", buffering=1)

    def note(message: str) -> None:
        line = f"{time.strftime('%H:%M:%S')}  {message}"
        try:
            log_handle.write(line + "\n")
            print(line)
        except Exception:
            pass

    note(f"打开{module_spec(module_id)['name']}登录窗口…")
    success = False
    final_url = ""
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(profile),
                channel="msedge",
                headless=False,
                no_viewport=True,
                args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
                ignore_default_args=["--enable-automation"],
            )
            context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )
            pages = context.pages
            page = pages[0] if pages else context.new_page()
            try:
                page.bring_to_front()
            except Exception:
                pass
            page.goto(login_url, wait_until="domcontentloaded", timeout=60000)
            note("请在登录窗口里完成登录；登录成功后窗口会自动关闭。")
            page.wait_for_timeout(3000)

            deadline = time.time() + 15 * 60
            cookie_re = re.compile(r"token|auth|session|ticket|jwt|sso|user", re.I)
            while time.time() < deadline:
                if page.is_closed():
                    note("登录窗口被关闭，未检测到登录成功。")
                    break
                current_url = ""
                try:
                    current_url = page.url
                except Exception:
                    pass
                cookies = []
                try:
                    cookies = context.cookies()
                except Exception:
                    pass
                parsed = urlparse(current_url)
                host = parsed.hostname or ""
                if module_id == "zjy":
                    auth_cookie = any(
                        "icve.com.cn" in str(cookie.get("domain", ""))
                        and cookie_re.search(str(cookie.get("name", "")))
                        for cookie in cookies
                    )
                    on_login = "sso.icve.com.cn" in host
                    url_ok = "zjy2.icve.com.cn" in host and "login" not in current_url.lower()
                else:
                    auth_cookie = any(
                        "ulearning.cn" in str(cookie.get("domain", ""))
                        and cookie_re.search(str(cookie.get("name", "")))
                        for cookie in cookies
                    )
                    on_login = "login" in current_url.lower() or "auth" in current_url.lower()
                    url_ok = ("ulearning.cn" in host and
                              any(part in parsed.path.lower()
                                  for part in ("/study", "/course", "/student", "/learn", "/class")))
                text_ok = False
                try:
                    text_ok = page.evaluate(
                        "() => /退出登录|我的课程|学习空间|我的班级|个人中心|登录成功/"
                        ".test(document.body.innerText || '')"
                    )
                    if module_id != "zjy" and text_ok:
                        body_text = page.evaluate("() => document.body.innerText || ''")
                        text_ok = not re.search(r"登录\s*[/|]\s*注册", body_text)
                except Exception:
                    pass
                if module_id == "zjy":
                    good = text_ok or url_ok or (auth_cookie and not on_login)
                else:
                    good = text_ok or url_ok
                if good:
                    success = True
                    final_url = current_url
                    note(f"登录成功：{current_url}（cookie {len(cookies)} 个）")
                    break
                page.wait_for_timeout(1000)

            if success:
                state = {
                    "logged_in": True,
                    "time": time.time(),
                    "time_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "url": final_url,
                    "cookies": len(context.cookies()),
                    "module": module_id,
                }
                write_json_atomic(state_file, state)
                note("账号会话已保存到本机，正在关闭登录窗口…")
                page.wait_for_timeout(1200)
            else:
                note("未完成登录。请重新点「打开登录」再试。")
            try:
                context.close()
            except Exception:
                pass
    except Exception as exc:
        note(f"登录窗口异常：{exc}")
        note(traceback.format_exc())
    finally:
        try:
            log_handle.close()
        except Exception:
            pass
    return 0 if success else 2


# --------------------------------------------------------------------------- #
# 扩展管理
# --------------------------------------------------------------------------- #

EXTENSION_MODULES = ("zjy", "ulearning")


def normalize_enabled(value, default: bool = True) -> dict:
    """把旧版 bool 或缺失状态统一成 {模块: 是否启用}。"""
    if isinstance(value, dict):
        return {module: bool(value.get(module, default)) for module in EXTENSION_MODULES}
    if isinstance(value, bool):
        return {module: value for module in EXTENSION_MODULES}
    return {module: default for module in EXTENSION_MODULES}


class ExtensionStore:
    def __init__(self) -> None:
        EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        state = read_json(EXTENSIONS_STATE, {})
        if not isinstance(state, dict):
            state = {}
        self.bundled_enabled = normalize_enabled(state.get("bundled_enabled", True), True)
        installed = state.get("installed", [])
        if not isinstance(installed, list):
            installed = []
        self.installed = []
        for entry in installed:
            if not isinstance(entry, dict):
                continue
            item = dict(entry)
            item["enabled"] = normalize_enabled(entry.get("enabled", True), True)
            self.installed.append(item)

    def _save(self) -> None:
        write_json_atomic(EXTENSIONS_STATE, {
            "bundled_enabled": dict(self.bundled_enabled),
            "installed": self.installed,
        })

    @staticmethod
    def _manifest(path: Path) -> dict:
        raw = read_json(path / "manifest.json", {})
        return raw if isinstance(raw, dict) else {}

    def _bundled_manifest(self) -> dict:
        return self._manifest(BUNDLED_EXT_DIR) if BUNDLED_EXT_DIR.is_dir() else {}

    @staticmethod
    def _icon_from_value(value) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            def size_key(key):
                try:
                    return int(key)
                except (TypeError, ValueError):
                    return 0
            for key in sorted(value, key=size_key, reverse=True):
                item = value.get(key)
                if isinstance(item, str) and item.strip():
                    return item
        return ""

    @classmethod
    def _icon_rel(cls, manifest: dict) -> str:
        rel = cls._icon_from_value(manifest.get("icons"))
        if rel:
            return rel
        for section in ("action", "browser_action", "page_action"):
            block = manifest.get(section)
            if isinstance(block, dict):
                rel = cls._icon_from_value(block.get("default_icon"))
                if rel:
                    return rel
        return ""

    def _root_for(self, ext_id: str) -> Optional[Path]:
        if ext_id == "speedpilot":
            return BUNDLED_EXT_DIR
        for entry in self.installed:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("id")) == ext_id:
                return EXTENSIONS_DIR / str(entry.get("folder", ""))
        return None

    def icon_path(self, ext_id: str) -> Optional[Path]:
        root = self._root_for(ext_id)
        if root is None or not root.is_dir():
            return None
        manifest = self._manifest(root)
        rel = self._icon_rel(manifest)
        if not rel:
            return None
        try:
            target = (root / rel).resolve()
            root_resolved = root.resolve()
            if root_resolved not in target.parents:
                return None
            if target.is_file() and target.suffix.lower() in (".png", ".jpg", ".jpeg",
                                                              ".webp", ".gif", ".svg", ".ico"):
                return target
        except OSError:
            pass
        return None

    def icon_url(self, ext_id: str) -> str:
        icon = self.icon_path(ext_id)
        if icon is None:
            return ""
        try:
            version = icon.stat().st_mtime_ns
        except OSError:
            version = 0
        return f"/api/extension_icon?id={quote(ext_id, safe='')}&v={version}"

    def list(self) -> list[dict]:
        items: list[dict] = []
        bundled = self._bundled_manifest()
        if bundled:
            items.append({
                "id": "speedpilot",
                "name": str(bundled.get("name", "SpeedPilot")),
                "version": str(bundled.get("version", "")),
                "enabled": dict(self.bundled_enabled),
                "bundled": True,
                "icon_url": self.icon_url("speedpilot"),
            })
        for entry in self.installed:
            if not isinstance(entry, dict):
                continue
            folder = str(entry.get("folder", ""))
            path = EXTENSIONS_DIR / folder
            manifest = self._manifest(path)
            if not manifest:
                continue
            ext_id = str(entry.get("id", folder))
            items.append({
                "id": ext_id,
                "name": str(entry.get("name") or manifest.get("name", folder)),
                "version": str(entry.get("version") or manifest.get("version", "")),
                "enabled": dict(normalize_enabled(entry.get("enabled", True), True)),
                "bundled": False,
                "icon_url": self.icon_url(ext_id),
            })
        return items

    def paths(self, module: str = "zjy") -> list[Path]:
        module = module if module in EXTENSION_MODULES else "zjy"
        result: list[Path] = []
        if self.bundled_enabled.get(module) and (BUNDLED_EXT_DIR / "manifest.json").is_file():
            result.append(BUNDLED_EXT_DIR)
        for entry in self.installed:
            if not isinstance(entry, dict):
                continue
            enabled = normalize_enabled(entry.get("enabled", True), True)
            if not enabled.get(module):
                continue
            path = EXTENSIONS_DIR / str(entry.get("folder", ""))
            if (path / "manifest.json").is_file():
                result.append(path)
        return result

    def toggle(self, ext_id: str, module: str, enabled: bool) -> dict:
        if module not in EXTENSION_MODULES:
            return {"ok": False, "error": "模块不存在"}
        with self.lock:
            if ext_id == "speedpilot":
                self.bundled_enabled[module] = bool(enabled)
                self._save()
                return {"ok": True, "enabled": dict(self.bundled_enabled)}
            for entry in self.installed:
                if isinstance(entry, dict) and str(entry.get("id")) == ext_id:
                    entry_enabled = normalize_enabled(entry.get("enabled", True), True)
                    entry_enabled[module] = bool(enabled)
                    entry["enabled"] = entry_enabled
                    self._save()
                    return {"ok": True, "enabled": dict(entry_enabled)}
            return {"ok": False, "error": "扩展不存在"}

    def remove(self, ext_id: str) -> dict:
        with self.lock:
            if ext_id == "speedpilot":
                return {"ok": False, "error": "内置扩展只能禁用，不能删除"}
            for entry in list(self.installed):
                if isinstance(entry, dict) and str(entry.get("id")) == ext_id:
                    folder = EXTENSIONS_DIR / str(entry.get("folder", ""))
                    shutil.rmtree(folder, ignore_errors=True)
                    self.installed.remove(entry)
                    self._save()
                    return {"ok": True}
            return {"ok": False, "error": "扩展不存在"}

    def install_zip(self, filename: str, b64_data: str) -> dict:
        try:
            payload = b64_data.split(",", 1)[-1]
            data = base64.b64decode(payload)
            if len(data) > 200 * 1024 * 1024:
                return {"ok": False, "error": "扩展包超过 200MB"}
            tmp = Path(tempfile.mkdtemp(prefix="zjy-ext-"))
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    archive.extractall(tmp)
                manifests = sorted(
                    tmp.rglob("manifest.json"),
                    key=lambda p: len(p.relative_to(tmp).parts),
                )
                if not manifests:
                    return {"ok": False, "error": "压缩包里没有 manifest.json"}
                source = manifests[0].parent
                manifest = self._manifest(source)
                name = str(manifest.get("name") or Path(filename).stem)
                version = str(manifest.get("version") or "")
                slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "extension"
                slug = f"{slug}-{version}".strip("-") if version else slug
                target = EXTENSIONS_DIR / slug
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(source, target)

                ext_id = f"installed:{slug}"
                with self.lock:
                    self.installed = [
                        entry for entry in self.installed
                        if not (isinstance(entry, dict) and entry.get("id") == ext_id)
                    ]
                    self.installed.append({
                        "id": ext_id,
                        "name": name,
                        "version": version,
                        "folder": slug,
                        "enabled": {module: True for module in EXTENSION_MODULES},
                    })
                    self._save()
                return {"ok": True, "name": name, "version": version}
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


# --------------------------------------------------------------------------- #
# AI 扩展（密钥启用 + AI_Extensions 目录）
# --------------------------------------------------------------------------- #

def ai_extension_status() -> dict:
    raw = read_json(AI_EXTENSION_STATE, {})
    key_text = str(raw.get("key") or "") if isinstance(raw, dict) else ""
    status = {
        "enabled": False,
        "kind": "",
        "kind_label": "",
        "expires_at": 0,
        "remaining": None,
        "error": "",
        "folder": str(AI_EXTENSIONS_DIR),
        "folder_exists": AI_EXTENSIONS_DIR.is_dir(),
    }
    if not key_text:
        return status
    try:
        info = license_core.verify_key(key_text)
    except license_core.LicenseExpired:
        status["error"] = "试用密钥已过期"
        return status
    except license_core.LicenseError as exc:
        status["error"] = str(exc)
        return status
    try:
        AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    status.update({
        "enabled": True,
        "kind": info["kind"],
        "kind_label": license_core.describe(info),
        "expires_at": info["expires_at"],
        "remaining": info["remaining"],
        "folder_exists": AI_EXTENSIONS_DIR.is_dir(),
    })
    return status


AI_EXT_SCHEMA = "maomao.ai-extension"
AI_EXT_VERSION = 1
AI_REASONING_LEVELS = ("low", "medium", "high")
AI_EXT_DEFAULT_NAME = "自定义模型"
AI_EXT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,48}$")


def normalize_ai_extension(raw: dict, fallback_id: str = "") -> Optional[dict]:
    """把 AI_Extensions 里的 JSON 规范成统一结构（字段缺失时给默认值）。"""
    if not isinstance(raw, dict):
        return None
    ext_id = str(raw.get("id") or fallback_id or "").strip()
    if not AI_EXT_ID_RE.match(ext_id):
        return None
    effort = str(raw.get("reasoning_effort") or "medium").strip().lower()
    if effort not in AI_REASONING_LEVELS:
        effort = "medium"
    try:
        created_at = int(raw.get("created_at") or 0)
    except (TypeError, ValueError):
        created_at = 0
    try:
        updated_at = int(raw.get("updated_at") or 0)
    except (TypeError, ValueError):
        updated_at = 0
    name = str(raw.get("name") or "").strip() or AI_EXT_DEFAULT_NAME
    return {
        "id": ext_id,
        "name": name[:48],
        "vendor": str(raw.get("vendor") or "").strip()[:32],
        "api_base": str(raw.get("api_base") or "").strip()[:300],
        "api_key": str(raw.get("api_key") or "").strip()[:400],
        "model": str(raw.get("model") or "").strip()[:120],
        "reasoning_effort": effort,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def ai_extension_path(ext_id: str) -> Optional[Path]:
    if not AI_EXT_ID_RE.match(str(ext_id or "")):
        return None
    return AI_EXTENSIONS_DIR / f"{ext_id}.json"


def list_ai_extensions() -> list[dict]:
    try:
        AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []
    items: list[dict] = []
    try:
        paths = sorted(AI_EXTENSIONS_DIR.glob("*.json"))
    except OSError:
        return []
    for path in paths:
        raw = read_json(path, {})
        ext = normalize_ai_extension(raw, path.stem)
        if ext:
            items.append(ext)
    items.sort(key=lambda item: (item["created_at"], item["id"]))
    return items


def create_ai_extension() -> dict:
    try:
        AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"无法创建 AI_Extensions 文件夹：{exc}"}
    now = int(time.time())
    ext_id = f"custom-{now}-{os.urandom(2).hex()}"
    extension = {
        "id": ext_id,
        "name": AI_EXT_DEFAULT_NAME,
        "vendor": "",
        "api_base": "",
        "api_key": "",
        "model": "",
        "reasoning_effort": "medium",
        "created_at": now,
        "updated_at": now,
    }
    path = ai_extension_path(ext_id)
    try:
        write_json_atomic(path, {
            "schema": AI_EXT_SCHEMA,
            "version": AI_EXT_VERSION,
            **extension,
        })
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "extension": extension, "list": list_ai_extensions()}


def save_ai_extension(data: dict) -> dict:
    if not isinstance(data, dict):
        return {"ok": False, "error": "参数格式不正确"}
    ext_id = str(data.get("id") or "").strip()
    path = ai_extension_path(ext_id)
    if path is None:
        return {"ok": False, "error": "扩展 ID 不合法"}
    existing = read_json(path, {})
    if not isinstance(existing, dict):
        existing = {}
    merged = dict(existing)
    merged.update({
        "id": ext_id,
        "name": str(data.get("name") or existing.get("name") or AI_EXT_DEFAULT_NAME),
        "vendor": str(data.get("vendor") or ""),
        "api_base": str(data.get("api_base") or ""),
        "api_key": str(data.get("api_key") or ""),
        "model": str(data.get("model") or ""),
        "reasoning_effort": str(data.get("reasoning_effort") or "medium"),
        "created_at": existing.get("created_at") or int(time.time()),
        "updated_at": int(time.time()),
    })
    extension = normalize_ai_extension(merged, ext_id)
    if not extension:
        return {"ok": False, "error": "扩展数据不合法"}
    try:
        AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
        write_json_atomic(path, {
            "schema": AI_EXT_SCHEMA,
            "version": AI_EXT_VERSION,
            **extension,
        })
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "extension": extension, "list": list_ai_extensions()}


def remove_ai_extension(ext_id: str) -> dict:
    path = ai_extension_path(str(ext_id or ""))
    if path is None:
        return {"ok": False, "error": "扩展 ID 不合法"}
    try:
        if path.is_file():
            path.unlink()
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "list": list_ai_extensions()}


def activate_ai_extension(key_text: str) -> dict:
    try:
        # 一次性密钥：激活即占用，同一枚密钥不能再次使用
        info = license_core.consume_key(key_text, AI_USED_KEYS_FILE)
    except license_core.LicenseError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"无法创建 AI_Extensions 文件夹：{exc}"}
    try:
        write_json_atomic(AI_EXTENSION_STATE, {
            "key": license_core.normalize_key(key_text),
            "kind": info["kind"],
            "expires_at": info["expires_at"],
            "activated_at": int(time.time()),
        })
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "status": ai_extension_status()}


# --------------------------------------------------------------------------- #
# WebUI API
# --------------------------------------------------------------------------- #

class WebApi:
    def __init__(self) -> None:
        self.window = None
        self._maximized = False
        self.proc: Optional[subprocess.Popen] = None
        self.login_proc: Optional[subprocess.Popen] = None
        self.stop_requested = False
        self.stop_deadline = 0.0
        self.log_pos = 0
        self.logs: deque[str] = deque(maxlen=500)
        self.login_pos = 0
        self.login_logs: deque[str] = deque(maxlen=200)
        self.exit_code: Optional[int] = None
        self.extensions = ExtensionStore()
        self.lock = threading.Lock()
        self.settings = self._load_settings()
        self.active_module = self.settings["active_module"]
        self.config = self.settings["modules"][self.active_module]
        self.zoom_rules = self._load_zoom_rules(self.active_module)

    # ---- settings / module config ----
    def _load_settings(self) -> dict:
        raw = read_json(CONFIG_FILE, {})
        if not isinstance(raw, dict):
            raw = {}
        nested = isinstance(raw.get("modules"), dict)
        try:
            settings_version = int(raw.get("settings_version", 1))
        except (TypeError, ValueError):
            settings_version = 1
        modules: dict[str, dict] = {}
        for module_id, defaults in DEFAULT_MODULE_CONFIGS.items():
            source = raw.get("modules", {}).get(module_id, {}) if nested else (
                raw if module_id == "zjy" else {}
            )
            if not isinstance(source, dict):
                source = {}
            config = dict(defaults)
            for key in config:
                if key in source:
                    try:
                        config[key] = float(source[key])
                    except (TypeError, ValueError):
                        pass
            spec = module_spec(module_id)
            config["start_url"] = str(source.get("start_url") or spec["start_url"]).strip()
            config["login_url"] = str(source.get("login_url") or spec["login_url"]).strip()
            if module_id == "ulearning" and settings_version < 2:
                config["start_url"] = spec["start_url"]
                config["login_url"] = spec["login_url"]
            if (module_id == "ulearning" and settings_version < 3
                    and abs(float(config.get("rate", 0)) - 1.5) < 1e-9):
                config["rate"] = 16.0
            if settings_version < 4 and abs(float(config.get("non_video_wait", 0)) - 5.0) < 1e-9:
                config["non_video_wait"] = 3.0
            modules[module_id] = config
        active = raw.get("active_module", "zjy") if nested else "zjy"
        if active not in modules:
            active = "zjy"
        return {"active_module": active, "modules": modules, "settings_version": 4}

    def _save_settings(self) -> None:
        self.settings["active_module"] = self.active_module
        self.settings["modules"][self.active_module] = dict(self.config)
        self.settings["settings_version"] = 4
        write_json_atomic(CONFIG_FILE, self.settings)

    def _load_zoom_rules(self, module_id: str) -> list[dict]:
        spec = module_spec(module_id)
        raw = read_json(spec["zoom_rules"], None)
        if isinstance(raw, list):
            rules = []
            for item in raw:
                if not isinstance(item, dict):
                    continue
                match = str(item.get("match", "")).strip()
                if not match:
                    continue
                try:
                    zoom = min(2.0, max(0.1, float(item.get("zoom", 1.0))))
                except (TypeError, ValueError):
                    continue
                rules.append({"match": match, "zoom": zoom})
            if module_id == "zjy":
                rules = core.migrate_zoom_rules(rules)
            return rules
        defaults = DEFAULT_ZOOM_RULES if module_id == "zjy" else ULEARNING_ZOOM_RULES
        return [dict(rule) for rule in defaults]

    def _save_config(self) -> None:
        self._save_settings()

    def _save_zoom_rules(self) -> None:
        spec = module_spec(self.active_module)
        write_json_atomic(spec["zoom_rules"], self.zoom_rules)

    def switch_module(self, module_id: str) -> dict:
        with self.lock:
            if module_id not in MODULE_SPECS:
                return {"ok": False, "error": "模块不存在"}
            if module_id == self.active_module:
                return {"ok": True, "active_module": module_id}
            if self.proc is not None or self._login_running():
                return {"ok": False, "error": "请先停止当前模块的浏览器/登录窗口"}
            if self.login_proc is not None and self.login_proc.poll() is not None:
                self.login_proc = None
            self.settings["modules"][self.active_module] = dict(self.config)
            self.active_module = module_id
            self.settings["active_module"] = module_id
            self.config = dict(self.settings["modules"][module_id])
            self.zoom_rules = self._load_zoom_rules(module_id)
            self._save_settings()
            self.logs.clear()
            self.log_pos = 0
            self.login_logs.clear()
            self.login_pos = 0
            self.exit_code = None
            self.stop_requested = False
            return {"ok": True, "active_module": module_id}

    # ---- logs ----
    def _drain(self, path: Path, pos_attr: str, target: deque[str]) -> None:
        try:
            if not path.is_file():
                return
            pos = getattr(self, pos_attr)
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                handle.seek(pos)
                while True:
                    line = handle.readline()
                    if not line:
                        break
                    if not line.endswith("\n"):
                        break
                    setattr(self, pos_attr, handle.tell())
                    text = line.rstrip("\r\n")
                    if text:
                        target.append(text)
        except Exception:
            pass

    def _drain_logs(self) -> None:
        spec = module_spec(self.active_module)
        self._drain(spec["run_log"], "log_pos", self.logs)
        self._drain(spec["login_log"], "login_pos", self.login_logs)

    # ---- login state ----
    def _login_info(self, module_id: Optional[str] = None) -> dict:
        spec = module_spec(module_id or self.active_module)
        raw = read_json(spec["login_state"], {})
        return raw if isinstance(raw, dict) and raw.get("logged_in") else {}

    def _login_running(self) -> bool:
        return self.login_proc is not None and self.login_proc.poll() is None

    # ---- process helpers ----
    def _spawn(self, command: list[str]) -> subprocess.Popen:
        return subprocess.Popen(
            command,
            cwd=str(app_dir()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
        )

    def _finish_if_exited(self) -> None:
        if self.proc is not None:
            code = self.proc.poll()
            if code is not None:
                self.exit_code = code
                self.proc = None
                self.stop_requested = False
                self.stop_deadline = 0.0
        if self.proc is not None and self.stop_requested and self.stop_deadline:
            if time.time() > self.stop_deadline:
                kill_tree(self.proc.pid)
                self.stop_deadline = time.time() + 8

    # ---- public API ----
    def get_state(self) -> dict:
        try:
            return self._get_state()
        except Exception as exc:
            return {"ok": False, "error": f"后台状态读取失败：{type(exc).__name__}: {exc}"}

    def _get_state(self) -> dict:
        with self.lock:
            self._finish_if_exited()
            self._drain_logs()
            spec = module_spec(self.active_module)
            login = self._login_info()
            login_running = self._login_running()
            login_error = ""
            if self.login_proc is not None and not login_running:
                code = self.login_proc.returncode
                if code not in (0, None) and not login:
                    login_error = self.login_logs[-1] if self.login_logs else "登录未完成"
                self.login_proc = None
            announcements, announcement_error, announcement_source = load_announcements_with_status(
                spec["announcements"])
            update_state = load_update_state()
            latest_announcement_version = str(announcements[0].get("version") or "") if announcements else ""
            current_announcement = update_notice_item(announcements, APP_VERSION) or {
                "version": APP_VERSION, "date": "", "notes": []
            }
            last_seen_version = str(update_state.get("last_seen_version") or "")
            version_advanced = version_tuple(APP_VERSION) > version_tuple(last_seen_version)
            same_version_notes_changed = (
                version_tuple(APP_VERSION) == version_tuple(last_seen_version)
                and announcement_signature(current_announcement) != update_state.get("last_seen_notice_signature")
            )
            show_update_notice = bool(version_advanced or same_version_notes_changed)
            update_dot = bool(
                update_state.get("unread_announcement")
                or (
                    latest_announcement_version
                    and latest_announcement_version != update_state.get("seen_announcement_version")
                )
            )
            credential_state = umooc_credential_state()
            running = self.proc is not None
            if running:
                status = "运行中"
            elif self.active_module == "ulearning":
                status = "账号已保存" if credential_state["saved"] else "未保存账号"
            elif login_running:
                status = "登录中…"
            elif login:
                status = "已就绪"
            else:
                status = "未登录"
            return {
                "ok": True,
                "version": APP_VERSION,
                "app_name": APP_NAME,
                "active_module": self.active_module,
                "module_name": spec["name"],
                "modules": [
                    {"id": module_id, "name": module_spec(module_id)["name"]}
                    for module_id in MODULE_SPECS
                ],
                "start_url": self.config.get("start_url") or spec["start_url"],
                "login_url": self.config.get("login_url") or spec["login_url"],
                "sso_url": self.config.get("login_url") or spec["login_url"],
                "disclaimer": load_disclaimer(),
                "logged_in": bool(login),
                "login": login,
                "login_running": login_running,
                "login_error": login_error,
                "credentials_saved": credential_state["saved"],
                "umooc_username": credential_state["username"],
                "credentials_path": credential_state["path"],
                "login_logs": list(self.login_logs)[-80:],
                "running": running,
                "stop_requested": self.stop_requested,
                "status": status,
                "exit_code": self.exit_code,
                "logs": list(self.logs)[-350:],
                "config": {
                    "rate": self.config["rate"],
                    "non_video_wait": self.config["non_video_wait"],
                    "post_video_delay": self.config["post_video_delay"],
                    "default_zoom": round(self.config["zoom"] * 100),
                    "start_url": self.config.get("start_url") or spec["start_url"],
                    "login_url": self.config.get("login_url") or spec["login_url"],
                },
                "zoom_rules": [
                    {"match": rule["match"], "zoom": round(float(rule["zoom"]) * 100)}
                    for rule in self.zoom_rules
                ],
                "extensions": self.extensions.list(),
                "ai_extension": ai_extension_status(),
                "ai_extensions": list_ai_extensions(),
                "announcements": announcements,
                "announcement_error": announcement_error,
                "announcement_source": str(announcement_source or spec["announcements"]),
                "announcement_file": str(spec["announcements"]),
                "show_update_notice": show_update_notice,
                "update_dot": update_dot,
                "current_announcement": current_announcement,
                "update_state": update_state,
                "logo_version": current_logo_version(),
                "logo_path": str(current_logo_path()),
            }

    def save_config(self, data: dict) -> dict:
        with self.lock:
            try:
                rate = float(data.get("rate", self.config["rate"]))
                nonvideo = float(data.get("non_video_wait", self.config["non_video_wait"]))
                postdelay = float(data.get("post_video_delay", self.config["post_video_delay"]))
                default_zoom = float(data.get("default_zoom", self.config["zoom"] * 100))
            except (TypeError, ValueError):
                return {"ok": False, "error": "参数格式不对"}
            start_url = str(data.get("start_url", self.config.get("start_url", ""))).strip()
            login_url = str(data.get("login_url", self.config.get("login_url", ""))).strip()
            for label, url in (("起始网址", start_url), ("登录网址", login_url)):
                if not re.match(r"^https?://", url, re.I):
                    return {"ok": False, "error": f"{label}必须以 http:// 或 https:// 开头"}
            self.config = {
                "rate": min(16.0, max(0.1, rate)),
                "non_video_wait": min(120.0, max(0.0, nonvideo)),
                "post_video_delay": min(60.0, max(0.0, postdelay)),
                "zoom": min(2.0, max(0.1, default_zoom / 100.0)),
                "start_url": start_url,
                "login_url": login_url,
            }
            self._save_config()
            return {"ok": True, "config": self.config}

    def save_zoom_rules(self, rules: list[dict]) -> dict:
        clean = []
        for item in rules or []:
            if not isinstance(item, dict):
                continue
            match = str(item.get("match", "")).strip()
            if not match:
                continue
            try:
                zoom = float(item.get("zoom", 100))
            except (TypeError, ValueError):
                continue
            clean.append({"match": match, "zoom": min(200.0, max(10.0, zoom)) / 100.0})
        with self.lock:
            self.zoom_rules = clean
            self._save_zoom_rules()
        return {"ok": True}

    def save_umooc_account(self, username: str, password: str) -> dict:
        with self.lock:
            result = save_umooc_credentials(username, password)
            return result

    def clear_umooc_account(self) -> dict:
        with self.lock:
            return clear_umooc_credentials()

    def login(self) -> dict:
        with self.lock:
            if self.active_module == "ulearning":
                return {"ok": False, "error": "优学院请直接在「账号」里保存账号密码，不需要登录窗口"}
            if self.proc is not None:
                return {"ok": False, "error": "自动化浏览器正在运行，请先停止"}
            if self._login_running():
                return {"ok": False, "error": "登录窗口已经打开"}
            spec = module_spec(self.active_module)
            try:
                spec["login_log"].write_text("", encoding="utf-8")
            except OSError:
                pass
            self.login_logs.clear()
            self.login_pos = 0
            command = self_command(
                "--login",
                "--module", self.active_module,
                "--login-url", self.config.get("login_url") or spec["login_url"],
                "--profile", str(spec["profile"]),
                "--login-state", str(spec["login_state"]),
                "--login-log", str(spec["login_log"]),
            )
            try:
                self.login_proc = self._spawn(command)
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True}

    def start(self) -> dict:
        with self.lock:
            if self.proc is not None:
                return {"ok": False, "error": "已经在运行"}
            if self._login_running():
                return {"ok": False, "error": "登录窗口还开着"}
            spec = module_spec(self.active_module)
            is_umooc = self.active_module == "ulearning"
            if is_umooc:
                creds = load_umooc_credentials()
                if not creds:
                    return {"ok": False, "error": "请先在「账号」里填写并保存优学院账号密码"}
            else:
                if not self._login_info():
                    return {"ok": False, "error": f"请先完成{spec['name']}登录"}
                if not (spec["profile"] / "Default").is_dir():
                    return {"ok": False, "error": "本机登录数据不完整，请重新登录"}
            self._save_settings()
            try:
                write_json_atomic(spec["zoom_rules"], self.zoom_rules)
            except OSError:
                pass
            try:
                spec["run_log"].write_text("", encoding="utf-8")
                spec["stop_file"].unlink(missing_ok=True)
            except OSError:
                pass
            self.logs.clear()
            self.log_pos = 0
            self.exit_code = None
            self.stop_requested = False

            command = self_command(
                "--cli",
                "--url", (self.config.get("login_url") if is_umooc else self.config.get("start_url"))
                or spec["start_url"],
                "--rate", f"{self.config['rate']:.2f}",
                "--non-video-wait", f"{self.config['non_video_wait']:g}",
                "--post-video-delay", f"{self.config['post_video_delay']:g}",
                "--zoom", f"{self.config['zoom']:.2f}",
                "--zoom-rules-file", str(spec["zoom_rules"]),
                "--profile", str(spec["profile"]),
                "--log-file", str(spec["run_log"]),
                "--stop-file", str(spec["stop_file"]),
            )
            if is_umooc:
                command.extend([
                    "--platform", "umooc",
                    "--credentials-file", str(ULEARNING_CREDENTIALS_FILE),
                ])
            else:
                command.extend(["--course-index-url", spec["course_index"]])
                for selector in spec["next_selectors"]:
                    command.extend(["--next-selector", selector])
            ext_paths = self.extensions.paths(self.active_module)
            for path in ext_paths:
                command.extend(["--extension-dir", str(path)])
            if not ext_paths:
                command.append("--no-extension")
            try:
                self.proc = self._spawn(command)
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True}

    def stop(self) -> dict:
        with self.lock:
            if self.proc is None:
                return {"ok": False, "error": "当前没有运行"}
            spec = module_spec(self.active_module)
            try:
                spec["stop_file"].write_text("stop", encoding="utf-8")
            except OSError:
                pass
            self.stop_requested = True
            self.stop_deadline = time.time() + 6
            return {"ok": True}

    def toggle_extension(self, ext_id: str, module: str, enabled: bool) -> dict:
        return self.extensions.toggle(ext_id, module, enabled)

    def ai_extension_state(self) -> dict:
        return {"ok": True, "status": ai_extension_status()}

    def activate_ai_extension(self, key_text: str) -> dict:
        return activate_ai_extension(key_text)

    def add_ai_extension(self) -> dict:
        return create_ai_extension()

    def save_ai_extension(self, data: dict) -> dict:
        return save_ai_extension(data)

    def remove_ai_extension(self, ext_id: str) -> dict:
        return remove_ai_extension(ext_id)

    def open_ai_extensions(self) -> dict:
        try:
            AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(AI_EXTENSIONS_DIR))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remove_extension(self, ext_id: str) -> dict:
        return self.extensions.remove(ext_id)

    def install_extension(self, filename: str, b64_data: str) -> dict:
        result = self.extensions.install_zip(filename, b64_data)
        return result

    def open_data_dir(self) -> dict:
        try:
            os.startfile(str(DATA_DIR))  # type: ignore[attr-defined]
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def open_announcements(self) -> dict:
        return open_announcements_file()

    def reset_announcements(self) -> dict:
        return {"ok": False, "error": "程序内不提供恢复默认公告"}

    def save_announcements_json(self, text: str) -> dict:
        return save_announcements(text)

    def upload_logo(self, filename: str, b64_data: str) -> dict:
        return save_logo(filename, b64_data)

    def reset_logo(self) -> dict:
        return {"ok": False, "error": "程序内不提供恢复默认 Logo"}

    def check_update(self) -> dict:
        try:
            release = github_latest_release()
        except Exception as exc:
            return {"ok": False, "fallback": True,
                    "error": f"检查更新失败：{type(exc).__name__}: {exc}"}
        latest = str(release.get("latest") or "")
        if not latest:
            return {"ok": False, "fallback": True, "error": "GitHub 上没有可用的版本"}
        has_update = version_tuple(latest) > version_tuple(APP_VERSION)
        if has_update:
            message = f"发现新版本 v{latest}，当前 v{APP_VERSION}"
        elif version_tuple(latest) == version_tuple(APP_VERSION):
            message = f"当前已是最新版本 v{APP_VERSION}"
        else:
            message = f"当前 v{APP_VERSION}，GitHub 最新 v{latest}"
        announcement = None
        announcements = None
        announcement_updated = False
        announcement_error = ""
        if has_update:
            try:
                announcements, announcement = save_release_announcement(
                    release, module_spec(self.active_module)["announcements"])
                announcement_updated = True
            except Exception as exc:
                announcement_error = f"{type(exc).__name__}: {exc}"
            if announcement_updated:
                try:
                    state = load_update_state()
                    state["unread_announcement"] = True
                    save_update_state(state)
                except OSError as exc:
                    announcement_error = f"{type(exc).__name__}: {exc}"
        return {
            "ok": True,
            "current": APP_VERSION,
            "latest": latest,
            "has_update": has_update,
            "message": message,
            "html_url": release.get("html_url") or GITHUB_RELEASES_URL,
            "asset_url": release.get("asset_url") or "",
            "asset_name": release.get("asset_name") or "",
            "frozen": bool(getattr(sys, "frozen", False)),
            "announcement_updated": announcement_updated,
            "announcement": announcement,
            "announcements": announcements,
            "announcement_error": announcement_error,
        }

    def install_update(self) -> dict:
        if not getattr(sys, "frozen", False):
            return {"ok": False, "fallback": False,
                    "error": "源码运行模式不支持自动更新，请使用发布包"}
        try:
            release = github_latest_release()
        except Exception as exc:
            return {"ok": False, "fallback": True,
                    "error": f"检查更新失败：{type(exc).__name__}: {exc}"}
        latest = str(release.get("latest") or "")
        if version_tuple(latest) <= version_tuple(APP_VERSION):
            return {"ok": False, "fallback": False, "error": "当前已是最新版本"}
        asset_url = str(release.get("asset_url") or "")
        parsed = urlparse(asset_url)
        if parsed.scheme != "https" or parsed.hostname != "github.com":
            return {"ok": False, "fallback": True, "error": "更新地址不是 GitHub"}
        temp_root = Path(tempfile.mkdtemp(prefix="maomao-update-"))
        zip_path = temp_root / "update.zip"
        updater_path = Path(tempfile.gettempdir()) / f"maomao-updater-{os.getpid()}.ps1"
        try:
            _download_asset(asset_url, zip_path)
            extract_root = temp_root / "app"
            extract_root.mkdir()
            root_resolved = extract_root.resolve()
            with zipfile.ZipFile(zip_path) as archive:
                for member in archive.infolist():
                    if member.is_dir():
                        continue
                    destination = (extract_root / member.filename).resolve()
                    if destination != root_resolved and root_resolved not in destination.parents:
                        raise ValueError("更新包路径异常")
                archive.extractall(extract_root)
            candidates = list(extract_root.rglob(f"{APP_NAME}.exe"))
            if not candidates:
                raise ValueError("更新包里没有找到程序")
            source_dir = candidates[0].parent
            target_dir = app_dir()
            exe_path = Path(sys.executable).resolve()
            updater_path.write_text(UPDATER_SCRIPT, encoding="utf-8-sig")
            flags = CREATE_NO_WINDOW | 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
            subprocess.Popen([
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-WindowStyle", "Hidden", "-File", str(updater_path),
                "-WaitPid", str(os.getpid()),
                "-Source", str(source_dir),
                "-Target", str(target_dir),
                "-Exe", str(exe_path),
                "-Cleanup", str(temp_root),
            ], creationflags=flags)
        except Exception as exc:
            shutil.rmtree(temp_root, ignore_errors=True)
            try:
                updater_path.unlink(missing_ok=True)
            except OSError:
                pass
            return {"ok": False, "fallback": True,
                    "error": f"更新失败：{type(exc).__name__}: {exc}"}
        return {"ok": True, "message": "更新已下载，程序即将重启安装",
                "latest": latest, "asset_name": release.get("asset_name") or ""}

    def open_github(self) -> dict:
        try:
            webbrowser.open(GITHUB_RELEASES_URL)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    def quit(self) -> dict:
        threading.Thread(target=self._shutdown, daemon=True).start()
        return {"ok": True}

    # ---- 免责声明（只认程序数据目录，避免随机端口导致每次重看）----
    def get_disclaimer(self) -> dict:
        raw = read_json(DISCLAIMER_STATE_FILE, {})
        accepted = bool(isinstance(raw, dict) and raw.get("accepted"))
        return {"ok": True, "accepted": accepted}

    def accept_disclaimer(self) -> dict:
        try:
            write_json_atomic(DISCLAIMER_STATE_FILE, {
                "accepted": True,
                "version": APP_VERSION,
                "accepted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    # ---- 更新公告弹窗 / 菜单红点 ----
    def accept_update_notice(self) -> dict:
        with self.lock:
            spec = module_spec(self.active_module)
            announcements, _error, _source = load_announcements_with_status(spec["announcements"])
            latest = str(announcements[0].get("version") or "") if announcements else ""
            state = load_update_state()
            state["last_seen_version"] = APP_VERSION
            state["last_seen_notice_signature"] = announcement_signature(
                update_notice_item(announcements, APP_VERSION) or (announcements[0] if announcements else None)
            )
            if (latest and not state.get("unread_announcement")
                    and version_tuple(latest) <= version_tuple(APP_VERSION)):
                state["seen_announcement_version"] = latest
            try:
                save_update_state(state)
            except OSError as exc:
                return {"ok": False, "error": str(exc)}
            update_dot = bool(
                state.get("unread_announcement")
                or (latest and latest != state.get("seen_announcement_version"))
            )
            return {"ok": True, "show_update_notice": False, "update_dot": update_dot}

    def accept_announcements(self) -> dict:
        with self.lock:
            spec = module_spec(self.active_module)
            announcements, _error, _source = load_announcements_with_status(spec["announcements"])
            latest = str(announcements[0].get("version") or "") if announcements else ""
            state = load_update_state()
            if latest:
                state["seen_announcement_version"] = latest
            state["unread_announcement"] = False
            try:
                save_update_state(state)
            except OSError as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True, "update_dot": False}

    # ---- 无边框窗口控制 ----
    def window_minimize(self) -> dict:
        try:
            if self.window is not None:
                self.window.minimize()
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def window_toggle_maximize(self) -> dict:
        try:
            if self.window is None:
                return {"ok": False, "error": "窗口尚未就绪"}
            self._maximized = not self._maximized
            if self._maximized:
                self.window.maximize()
            else:
                self.window.restore()
            return {"ok": True, "maximized": self._maximized}
        except Exception as exc:
            self._maximized = not self._maximized
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def window_close(self) -> dict:
        try:
            if self.window is not None:
                self.window.destroy()
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def _shutdown(self) -> None:
        try:
            if self.proc is not None:
                try:
                    module_spec(self.active_module)["stop_file"].write_text(
                        "stop", encoding="utf-8")
                except OSError:
                    pass
                time.sleep(1.0)
                if self.proc.poll() is None:
                    kill_tree(self.proc.pid)
            if self.login_proc is not None and self.login_proc.poll() is None:
                kill_tree(self.login_proc.pid)
        finally:
            if self.window is not None:
                try:
                    self.window.destroy()
                except Exception:
                    pass
            os._exit(0)


# --------------------------------------------------------------------------- #
# 打包自检
# --------------------------------------------------------------------------- #

def run_selftest() -> int:
    from playwright.sync_api import sync_playwright
    import http.server
    import socket
    import threading as th

    lines: list[str] = []
    ok = True

    def note(message: str) -> None:
        lines.append(message)

    # 打包后 WebUI 必须与 APP_VERSION 同步，避免旧版静态页被打进新包
    webui_dir = resource_dir() / "webui"
    stale: list[str] = []
    for name in ("index.html", "app.js"):
        try:
            text = (webui_dir / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            stale.append(f"{name} 缺失")
            continue
        if APP_VERSION not in text:
            stale.append(f"{name} 未同步")
    if stale:
        ok = False
        note("版本号检查: FAIL (" + "、".join(stale) + ")")
    else:
        note(f"版本号检查: PASS ({APP_VERSION})")

    tests_dir = resource_dir() / "tests"
    ext_dir = BUNDLED_EXT_DIR
    profile = DATA_DIR / "selftest-profile"
    if profile.exists():
        shutil.rmtree(profile, ignore_errors=True)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    httpd = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), partial(Quiet, directory=str(tests_dir)))
    httpd.daemon_threads = True
    th.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        args = core.parse_args([
            "--url", f"http://127.0.0.1:{port}/fixture.html",
            "--rate", "3.65",
            "--profile", str(profile),
            "--extension-dir", str(ext_dir),
            "--log-file", "",
        ])
        core.setup_logging(False, None)
        with sync_playwright() as playwright:
            context = core.launch_context(playwright, args, [ext_dir])
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(args.url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1200)
            configured = core.configure_extension(context, 3.65)
            page.wait_for_timeout(1500)
            rates = []
            for frame in page.frames:
                try:
                    if frame.query_selector("video"):
                        rates.append(frame.evaluate("document.querySelector('video').playbackRate"))
                except Exception:
                    pass
            note(f"configure_extension: {configured}")
            note(f"video playbackRate: {rates}")
            ok = ok and configured and bool(rates) and all(abs(float(r) - 3.65) < 0.01 for r in rates)
            context.close()
    except Exception as exc:
        ok = False
        note("EXCEPTION: " + repr(exc))
        note(traceback.format_exc())
    finally:
        httpd.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    note("RESULT: " + ("PASS" if ok else "FAIL"))
    try:
        (DATA_DIR / "selftest.log").write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
    return 0 if ok else 1


# --------------------------------------------------------------------------- #
# 启动 WebUI
# --------------------------------------------------------------------------- #

def version_tuple(value: str) -> tuple[int, ...]:
    return tuple(int(piece) for piece in re.findall(r"\d+", str(value))[:4]) or (0,)


def _release_info(tag: str, html_url: str) -> dict:
    latest = tag.lstrip("vV")
    asset_name = f"MaoMaoHelper-v{latest}-win64.zip"
    return {
        "tag": tag,
        "latest": latest,
        "asset_name": asset_name,
        "asset_url": (f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"
                      f"{tag}/{asset_name}"),
        "html_url": html_url,
        "body": "",
        "published_at": "",
    }


def _github_release_via_api() -> Optional[dict]:
    curl = shutil.which("curl")
    if not curl:
        return None
    try:
        result = subprocess.run(
            [curl, "-sS", "--ssl-no-revoke", "-L", "--retry", "2", "--retry-delay", "1",
             "--max-time", "15",
             "--header", "Accept: application/vnd.github+json",
             "--header", f"User-Agent: MaoMaoHelper/{APP_VERSION}",
             GITHUB_API_LATEST],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
            creationflags=CREATE_NO_WINDOW)
        if result.returncode != 0:
            return None
        data = json.loads(result.stdout)
        tag = str(data.get("tag_name") or "")
        if not tag:
            return None
        latest = tag.lstrip("vV")
        asset = None
        for item in data.get("assets") or []:
            name = str(item.get("name") or "")
            if name.startswith("MaoMaoHelper-") and name.endswith(".zip"):
                asset = item
                break
        asset_name = (str(asset.get("name")) if asset
                      else f"MaoMaoHelper-v{latest}-win64.zip")
        asset_url = (str(asset.get("browser_download_url")) if asset
                     else f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/"
                          f"{tag}/{asset_name}")
        return {
            "tag": tag,
            "latest": latest,
            "asset_name": asset_name,
            "asset_url": asset_url,
            "html_url": str(data.get("html_url") or
                            f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/tag/{tag}"),
            "body": str(data.get("body") or ""),
            "published_at": str(data.get("published_at") or ""),
        }
    except Exception:
        return None


def github_latest_release() -> dict:
    """读取 GitHub 最新 Release；API/重定向优先（curl），urllib 最后回退。"""
    api_info = _github_release_via_api()
    if api_info:
        return api_info
    curl = shutil.which("curl")
    if curl:
        try:
            result = subprocess.run(
                [curl, "-sS", "-L", "-o", os.devnull, "-w", "%{url_effective}",
                 "--ssl-no-revoke", "--retry", "2", "--retry-delay", "1",
                 "--max-time", "15", GITHUB_LATEST_URL],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                creationflags=CREATE_NO_WINDOW)
            if result.returncode == 0:
                final_url = result.stdout.strip()
                match = re.search(r"/releases/tag/([^/?#]+)", final_url)
                if match:
                    return _release_info(match.group(1), final_url)
        except Exception:
            pass
    request = urllib.request.Request(
        GITHUB_LATEST_URL,
        headers={"User-Agent": f"MaoMaoHelper/{APP_VERSION}"},
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        final_url = response.geturl()
        body = b""
        if "/releases/tag/" not in final_url:
            body = response.read(400_000)
    match = re.search(r"/releases/tag/([^/?#]+)", final_url)
    if not match and body:
        match = re.search(r"/releases/tag/([^\"'?#/]+)",
                          body.decode("utf-8", "replace"))
    if not match:
        raise ValueError("无法解析 GitHub 最新版本")
    return _release_info(match.group(1), final_url)


def _download_asset(asset_url: str, zip_path: Path) -> None:
    curl = shutil.which("curl")
    curl_error = ""
    if curl:
        try:
            result = subprocess.run(
                [curl, "-sS", "-L", "--fail", "--retry", "2", "--ssl-no-revoke",
                 "--connect-timeout", "15", "--max-time", "300",
                 "-o", str(zip_path), asset_url],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=320,
                creationflags=CREATE_NO_WINDOW)
            if result.returncode == 0 and zip_path.is_file() and zip_path.stat().st_size > 1024:
                return
            curl_error = (result.stderr or "").strip() or f"curl exit {result.returncode}"
        except Exception as exc:
            curl_error = str(exc)
        try:
            zip_path.unlink(missing_ok=True)
        except OSError:
            pass
    request = urllib.request.Request(
        asset_url, headers={"User-Agent": f"MaoMaoHelper/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response, \
                zip_path.open("wb") as target:
            shutil.copyfileobj(response, target)
    except Exception as exc:
        if curl_error:
            raise RuntimeError(f"curl: {curl_error}; urllib: {exc}") from exc
        raise


UPDATER_SCRIPT = r"""
param(
    [int]$WaitPid,
    [string]$Source,
    [string]$Target,
    [string]$Exe,
    [string]$Cleanup
)
$ErrorActionPreference = "Continue"
$log = Join-Path $env:TEMP "maomao-update.log"
function Write-Log([string]$text) {
    try {
        $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $text
        Add-Content -LiteralPath $log -Value $line -Encoding UTF8
    } catch {}
}
Write-Log "start wait=$WaitPid"
try { Wait-Process -Id $WaitPid -Timeout 90 -ErrorAction SilentlyContinue } catch {}
Start-Sleep -Milliseconds 900
try {
    Copy-Item -Path (Join-Path $Source "*") -Destination $Target -Recurse -Force -ErrorAction Stop
    Write-Log "copy ok"
} catch {
    Write-Log ("copy failed: " + $_.Exception.Message)
}
try {
    Start-Process -FilePath $Exe -WorkingDirectory $Target
    Write-Log "started"
} catch {
    Write-Log ("start failed: " + $_.Exception.Message)
}
try { Remove-Item -LiteralPath $Cleanup -Recurse -Force -ErrorAction SilentlyContinue } catch {}
try { Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue } catch {}
"""


def _fit_maximized_bounds(window) -> None:
    try:
        import System.Windows.Forms as WinForms

        form = window.native
        form.MaximizedBounds = WinForms.Screen.FromControl(form).WorkingArea
    except Exception:
        pass


def _install_border_hit_test(window) -> None:
    """无边框窗口没有原生缩放边框，这里补 6px 边缘命中区。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return
    try:
        handle = int(window.native.Handle)
    except Exception:
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        wndproc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        user32.CallWindowProcW.restype = ctypes.c_ssize_t
        user32.CallWindowProcW.argtypes = [
            ctypes.c_void_p,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]

        GWL_WNDPROC = -4
        old_proc = user32.GetWindowLongPtrW(wintypes.HWND(handle), GWL_WNDPROC)
        if not old_proc:
            return

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == 0x0084:  # WM_NCHITTEST
                x = ctypes.c_short(lparam & 0xFFFF).value
                y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                point = wintypes.POINT(x, y)
                user32.ScreenToClient(hwnd, ctypes.byref(point))
                rect = wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(rect))
                border = 6
                left = point.x < border
                right = point.x >= rect.right - border
                top = point.y < border
                bottom = point.y >= rect.bottom - border
                if top and left:
                    return 13  # HTTOPLEFT
                if top and right:
                    return 14  # HTTOPRIGHT
                if bottom and left:
                    return 16  # HTBOTTOMLEFT
                if bottom and right:
                    return 17  # HTBOTTOMRIGHT
                if left:
                    return 10  # HTLEFT
                if right:
                    return 11  # HTRIGHT
                if top:
                    return 12  # HTTOP
                if bottom:
                    return 15  # HTBOTTOM
            return user32.CallWindowProcW(old_proc, hwnd, msg, wparam, lparam)

        callback = wndproc_type(wndproc)
        user32.SetWindowLongPtrW(
            wintypes.HWND(handle),
            GWL_WNDPROC,
            ctypes.cast(callback, ctypes.c_void_p),
        )
        window._border_wndproc = callback
        window._old_wndproc = old_proc
    except Exception:
        pass


def _install_window_chrome(window) -> None:
    _fit_maximized_bounds(window)
    if os.environ.get("MAOMAO_NO_HITTEST") != "1":
        _install_border_hit_test(window)


def run_gui() -> int:
    install_kill_on_close_job()
    try:
        import webview
    except Exception as exc:
        print(f"无法启动 WebUI：{exc}")
        return 2

    api = WebApi()
    static_root = WEBUI_DIR.resolve()

    class Handler(http.server.BaseHTTPRequestHandler):
        api_ref = api

        def log_message(self, *args):
            pass

        def _json(self, payload, status=200):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _file(self, target: Path):
            try:
                data = target.read_bytes()
            except OSError:
                self.send_error(404)
                return
            mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
                mime += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/state":
                self._json(self.api_ref.get_state())
                return
            if path == "/api/disclaimer":
                self._json(self.api_ref.get_disclaimer())
                return
            if path == "/api/extension_icon":
                query = parse_qs(urlparse(self.path).query)
                ext_id = (query.get("id") or [""])[0]
                icon = self.api_ref.extensions.icon_path(ext_id)
                if icon is None:
                    self.send_error(404)
                    return
                try:
                    data = icon.read_bytes()
                except OSError:
                    self.send_error(404)
                    return
                mime = mimetypes.guess_type(icon.name)[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/logo":
                logo = current_logo_path()
                try:
                    data = logo.read_bytes()
                except OSError:
                    self.send_error(404)
                    return
                mime = LOGO_MIME.get(logo.suffix.lower(), "application/octet-stream")
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            if path in ("", "/", "/index.html"):
                self._file(static_root / "index.html")
                return
            target = (static_root / path.lstrip("/")).resolve()
            if static_root not in target.parents and target != static_root:
                self.send_error(403)
                return
            if target.is_file():
                self._file(target)
            else:
                self.send_error(404)

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                data = {}
            if not isinstance(data, dict):
                data = {}
            handlers = {
                "/api/start": lambda: self.api_ref.start(),
                "/api/stop": lambda: self.api_ref.stop(),
                "/api/switch_module": lambda: self.api_ref.switch_module(
                    str(data.get("module", ""))),
                "/api/login": lambda: self.api_ref.login(),
                "/api/save_umooc_account": lambda: self.api_ref.save_umooc_account(
                    str(data.get("username", "")), str(data.get("password", ""))),
                "/api/clear_umooc_account": lambda: self.api_ref.clear_umooc_account(),
                "/api/save_config": lambda: self.api_ref.save_config(data),
                "/api/save_rules": lambda: self.api_ref.save_zoom_rules(data.get("rules", [])),
                "/api/toggle_ext": lambda: self.api_ref.toggle_extension(
                    str(data.get("id", "")), str(data.get("module") or "zjy"),
                    bool(data.get("enabled", True))),
                "/api/ai_ext_status": lambda: self.api_ref.ai_extension_state(),
                "/api/ai_ext_activate": lambda: self.api_ref.activate_ai_extension(
                    str(data.get("key", ""))),
                "/api/ai_ext_open": lambda: self.api_ref.open_ai_extensions(),
                "/api/ai_ext_add": lambda: self.api_ref.add_ai_extension(),
                "/api/ai_ext_save": lambda: self.api_ref.save_ai_extension(data),
                "/api/ai_ext_remove": lambda: self.api_ref.remove_ai_extension(
                    str(data.get("id", ""))),
                "/api/remove_ext": lambda: self.api_ref.remove_extension(str(data.get("id", ""))),
                "/api/install_ext": lambda: self.api_ref.install_extension(
                    str(data.get("filename", "extension.zip")), str(data.get("data", ""))),
                "/api/open_data": lambda: self.api_ref.open_data_dir(),
                "/api/open_announcements": lambda: self.api_ref.open_announcements(),
                "/api/reset_announcements": lambda: self.api_ref.reset_announcements(),
                "/api/save_announcements": lambda: self.api_ref.save_announcements_json(
                    str(data.get("json", ""))),
                "/api/upload_logo": lambda: self.api_ref.upload_logo(
                    str(data.get("filename", "logo.png")), str(data.get("data", ""))),
                "/api/reset_logo": lambda: self.api_ref.reset_logo(),
                "/api/check_update": lambda: self.api_ref.check_update(),
                "/api/install_update": lambda: self.api_ref.install_update(),
                "/api/open_github": lambda: self.api_ref.open_github(),
                "/api/accept_disclaimer": lambda: self.api_ref.accept_disclaimer(),
                "/api/accept_update_notice": lambda: self.api_ref.accept_update_notice(),
                "/api/accept_announcements": lambda: self.api_ref.accept_announcements(),
                "/api/window/minimize": lambda: self.api_ref.window_minimize(),
                "/api/window/maximize": lambda: self.api_ref.window_toggle_maximize(),
                "/api/window/close": lambda: self.api_ref.window_close(),
                "/api/quit": lambda: self.api_ref.quit(),
            }
            handler = handlers.get(path)
            if handler is None:
                self._json({"ok": False, "error": "接口不存在"}, 404)
                return
            try:
                self._json(handler())
            except Exception as exc:
                self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, 500)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"

    window = webview.create_window(
        f"{APP_NAME} v{APP_VERSION}",
        url=url,
        width=1180,
        height=780,
        min_size=(1000, 700),
        background_color="#f4f5f7",
        frameless=True,
        easy_drag=False,
        shadow=True,
    )
    api.window = window
    window.events.shown += lambda *_: _install_window_chrome(window)

    def on_closed() -> None:
        try:
            server.shutdown()
        except Exception:
            pass
        api._shutdown()

    window.events.closed += on_closed
    icon_path = current_app_icon()
    webview.start(gui="edgechromium",
                  debug=bool(os.environ.get("ZJY_WEBVIEW_DEBUG")),
                  private_mode=False,
                  storage_path=str(WEBVIEW_STORAGE_DIR),
                  icon=str(icon_path) if icon_path else None)
    return 0


def main() -> int:
    if "--cli" in sys.argv:
        index = sys.argv.index("--cli")
        return core.main(sys.argv[index + 1:])
    if "--login" in sys.argv:
        index = sys.argv.index("--login")
        return run_login_helper(sys.argv[index + 1:])
    if "--selftest" in sys.argv:
        return run_selftest()
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())







