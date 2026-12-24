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
import urllib.error
import urllib.request
import webbrowser
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, quote, urlparse

import zjy_auto_next as core
import license_core

APP_NAME = "猫猫网课助手"
APP_VERSION = "2.6.0"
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

UNIPUS_ZOOM_RULES = [
    {"match": "login", "zoom": 1.0},
    {"match": "unipus.cn", "zoom": 1.0},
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
    "unipus": {
        "rate": 1.0,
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


def clear_zone_identifier(path: Path, skip_dirs: tuple[str, ...] = ("data",)) -> int:
    """清理 Windows 网络来源标记（Zone.Identifier ADS），返回处理掉标记的文件数。"""
    if os.name != "nt":
        return 0
    root = Path(path)
    removed = 0

    def _clear(file_path: Path) -> None:
        nonlocal removed
        try:
            os.remove(str(file_path) + ":Zone.Identifier")
            removed += 1
        except OSError:
            pass

    try:
        if root.is_file():
            _clear(root)
            return removed
        if not root.is_dir():
            return 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for name in filenames:
                _clear(Path(dirpath) / name)
    except OSError:
        pass
    return removed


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
LOGIN_QR_FILE = DATA_DIR / "login_qr.json"
LOGIN_COOKIES_FILE = DATA_DIR / "login_cookies.json"
PROFILE_CACHE_FILE = DATA_DIR / "profile_cache.json"
PROFILE_AVATAR_FILE = DATA_DIR / "profile_avatar.img"
SELECTED_COURSE_FILE = DATA_DIR / "selected_course.json"
UMOOC_PROFILE_CACHE_FILE = DATA_DIR / "ulearning_profile_cache.json"
UMOOC_AVATAR_FILE = DATA_DIR / "ulearning_avatar.img"
UMOOC_SELECTED_COURSE_FILE = DATA_DIR / "ulearning_selected_course.json"
UMOOC_SYNC_LOG_FILE = DATA_DIR / "ulearning_sync.log"
LOGIN_LOG = DATA_DIR / "login.log"
ZJY_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")
ZJY_DEFAULT_AVATAR = "https://file.icve.com.cn/file_doc/175/35/2BF08C47D9AA49AD02C42E43DDA335B8.jpg"
ZJY_API_BASE = "https://zjy2.icve.com.cn/prod-api"
ZJY_SSO_USERINFO = "https://sso.icve.com.cn/prod-api/user/userInfo"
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
UNIPUS_PROFILE = DATA_DIR / "browser-profile-unipus"
UNIPUS_LOGIN_STATE = DATA_DIR / "login_state_unipus.json"
UNIPUS_LOGIN_LOG = DATA_DIR / "login_unipus.log"
UNIPUS_RUN_LOG = DATA_DIR / "run_unipus.log"
UNIPUS_STOP_FILE = DATA_DIR / "stop_unipus.flag"
UNIPUS_ZOOM_RULES_FILE = DATA_DIR / "zoom_rules_unipus.json"
UNIPUS_CREDENTIALS_FILE = DATA_DIR / "unipus_credentials.json"
UNIPUS_PROFILE_CACHE_FILE = DATA_DIR / "unipus_profile_cache.json"
UNIPUS_AVATAR_FILE = DATA_DIR / "unipus_avatar.img"
UNIPUS_SELECTED_COURSE_FILE = DATA_DIR / "unipus_selected_course.json"
UNIPUS_SYNC_LOG_FILE = DATA_DIR / "unipus_sync.log"
UNIPUS_AI_CONFIG_FILE = DATA_DIR / "unipus_ai_config.json"
UNIPUS_TTS_CONFIG_FILE = DATA_DIR / "unipus_tts_config.json"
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
    "unipus": {
        "id": "unipus",
        "name": "U校园（旧版）",
        "start_url": "https://u.unipus.cn/user/student",
        "login_url": "https://sso.unipus.cn/sso/login",
        "announcements": ANNOUNCEMENTS_FILE,
        "profile": UNIPUS_PROFILE,
        "login_state": UNIPUS_LOGIN_STATE,
        "login_log": UNIPUS_LOGIN_LOG,
        "run_log": UNIPUS_RUN_LOG,
        "stop_file": UNIPUS_STOP_FILE,
        "zoom_rules": UNIPUS_ZOOM_RULES_FILE,
        "next_selectors": [],
        "course_index": "https://u.unipus.cn/user/student",
        "login_host": "unipus.cn",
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


def load_unipus_credentials() -> dict:
    raw = read_json(UNIPUS_CREDENTIALS_FILE, {})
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


def unipus_credential_state() -> dict:
    creds = load_unipus_credentials()
    return {
        "saved": bool(creds),
        "username": creds.get("username", ""),
        "path": str(UNIPUS_CREDENTIALS_FILE),
    }


def save_unipus_credentials(username: str, password: str) -> dict:
    username = str(username or "").strip()
    password = str(password or "")
    if not username:
        return {"ok": False, "error": "请输入 U校园账号"}
    existing = load_unipus_credentials()
    if not password:
        if existing.get("password"):
            password = existing["password"]
        else:
            return {"ok": False, "error": "请输入 U校园密码"}
    payload = {
        "username": username,
        "password_b64": base64.b64encode(password.encode("utf-8")).decode("ascii"),
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    try:
        write_json_atomic(UNIPUS_CREDENTIALS_FILE, payload)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "credentials_saved": True, "username": username}


def clear_unipus_credentials() -> dict:
    try:
        UNIPUS_CREDENTIALS_FILE.unlink(missing_ok=True)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "credentials_saved": False}


def unipus_ai_models_payload() -> dict:
    items = []
    for ext in list_ai_extensions():
        if str(ext.get("kind") or "chat") != "chat":
            continue
        items.append({
            "id": str(ext.get("id") or ""),
            "name": str(ext.get("name") or "自定义模型"),
            "vendor": str(ext.get("vendor") or ""),
            "provider_type": str(ext.get("provider_type") or "api"),
            "model": str(ext.get("model") or ""),
            "ready": ai_extension_ready(ext),
        })
    cfg = read_json(UNIPUS_AI_CONFIG_FILE, {})
    selected_id = str(cfg.get("extension_id") or "").strip() if isinstance(cfg, dict) else ""
    selected = next((item for item in items if item["id"] == selected_id), None)
    if selected is None:
        selected = next((item for item in items if item["ready"]), None)
    return {
        "models": items,
        "selected_id": selected["id"] if selected else "",
        "selected": selected,
        "ready": bool(selected and selected.get("ready")),
        "configured": bool(items),
    }


def save_unipus_ai_extension(ext_id: str) -> dict:
    wanted = str(ext_id or "").strip()
    items = unipus_ai_models_payload().get("models", [])
    if wanted:
        match = next((item for item in items if item.get("id") == wanted), None)
        if match is None:
            return {"ok": False, "error": "所选 AI 模型不存在，请刷新后重试"}
        if not match.get("ready"):
            return {"ok": False, "error": "所选 AI 模型尚未填写完整，请先填写 API 地址、API Key 和模型"}
    try:
        write_json_atomic(UNIPUS_AI_CONFIG_FILE, {
            "extension_id": wanted,
            "updated_at": int(time.time()),
        })
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "ai": unipus_ai_models_payload()}


def load_unipus_tts_config() -> dict:
    raw = read_json(UNIPUS_TTS_CONFIG_FILE, {})
    if not isinstance(raw, dict):
        raw = {}
    engine = str(raw.get("engine") or "local").strip().lower()
    if engine not in ("local", "ai"):
        engine = "local"
    return {
        "engine": engine,
        "local_voice": str(raw.get("local_voice") or "").strip(),
        "api_base": str(raw.get("api_base") or "https://api.openai.com/v1").strip() or "https://api.openai.com/v1",
        "api_key": str(raw.get("api_key") or "").strip(),
        "model": str(raw.get("model") or "tts-1").strip() or "tts-1",
        "voice": str(raw.get("voice") or "alloy").strip() or "alloy",
    }


def unipus_tts_payload() -> dict:
    cfg = load_unipus_tts_config()
    raw = read_json(UNIPUS_TTS_CONFIG_FILE, {})
    extension_id = str(raw.get("extension_id") or "").strip() if isinstance(raw, dict) else ""
    tts_exts = [ext for ext in list_ai_extensions() if str(ext.get("kind") or "chat") == "tts"]
    models = [
        {
            "id": str(ext.get("id") or ""),
            "name": str(ext.get("name") or "语音模型"),
            "vendor": str(ext.get("vendor") or ""),
            "model": str(ext.get("model") or ""),
            "voice": str(ext.get("voice") or ""),
            "ready": ai_extension_ready(ext),
        }
        for ext in tts_exts
    ]
    selected_ext = next((ext for ext in tts_exts if str(ext.get("id") or "") == extension_id), None)
    selected = next((item for item in models if item["id"] == extension_id), None)
    legacy = cfg["engine"] == "ai" and not extension_id
    if cfg["engine"] == "ai" and extension_id:
        ready = bool(selected and selected["ready"])
        label = ("AI 语音合成 · " + (selected["model"] if selected else cfg["model"])) if selected else "AI 语音模型不可用"
        api_base = str(selected_ext.get("api_base") or "") if selected_ext else cfg["api_base"]
        model = str(selected_ext.get("model") or "") if selected_ext else cfg["model"]
        voice = str(selected_ext.get("voice") or "") if selected_ext else cfg["voice"]
        key_saved = bool(str(selected_ext.get("api_key") or "")) if selected_ext else False
    elif cfg["engine"] == "ai":
        ready = bool(cfg["api_base"] and cfg["api_key"] and cfg["model"])
        label = f"AI 语音合成 · {cfg['model']}"
        api_base, model, voice, key_saved = cfg["api_base"], cfg["model"], cfg["voice"], bool(cfg["api_key"])
    else:
        ready = True
        label = "本地语音"
        api_base, model, voice, key_saved = cfg["api_base"], cfg["model"], cfg["voice"], bool(cfg["api_key"])
    return {
        "engine": cfg["engine"],
        "extension_id": extension_id,
        "models": models,
        "legacy": legacy,
        "api_base": api_base,
        "model": model,
        "voice": voice,
        "api_key_saved": key_saved,
        "ready": ready,
        "label": label,
    }


def select_unipus_tts_extension(ext_id: str) -> dict:
    wanted = str(ext_id or "").strip()
    existing = load_unipus_tts_config()
    raw_existing = read_json(UNIPUS_TTS_CONFIG_FILE, {})
    if not isinstance(raw_existing, dict):
        raw_existing = {}
    if wanted:
        path = ai_extension_path(wanted)
        raw = read_json(path, {}) if path else {}
        extension = normalize_ai_extension(raw, path.stem if path else "") if isinstance(raw, dict) and raw else None
        if not extension or str(extension.get("kind") or "chat") != "tts":
            return {"ok": False, "error": "所选语音模型不存在，请刷新后重试"}
        if not ai_extension_ready(extension):
            return {"ok": False, "error": "所选语音模型尚未填写完整，请先补全 API 地址、API Key 和模型"}
    payload = dict(raw_existing)
    payload.update({
        "engine": "ai" if wanted else "local",
        "extension_id": wanted,
        "local_voice": existing.get("local_voice") or "",
        "api_base": str(payload.get("api_base") or "https://api.openai.com/v1"),
        "api_key": str(payload.get("api_key") or ""),
        "model": str(payload.get("model") or "tts-1"),
        "voice": str(payload.get("voice") or "alloy"),
        "updated_at": int(time.time()),
    })
    try:
        write_json_atomic(UNIPUS_TTS_CONFIG_FILE, payload)
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "tts": unipus_tts_payload()}


def save_unipus_tts_config(data: dict) -> dict:
    if not isinstance(data, dict):
        data = {}
    existing = load_unipus_tts_config()
    engine = str(data.get("engine") or existing["engine"]).strip().lower()
    if engine not in ("local", "ai"):
        return {"ok": False, "error": "不支持的语音合成方式"}
    api_base = str(data.get("api_base", existing["api_base"]) or "").strip()
    model = str(data.get("model", existing["model"]) or "").strip() or "tts-1"
    voice = str(data.get("voice", existing["voice"]) or "").strip() or "alloy"
    api_key = str(data.get("api_key") or "").strip() or existing["api_key"]
    if engine == "ai":
        if not re.match(r"^https?://", api_base, re.I):
            return {"ok": False, "error": "TTS API 地址必须以 http:// 或 https:// 开头"}
        if not model:
            return {"ok": False, "error": "请填写 TTS 模型名称"}
        if not api_key:
            return {"ok": False, "error": "请填写 TTS 接口 API Key"}
    try:
        write_json_atomic(UNIPUS_TTS_CONFIG_FILE, {
            "engine": engine,
            "local_voice": existing.get("local_voice") or "",
            "api_base": api_base or "https://api.openai.com/v1",
            "api_key": api_key,
            "model": model,
            "voice": voice,
            "updated_at": int(time.time()),
        })
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "tts": unipus_tts_payload()}


_DESKTOP_COLORS_CACHE = {"at": 0.0, "colors": None}
_DESKTOP_COLORS_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Drawing
$dwm = @"
using System;
using System.Runtime.InteropServices;
public static class MmDwmColor {
  [DllImport("dwmapi.dll")]
  public static extern int DwmGetColorizationColor(out uint colorization, out bool opaqueBlend);
}
"@
try { Add-Type -TypeDefinition $dwm } catch {}
$out = New-Object System.Collections.ArrayList
try {
  $c = [uint32]0; $op = $false
  [MmDwmColor]::DwmGetColorizationColor([ref]$c, [ref]$op) | Out-Null
  $r = [int](($c -shr 16) -band 255); $g = [int](($c -shr 8) -band 255); $b = [int]($c -band 255)
  if (($r + $g + $b) -gt 24) { [void]$out.Add(@{hex=("#{0:X2}{1:X2}{2:X2}" -f $r,$g,$b); r=$r; g=$g; b=$b; source="accent"}) }
} catch {}
try {
  $wp = (Get-ItemProperty -Path 'HKCU:\Control Panel\Desktop' -Name WallPaper).WallPaper
  if (-not $wp -or -not (Test-Path -LiteralPath $wp)) { $wp = 'C:\Windows\Web\Wallpaper\Windows\img0.jpg' }
  if ($wp -and (Test-Path -LiteralPath $wp)) {
    $img = [System.Drawing.Image]::FromFile($wp)
    $bmp = New-Object System.Drawing.Bitmap 72, 40
    $gfx = [System.Drawing.Graphics]::FromImage($bmp)
    $gfx.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBilinear
    $gfx.DrawImage($img, 0, 0, 72, 40)
    $gfx.Dispose(); $img.Dispose()
    $buckets = @{}
    for ($y=0; $y -lt 40; $y+=2) {
      for ($x=0; $x -lt 72; $x+=2) {
        $p = $bmp.GetPixel($x,$y)
        $pr=[int]$p.R; $pg=[int]$p.G; $pb=[int]$p.B
        $mx=[Math]::Max($pr,[Math]::Max($pg,$pb)); $mn=[Math]::Min($pr,[Math]::Min($pg,$pb))
        if ($mx -gt 242 -or $mx -lt 18) { continue }
        $sat = 0.0; if ($mx -gt 0) { $sat = ($mx - $mn) / [double]$mx }
        if ($sat -lt 0.10) { continue }
        $key = "{0}_{1}_{2}" -f ([int]($pr/24)),([int]($pg/24)),([int]($pb/24))
        if (-not $buckets.ContainsKey($key)) { $buckets[$key] = @{ r=0; g=0; b=0; n=0 } }
        $bk = $buckets[$key]; $bk.r += $pr; $bk.g += $pg; $bk.b += $pb; $bk.n += 1
      }
    }
    $bmp.Dispose()
    $picked = New-Object System.Collections.ArrayList
    $ordered = $buckets.Values | Sort-Object -Property @{Expression={$_.n};Descending=$true}
    foreach ($bk in $ordered) {
      if ($bk.n -lt 2) { continue }
      $cr=[int]($bk.r/$bk.n); $cg=[int]($bk.g/$bk.n); $cb=[int]($bk.b/$bk.n)
      $dup = $false
      foreach ($pc in $picked) { if (([Math]::Abs($cr-$pc.r) + [Math]::Abs($cg-$pc.g) + [Math]::Abs($cb-$pc.b)) -lt 75) { $dup=$true; break } }
      if ($dup) { continue }
      [void]$picked.Add(@{hex=("#{0:X2}{1:X2}{2:X2}" -f $cr,$cg,$cb); r=$cr; g=$cg; b=$cb; source="wallpaper"})
      if ($picked.Count -ge 5) { break }
    }
    foreach ($pc in $picked) { [void]$out.Add($pc) }
  }
} catch {}
ConvertTo-Json -InputObject @($out) -Compress -Depth 4
"""


def _desktop_color_fallbacks() -> list[dict]:
    return [
        {"hex": "#0078D4", "r": 0, "g": 120, "b": 212, "label": "Windows 蓝", "source": "preset"},
        {"hex": "#2F5FE0", "r": 47, "g": 95, "b": 224, "label": "默认蓝", "source": "preset"},
        {"hex": "#1F7A5C", "r": 31, "g": 122, "b": 92, "label": "松石绿", "source": "preset"},
        {"hex": "#B45309", "r": 180, "g": 83, "b": 9, "label": "琥珀橙", "source": "preset"},
        {"hex": "#7C3AED", "r": 124, "g": 58, "b": 237, "label": "暮光紫", "source": "preset"},
    ]


def desktop_colors_payload(force: bool = False) -> list[dict]:
    now = time.time()
    cached = _DESKTOP_COLORS_CACHE.get("colors")
    if not force and cached is not None and now - float(_DESKTOP_COLORS_CACHE.get("at") or 0.0) < 30.0:
        return [dict(item) for item in cached]
    colors: list[dict] = []
    tmp = Path(tempfile.mkdtemp(prefix="maomao-desk-"))
    try:
        ps1 = tmp / "colors.ps1"
        ps1.write_text(_DESKTOP_COLORS_PS, encoding="utf-8-sig")
        raw = ""
        try:
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
                capture_output=True, timeout=18, creationflags=CREATE_NO_WINDOW,
            )
            raw = completed.stdout.decode("utf-8", "ignore").strip()
        except Exception:
            raw = ""
        try:
            parsed = json.loads(raw) if raw else []
        except Exception:
            parsed = []
        if isinstance(parsed, dict):
            parsed = [parsed]
        seen: set[str] = set()
        for item in parsed if isinstance(parsed, list) else []:
            if not isinstance(item, dict):
                continue
            try:
                r = min(255, max(0, int(item.get("r"))))
                g = min(255, max(0, int(item.get("g"))))
                b = min(255, max(0, int(item.get("b"))))
            except Exception:
                continue
            hexv = f"#{r:02X}{g:02X}{b:02X}"
            if hexv in seen:
                continue
            source = str(item.get("source") or "wallpaper")
            if source == "accent":
                label = "系统强调色"
            elif source == "wallpaper":
                label = f"壁纸色彩 {len(colors) + 1}"
            else:
                label = "桌面配色"
            seen.add(hexv)
            colors.append({"hex": hexv, "r": r, "g": g, "b": b, "label": label, "source": source})
            if len(colors) >= 6:
                break
        for fallback in _desktop_color_fallbacks():
            if len(colors) >= 5:
                break
            if fallback["hex"] not in seen:
                seen.add(fallback["hex"])
                colors.append(dict(fallback))
        if not colors:
            colors = _desktop_color_fallbacks()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _DESKTOP_COLORS_CACHE.update({"at": now, "colors": [dict(item) for item in colors]})
    return colors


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

JS_ZJY_QR_SRC = r"""
() => {
  const candidates = [
    '.qr-code-wrapper img[alt="Scan me!"]',
    '.qr-code-wrapper img',
    '#qrcode-container-17 img',
    'img[alt="Scan me!"]',
  ];
  for (const sel of candidates) {
    const el = document.querySelector(sel);
    if (!el) continue;
    const rect = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    if (rect.width >= 40 && rect.height >= 40 && style.display !== 'none' && style.visibility !== 'hidden') {
      return el.currentSrc || el.src || '';
    }
  }
  return '';
}
"""


def write_login_qr(payload: dict) -> None:
    data = dict(payload)
    data["updated_at"] = time.time()
    try:
        write_json_atomic(LOGIN_QR_FILE, data)
    except OSError:
        pass


def clear_login_qr() -> None:
    try:
        LOGIN_QR_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def load_login_qr() -> dict:
    raw = read_json(LOGIN_QR_FILE, {})
    if not isinstance(raw, dict):
        return {}
    return {
        "state": str(raw.get("state") or ""),
        "data_url": str(raw.get("data_url") or ""),
        "message": str(raw.get("message") or ""),
        "updated_at": raw.get("updated_at"),
    }


def normalize_login_cookies(cookies) -> list[dict]:
    clean: list[dict] = []
    for cookie in cookies or []:
        if not isinstance(cookie, dict):
            continue
        name = str(cookie.get("name") or "").strip()
        domain = str(cookie.get("domain") or "").strip()
        path = str(cookie.get("path") or "/").strip() or "/"
        if not name or not domain or "icve.com.cn" not in domain.lower():
            continue
        item = {
            "name": name,
            "value": str(cookie.get("value") or ""),
            "domain": domain,
            "path": path,
            "httpOnly": bool(cookie.get("httpOnly")),
            "secure": bool(cookie.get("secure")),
        }
        try:
            expires = float(cookie.get("expires"))
            if expires > 0:
                item["expires"] = expires
        except (TypeError, ValueError):
            pass
        clean.append(item)
    return clean


def save_login_cookies(cookies) -> int:
    clean = normalize_login_cookies(cookies)
    if clean:
        try:
            write_json_atomic(LOGIN_COOKIES_FILE, clean)
        except OSError:
            return 0
    return len(clean)

# --------------------------------------------------------------------------- #
# 智慧职教个人中心资料与课程同步（官方接口，Cookie 仅在本机使用）
# --------------------------------------------------------------------------- #

class ZjyProfileError(RuntimeError):
    pass


def _first_text(*values) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def load_saved_login_cookies() -> list[dict]:
    raw = read_json(LOGIN_COOKIES_FILE, [])
    if not isinstance(raw, list):
        return []
    items: list[dict] = []
    for cookie in raw:
        if not isinstance(cookie, dict):
            continue
        name = str(cookie.get("name") or "").strip()
        domain = str(cookie.get("domain") or "").strip()
        if not name or "icve.com.cn" not in domain.lower():
            continue
        items.append({"name": name, "value": str(cookie.get("value") or "")})
    return items


def zjy_auth_token_from_cookies(cookies: list[dict]) -> str:
    for cookie in cookies:
        if cookie.get("name") == "token" and cookie.get("value"):
            return str(cookie["value"])
    return ""


def _friendly_http_error(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    if code:
        return f"官方接口返回 HTTP {code}"
    reason = getattr(exc, "reason", None)
    if reason:
        return f"网络连接失败：{str(reason)[:80]}"
    return f"网络连接失败：{type(exc).__name__}"


def _http_request_json(url: str, *, method: str = "GET", headers: Optional[dict] = None,
                       body: Optional[bytes] = None, timeout: float = 18.0) -> dict:
    request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except ZjyProfileError:
        raise
    except Exception as exc:
        raise ZjyProfileError(_friendly_http_error(exc)) from exc
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception as exc:
        raise ZjyProfileError("官方接口返回了无法解析的数据") from exc
    if not isinstance(data, dict):
        raise ZjyProfileError("官方接口返回的数据格式异常")
    return data


def normalize_course_image(value) -> str:
    url = _first_text(value)
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[7:]
    if url.startswith("/"):
        return "https://file.icve.com.cn" + url
    return url


def normalize_course_row(row: dict, index: int = 0) -> Optional[dict]:
    if not isinstance(row, dict):
        return None
    course_info_id = _first_text(row.get("courseInfoId"), row.get("courseInfoID"), row.get("id"))
    row_id = _first_text(row.get("id"))
    class_id = _first_text(row.get("classId"))
    course_id = _first_text(row.get("courseId"), course_info_id)
    name = _first_text(row.get("courseName"), row.get("courseInfoName"),
                       row.get("name"), row.get("title"))
    if not name:
        return None
    teacher = _first_text(row.get("presidingTeacher"), row.get("userName"),
                          row.get("teacherName"), row.get("teacher"))
    class_name = _first_text(row.get("className"), row.get("classNames"))
    term = _first_text(row.get("termName"), row.get("term"), row.get("termCode"))
    cover = normalize_course_image(_first_text(row.get("imageUrl"), row.get("cover"),
                                               row.get("imgUrl")))
    try:
        progress = max(0, min(100, int(round(float(row.get("studySpeed") or 0)))))
    except (TypeError, ValueError):
        progress = 0
    unique_id = row_id or ":".join(part for part in (course_info_id, class_id) if part)
    if not unique_id:
        unique_id = f"course-{index}"
    return {
        "id": unique_id,
        "course_info_id": course_info_id,
        "course_id": course_id,
        "class_id": class_id,
        "name": name,
        "class_name": class_name,
        "teacher": teacher,
        "term": term,
        "cover": cover,
        "progress": progress,
    }


def detect_image_mime(blob: bytes, header_mime: str = "") -> str:
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if blob.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "image/webp"
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    head = blob[:256].lower()
    if b"<svg" in head:
        return "image/svg+xml"
    mime = (header_mime or "").split(";")[0].strip().lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime in ("image/png", "image/jpeg", "image/webp", "image/gif", "image/svg+xml"):
        return mime
    return "application/octet-stream"


def download_avatar_bytes(url: str, timeout: float = 8.0) -> tuple[bytes, str]:
    if not url or not url.lower().startswith("https://"):
        return b"", ""
    request = urllib.request.Request(url, headers={
        "User-Agent": ZJY_UA,
        "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8,*/*;q=0.5",
        "Referer": "https://sso.icve.com.cn/",
    })
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                blob = response.read(2 * 1024 * 1024 + 1)
                header_mime = response.headers.get("Content-Type") or ""
            if not blob or len(blob) > 2 * 1024 * 1024:
                return b"", ""
            mime = detect_image_mime(blob, header_mime)
            if not mime.startswith("image/"):
                return b"", ""
            return blob, mime
        except Exception:
            if attempt < 1:
                time.sleep(0.4)
    return b"", ""


def resolve_avatar_url(avatar_value) -> str:
    raw = _first_text(avatar_value)
    if not raw:
        return ZJY_DEFAULT_AVATAR
    if raw.startswith("//"):
        return "https:" + raw
    if raw.startswith("http://"):
        return "https://" + raw[7:]
    if raw.lower().startswith("https://"):
        return raw
    if raw.startswith("/"):
        return "https://user.icve.com.cn" + raw
    return "https://user.icve.com.cn/" + raw


def fetch_zjy_account_snapshot(log_sink=None) -> dict:
    """通过官方接口同步个人中心资料与学习空间课程（不保存任何令牌）。"""
    started_at = time.time()

    def emit(message: str) -> None:
        if log_sink is not None:
            try:
                log_sink(message)
            except Exception:
                pass

    emit("校验智慧职教登录状态…")
    cookies = load_saved_login_cookies()
    token = zjy_auth_token_from_cookies(cookies)
    if not token:
        raise ZjyProfileError("未找到本机登录凭据，请重新扫码登录")
    cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
    common = {
        "User-Agent": ZJY_UA,
        "Accept": "application/json, text/plain, */*",
        "Cookie": cookie_header,
    }
    pass_login = _http_request_json(
        f"{ZJY_API_BASE}/auth/passLogin?token={quote(token)}",
        headers={**common, "Referer": START_URL},
    )
    if int(pass_login.get("code") or 0) != 200:
        message = str(pass_login.get("msg") or "").replace(token, "").strip()[:80]
        raise ZjyProfileError(message or "登录会话已失效，请重新扫码登录")
    token_data = pass_login.get("data") if isinstance(pass_login.get("data"), dict) else {}
    jwt = str(token_data.get("access_token") or "")
    if not jwt:
        raise ZjyProfileError("登录会话已失效，请重新扫码登录")
    auth_headers = {**common, "Authorization": "Bearer " + jwt, "Referer": START_URL}
    emit(f"登录状态有效（{time.time() - started_at:.1f}s）")

    def _fetch_courses() -> list[dict]:
        items: list[dict] = []
        seen_ids: set[str] = set()
        page_no = 1
        while page_no <= 50:
            listing = _http_request_json(
                f"{ZJY_API_BASE}/spoc/courseInfoStudent/myCourseListNew"
                f"?pageNum={page_no}&pageSize=100",
                headers=auth_headers,
            )
            code = listing.get("code")
            if code not in (None, 0, 200):
                raise ZjyProfileError("无法读取课程列表，请稍后重试")
            rows = listing.get("rows") if isinstance(listing.get("rows"), list) else []
            if not rows:
                break
            added = 0
            for row in rows:
                course = normalize_course_row(row, len(items))
                if not course:
                    continue
                key = course["id"]
                if key in seen_ids:
                    continue
                seen_ids.add(key)
                items.append(course)
                added += 1
            total = 0
            try:
                total = int(listing.get("total") or 0)
            except (TypeError, ValueError):
                total = 0
            if added == 0:
                break
            if total and len(items) >= total:
                break
            if not total and len(rows) < 100:
                break
            page_no += 1
        return items

    def _fetch_sso_userinfo() -> dict:
        try:
            sso = _http_request_json(
                f"{ZJY_SSO_USERINFO}?token={quote(token)}",
                method="POST",
                headers={
                    **common,
                    "Authorization": "Bearer " + token,
                    "Content-Type": "application/json;charset=UTF-8",
                    "Origin": "https://sso.icve.com.cn",
                    "Referer": "https://sso.icve.com.cn/sso/backstage",
                },
                body=b"{}",
            )
        except ZjyProfileError:
            return {}
        if int(sso.get("code") or 0) == 200 and isinstance(sso.get("data"), dict):
            return sso["data"]
        return {}

    # 账号信息、课程列表与 SSO 资料互不依赖，并行请求缩短同步耗时
    emit("读取个人资料与课程列表…")
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="zjy-profile") as pool:
        info_future = pool.submit(
            _http_request_json, f"{ZJY_API_BASE}/system/user/getInfo", headers=auth_headers)
        courses_future = pool.submit(_fetch_courses)
        sso_future = pool.submit(_fetch_sso_userinfo)
        info = info_future.result()
        courses = courses_future.result()
        sso_data = sso_future.result()
    if int(info.get("code") or 0) != 200:
        raise ZjyProfileError("无法读取账号信息，请重新扫码登录")
    emit(f"已读取 {len(courses)} 门课程与个人资料（{time.time() - started_at:.1f}s）")
    user = info.get("user") if isinstance(info.get("user"), dict) else {}

    name = _first_text(sso_data.get("displayName"), user.get("nickName"),
                       user.get("realName"), user.get("userName"))
    if not name:
        raise ZjyProfileError("未能读取个人中心姓名，请稍后重试")
    avatar_remote = resolve_avatar_url(sso_data.get("avatarUrl"))
    profile = {
        "name": name,
        "avatar_remote": avatar_remote,
        "school": _first_text(sso_data.get("schoolName"), user.get("schoolName")),
        "class_name": _first_text(user.get("classesName"), sso_data.get("classesName")),
        "grade_name": _first_text(user.get("gradeName"), sso_data.get("gradeName")),
        "major_name": _first_text(user.get("majoeName"), user.get("majorName"),
                                  sso_data.get("majorName")),
        "faculty_name": _first_text(user.get("facultyName"), sso_data.get("facultyName")),
    }
    emit("下载头像…")
    avatar_started = time.time()
    avatar_bytes, avatar_mime = download_avatar_bytes(avatar_remote)
    if avatar_bytes:
        emit(f"头像已获取（{max(1, len(avatar_bytes) // 1024)} KB，{time.time() - avatar_started:.1f}s）")
    else:
        emit(f"头像下载失败，将使用远程地址（{time.time() - avatar_started:.1f}s）")
    return {
        "profile": profile,
        "courses": courses,
        "avatar_bytes": avatar_bytes,
        "avatar_mime": avatar_mime,
    }


def read_zjy_qr(page) -> str:
    try:
        src = page.evaluate(JS_ZJY_QR_SRC)
    except Exception:
        src = ""
    if isinstance(src, str) and src.startswith("data:image"):
        return src
    for selector in ('.qr-code-wrapper img[alt="Scan me!"]', ".qr-code-wrapper img", ".qr-code-wrapper"):
        try:
            locator = page.locator(selector).first
            if locator.count() > 0 and locator.is_visible():
                png = locator.screenshot(type="png", timeout=1500)
                return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        except Exception:
            continue
    return ""


def _zjy_qr_login(profile: Path, state_file: Path, login_url: str, note) -> bool:
    """无窗口打开智慧职教 SSO 页，抓取登录二维码并通过 data/login_qr.json 提供给软件弹窗。"""
    from playwright.sync_api import sync_playwright

    success = False
    final_url = ""
    cookie_count = 0
    context = None
    flow_started = time.time()
    profile = profile.expanduser().resolve()
    write_login_qr({"state": "starting", "message": "正在静默获取登录二维码…"})
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(profile),
                channel="msedge",
                headless=True,
                viewport={"width": 1280, "height": 900},
                args=["--disable-blink-features=AutomationControlled", "--mute-audio"],
                ignore_default_args=["--enable-automation"],
            )
            context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )
            pages = context.pages
            page = pages[0] if pages else context.new_page()
            try:
                page.goto(login_url, wait_until="domcontentloaded", timeout=60000)
            except Exception as exc:
                note(f"打开登录页失败：{exc}")
                write_login_qr({"state": "error", "message": "无法打开智慧职教登录页"})
                try:
                    core.fast_close_browser(context)
                except Exception:
                    pass
                return False
            note(f"登录页已打开，正在识别二维码（{time.time() - flow_started:.1f}s）")
            deadline = time.time() + 30
            last_qr = ""
            have_qr = False
            while time.time() < deadline:
                try:
                    current_url = page.url
                except Exception:
                    current_url = ""
                host = urlparse(current_url).hostname or ""
                if "zjy2.icve.com.cn" in host and "login" not in current_url.lower():
                    success = True
                    final_url = current_url
                    break
                data = read_zjy_qr(page)
                if data:
                    last_qr = data
                    have_qr = True
                    write_login_qr({
                        "state": "waiting",
                        "data_url": data,
                        "message": "请使用微信或「智慧职教+」APP扫码登录",
                    })
                    note(f"二维码已就绪，等待扫码（{time.time() - flow_started:.1f}s）")
                    break
                page.wait_for_timeout(120)
            if not success and not have_qr:
                note("未能识别登录二维码，请重试")
                write_login_qr({"state": "error", "message": "未获取到登录二维码，请关闭后重试"})
                try:
                    core.fast_close_browser(context)
                except Exception:
                    pass
                return False
            cookie_re = re.compile(r"token|auth|session|ticket|jwt|sso|user", re.I)
            deadline = time.time() + 15 * 60
            loop_index = 0
            last_qr_check = time.time()
            while time.time() < deadline and not success:
                if page.is_closed():
                    note("登录页面已关闭，未检测到登录成功")
                    break
                try:
                    current_url = page.url
                except Exception:
                    current_url = ""
                host = urlparse(current_url).hostname or ""
                try:
                    cookies = context.cookies()
                except Exception:
                    cookies = []
                url_ok = "zjy2.icve.com.cn" in host and "login" not in current_url.lower()
                auth_cookie = any(
                    "icve.com.cn" in str(cookie.get("domain", ""))
                    and cookie_re.search(str(cookie.get("name", "")))
                    for cookie in cookies
                )
                on_login = "sso.icve.com.cn" in host
                text_ok = False
                if loop_index % 4 == 0 or url_ok or (auth_cookie and not on_login):
                    try:
                        text_ok = page.evaluate(
                            "() => /退出登录|我的课程|学习空间|我的班级|个人中心|登录成功/"
                            ".test(document.body ? document.body.innerText : '')"
                        )
                    except Exception:
                        pass
                if text_ok or url_ok or (auth_cookie and not on_login):
                    success = True
                    final_url = current_url
                    break
                now = time.time()
                if now - last_qr_check >= 0.6:
                    last_qr_check = now
                    data = read_zjy_qr(page)
                    if data and data != last_qr:
                        last_qr = data
                        write_login_qr({
                            "state": "waiting",
                            "data_url": data,
                            "message": "请使用微信或「智慧职教+」APP扫码登录",
                        })
                        note("二维码已刷新，请重新扫码")
                page.wait_for_timeout(160)
                loop_index += 1
            if success:
                cookies: list[dict] = []
                try:
                    cookies = context.cookies()
                except Exception:
                    cookies = []
                cookie_count = len(cookies)
                saved_count = save_login_cookies(cookies)
                state = {
                    "logged_in": True,
                    "time": time.time(),
                    "time_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "url": final_url,
                    "cookies": cookie_count,
                    "module": "zjy",
                }
                write_json_atomic(state_file, state)
                write_login_qr({"state": "success", "message": "登录成功"})
                note(f"扫码成功，已保存账号会话（{saved_count} 个 Cookie，{time.time() - flow_started:.1f}s）")
                note("正在释放登录浏览器…")
            else:
                write_login_qr({"state": "error", "message": "登录超时，请重新获取二维码"})
                note("登录超时，请重新获取二维码")
            close_started = time.time()
            try:
                core.fast_close_browser(context)
            except Exception:
                pass
            if success:
                note(f"登录进程已结束（{time.time() - close_started:.1f}s）")
    except Exception as exc:
        note(f"扫码登录异常：{exc}")
        note(traceback.format_exc())
        write_login_qr({"state": "error", "message": "登录异常，请重试"})
    return success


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

    if module_id == "zjy":
        note("正在获取智慧职教登录二维码…")
        try:
            success = _zjy_qr_login(profile, state_file, login_url, note)
        finally:
            try:
                log_handle.close()
            except Exception:
                pass
        return 0 if success else 2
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
                args=["--start-maximized", "--disable-blink-features=AutomationControlled", "--mute-audio"],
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
                core.fast_close_browser(context)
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
                clear_zone_identifier(target, skip_dirs=())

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
AI_EXT_DEFAULT_PROMPT = getattr(
    core, "DEFAULT_AI_CUSTOM_PROMPT",
    "仅需给我提供题目和答案即可，不需要有任何与题目无关的词语出现在输出里")
AI_EXT_PROVIDER_TYPES = ("api", "web")
AI_EXT_KINDS = ("chat", "tts")
AI_EXT_WEB_VENDORS = ()
AI_EXT_WEB_SITES = {}
AI_EXT_MODEL_PRESETS = [
    {"id": "deepseek", "label": "DeepSeek", "vendor": "deepseek", "region": "cn", "provider_type": "api",
     "api_base": "https://api.deepseek.com", "model": "deepseek-chat",
     "note": "通用对话模型；可用 API Key 自动识别切换 deepseek-chat / deepseek-reasoner"},
    {"id": "qwen", "label": "通义千问", "vendor": "qwen", "region": "cn", "provider_type": "api",
     "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus",
     "note": "阿里云百炼 DashScope 兼容接口"},
    {"id": "moonshot", "label": "Kimi 月之暗面", "vendor": "moonshot", "region": "cn", "provider_type": "api",
     "api_base": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k",
     "note": "Moonshot 开放平台"},
    {"id": "zhipu", "label": "智谱 GLM", "vendor": "zhipu", "region": "cn", "provider_type": "api",
     "api_base": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash",
     "note": "智谱开放平台；可用 API Key 自动识别模型"},
    {"id": "doubao", "label": "豆包 · 火山方舟", "vendor": "doubao", "region": "cn", "provider_type": "api",
     "api_base": "https://ark.cn-beijing.volces.com/api/v3", "model": "",
     "model_placeholder": "填写方舟接入点 ID（ep-...）或模型名",
     "note": "API 版需在火山方舟控制台创建推理接入点并填写接入点 ID"},
    {"id": "hunyuan", "label": "腾讯混元", "vendor": "hunyuan", "region": "cn", "provider_type": "api",
     "api_base": "https://api.hunyuan.cloud.tencent.com/v1", "model": "hunyuan-turbos-latest",
     "note": "腾讯云混元 OpenAI 兼容接口"},
    {"id": "ernie", "label": "百度文心", "vendor": "ernie", "region": "cn", "provider_type": "api",
     "api_base": "https://qianfan.baidubce.com/v2", "model": "ernie-4.5-turbo-128k",
     "note": "百度智能云千帆 ModelBuilder"},
    {"id": "spark", "label": "讯飞星火", "vendor": "spark", "region": "cn", "provider_type": "api",
     "api_base": "https://spark-api-open.xf-yun.com/v1", "model": "generalv3.5",
     "note": "讯飞星火 HTTP 接口"},
    {"id": "minimax", "label": "MiniMax", "vendor": "minimax", "region": "cn", "provider_type": "api",
     "api_base": "https://api.minimaxi.com/v1", "model": "MiniMax-Text-01",
     "note": "MiniMax 开放平台"},
    {"id": "siliconflow", "label": "硅基流动", "vendor": "siliconflow", "region": "cn", "provider_type": "api",
     "api_base": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V3",
     "note": "SiliconFlow 聚合接口，可自动识别全部可用模型"},
    {"id": "openai", "label": "OpenAI", "vendor": "openai", "region": "global", "provider_type": "api",
     "api_base": "https://api.openai.com/v1", "model": "gpt-4o-mini",
     "note": "OpenAI 官方接口"},
    {"id": "anthropic", "label": "Anthropic Claude", "vendor": "anthropic", "region": "global", "provider_type": "api",
     "api_base": "https://api.anthropic.com", "model": "claude-sonnet-4-20250514",
     "note": "Anthropic Messages 接口"},
    {"id": "gemini", "label": "Google Gemini", "vendor": "gemini", "region": "global", "provider_type": "api",
     "api_base": "https://generativelanguage.googleapis.com", "model": "gemini-2.5-flash",
     "note": "Google AI Studio Gemini 接口"},
    {"id": "xai", "label": "xAI", "vendor": "xai", "region": "global", "provider_type": "api",
     "api_base": "https://api.x.ai/v1", "model": "grok-3-mini", "note": "xAI Grok 接口"},
    {"id": "mistral", "label": "Mistral", "vendor": "mistral", "region": "global", "provider_type": "api",
     "api_base": "https://api.mistral.ai/v1", "model": "mistral-small-latest", "note": "Mistral La Plateforme"},
    {"id": "groq", "label": "Groq", "vendor": "groq", "region": "global", "provider_type": "api",
     "api_base": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile", "note": "Groq 高速推理接口"},
    {"id": "openrouter", "label": "OpenRouter", "vendor": "openrouter", "region": "global", "provider_type": "api",
     "api_base": "https://openrouter.ai/api/v1", "model": "openai/gpt-4o-mini", "note": "一个 Key 调用多家模型"},
    {"id": "azure", "label": "Azure OpenAI", "vendor": "azure", "region": "global", "provider_type": "api",
     "api_base": "https://your-resource.openai.azure.com", "model": "",
     "model_placeholder": "填写部署名称（deployment）",
     "note": "将地址中的 your-resource 改成你的 Azure 资源名"},
    {"id": "ollama", "label": "Ollama 本地", "vendor": "ollama", "region": "global", "provider_type": "api",
     "api_base": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b",
     "note": "本地运行，无需 API Key"},
]

AI_EXT_TTS_PRESETS = [
    {"id": "qwen_tts", "label": "通义千问 Qwen-TTS", "vendor": "qwen", "region": "cn", "provider_type": "api", "kind": "tts",
     "api_base": "https://dashscope.aliyuncs.com", "model": "qwen-tts", "voice": "Cherry",
     "note": "阿里云百炼 Qwen-TTS 原生语音接口；音色可填 Cherry / Serena / Ethan / Chelsie"},
    {"id": "qwen3_tts_flash", "label": "通义千问 Qwen3-TTS Flash", "vendor": "qwen", "region": "cn", "provider_type": "api", "kind": "tts",
     "api_base": "https://dashscope.aliyuncs.com", "model": "qwen3-tts-flash", "voice": "Cherry",
     "note": "阿里云百炼 Qwen3-TTS Flash；音色可填 Cherry / Serena / Ethan / Chelsie"},
    {"id": "siliconflow_cosyvoice2", "label": "硅基流动 CosyVoice2", "vendor": "siliconflow", "region": "cn", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.siliconflow.cn/v1", "model": "FunAudioLLM/CosyVoice2-0.5B",
     "voice": "FunAudioLLM/CosyVoice2-0.5B:alex",
     "note": "OpenAI 兼容 /audio/speech；音色可改为 FunAudioLLM/CosyVoice2-0.5B:anna / bella / claire 等"},
    {"id": "siliconflow_fish_speech", "label": "硅基流动 Fish Speech", "vendor": "siliconflow", "region": "cn", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.siliconflow.cn/v1", "model": "fishaudio/fish-speech-1.5",
     "voice": "fishaudio/fish-speech-1.5:anna",
     "note": "OpenAI 兼容 /audio/speech；音色需带模型名前缀"},
    {"id": "minimax_speech02", "label": "MiniMax Speech-02（海螺）", "vendor": "minimax", "region": "cn", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.minimaxi.com/v1", "model": "speech-02-turbo", "voice": "English_Graceful_Lady",
     "note": "MiniMax t2a_v2 语音合成；如控制台要求 GroupId，可在 API 地址后添加 ?GroupId=..."},
    {"id": "minimax_speech02_hd", "label": "MiniMax Speech-02 HD", "vendor": "minimax", "region": "cn", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.minimaxi.com/v1", "model": "speech-02-hd", "voice": "English_Graceful_Lady",
     "note": "MiniMax 高保真语音合成；如控制台要求 GroupId，可在 API 地址后添加 ?GroupId=..."},
    {"id": "openai_tts", "label": "OpenAI TTS", "vendor": "openai", "region": "global", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.openai.com/v1", "model": "gpt-4o-mini-tts", "voice": "alloy",
     "note": "OpenAI 官方 /audio/speech；模型可填 tts-1 或 gpt-4o-mini-tts，音色 alloy / nova / shimmer 等"},
    {"id": "gemini_tts", "label": "Google Gemini TTS", "vendor": "gemini", "region": "global", "provider_type": "api", "kind": "tts",
     "api_base": "https://generativelanguage.googleapis.com", "model": "gemini-2.5-flash-preview-tts", "voice": "Puck",
     "note": "Gemini 原生 TTS；音色可填 North / Puck / Kore 等"},
    {"id": "elevenlabs_tts", "label": "ElevenLabs", "vendor": "elevenlabs", "region": "global", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.elevenlabs.io/v1", "model": "eleven_multilingual_v2", "voice": "21m00Tcm4TlvDq8ikWAM",
     "note": "ElevenLabs 原生接口；音色填写 Voice ID"},
    {"id": "azure_tts", "label": "Microsoft Azure AI Speech", "vendor": "azure_tts", "region": "global", "provider_type": "api", "kind": "tts",
     "api_base": "https://eastasia.tts.speech.microsoft.com/cognitiveservices/v1", "model": "en-US-JennyNeural", "voice": "en-US-JennyNeural",
     "note": "将地址中的 eastasia 改为你的 Azure 区域；音色填 en-US-JennyNeural 等"},
    {"id": "groq_playai_tts", "label": "Groq PlayAI TTS", "vendor": "groq", "region": "global", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.groq.com/openai/v1", "model": "playai-tts", "voice": "Fritz-PlayAI",
     "note": "Groq OpenAI 兼容 /audio/speech"},
    {"id": "deepgram_tts", "label": "Deepgram Aura", "vendor": "deepgram", "region": "global", "provider_type": "api", "kind": "tts",
     "api_base": "https://api.deepgram.com/v1/speak", "model": "aura-asteria-en", "voice": "",
     "note": "Deepgram 原生语音接口；音色即模型名 aura-asteria-en 等"},
    {"id": "custom_tts", "label": "自定义语音模型（OpenAI 兼容）", "vendor": "", "region": "custom", "provider_type": "api", "kind": "tts",
     "api_base": "", "model": "", "voice": "alloy", "model_placeholder": "填写 TTS 模型名",
     "note": "填写兼容 OpenAI /audio/speech 的 API 地址、API Key、模型与音色"},
]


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
    vendor = str(raw.get("vendor") or "").strip()[:32]
    kind = str(raw.get("kind") or "chat").strip().lower()
    if kind not in AI_EXT_KINDS:
        kind = "chat"
    provider_type = str(raw.get("provider_type") or "").strip().lower()
    if kind == "tts":
        provider_type = "api"
    elif vendor in AI_EXT_WEB_VENDORS:
        provider_type = "web"
    elif provider_type not in AI_EXT_PROVIDER_TYPES:
        provider_type = "api"
    if provider_type == "web" and vendor not in AI_EXT_WEB_VENDORS:
        provider_type = "api"
    site = AI_EXT_WEB_SITES.get(vendor) if provider_type == "web" else None
    api_base = str(raw.get("api_base") or "").strip()[:300]
    if site and not api_base:
        api_base = site["url"]
    api_key = "" if provider_type == "web" else str(raw.get("api_key") or "").strip()[:400]
    model = str(raw.get("model") or "").strip()[:120]
    name = str(raw.get("name") or "").strip() or (site["label"] if site else AI_EXT_DEFAULT_NAME)
    prompt_raw = raw.get("custom_prompt")
    if prompt_raw is None:
        custom_prompt = AI_EXT_DEFAULT_PROMPT
    else:
        custom_prompt = str(prompt_raw).strip()[:2000]
    return {
        "id": ext_id,
        "name": name[:48],
        "vendor": vendor,
        "kind": kind,
        "provider_type": provider_type,
        "api_base": api_base,
        "api_key": api_key,
        "model": model,
        "voice": str(raw.get("voice") or "").strip()[:160],
        "reasoning_effort": effort,
        "custom_prompt": custom_prompt,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def ai_extension_ready(ext: dict) -> bool:
    if not isinstance(ext, dict):
        return False
    if str(ext.get("provider_type") or "api").strip().lower() == "web":
        return str(ext.get("vendor") or "") in AI_EXT_WEB_VENDORS
    return bool(str(ext.get("api_base") or "").strip()
                and str(ext.get("api_key") or "").strip()
                and str(ext.get("model") or "").strip())


def ai_model_presets_payload() -> list[dict]:
    return [dict(item) for item in AI_EXT_MODEL_PRESETS]


def ai_tts_presets_payload() -> list[dict]:
    return [dict(item) for item in AI_EXT_TTS_PRESETS]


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


def create_ai_extension(preset_id: str = "") -> dict:
    wanted = str(preset_id or "").strip()
    preset = None
    if wanted:
        all_presets = AI_EXT_MODEL_PRESETS + AI_EXT_TTS_PRESETS
        preset = next((item for item in all_presets if item.get("id") == wanted), None)
        if preset is None:
            return {"ok": False, "error": "所选模型不存在，请重新选择"}
    try:
        AI_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "error": f"无法创建 AI_Extensions 文件夹：{exc}"}
    now = int(time.time())
    ext_id = f"custom-{now}-{os.urandom(2).hex()}"
    kind = str((preset or {}).get("kind") or "chat").strip().lower()
    if kind not in AI_EXT_KINDS:
        kind = "chat"
    extension = {
        "id": ext_id,
        "name": str((preset or {}).get("label") or AI_EXT_DEFAULT_NAME),
        "vendor": str((preset or {}).get("vendor") or ""),
        "kind": kind,
        "provider_type": "api" if kind == "tts" else str((preset or {}).get("provider_type") or "api"),
        "api_base": str((preset or {}).get("api_base") or ""),
        "api_key": "",
        "model": str((preset or {}).get("model") or ""),
        "voice": str((preset or {}).get("voice") or ""),
        "reasoning_effort": "medium",
        "custom_prompt": AI_EXT_DEFAULT_PROMPT,
        "created_at": now,
        "updated_at": now,
    }
    extension = normalize_ai_extension(extension, ext_id) or extension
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

    def pick(key):
        return data.get(key) if key in data else existing.get(key)

    vendor = str(pick("vendor") or "").strip()
    kind = str(pick("kind") or existing.get("kind") or "chat").strip().lower()
    if kind not in AI_EXT_KINDS:
        kind = "chat"
    provider_type = str(pick("provider_type") or "").strip().lower()
    if kind == "tts":
        provider_type = "api"
    elif vendor in AI_EXT_WEB_VENDORS:
        provider_type = "web"
    elif provider_type not in AI_EXT_PROVIDER_TYPES:
        provider_type = "api"
    if provider_type == "web" and vendor not in AI_EXT_WEB_VENDORS:
        return {"ok": False, "error": "网页版模型类型不正确"}
    site = AI_EXT_WEB_SITES.get(vendor) if provider_type == "web" else None
    api_base = str(pick("api_base") or "").strip()
    api_key = str(pick("api_key") or "")
    model = str(pick("model") or "").strip()
    name = str(pick("name") or "").strip()
    if site:
        api_base = api_base or site["url"]
        api_key = ""
        name = name or site["label"]
    prompt_value = pick("custom_prompt")
    if prompt_value is None:
        prompt_value = AI_EXT_DEFAULT_PROMPT
    merged = dict(existing)
    merged.update({
        "id": ext_id,
        "name": name or AI_EXT_DEFAULT_NAME,
        "vendor": vendor,
        "kind": kind,
        "provider_type": provider_type,
        "api_base": api_base,
        "api_key": api_key,
        "model": model,
        "voice": str(pick("voice") or "").strip()[:160],
        "reasoning_effort": str(pick("reasoning_effort") or "medium"),
        "custom_prompt": prompt_value,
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


def _redact_ai_secret(text, secret: str) -> str:
    message = str(text or "")
    if secret:
        message = message.replace(secret, "***")
        escaped = quote(secret, safe="")
        if escaped and escaped != secret:
            message = message.replace(escaped, "***")
    return message


def _describe_ai_http_error(exc: urllib.error.HTTPError, secret: str = "") -> str:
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
    message = re.sub(r"\s+", " ", _redact_ai_secret(message, secret)).strip()[:180]
    if exc.code == 401:
        return "API Key 无效或已过期（HTTP 401）"
    if exc.code == 403:
        return "该 API Key 没有权限读取模型列表（HTTP 403）"
    if exc.code == 404:
        return "该接口不支持自动识别模型（HTTP 404），请手动填写模型"
    if exc.code == 429:
        return "请求过于频繁（HTTP 429），请稍后再试"
    suffix = f"：{message}" if message else ""
    return f"识别失败：HTTP {exc.code}{suffix}"


def _detect_models_get(url: str, headers: dict, secret: str = "", timeout: float = 15.0) -> dict:
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_describe_ai_http_error(exc, secret))
    except Exception as exc:
        message = _redact_ai_secret(str(exc), secret)
        raise RuntimeError(f"连接失败：{type(exc).__name__}: {message[:140]}")
    try:
        parsed = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        raise RuntimeError("模型列表返回内容不是 JSON")
    if not isinstance(parsed, dict):
        raise RuntimeError("模型列表返回格式异常")
    return parsed


def _openai_models_url(base: str) -> str:
    if base.endswith("/chat/completions"):
        return base[:-len("/chat/completions")] + "/models"
    if not urlparse(base).path.rstrip("/"):
        return base + "/v1/models"
    return base + "/models"


def _anthropic_models_url(base: str) -> str:
    if base.endswith("/messages"):
        return base[:-len("/messages")] + "/models"
    if base.endswith("/v1"):
        return base + "/models"
    return base + "/v1/models"


def _gemini_models_url(base: str, key: str) -> str:
    root = base if base.endswith("/v1beta") else base + "/v1beta"
    return f"{root}/models?key={quote(key, safe='')}"


def _extract_model_ids(payload: dict, vendor: str, kind: str = "chat") -> list[str]:
    raw_items = []
    if vendor == "gemini":
        raw_items = payload.get("models") if isinstance(payload.get("models"), list) else []
    elif vendor == "ollama":
        if isinstance(payload.get("models"), list):
            raw_items = payload.get("models")
        elif isinstance(payload.get("data"), list):
            raw_items = payload.get("data")
    else:
        for key in ("data", "models", "result"):
            if isinstance(payload.get(key), list):
                raw_items = payload.get(key)
                break
    ids: list[str] = []
    for item in raw_items:
        extra: dict = {}
        if isinstance(item, str):
            name = item
        elif isinstance(item, dict):
            name = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
            extra = item
        else:
            continue
        for prefix in ("models/", "model/"):
            if name.startswith(prefix):
                name = name[len(prefix):]
        name = name.strip()
        if not name:
            continue
        if vendor == "gemini":
            methods = extra.get("supportedGenerationMethods")
            if isinstance(methods, list) and methods and "generateContent" not in methods:
                continue
            if re.search(r"embedding|aqa", name, re.I):
                continue
        if kind == "tts":
            if re.search(r"embedding|embed-|moderation|whisper|transcrib|dall-e|rerank|vision|image", name, re.I):
                continue
            if not re.search(r"tts|speech|audio|voice|cosy|fish|index|playai|aura|eleven|orpheus|sonic", name, re.I):
                continue
        elif re.search(r"embedding|embed-|moderation|whisper|transcribe|tts-|dall-e|rerank", name, re.I):
            continue
        ids.append(name[:120])
    seen = set()
    clean = []
    for name in ids:
        low = name.lower()
        if low in seen:
            continue
        seen.add(low)
        clean.append(name)
    clean.sort(key=lambda item: item.lower())
    return clean[:200]


def detect_ai_key_models(data: dict) -> dict:
    if not isinstance(data, dict):
        return {"ok": False, "error": "参数格式不正确"}
    provider_type = str(data.get("provider_type") or "api").strip().lower()
    kind = str(data.get("kind") or "chat").strip().lower()
    if provider_type == "web":
        return {"ok": False, "error": "网页版模型无需 API Key"}
    api_base = str(data.get("api_base") or "").strip().rstrip("/")
    api_key = str(data.get("api_key") or "").strip()
    vendor = str(data.get("vendor") or "").strip().lower()
    if not api_base:
        return {"ok": False, "error": "请先填写 API 地址"}
    if not re.match(r"^https?://", api_base, re.I):
        return {"ok": False, "error": "API 地址需以 http:// 或 https:// 开头"}
    parsed_base = urlparse(api_base)
    host = (parsed_base.hostname or "").lower()
    if not vendor:
        if "api.anthropic.com" in host:
            vendor = "anthropic"
        elif "generativelanguage.googleapis.com" in host:
            vendor = "gemini"
        elif host.endswith(".openai.azure.com"):
            vendor = "azure"
        elif host in ("localhost", "127.0.0.1") and parsed_base.port == 11434:
            vendor = "ollama"
    if vendor == "azure":
        return {"ok": False, "error": "Azure OpenAI 不支持自动识别模型，请手动填写部署名称"}
    if not api_key and vendor != "ollama":
        return {"ok": False, "error": "请先填写 API Key"}
    try:
        if vendor == "anthropic" or "api.anthropic.com" in host:
            vendor = "anthropic"
            headers = {
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            }
            payload = _detect_models_get(_anthropic_models_url(api_base), headers, secret=api_key)
        elif vendor == "gemini" or "generativelanguage.googleapis.com" in host:
            vendor = "gemini"
            payload = _detect_models_get(_gemini_models_url(api_base, api_key), {"Content-Type": "application/json"}, secret=api_key)
        else:
            if vendor == "ollama" and not parsed_base.path.rstrip("/"):
                try:
                    tag_payload = _detect_models_get(api_base + "/api/tags", {"Content-Type": "application/json"}, secret="")
                    models = _extract_model_ids(tag_payload, "ollama", kind)
                    if models:
                        return {"ok": True, "models": models, "count": len(models)}
                except RuntimeError:
                    pass
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = "Bearer " + api_key
            payload = _detect_models_get(_openai_models_url(api_base), headers, secret=api_key)
        models = _extract_model_ids(payload, vendor, kind)
        if not models:
            return {"ok": False, "error": "接口返回了空的模型列表，请手动填写模型名称"}
        return {"ok": True, "models": models, "count": len(models)}
    except RuntimeError as exc:
        return {"ok": False, "error": _redact_ai_secret(str(exc), api_key)[:220]}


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
        self.profile_cache = self._load_profile_cache()
        self.profile_loading = False
        self.profile_last_attempt = 0.0
        self.profile_last_sig = ""
        self.selected_course = self._load_selected_course()
        self.umooc_cache = self._load_umooc_cache()
        self.umooc_loading = False
        self.umooc_last_attempt = 0.0
        self.umooc_last_sig = ""
        self.umooc_thread_active = False
        self.umooc_job_seq = 0
        self.umooc_logs: deque[str] = self._load_umooc_logs()
        self.umooc_selected_course = self._load_umooc_selected_course()
        self.unipus_cache = self._load_unipus_cache()
        self.unipus_loading = False
        self.unipus_last_attempt = 0.0
        self.unipus_last_sig = ""
        self.unipus_thread_active = False
        self.unipus_job_seq = 0
        self.unipus_logs: deque[str] = self._load_unipus_logs()
        self.unipus_selected_course = self._load_unipus_selected_course()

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
        defaults_map = {
            "zjy": DEFAULT_ZOOM_RULES,
            "ulearning": ULEARNING_ZOOM_RULES,
            "unipus": UNIPUS_ZOOM_RULES,
        }
        defaults = defaults_map.get(module_id, ULEARNING_ZOOM_RULES)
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

    # ---- 智慧职教登录 / 同步运行日志 ----
    def _append_zjy_log(self, message: str) -> None:
        text = str(message or "").strip()
        if not text:
            return
        line = f"{time.strftime('%H:%M:%S')}  {text}\n"
        path = module_spec("zjy")["login_log"]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError:
            pass

    # ---- 优学院同步运行日志 ----
    def _load_umooc_logs(self) -> deque[str]:
        lines: deque[str] = deque(maxlen=200)
        try:
            if UMOOC_SYNC_LOG_FILE.is_file():
                raw = UMOOC_SYNC_LOG_FILE.read_text(encoding="utf-8", errors="replace")
                for item in raw.splitlines()[-200:]:
                    text = item.rstrip()
                    if text.strip():
                        lines.append(text)
        except Exception:
            pass
        return lines

    def _umooc_log_line(self, job_id: int, message: str) -> None:
        text = str(message or "").strip()
        if not text:
            return
        stamped = f"{time.strftime('%H:%M:%S')} {text}"
        with self.lock:
            if job_id != self.umooc_job_seq:
                return
            self.umooc_logs.append(stamped)
            try:
                with UMOOC_SYNC_LOG_FILE.open("a", encoding="utf-8") as handle:
                    handle.write(stamped + "\n")
            except OSError:
                pass

    # ---- U校园同步运行日志 ----
    def _load_unipus_logs(self) -> deque[str]:
        lines: deque[str] = deque(maxlen=200)
        try:
            if UNIPUS_SYNC_LOG_FILE.is_file():
                raw = UNIPUS_SYNC_LOG_FILE.read_text(encoding="utf-8", errors="replace")
                for item in raw.splitlines()[-200:]:
                    text = item.rstrip()
                    if text.strip():
                        lines.append(text)
        except Exception:
            pass
        return lines

    def _unipus_log_line(self, job_id: int, message: str) -> None:
        text = str(message or "").strip()
        if not text:
            return
        stamped = f"{time.strftime('%H:%M:%S')} {text}"
        with self.lock:
            if job_id != self.unipus_job_seq:
                return
            self.unipus_logs.append(stamped)
            try:
                with UNIPUS_SYNC_LOG_FILE.open("a", encoding="utf-8") as handle:
                    handle.write(stamped + "\n")
            except OSError:
                pass

    # ---- login state ----
    def _login_info(self, module_id: Optional[str] = None) -> dict:
        spec = module_spec(module_id or self.active_module)
        raw = read_json(spec["login_state"], {})
        return raw if isinstance(raw, dict) and raw.get("logged_in") else {}

    def _login_running(self) -> bool:
        return self.login_proc is not None and self.login_proc.poll() is None

    # ---- 个人中心资料 / 学习空间课程 ----
    PROFILE_TTL = 300.0
    PROFILE_RETRY = 30.0

    def _load_profile_cache(self) -> dict:
        raw = read_json(PROFILE_CACHE_FILE, {})
        if not isinstance(raw, dict) or not raw:
            return {}
        profile = raw.get("profile") if isinstance(raw.get("profile"), dict) else {}
        courses = raw.get("courses") if isinstance(raw.get("courses"), list) else []
        clean_courses = [item for item in courses if isinstance(item, dict) and item.get("id")]
        try:
            fetched_at = float(raw.get("fetched_at") or 0)
        except (TypeError, ValueError):
            fetched_at = 0.0
        return {
            "ok": bool(raw.get("ok")),
            "error": str(raw.get("error") or ""),
            "fetched_at": fetched_at,
            "fetched_text": str(raw.get("fetched_text") or ""),
            "cookie_sig": str(raw.get("cookie_sig") or ""),
            "profile": profile,
            "courses": clean_courses,
            "avatar_version": str(raw.get("avatar_version") or ""),
            "avatar_mime": str(raw.get("avatar_mime") or ""),
            "avatar_remote": str(raw.get("avatar_remote") or ""),
        }

    def _load_selected_course(self) -> dict:
        raw = read_json(SELECTED_COURSE_FILE, {})
        if not isinstance(raw, dict):
            return {}
        name = str(raw.get("name") or "").strip()
        if not name:
            return {}
        selected = {}
        for key in ("id", "course_info_id", "course_id", "class_id", "name",
                    "class_name", "teacher", "term", "cover"):
            selected[key] = str(raw.get(key) or "").strip()
        try:
            selected["progress"] = max(0, min(100, int(round(float(raw.get("progress") or 0)))))
        except (TypeError, ValueError):
            selected["progress"] = 0
        return selected

    def _save_selected_course(self) -> None:
        try:
            if self.selected_course:
                write_json_atomic(SELECTED_COURSE_FILE, self.selected_course)
            else:
                SELECTED_COURSE_FILE.unlink(missing_ok=True)
        except OSError:
            pass

    def _cookie_signature(self) -> str:
        try:
            stat = LOGIN_COOKIES_FILE.stat()
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except OSError:
            return ""

    def _profile_cache_matches_locked(self, cache: dict) -> bool:
        if not isinstance(cache, dict) or not cache:
            return False
        current = self._cookie_signature()
        stored = str(cache.get("cookie_sig") or "")
        if not current:
            return not stored
        return stored == current

    def _profile_payload_locked(self, login: dict) -> dict:
        empty = {
            "ok": False, "loading": False, "error": "", "fetched_at": 0.0,
            "fetched_text": "", "name": "", "avatar_url": "", "avatar_version": "",
            "avatar_remote": "", "school": "", "class_name": "", "grade_name": "",
            "major_name": "", "source": "",
        }
        if self.active_module != "zjy" or not login:
            return empty
        cache = self.profile_cache if isinstance(self.profile_cache, dict) else {}
        if not self._profile_cache_matches_locked(cache):
            empty["loading"] = bool(self.profile_loading)
            return empty
        profile = cache.get("profile") if isinstance(cache.get("profile"), dict) else {}
        avatar_version = str(cache.get("avatar_version") or "")
        avatar_remote = str(cache.get("avatar_remote") or profile.get("avatar_remote") or "")
        avatar_url = avatar_remote
        if avatar_version:
            try:
                if PROFILE_AVATAR_FILE.is_file():
                    avatar_url = f"/api/avatar?m=zjy&v={avatar_version}"
            except OSError:
                pass
        return {
            "ok": bool(cache.get("ok") and profile.get("name")),
            "loading": bool(self.profile_loading),
            "error": str(cache.get("error") or ""),
            "fetched_at": float(cache.get("fetched_at") or 0),
            "fetched_text": str(cache.get("fetched_text") or ""),
            "name": str(profile.get("name") or ""),
            "avatar_url": avatar_url,
            "avatar_version": avatar_version,
            "avatar_remote": avatar_remote,
            "school": str(profile.get("school") or ""),
            "class_name": str(profile.get("class_name") or ""),
            "grade_name": str(profile.get("grade_name") or ""),
            "major_name": str(profile.get("major_name") or ""),
            "source": "个人中心" if cache.get("ok") else "",
        }

    def _profile_courses_locked(self) -> list[dict]:
        cache = self.profile_cache if isinstance(self.profile_cache, dict) else {}
        if not cache.get("ok") or not self._profile_cache_matches_locked(cache):
            return []
        courses = cache.get("courses") if isinstance(cache.get("courses"), list) else []
        return [dict(item) for item in courses if isinstance(item, dict) and item.get("id")]

    def _profile_needs_refresh_locked(self) -> bool:
        if self.active_module != "zjy" or not self._login_info() or self.profile_loading:
            return False
        cache = self.profile_cache if isinstance(self.profile_cache, dict) else {}
        now = time.time()
        try:
            fetched_at = float(cache.get("fetched_at") or 0)
        except (TypeError, ValueError):
            fetched_at = 0.0
        if (self._profile_cache_matches_locked(cache) and cache.get("ok")
                and now - fetched_at < self.PROFILE_TTL):
            return False
        if (now - self.profile_last_attempt < self.PROFILE_RETRY
                and self.profile_last_sig == self._cookie_signature()):
            return False
        return True

    def _start_profile_refresh_locked(self) -> bool:
        if self.profile_loading:
            return False
        self.profile_loading = True
        self.profile_last_attempt = time.time()
        self.profile_last_sig = self._cookie_signature()
        try:
            threading.Thread(target=self._profile_worker, daemon=True,
                             name="zjy-profile-refresh").start()
        except Exception:
            self.profile_loading = False
            return False
        return True

    def _reconcile_selected_locked(self, courses: list[dict], clear_missing: bool = True) -> None:
        if not self.selected_course or not courses:
            return
        selected = self.selected_course
        match = None
        for course in courses:
            if str(course.get("id") or "") == str(selected.get("id") or ""):
                match = course
                break
        if match is None and selected.get("course_info_id"):
            for course in courses:
                same_info = str(course.get("course_info_id") or "") == str(selected.get("course_info_id") or "")
                same_class = (not selected.get("class_id")
                              or str(course.get("class_id") or "") == str(selected.get("class_id") or ""))
                if same_info and same_class:
                    match = course
                    break
        if match is not None:
            if dict(match) != dict(selected):
                self.selected_course = dict(match)
                self._save_selected_course()
        elif clear_missing:
            self.selected_course = {}
            self._save_selected_course()

    def _profile_worker(self) -> None:
        started_at = time.time()

        def _sink(message: str) -> None:
            self._append_zjy_log(message)

        try:
            _sink("开始同步智慧职教个人资料与课程…")
            snapshot = fetch_zjy_account_snapshot(log_sink=_sink)
            profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), dict) else {}
            courses = snapshot.get("courses") if isinstance(snapshot.get("courses"), list) else []
            avatar_version = ""
            avatar_mime = ""
            blob = snapshot.get("avatar_bytes") or b""
            mime = str(snapshot.get("avatar_mime") or "")
            if blob and mime.startswith("image/"):
                try:
                    tmp = PROFILE_AVATAR_FILE.with_name(PROFILE_AVATAR_FILE.name + ".tmp")
                    tmp.write_bytes(blob)
                    os.replace(tmp, PROFILE_AVATAR_FILE)
                    avatar_version = hashlib.sha1(blob).hexdigest()[:12]
                    avatar_mime = mime
                except OSError:
                    avatar_version = ""
                    avatar_mime = ""
            with self.lock:
                prev = self.profile_cache if isinstance(self.profile_cache, dict) else {}
                if not avatar_version:
                    try:
                        keep_old = (
                            bool(prev.get("avatar_version"))
                            and PROFILE_AVATAR_FILE.is_file()
                            and str(prev.get("avatar_remote") or "") == str(profile.get("avatar_remote") or "")
                        )
                    except OSError:
                        keep_old = False
                    if keep_old:
                        avatar_version = str(prev.get("avatar_version") or "")
                        avatar_mime = str(prev.get("avatar_mime") or "")
                cache = {
                    "ok": True,
                    "error": "",
                    "fetched_at": time.time(),
                    "fetched_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "cookie_sig": self._cookie_signature(),
                    "profile": profile,
                    "courses": courses,
                    "avatar_version": avatar_version,
                    "avatar_mime": avatar_mime,
                    "avatar_remote": str(profile.get("avatar_remote") or ""),
                }
                self.profile_cache = cache
                self.profile_loading = False
                try:
                    write_json_atomic(PROFILE_CACHE_FILE, cache)
                except OSError:
                    pass
                self._reconcile_selected_locked(courses, clear_missing=True)
            _sink(f"同步完成：资料与 {len(courses)} 门课程已更新（用时 {time.time() - started_at:.1f}s）")
        except Exception as exc:
            message = str(exc).strip()[:160] or "同步失败"
            with self.lock:
                prev = self.profile_cache if isinstance(self.profile_cache, dict) else {}
                now = time.time()
                same_login = bool(prev.get("ok")) and self._profile_cache_matches_locked(prev)
                if same_login:
                    cache = dict(prev)
                    cache["error"] = message
                    cache["last_attempt_at"] = now
                else:
                    cache = {
                        "ok": False, "error": message, "fetched_at": 0.0,
                        "fetched_text": "", "cookie_sig": self._cookie_signature(),
                        "profile": {}, "courses": [], "avatar_version": "",
                        "avatar_mime": "", "avatar_remote": "",
                    }
                self.profile_cache = cache
                self.profile_loading = False
                try:
                    write_json_atomic(PROFILE_CACHE_FILE, cache)
                except OSError:
                    pass
            _sink(f"同步失败：{message}")


    # ---- 优学院个人中心资料 / 课程同步 ----
    UMOOC_PROFILE_TTL = 300.0
    UMOOC_PROFILE_RETRY = 20.0

    def _load_selected_course_from(self, path: Path) -> dict:
        raw = read_json(path, {})
        if not isinstance(raw, dict):
            return {}
        name = str(raw.get("name") or "").strip()
        if not name:
            return {}
        selected = {}
        for key in ("id", "course_info_id", "course_id", "class_id", "name",
                    "class_name", "teacher", "term", "cover"):
            selected[key] = str(raw.get(key) or "").strip()
        try:
            selected["progress"] = max(0, min(100, int(round(float(raw.get("progress") or 0)))))
        except (TypeError, ValueError):
            selected["progress"] = 0
        return selected

    def _write_selected_course_file(self, path: Path, value: dict) -> None:
        try:
            if value:
                write_json_atomic(path, value)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            pass

    def _load_umooc_selected_course(self) -> dict:
        return self._load_selected_course_from(UMOOC_SELECTED_COURSE_FILE)

    def _save_umooc_selected_course(self) -> None:
        self._write_selected_course_file(UMOOC_SELECTED_COURSE_FILE, self.umooc_selected_course)

    def _load_umooc_cache(self) -> dict:
        raw = read_json(UMOOC_PROFILE_CACHE_FILE, {})
        if not isinstance(raw, dict) or not raw:
            return {}
        profile = raw.get("profile") if isinstance(raw.get("profile"), dict) else {}
        if profile:
            profile = dict(profile)
            for key in ("name", "org_name"):
                if profile.get(key):
                    profile[key] = core.decode_umooc_text(profile.get(key))
        courses = raw.get("courses") if isinstance(raw.get("courses"), list) else []
        clean_courses = []
        for item in courses:
            if not (isinstance(item, dict) and item.get("id")):
                continue
            clean = dict(item)
            for key in ("name", "class_name", "teacher", "term"):
                if clean.get(key):
                    clean[key] = core.decode_umooc_text(clean.get(key))
            clean_courses.append(clean)
        try:
            fetched_at = float(raw.get("fetched_at") or 0)
        except (TypeError, ValueError):
            fetched_at = 0.0
        return {
            "ok": bool(raw.get("ok")),
            "error": str(raw.get("error") or ""),
            "fetched_at": fetched_at,
            "fetched_text": str(raw.get("fetched_text") or ""),
            "cred_sig": str(raw.get("cred_sig") or ""),
            "profile": profile,
            "courses": clean_courses,
            "avatar_version": str(raw.get("avatar_version") or ""),
            "avatar_mime": str(raw.get("avatar_mime") or ""),
            "avatar_remote": str(raw.get("avatar_remote") or ""),
        }

    def _umooc_credentials_present(self) -> bool:
        return bool(load_umooc_credentials())

    def _umooc_cred_signature(self) -> str:
        try:
            stat = ULEARNING_CREDENTIALS_FILE.stat()
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except OSError:
            return ""

    def _umooc_cache_matches_locked(self, cache: dict) -> bool:
        if not isinstance(cache, dict) or not cache:
            return False
        if not self._umooc_credentials_present():
            return False
        current = self._umooc_cred_signature()
        return bool(current) and str(cache.get("cred_sig") or "") == current

    def _umooc_profile_payload_locked(self) -> dict:
        empty = {
            "ok": False, "loading": False, "error": "", "fetched_at": 0.0,
            "fetched_text": "", "name": "", "avatar_url": "", "avatar_version": "",
            "avatar_remote": "", "school": "", "class_name": "", "grade_name": "",
            "major_name": "", "source": "",
        }
        if self.active_module != "ulearning" or not self._umooc_credentials_present():
            return empty
        cache = self.umooc_cache if isinstance(self.umooc_cache, dict) else {}
        if not self._umooc_cache_matches_locked(cache):
            empty["loading"] = bool(self.umooc_loading or self.umooc_thread_active)
            return empty
        profile = cache.get("profile") if isinstance(cache.get("profile"), dict) else {}
        avatar_version = str(cache.get("avatar_version") or "")
        avatar_remote = str(cache.get("avatar_remote") or profile.get("avatar_remote") or "")
        avatar_url = avatar_remote
        if avatar_version:
            try:
                if UMOOC_AVATAR_FILE.is_file():
                    avatar_url = f"/api/avatar?m=ulearning&v={avatar_version}"
            except OSError:
                pass
        return {
            "ok": bool(cache.get("ok") and profile.get("name")),
            "loading": bool(self.umooc_loading or self.umooc_thread_active),
            "error": str(cache.get("error") or ""),
            "fetched_at": float(cache.get("fetched_at") or 0),
            "fetched_text": str(cache.get("fetched_text") or ""),
            "name": core.decode_umooc_text(profile.get("name") or ""),
            "avatar_url": avatar_url,
            "avatar_version": avatar_version,
            "avatar_remote": avatar_remote,
            "school": core.decode_umooc_text(profile.get("org_name") or ""),
            "class_name": "", "grade_name": "", "major_name": "",
            "source": "个人中心" if cache.get("ok") else "",
        }

    def _umooc_courses_locked(self) -> list[dict]:
        cache = self.umooc_cache if isinstance(self.umooc_cache, dict) else {}
        if not cache.get("ok") or not self._umooc_cache_matches_locked(cache):
            return []
        courses = cache.get("courses") if isinstance(cache.get("courses"), list) else []
        return [dict(item) for item in courses if isinstance(item, dict) and item.get("id")]

    def _umooc_needs_refresh_locked(self) -> bool:
        if self.active_module != "ulearning" or not self._umooc_credentials_present():
            return False
        if self.proc is not None or self._login_running() or self.umooc_thread_active:
            return False
        cache = self.umooc_cache if isinstance(self.umooc_cache, dict) else {}
        now = time.time()
        try:
            fetched_at = float(cache.get("fetched_at") or 0)
        except (TypeError, ValueError):
            fetched_at = 0.0
        if not self.umooc_loading:
            if (self._umooc_cache_matches_locked(cache) and cache.get("ok")
                    and now - fetched_at < self.UMOOC_PROFILE_TTL):
                return False
            if (now - self.umooc_last_attempt < self.UMOOC_PROFILE_RETRY
                    and self.umooc_last_sig == self._umooc_cred_signature()):
                return False
        return True

    def _start_umooc_refresh_locked(self) -> bool:
        if self.umooc_thread_active:
            return False
        if not self._umooc_credentials_present():
            return False
        if self.proc is not None or self._login_running():
            return False
        self.umooc_job_seq += 1
        job_id = self.umooc_job_seq
        self.umooc_loading = True
        self.umooc_last_attempt = time.time()
        self.umooc_last_sig = self._umooc_cred_signature()
        self.umooc_thread_active = True
        start_stamp = f"{time.strftime('%H:%M:%S')} 开始同步优学院账号…"
        self.umooc_logs.clear()
        self.umooc_logs.append(start_stamp)
        try:
            UMOOC_SYNC_LOG_FILE.write_text(start_stamp + "\n", encoding="utf-8")
        except OSError:
            pass
        try:
            threading.Thread(target=self._umooc_worker, args=(job_id,), daemon=True,
                             name="umooc-profile-refresh").start()
        except Exception:
            self.umooc_thread_active = False
            self.umooc_loading = False
            self.umooc_logs.append(f"{time.strftime('%H:%M:%S')} 无法启动同步线程")
            return False
        return True

    def _reconcile_umooc_selected_locked(self, courses: list[dict], clear_missing: bool = True) -> None:
        if not self.umooc_selected_course or not courses:
            return
        selected = self.umooc_selected_course
        match = None
        for course in courses:
            if str(course.get("id") or "") == str(selected.get("id") or ""):
                match = course
                break
        if match is not None:
            if dict(match) != dict(selected):
                self.umooc_selected_course = dict(match)
                self._save_umooc_selected_course()
        elif clear_missing:
            self.umooc_selected_course = {}
            self._save_umooc_selected_course()

    def _umooc_worker(self, job_id: int) -> None:
        job_started = time.time()

        def _sink(message: str) -> None:
            self._umooc_log_line(job_id, message)

        try:
            snapshot = core.capture_umooc_snapshot(
                ULEARNING_PROFILE, ULEARNING_CREDENTIALS_FILE, log_sink=_sink)
            profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), dict) else {}
            courses = snapshot.get("courses") if isinstance(snapshot.get("courses"), list) else []
            avatar_version = ""
            avatar_mime = ""
            blob = snapshot.get("avatar_bytes") or b""
            if blob:
                mime = detect_image_mime(blob, str(snapshot.get("avatar_mime") or ""))
                if mime.startswith("image/"):
                    try:
                        tmp = UMOOC_AVATAR_FILE.with_name(UMOOC_AVATAR_FILE.name + ".tmp")
                        tmp.write_bytes(blob)
                        os.replace(tmp, UMOOC_AVATAR_FILE)
                        avatar_version = hashlib.sha1(blob).hexdigest()[:12]
                        avatar_mime = mime
                    except OSError:
                        avatar_version = ""
                        avatar_mime = ""
            with self.lock:
                if job_id == self.umooc_job_seq:
                    prev = self.umooc_cache if isinstance(self.umooc_cache, dict) else {}
                    if not avatar_version:
                        try:
                            keep_old = (
                                bool(prev.get("avatar_version"))
                                and UMOOC_AVATAR_FILE.is_file()
                                and str(prev.get("avatar_remote") or "") == str(profile.get("avatar_remote") or "")
                            )
                        except OSError:
                            keep_old = False
                        if keep_old:
                            avatar_version = str(prev.get("avatar_version") or "")
                            avatar_mime = str(prev.get("avatar_mime") or "")
                    cache = {
                        "ok": True,
                        "error": "",
                        "fetched_at": time.time(),
                        "fetched_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "cred_sig": self._umooc_cred_signature(),
                        "profile": profile,
                        "courses": courses,
                        "avatar_version": avatar_version,
                        "avatar_mime": avatar_mime,
                        "avatar_remote": str(profile.get("avatar_remote") or ""),
                    }
                    self.umooc_cache = cache
                    self.umooc_loading = False
                    try:
                        write_json_atomic(UMOOC_PROFILE_CACHE_FILE, cache)
                    except OSError:
                        pass
                    self._reconcile_umooc_selected_locked(courses, clear_missing=True)
            self._umooc_log_line(
                job_id, f"同步完成：资料与 {len(courses)} 门课程已更新（用时 {time.time() - job_started:.1f}s）")
        except Exception as exc:
            message = str(exc).strip()[:160] or "同步失败"
            with self.lock:
                if job_id == self.umooc_job_seq:
                    prev = self.umooc_cache if isinstance(self.umooc_cache, dict) else {}
                    same_creds = bool(prev.get("ok")) and self._umooc_cache_matches_locked(prev)
                    if same_creds:
                        cache = dict(prev)
                        cache["error"] = message
                        cache["last_attempt_at"] = time.time()
                    else:
                        cache = {
                            "ok": False, "error": message, "fetched_at": 0.0,
                            "fetched_text": "", "cred_sig": self._umooc_cred_signature(),
                            "profile": {}, "courses": [], "avatar_version": "",
                            "avatar_mime": "", "avatar_remote": "",
                        }
                    self.umooc_cache = cache
                    self.umooc_loading = False
                    try:
                        write_json_atomic(UMOOC_PROFILE_CACHE_FILE, cache)
                    except OSError:
                        pass
            self._umooc_log_line(job_id, f"同步失败：{message}")
        finally:
            with self.lock:
                self.umooc_thread_active = False

    # ---- U校园资料 / 课程同步 ----
    UNIPUS_PROFILE_TTL = 300.0
    UNIPUS_PROFILE_RETRY = 20.0

    def _load_unipus_selected_course(self) -> dict:
        raw = read_json(UNIPUS_SELECTED_COURSE_FILE, {})
        if not isinstance(raw, dict):
            return {}
        name = str(raw.get("name") or "").strip()
        course_id = str(raw.get("id") or "").strip()
        if not name or not course_id:
            return {}
        selected = {}
        for key in ("id", "tutorialid", "name", "cover", "status", "group", "class_name",
                    "class_date", "catalog_path", "course_id", "class_id", "ecc_id",
                    "teacher", "term"):
            value = str(raw.get(key) or "").strip()
            selected[key] = core.decode_umooc_text(value) if value else ""
        try:
            selected["progress"] = max(0, min(100, int(round(float(raw.get("progress") or 0)))))
        except (TypeError, ValueError):
            selected["progress"] = 0
        return selected

    def _save_unipus_selected_course(self) -> None:
        self._write_selected_course_file(UNIPUS_SELECTED_COURSE_FILE, self.unipus_selected_course)

    def _load_unipus_cache(self) -> dict:
        raw = read_json(UNIPUS_PROFILE_CACHE_FILE, {})
        if not isinstance(raw, dict) or not raw:
            return {}
        profile = raw.get("profile") if isinstance(raw.get("profile"), dict) else {}
        if profile:
            profile = dict(profile)
            for key in ("name", "org_name"):
                if profile.get(key):
                    profile[key] = core.decode_umooc_text(profile.get(key))
        courses = raw.get("courses") if isinstance(raw.get("courses"), list) else []
        clean_courses = []
        for item in courses:
            if not (isinstance(item, dict) and item.get("id")):
                continue
            clean = dict(item)
            for key in ("name", "class_name", "group", "status", "class_date", "teacher", "term"):
                if clean.get(key):
                    clean[key] = core.decode_umooc_text(clean.get(key))
            clean_courses.append(clean)
        try:
            fetched_at = float(raw.get("fetched_at") or 0)
        except (TypeError, ValueError):
            fetched_at = 0.0
        return {
            "ok": bool(raw.get("ok")),
            "error": str(raw.get("error") or ""),
            "fetched_at": fetched_at,
            "fetched_text": str(raw.get("fetched_text") or ""),
            "cred_sig": str(raw.get("cred_sig") or ""),
            "profile": profile,
            "courses": clean_courses,
            "avatar_version": str(raw.get("avatar_version") or ""),
            "avatar_mime": str(raw.get("avatar_mime") or ""),
            "avatar_remote": str(raw.get("avatar_remote") or ""),
        }

    def _unipus_credentials_present(self) -> bool:
        return bool(load_unipus_credentials())

    def _unipus_cred_signature(self) -> str:
        try:
            stat = UNIPUS_CREDENTIALS_FILE.stat()
            return f"{stat.st_mtime_ns}:{stat.st_size}"
        except OSError:
            return ""

    def _unipus_cache_matches_locked(self, cache: dict) -> bool:
        if not isinstance(cache, dict) or not cache:
            return False
        if not self._unipus_credentials_present():
            return False
        current = self._unipus_cred_signature()
        return bool(current) and str(cache.get("cred_sig") or "") == current

    def _unipus_profile_payload_locked(self) -> dict:
        empty = {
            "ok": False, "loading": False, "error": "", "fetched_at": 0.0,
            "fetched_text": "", "name": "", "avatar_url": "", "avatar_version": "",
            "avatar_remote": "", "school": "", "class_name": "", "grade_name": "",
            "major_name": "", "source": "",
        }
        if self.active_module != "unipus" or not self._unipus_credentials_present():
            return empty
        cache = self.unipus_cache if isinstance(self.unipus_cache, dict) else {}
        if not self._unipus_cache_matches_locked(cache):
            empty["loading"] = bool(self.unipus_loading or self.unipus_thread_active)
            return empty
        profile = cache.get("profile") if isinstance(cache.get("profile"), dict) else {}
        avatar_version = str(cache.get("avatar_version") or "")
        avatar_remote = str(cache.get("avatar_remote") or profile.get("avatar_remote") or "")
        avatar_url = avatar_remote
        if avatar_version:
            try:
                if UNIPUS_AVATAR_FILE.is_file():
                    avatar_url = f"/api/avatar?m=unipus&v={avatar_version}"
            except OSError:
                pass
        return {
            "ok": bool(cache.get("ok") and profile.get("name")),
            "loading": bool(self.unipus_loading or self.unipus_thread_active),
            "error": str(cache.get("error") or ""),
            "fetched_at": float(cache.get("fetched_at") or 0),
            "fetched_text": str(cache.get("fetched_text") or ""),
            "name": core.decode_umooc_text(profile.get("name") or ""),
            "avatar_url": avatar_url,
            "avatar_version": avatar_version,
            "avatar_remote": avatar_remote,
            "school": core.decode_umooc_text(profile.get("org_name") or ""),
            "class_name": "", "grade_name": "", "major_name": "",
            "source": "U校园学生主页" if cache.get("ok") else "",
        }

    def _unipus_courses_locked(self) -> list[dict]:
        cache = self.unipus_cache if isinstance(self.unipus_cache, dict) else {}
        if not cache.get("ok") or not self._unipus_cache_matches_locked(cache):
            return []
        courses = cache.get("courses") if isinstance(cache.get("courses"), list) else []
        return [dict(item) for item in courses if isinstance(item, dict) and item.get("id")]

    def _unipus_needs_refresh_locked(self) -> bool:
        if self.active_module != "unipus" or not self._unipus_credentials_present():
            return False
        if self.proc is not None or self._login_running() or self.unipus_thread_active:
            return False
        cache = self.unipus_cache if isinstance(self.unipus_cache, dict) else {}
        now = time.time()
        try:
            fetched_at = float(cache.get("fetched_at") or 0)
        except (TypeError, ValueError):
            fetched_at = 0.0
        if not self.unipus_loading:
            if (self._unipus_cache_matches_locked(cache) and cache.get("ok")
                    and now - fetched_at < self.UNIPUS_PROFILE_TTL):
                return False
            if (now - self.unipus_last_attempt < self.UNIPUS_PROFILE_RETRY
                    and self.unipus_last_sig == self._unipus_cred_signature()):
                return False
        return True

    def _start_unipus_refresh_locked(self) -> bool:
        if self.unipus_thread_active:
            return False
        if not self._unipus_credentials_present():
            return False
        if self.proc is not None or self._login_running():
            return False
        self.unipus_job_seq += 1
        job_id = self.unipus_job_seq
        self.unipus_loading = True
        self.unipus_last_attempt = time.time()
        self.unipus_last_sig = self._unipus_cred_signature()
        self.unipus_thread_active = True
        start_stamp = f"{time.strftime('%H:%M:%S')} 开始同步U校园账号…"
        self.unipus_logs.clear()
        self.unipus_logs.append(start_stamp)
        try:
            UNIPUS_SYNC_LOG_FILE.write_text(start_stamp + "\n", encoding="utf-8")
        except OSError:
            pass
        try:
            threading.Thread(target=self._unipus_worker, args=(job_id,), daemon=True,
                             name="unipus-profile-refresh").start()
        except Exception:
            self.unipus_thread_active = False
            self.unipus_loading = False
            self.unipus_logs.append(f"{time.strftime('%H:%M:%S')} 无法启动同步线程")
            return False
        return True

    def _reconcile_unipus_selected_locked(self, courses: list[dict], clear_missing: bool = True) -> None:
        if not self.unipus_selected_course or not courses:
            return
        selected = self.unipus_selected_course
        match = None
        for course in courses:
            if str(course.get("id") or "") == str(selected.get("id") or ""):
                match = course
                break
        if match is not None:
            if dict(match) != dict(selected):
                self.unipus_selected_course = dict(match)
                self._save_unipus_selected_course()
        elif clear_missing:
            self.unipus_selected_course = {}
            self._save_unipus_selected_course()

    def _unipus_worker(self, job_id: int) -> None:
        job_started = time.time()

        def _sink(message: str) -> None:
            self._unipus_log_line(job_id, message)

        try:
            import unipus_auto
            snapshot = unipus_auto.capture_unipus_snapshot(
                UNIPUS_PROFILE, UNIPUS_CREDENTIALS_FILE, log_sink=_sink)
            profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), dict) else {}
            courses = snapshot.get("courses") if isinstance(snapshot.get("courses"), list) else []
            avatar_version = ""
            avatar_mime = ""
            blob = snapshot.get("avatar_bytes") or b""
            if blob:
                mime = detect_image_mime(blob, str(snapshot.get("avatar_mime") or ""))
                if mime.startswith("image/"):
                    try:
                        tmp = UNIPUS_AVATAR_FILE.with_name(UNIPUS_AVATAR_FILE.name + ".tmp")
                        tmp.write_bytes(blob)
                        os.replace(tmp, UNIPUS_AVATAR_FILE)
                        avatar_version = hashlib.sha1(blob).hexdigest()[:12]
                        avatar_mime = mime
                    except OSError:
                        avatar_version = ""
                        avatar_mime = ""
            with self.lock:
                if job_id == self.unipus_job_seq:
                    prev = self.unipus_cache if isinstance(self.unipus_cache, dict) else {}
                    if not avatar_version:
                        try:
                            keep_old = (
                                bool(prev.get("avatar_version"))
                                and UNIPUS_AVATAR_FILE.is_file()
                                and str(prev.get("avatar_remote") or "") == str(profile.get("avatar_remote") or "")
                            )
                        except OSError:
                            keep_old = False
                        if keep_old:
                            avatar_version = str(prev.get("avatar_version") or "")
                            avatar_mime = str(prev.get("avatar_mime") or "")
                    cache = {
                        "ok": True,
                        "error": "",
                        "fetched_at": time.time(),
                        "fetched_text": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "cred_sig": self._unipus_cred_signature(),
                        "profile": profile,
                        "courses": courses,
                        "avatar_version": avatar_version,
                        "avatar_mime": avatar_mime,
                        "avatar_remote": str(profile.get("avatar_remote") or ""),
                    }
                    self.unipus_cache = cache
                    self.unipus_loading = False
                    try:
                        write_json_atomic(UNIPUS_PROFILE_CACHE_FILE, cache)
                    except OSError:
                        pass
                    self._reconcile_unipus_selected_locked(courses, clear_missing=True)
            self._unipus_log_line(
                job_id, f"同步完成：资料与 {len(courses)} 门课程已更新（用时 {time.time() - job_started:.1f}s）")
        except Exception as exc:
            message = str(exc).strip()[:160] or "同步失败"
            with self.lock:
                if job_id == self.unipus_job_seq:
                    prev = self.unipus_cache if isinstance(self.unipus_cache, dict) else {}
                    same_creds = bool(prev.get("ok")) and self._unipus_cache_matches_locked(prev)
                    if same_creds:
                        cache = dict(prev)
                        cache["error"] = message
                        cache["last_attempt_at"] = time.time()
                    else:
                        cache = {
                            "ok": False, "error": message, "fetched_at": 0.0,
                            "fetched_text": "", "cred_sig": self._unipus_cred_signature(),
                            "profile": {}, "courses": [], "avatar_version": "",
                            "avatar_mime": "", "avatar_remote": "",
                        }
                    self.unipus_cache = cache
                    self.unipus_loading = False
                    try:
                        write_json_atomic(UNIPUS_PROFILE_CACHE_FILE, cache)
                    except OSError:
                        pass
            self._unipus_log_line(job_id, f"同步失败：{message}")
        finally:
            with self.lock:
                self.unipus_thread_active = False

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
            login_qr = load_login_qr()
            if login_running and not login_qr:
                login_qr = {"state": "starting", "data_url": "",
                            "message": "正在静默获取登录二维码…"}
            login_error = ""
            if self.login_proc is not None and not login_running:
                code = self.login_proc.returncode
                if code not in (0, None) and not login:
                    login_error = self.login_logs[-1] if self.login_logs else "登录未完成"
                self.login_proc = None
            if self.active_module == "zjy":
                if login and not login_running and self._profile_needs_refresh_locked():
                    self._start_profile_refresh_locked()
                profile_state = self._profile_payload_locked(login)
                courses_state = self._profile_courses_locked() if login else []
                selected_state = {}
                if login and self.selected_course and courses_state:
                    selected_id = str(self.selected_course.get("id") or "")
                    if any(str(item.get("id") or "") == selected_id for item in courses_state):
                        selected_state = dict(self.selected_course)
            elif self.active_module == "unipus":
                if self._unipus_needs_refresh_locked():
                    self._start_unipus_refresh_locked()
                profile_state = self._unipus_profile_payload_locked()
                courses_state = self._unipus_courses_locked()
                selected_state = {}
                if self.unipus_selected_course and courses_state:
                    selected_id = str(self.unipus_selected_course.get("id") or "")
                    if any(str(item.get("id") or "") == selected_id for item in courses_state):
                        selected_state = dict(self.unipus_selected_course)
            else:
                if self._umooc_needs_refresh_locked():
                    self._start_umooc_refresh_locked()
                profile_state = self._umooc_profile_payload_locked()
                courses_state = self._umooc_courses_locked()
                selected_state = {}
                if self.umooc_selected_course and courses_state:
                    selected_id = str(self.umooc_selected_course.get("id") or "")
                    if any(str(item.get("id") or "") == selected_id for item in courses_state):
                        selected_state = dict(self.umooc_selected_course)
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
            umooc_credential = umooc_credential_state()
            unipus_credential = unipus_credential_state()
            credential_state = unipus_credential if self.active_module == "unipus" else umooc_credential
            running = self.proc is not None
            if running:
                status = "运行中"
            elif self.active_module in ("ulearning", "unipus"):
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
                "login_qr": login_qr,
                "login_error": login_error,
                "profile": profile_state,
                "courses": courses_state,
                "selected_course": selected_state,
                "credentials_saved": credential_state["saved"],
                "umooc_username": umooc_credential["username"],
                "unipus_username": unipus_credential["username"] if self.active_module == "unipus" else "",
                "credentials_path": credential_state["path"],
                "login_logs": list(self.login_logs)[-120:],
                "umooc_logs": list(self.umooc_logs)[-160:],
                "umooc_syncing": bool(self.umooc_loading or self.umooc_thread_active),
                "unipus_logs": list(self.unipus_logs)[-160:],
                "unipus_syncing": bool(self.unipus_loading or self.unipus_thread_active),
                "unipus_ai": unipus_ai_models_payload(),
                "unipus_tts": unipus_tts_payload(),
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
                "ai_presets": ai_model_presets_payload(),
                "ai_tts_presets": ai_tts_presets_payload(),
                "ai_default_prompt": AI_EXT_DEFAULT_PROMPT,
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
            if not result.get("ok"):
                return result
            # 账号密码变化后，旧同步任务作废并静默重新登录同步
            self.umooc_job_seq += 1
            self.umooc_loading = True
            self.umooc_last_attempt = 0.0
            self.umooc_last_sig = ""
            if self.active_module == "ulearning" and self.proc is None and not self._login_running():
                self._start_umooc_refresh_locked()
            return result

    def clear_umooc_account(self) -> dict:
        with self.lock:
            result = clear_umooc_credentials()
            self.umooc_job_seq += 1
            self.umooc_loading = False
            self.umooc_cache = {}
            self.umooc_selected_course = {}
            self.umooc_logs.clear()
            for path in (UMOOC_PROFILE_CACHE_FILE, UMOOC_SELECTED_COURSE_FILE, UMOOC_AVATAR_FILE,
                         UMOOC_SYNC_LOG_FILE):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            return result

    def save_unipus_account(self, username: str, password: str) -> dict:
        with self.lock:
            result = save_unipus_credentials(username, password)
            if not result.get("ok"):
                return result
            # 账号密码变化后，旧同步任务作废并静默重新登录同步
            self.unipus_job_seq += 1
            self.unipus_loading = True
            self.unipus_last_attempt = 0.0
            self.unipus_last_sig = ""
            if self.active_module == "unipus" and self.proc is None and not self._login_running():
                self._start_unipus_refresh_locked()
            return result

    def clear_unipus_account(self) -> dict:
        with self.lock:
            result = clear_unipus_credentials()
            self.unipus_job_seq += 1
            self.unipus_loading = False
            self.unipus_cache = {}
            self.unipus_selected_course = {}
            self.unipus_logs.clear()
            for path in (UNIPUS_PROFILE_CACHE_FILE, UNIPUS_SELECTED_COURSE_FILE, UNIPUS_AVATAR_FILE,
                         UNIPUS_SYNC_LOG_FILE):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            return result

    def select_unipus_ai_extension(self, ext_id: str) -> dict:
        return save_unipus_ai_extension(ext_id)

    def save_unipus_tts_config(self, data: dict) -> dict:
        return save_unipus_tts_config(data)

    def select_unipus_tts_extension(self, ext_id: str) -> dict:
        return select_unipus_tts_extension(ext_id)

    def desktop_colors(self) -> dict:
        return {"ok": True, "colors": desktop_colors_payload()}

    def login(self) -> dict:
        with self.lock:
            if self.active_module == "ulearning":
                return {"ok": False, "error": "优学院请直接在「账号」里保存账号密码，不需要登录窗口"}
            if self.active_module == "unipus":
                return {"ok": False, "error": "U校园请直接在「账号」里保存账号密码，不需要登录窗口"}
            if self.proc is not None:
                return {"ok": False, "error": "自动化浏览器正在运行，请先停止"}
            if self._login_running():
                return {"ok": False, "error": "扫码登录正在进行"}
            spec = module_spec(self.active_module)
            try:
                spec["login_log"].write_text("", encoding="utf-8")
            except OSError:
                pass
            self.login_logs.clear()
            self.login_pos = 0
            clear_login_qr()
            write_login_qr({"state": "starting", "message": "正在静默获取登录二维码…"})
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
                write_login_qr({"state": "error", "message": "无法启动登录助手"})
                return {"ok": False, "error": str(exc)}
            return {"ok": True}

    def cancel_login(self) -> dict:
        with self.lock:
            if self.login_proc is not None and self.login_proc.poll() is None:
                try:
                    kill_tree(self.login_proc.pid)
                except Exception:
                    pass
                try:
                    self.login_proc.wait(timeout=2)
                except Exception:
                    pass
            self.login_proc = None
            clear_login_qr()
            return {"ok": True}


    def select_course(self, course_id: str) -> dict:
        target_id = str(course_id or "").strip()
        if not target_id:
            return {"ok": False, "error": "请选择要学习的课程"}
        with self.lock:
            if self.active_module == "ulearning":
                if not self._umooc_credentials_present():
                    return {"ok": False, "error": "请先保存优学院账号密码"}
                courses = self._umooc_courses_locked()
                match = next((item for item in courses if str(item.get("id")) == target_id), None)
                if match is None:
                    return {"ok": False, "error": "课程尚未同步完成或已失效，请刷新课程后重试"}
                self.umooc_selected_course = dict(match)
                self._save_umooc_selected_course()
                return {"ok": True, "selected_course": dict(match)}
            if self.active_module == "unipus":
                if not self._unipus_credentials_present():
                    return {"ok": False, "error": "请先保存 U校园账号密码"}
                courses = self._unipus_courses_locked()
                match = next((item for item in courses if str(item.get("id")) == target_id), None)
                if match is None:
                    return {"ok": False, "error": "课程尚未同步完成或已失效，请刷新课程后重试"}
                self.unipus_selected_course = dict(match)
                self._save_unipus_selected_course()
                return {"ok": True, "selected_course": dict(match)}
            if self.active_module != "zjy":
                return {"ok": False, "error": "当前模块不是智慧职教"}
            if not self._login_info():
                return {"ok": False, "error": "请先完成智慧职教登录"}
            courses = self._profile_courses_locked()
            match = next((item for item in courses if str(item.get("id")) == target_id), None)
            if match is None:
                return {"ok": False, "error": "课程尚未同步完成或已失效，请刷新课程后重试"}
            self.selected_course = dict(match)
            self._save_selected_course()
            return {"ok": True, "selected_course": dict(match)}

    def refresh_profile(self) -> dict:
        with self.lock:
            if self.active_module == "ulearning":
                if not self._umooc_credentials_present():
                    return {"ok": False, "error": "请先保存优学院账号密码"}
                if self.proc is not None:
                    return {"ok": False, "error": "自动化浏览器正在运行，请先停止"}
                if self._login_running():
                    return {"ok": False, "error": "登录窗口正在运行，请稍候"}
                self.umooc_loading = True
                self.umooc_last_attempt = 0.0
                self.umooc_job_seq += 1
                self._start_umooc_refresh_locked()
                return {"ok": True, "loading": True}
            if self.active_module == "unipus":
                if not self._unipus_credentials_present():
                    return {"ok": False, "error": "请先保存 U校园账号密码"}
                if self.proc is not None:
                    return {"ok": False, "error": "自动化浏览器正在运行，请先停止"}
                if self._login_running():
                    return {"ok": False, "error": "登录窗口正在运行，请稍候"}
                self.unipus_loading = True
                self.unipus_last_attempt = 0.0
                self.unipus_job_seq += 1
                self._start_unipus_refresh_locked()
                return {"ok": True, "loading": True}
            if self.active_module != "zjy":
                return {"ok": False, "error": "当前模块不是智慧职教"}
            if not self._login_info():
                return {"ok": False, "error": "请先完成智慧职教登录"}
            if self.profile_loading:
                return {"ok": True, "loading": True}
            self.profile_last_attempt = 0.0
            self._start_profile_refresh_locked()
            return {"ok": True, "loading": True}

    def profile_avatar(self, module_id: str = "") -> Optional[tuple[bytes, str]]:
        module = module_id if module_id in ("zjy", "ulearning", "unipus") else self.active_module
        with self.lock:
            if module == "ulearning":
                cache = self.umooc_cache if isinstance(self.umooc_cache, dict) else {}
                avatar_file = UMOOC_AVATAR_FILE
            elif module == "unipus":
                cache = self.unipus_cache if isinstance(self.unipus_cache, dict) else {}
                avatar_file = UNIPUS_AVATAR_FILE
            else:
                cache = self.profile_cache if isinstance(self.profile_cache, dict) else {}
                avatar_file = PROFILE_AVATAR_FILE
            if not cache.get("avatar_version"):
                return None
            mime = str(cache.get("avatar_mime") or "image/png")
        try:
            data = avatar_file.read_bytes()
        except OSError:
            return None
        if not data:
            return None
        return data, mime

    def start(self) -> dict:
        with self.lock:
            if self.proc is not None:
                return {"ok": False, "error": "已经在运行"}
            if self._login_running():
                return {"ok": False, "error": "扫码登录还在进行"}
            spec = module_spec(self.active_module)
            is_umooc = self.active_module == "ulearning"
            is_unipus = self.active_module == "unipus"
            ai_info: dict = {}
            if is_umooc:
                creds = load_umooc_credentials()
                if not creds:
                    return {"ok": False, "error": "请先在「账号」里填写并保存优学院账号密码"}
                if self.umooc_thread_active or self.umooc_loading:
                    return {"ok": False, "error": "正在静默同步优学院个人中心与课程，请稍候再启动"}
                ai_info = unipus_ai_models_payload()
            elif is_unipus:
                creds = load_unipus_credentials()
                if not creds:
                    return {"ok": False, "error": "请先在「账号」里填写并保存 U校园账号密码"}
                if self.unipus_thread_active or self.unipus_loading:
                    return {"ok": False, "error": "正在静默同步 U校园资料与课程，请稍候再启动"}
                ai_info = unipus_ai_models_payload()
                if not ai_info.get("ready") or not ai_info.get("selected_id"):
                    return {"ok": False, "error": "请先在「扩展 → AI 扩展」配置答题模型（API 地址、API Key 和模型）"}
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
                    "--ai-extensions-dir", str(AI_EXTENSIONS_DIR),
                    "--ai-extension-id", str(ai_info.get("selected_id") or ""),
                    "--ai-web-profile-dir", str(DATA_DIR),
                ])
                selected = self.umooc_selected_course if isinstance(self.umooc_selected_course, dict) else {}
                courses_ready = self._umooc_courses_locked()
                selected_valid = bool(selected.get("name")) and any(
                    str(item.get("id") or "") == str(selected.get("id") or "")
                    for item in courses_ready
                )
                if selected_valid:
                    command.extend(["--selected-course", str(selected.get("name"))[:120]])
                    if selected.get("class_name"):
                        command.extend(["--selected-course-class", str(selected.get("class_name"))[:200]])
                    course_ref = selected.get("course_info_id") or selected.get("id")
                    if course_ref:
                        command.extend(["--selected-course-id", str(course_ref)[:120]])
            elif is_unipus:
                command.extend([
                    "--platform", "unipus",
                    "--credentials-file", str(UNIPUS_CREDENTIALS_FILE),
                    "--ai-extensions-dir", str(AI_EXTENSIONS_DIR),
                    "--ai-extension-id", str(ai_info.get("selected_id") or ""),
                    "--ai-web-profile-dir", str(DATA_DIR),
                    "--tts-config-file", str(UNIPUS_TTS_CONFIG_FILE),
                ])
                selected = self.unipus_selected_course if isinstance(self.unipus_selected_course, dict) else {}
                courses_ready = self._unipus_courses_locked()
                selected_valid = bool(selected.get("name")) and any(
                    str(item.get("id") or "") == str(selected.get("id") or "")
                    for item in courses_ready
                )
                if selected_valid:
                    command.extend(["--selected-course", str(selected.get("name"))[:120]])
                    if selected.get("class_name"):
                        command.extend(["--selected-course-class", str(selected.get("class_name"))[:200]])
                    if selected.get("id"):
                        command.extend(["--selected-course-id", str(selected.get("id"))[:120]])
            else:
                command.extend([
                    "--course-index-url", spec["course_index"],
                    "--session-cookies-file", str(LOGIN_COOKIES_FILE),
                ])
                for selector in spec["next_selectors"]:
                    command.extend(["--next-selector", selector])
                selected = self.selected_course if isinstance(self.selected_course, dict) else {}
                courses_ready = self._profile_courses_locked()
                selected_valid = bool(selected.get("name")) and any(
                    str(item.get("id") or "") == str(selected.get("id") or "")
                    for item in courses_ready
                )
                if selected_valid:
                    command.extend(["--selected-course", str(selected.get("name"))[:120]])
                    if selected.get("class_name"):
                        command.extend(["--selected-course-class", str(selected.get("class_name"))[:200]])
                    if selected.get("course_info_id"):
                        command.extend(["--selected-course-id", str(selected.get("course_info_id"))[:120]])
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

    def add_ai_extension(self, preset_id: str = "") -> dict:
        return create_ai_extension(preset_id)

    def save_ai_extension(self, data: dict) -> dict:
        return save_ai_extension(data)

    def remove_ai_extension(self, ext_id: str) -> dict:
        return remove_ai_extension(ext_id)

    def detect_ai_models(self, data: dict) -> dict:
        return detect_ai_key_models(data if isinstance(data, dict) else {})

    def open_web_ai_login(self, ext_id: str) -> dict:
        path = ai_extension_path(str(ext_id or "").strip())
        raw = read_json(path, {}) if path else {}
        extension = normalize_ai_extension(raw, path.stem if path else "") if isinstance(raw, dict) and raw else None
        if not extension:
            return {"ok": False, "error": "模型不存在，请先保存"}
        vendor = str(extension.get("vendor") or "")
        if extension.get("provider_type") != "web" or vendor not in AI_EXT_WEB_VENDORS:
            return {"ok": False, "error": "只有免费网页版模型需要网页版登录"}
        profile = DATA_DIR / f"browser-profile-ai-{vendor}"
        try:
            profile.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        command = self_command(
            "--web-ai-login",
            "--vendor", vendor,
            "--profile", str(profile),
        )
        try:
            self._spawn(command)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "message": "已打开网页版登录窗口，登录完成后请关闭浏览器窗口再启动答题"}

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
            clear_zone_identifier(zip_path)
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
            clear_zone_identifier(extract_root)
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
    Get-ChildItem -LiteralPath $Target -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object {
        try { Unblock-File -LiteralPath $_.FullName -ErrorAction SilentlyContinue } catch {}
    }
    Write-Log "unblock ok"
} catch {
    Write-Log ("unblock failed: " + $_.Exception.Message)
}
try {
    try { Unblock-File -LiteralPath $Exe -ErrorAction SilentlyContinue } catch {}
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
        cleared = clear_zone_identifier(app_dir())
        if cleared:
            log.info("已解除程序目录中 %d 个文件的 Windows 网络来源锁定标记", cleared)
    except Exception:
        pass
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
            if path == "/api/avatar":
                query = parse_qs(urlparse(self.path).query)
                module_id = (query.get("m") or [""])[0]
                payload = self.api_ref.profile_avatar(module_id)
                if not payload:
                    self.send_error(404)
                    return
                data, mime = payload
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, max-age=86400")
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
                "/api/select_course": lambda: self.api_ref.select_course(
                    str(data.get("id", ""))),
                "/api/refresh_profile": lambda: self.api_ref.refresh_profile(),
                "/api/save_umooc_account": lambda: self.api_ref.save_umooc_account(
                    str(data.get("username", "")), str(data.get("password", ""))),
                "/api/clear_umooc_account": lambda: self.api_ref.clear_umooc_account(),
                "/api/save_unipus_account": lambda: self.api_ref.save_unipus_account(
                    str(data.get("username", "")), str(data.get("password", ""))),
                "/api/clear_unipus_account": lambda: self.api_ref.clear_unipus_account(),
                "/api/select_unipus_ai_extension": lambda: self.api_ref.select_unipus_ai_extension(
                    str(data.get("id", ""))),
                "/api/save_unipus_tts_config": lambda: self.api_ref.save_unipus_tts_config(data),
                "/api/select_unipus_tts_extension": lambda: self.api_ref.select_unipus_tts_extension(
                    str(data.get("id", ""))),
                "/api/desktop_colors": lambda: self.api_ref.desktop_colors(),
                "/api/save_config": lambda: self.api_ref.save_config(data),
                "/api/save_rules": lambda: self.api_ref.save_zoom_rules(data.get("rules", [])),
                "/api/toggle_ext": lambda: self.api_ref.toggle_extension(
                    str(data.get("id", "")), str(data.get("module") or "zjy"),
                    bool(data.get("enabled", True))),
                "/api/ai_ext_status": lambda: self.api_ref.ai_extension_state(),
                "/api/ai_ext_activate": lambda: self.api_ref.activate_ai_extension(
                    str(data.get("key", ""))),
                "/api/ai_ext_open": lambda: self.api_ref.open_ai_extensions(),
                "/api/ai_ext_add": lambda: self.api_ref.add_ai_extension(
                    str(data.get("preset", ""))),
                "/api/ai_ext_save": lambda: self.api_ref.save_ai_extension(data),
                "/api/ai_ext_detect_models": lambda: self.api_ref.detect_ai_models(data),
                "/api/ai_ext_open_web_login": lambda: self.api_ref.open_web_ai_login(
                    str(data.get("id", ""))),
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
                "/api/cancel_login": lambda: self.api_ref.cancel_login(),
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
    if "--web-ai-call" in sys.argv:
        index = sys.argv.index("--web-ai-call")
        import unipus_auto
        return unipus_auto.web_ai_call_cli(sys.argv[index + 1:])
    if "--web-ai-login" in sys.argv:
        index = sys.argv.index("--web-ai-login")
        import unipus_auto
        return unipus_auto.web_ai_login_cli(sys.argv[index + 1:])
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







