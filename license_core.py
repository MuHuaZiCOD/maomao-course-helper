#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 扩展密钥：程序内置的本地解密 / 校验核心。

与生成器 keygen_gui.py 成对使用：
    生成端：把载荷用内置密钥流加密、追加校验标签，输出 32 位 Base32 字符串；
    本模块：把密钥解回载荷并校验标签、类型和有效期（生成过程的逆运算）。

密钥结构（20 字节 = 32 个 Base32 字符，每 4 位一组用短横线分隔）：
    nonce(4) | cipher(10) | tag(6)
    payload(10) = version(2) | kind(1, 含一次性标记 0x10) | expiry(4, 秒级时间戳，永久为 0) | seed(4)
每枚密钥只能使用一次：程序激活时把密钥指纹写入本机已使用记录，重复使用会被拒绝。

说明：这是本地离线校验方案，密钥材料随程序一起分发，不依赖服务器。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import struct
import time
from pathlib import Path
from typing import Optional

# v2：所有生成的密钥都是一次性密钥（kind 字节最高位标记）
KEY_VERSION = 2
ONE_TIME_FLAG = 0x10
KIND_PERMANENT = "permanent"
KIND_TRIAL = "trial"
TRIAL_SECONDS = 86400
KIND_LABELS = {KIND_PERMANENT: "永久密钥", KIND_TRIAL: "试用密钥（1 天）"}

B32_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_B32_INDEX = {ch: index for index, ch in enumerate(B32_ALPHABET)}

# 内置密钥材料：两组字节异或得到实际密钥
_PART_A = bytes.fromhex("5a1c33e7b2049fd08c6e51aa73d24b9f41e8c2650fb739d4aa1e6c8042b7d95e")
_PART_B = bytes.fromhex("2f60d9a4e85317c2b0fd4a6e19c7825d3b94f0e1c6a85720d45e9b3fa071c268")


class LicenseError(Exception):
    """密钥无效（格式、标签或版本不对）。"""


class LicenseExpired(LicenseError):
    """试用密钥已过期。"""


class LicenseUsed(LicenseError):
    """一次性密钥已被使用过。"""


def _secret() -> bytes:
    return bytes(a ^ b for a, b in zip(_PART_A, _PART_B))


def _keystream(nonce: bytes, length: int) -> bytes:
    digest = hmac.new(_secret(), b"stream" + nonce, hashlib.sha256).digest()
    return digest[:length]


def _tag(nonce: bytes, cipher: bytes) -> bytes:
    digest = hmac.new(_secret(), b"tag" + nonce + cipher, hashlib.sha256).digest()
    return digest[:6]


def _b32_encode(data: bytes) -> str:
    bits = "".join(format(byte, "08b") for byte in data)
    out = []
    for index in range(0, len(bits), 5):
        out.append(B32_ALPHABET[int(bits[index:index + 5], 2)])
    return "".join(out)


def _b32_decode(text: str) -> bytes:
    bits = "".join(format(_B32_INDEX[ch], "05b") for ch in text)
    if len(bits) % 8:
        raise ValueError("长度不是整字节")
    return bytes(int(bits[index:index + 8], 2) for index in range(0, len(bits), 8))


def normalize_key(text: str) -> str:
    """去掉分隔符并做 Crockford 纠错映射（O→0，I/L→1）。"""
    cleaned = []
    for ch in str(text or "").strip().upper():
        if ch in "-_ ":
            continue
        if ch == "O":
            ch = "0"
        elif ch in ("I", "L"):
            ch = "1"
        cleaned.append(ch)
    return "".join(cleaned)


def generate_key(kind: str, now: Optional[float] = None,
                 seconds: Optional[int] = None) -> str:
    """生成密钥（供生成器调用）：加密载荷并附加标签。"""
    if kind not in (KIND_PERMANENT, KIND_TRIAL):
        raise ValueError("密钥类型只能是 permanent 或 trial")
    current = time.time() if now is None else float(now)
    if kind == KIND_TRIAL:
        lifetime = int(seconds) if seconds else TRIAL_SECONDS
        expiry = int(current) + lifetime
        if expiry > 0xFFFFFFFF:
            raise ValueError("有效期超出范围")
        kind_byte = 2 | ONE_TIME_FLAG
    else:
        expiry = 0
        kind_byte = 1 | ONE_TIME_FLAG
    nonce = os.urandom(4)
    seed = os.urandom(4)
    payload = bytes([KEY_VERSION, kind_byte]) + struct.pack(">I", expiry) + seed
    cipher = bytes(a ^ b for a, b in zip(payload, _keystream(nonce, len(payload))))
    blob = nonce + cipher + _tag(nonce, cipher)
    raw = _b32_encode(blob)
    return "-".join(raw[index:index + 4] for index in range(0, len(raw), 4))


def parse_key(key: str) -> dict:
    """把密钥解回载荷（不做有效期判断）。"""
    cleaned = normalize_key(key)
    if len(cleaned) != 32:
        raise LicenseError("密钥长度不正确")
    try:
        blob = _b32_decode(cleaned)
    except (KeyError, ValueError) as exc:
        raise LicenseError("密钥包含无法识别的字符") from exc
    if len(blob) != 20:
        raise LicenseError("密钥格式不正确")
    nonce, cipher, mac = blob[0:4], blob[4:14], blob[14:20]
    if not hmac.compare_digest(mac, _tag(nonce, cipher)):
        raise LicenseError("密钥校验失败")
    payload = bytes(a ^ b for a, b in zip(cipher, _keystream(nonce, len(cipher))))
    version, kind_byte = payload[0], payload[1]
    if version != KEY_VERSION:
        raise LicenseError("旧版密钥已停用，请使用新版一次性密钥")
    if not kind_byte & ONE_TIME_FLAG:
        raise LicenseError("仅支持一次性密钥")
    kind = {1: KIND_PERMANENT, 2: KIND_TRIAL}.get(kind_byte & 0x0F)
    if kind is None:
        raise LicenseError("密钥类型无法识别")
    expiry = struct.unpack(">I", payload[2:6])[0]
    return {
        "kind": kind,
        "expires_at": expiry,
        "seed": payload[6:10].hex(),
        "one_time": True,
    }


def verify_key(key: str, now: Optional[float] = None) -> dict:
    """解密并校验密钥；返回 kind / expires_at / remaining 秒（永久为 None）。"""
    info = parse_key(key)
    current = time.time() if now is None else float(now)
    if info["kind"] == KIND_TRIAL:
        if not info["expires_at"]:
            raise LicenseError("密钥缺少有效期")
        if current > info["expires_at"]:
            raise LicenseExpired("试用密钥已过期")
        remaining = max(0, int(info["expires_at"] - current))
    else:
        remaining = None
    info["remaining"] = remaining
    return info


def fingerprint(key: str) -> str:
    """密钥指纹（用于记录“已使用”，不保存密钥原文）。"""
    cleaned = normalize_key(key)
    return hashlib.sha256(("maomao-ai-key:" + cleaned).encode("utf-8")).hexdigest()[:24]


def _load_used(store: Path) -> list[str]:
    try:
        if store.is_file():
            raw = json.loads(store.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and isinstance(raw.get("used"), list):
                return [str(item) for item in raw["used"]]
    except Exception:
        pass
    return []


def consume_key(key: str, store_path, now: Optional[float] = None) -> dict:
    """校验并占用一枚一次性密钥：写入已使用记录，同一密钥不能再次使用。"""
    info = verify_key(key, now)
    store = Path(store_path)
    used = _load_used(store)
    code = fingerprint(key)
    if code in used:
        raise LicenseUsed("该密钥已被使用")
    used.append(code)
    try:
        store.parent.mkdir(parents=True, exist_ok=True)
        tmp = store.with_name(store.name + ".tmp")
        tmp.write_text(json.dumps({"used": used}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, store)
    except OSError as exc:
        raise LicenseError(f"无法写入密钥使用记录：{exc}") from exc
    info["fingerprint"] = code
    return info


def describe(info: dict) -> str:
    """给界面显示用的一句话描述。"""
    kind = info.get("kind")
    if kind == KIND_PERMANENT:
        return "永久密钥"
    remaining = info.get("remaining")
    if remaining is None:
        return "试用密钥"
    hours = max(1, (int(remaining) + 3599) // 3600)
    return f"试用密钥 · 剩余 {hours} 小时"


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="本地校验一枚 AI 扩展密钥")
    parser.add_argument("key")
    args = parser.parse_args()
    try:
        result = verify_key(args.key)
        print("有效：", describe(result), "|", result)
    except LicenseError as exc:
        print("无效：", exc)
        raise SystemExit(1)
