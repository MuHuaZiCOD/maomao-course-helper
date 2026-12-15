#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Logo 图片转换成多尺寸 app.ico（纯标准库，不依赖 Pillow）。

    python icon_tool.py                       # logo.png -> app.ico
    python icon_tool.py --source a.png --target b.ico
    python icon_tool.py --sizes 16,32,256

支持 8 位深、非隔行的 PNG（灰度 / RGB / 调色板 / 灰度+透明 / RGBA）。
其它格式（SVG、JPG、16 位 PNG）会抛出 ValueError，由调用方回退到现有图标。
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCE = ROOT / "webui" / "assets" / "logo.png"
DEFAULT_TARGET = ROOT / "webui" / "assets" / "app.ico"
DEFAULT_SIZES = (16, 24, 32, 48, 64, 128, 256)
PNG_SIGNATURE = bytes((0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A))
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png(data: bytes) -> tuple[int, int, bytearray]:
    """解码 PNG，返回 (宽, 高, RGBA 字节)。"""
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError("不是 PNG 文件")
    pos = len(PNG_SIGNATURE)
    width = height = 0
    depth = color_type = interlace = 0
    palette = b""
    transparency = b""
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        chunk_type = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"IHDR":
            (width, height, depth, color_type,
             _compression, _filter, interlace) = struct.unpack(">IIBBBBB", chunk)
        elif chunk_type == b"PLTE":
            palette = chunk
        elif chunk_type == b"tRNS":
            transparency = chunk
        elif chunk_type == b"IDAT":
            idat += chunk
        elif chunk_type == b"IEND":
            break
    if not width or not height:
        raise ValueError("PNG 缺少 IHDR")
    if depth != 8 or interlace != 0:
        raise ValueError(f"只支持 8 位非隔行 PNG（当前 {depth} 位 / 隔行 {interlace}）")
    channels = CHANNELS.get(color_type)
    if channels is None:
        raise ValueError(f"不支持的 PNG 颜色类型：{color_type}")
    if color_type == 3 and not palette:
        raise ValueError("调色板 PNG 缺少 PLTE")

    alpha_table = [255] * 256
    if color_type == 3 and transparency:
        for index, value in enumerate(transparency):
            if index < 256:
                alpha_table[index] = value

    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise ValueError(f"PNG 数据损坏：{exc}") from exc

    stride = width * channels
    if len(raw) < (stride + 1) * height:
        raise ValueError("PNG 数据长度不足")
    pixels = bytearray(height * stride)
    previous = bytearray(stride)
    offset = 0
    for row in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset:offset + stride])
        offset += stride
        if filter_type == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                upper = previous[i]
                corner = previous[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, upper, corner)) & 0xFF
        elif filter_type != 0:
            raise ValueError(f"PNG 过滤类型不支持：{filter_type}")
        pixels[row * stride:(row + 1) * stride] = line
        previous = line

    rgba = bytearray(width * height * 4)
    if color_type == 6:
        rgba[:] = pixels
    elif color_type == 2:
        for i in range(width * height):
            src = i * 3
            dst = i * 4
            rgba[dst] = pixels[src]
            rgba[dst + 1] = pixels[src + 1]
            rgba[dst + 2] = pixels[src + 2]
            rgba[dst + 3] = 255
    elif color_type == 0:
        for i in range(width * height):
            value = pixels[i]
            dst = i * 4
            rgba[dst] = value
            rgba[dst + 1] = value
            rgba[dst + 2] = value
            rgba[dst + 3] = 255
    elif color_type == 4:
        for i in range(width * height):
            src = i * 2
            dst = i * 4
            value = pixels[src]
            rgba[dst] = value
            rgba[dst + 1] = value
            rgba[dst + 2] = value
            rgba[dst + 3] = pixels[src + 1]
    else:  # 调色板
        for i in range(width * height):
            index = pixels[i]
            src = index * 3
            dst = i * 4
            rgba[dst] = palette[src]
            rgba[dst + 1] = palette[src + 1] if src + 1 < len(palette) else 0
            rgba[dst + 2] = palette[src + 2] if src + 2 < len(palette) else 0
            rgba[dst + 3] = alpha_table[index]
    return width, height, rgba


def resize_rgba(src: bytearray, sw: int, sh: int, dw: int, dh: int) -> bytearray:
    """面积平均缩放（按 alpha 预乘），缩小时边缘不发黑。"""
    dst = bytearray(dw * dh * 4)
    if sw == dw and sh == dh:
        dst[:] = src
        return dst
    x_ratio = sw / dw
    y_ratio = sh / dh
    for dy in range(dh):
        y0 = int(dy * y_ratio)
        y1 = max(y0 + 1, int((dy + 1) * y_ratio + 0.5))
        y1 = min(y1, sh)
        for dx in range(dw):
            x0 = int(dx * x_ratio)
            x1 = max(x0 + 1, int((dx + 1) * x_ratio + 0.5))
            x1 = min(x1, sw)
            red = green = blue = alpha = 0
            count = 0
            for y in range(y0, y1):
                base = (y * sw) * 4
                for x in range(x0, x1):
                    index = base + x * 4
                    a = src[index + 3]
                    red += src[index] * a
                    green += src[index + 1] * a
                    blue += src[index + 2] * a
                    alpha += a
                    count += 1
            out = (dy * dw + dx) * 4
            if alpha > 0:
                dst[out] = min(255, int(red / alpha + 0.5))
                dst[out + 1] = min(255, int(green / alpha + 0.5))
                dst[out + 2] = min(255, int(blue / alpha + 0.5))
                dst[out + 3] = min(255, int(alpha / max(count, 1) + 0.5))
    return dst


def encode_png(rgba: bytes, width: int, height: int) -> bytes:
    raw = bytearray()
    stride = width * 4
    for row in range(height):
        raw.append(0)
        raw += rgba[row * stride:(row + 1) * stride]

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (PNG_SIGNATURE + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def build_ico(source: Path, target: Path, sizes=DEFAULT_SIZES) -> list[int]:
    width, height, rgba = decode_png(Path(source).read_bytes())
    frames: list[tuple[int, bytes]] = []
    for size in sizes:
        small = resize_rgba(rgba, width, height, size, size)
        frames.append((size, encode_png(small, size, size)))
    header = struct.pack("<HHH", 0, 1, len(frames))
    entries = b""
    payload = b""
    offset = 6 + 16 * len(frames)
    for size, png in frames:
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        payload += png
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(target).with_suffix(".ico.tmp")
    tmp.write_bytes(header + entries + payload)
    tmp.replace(target)
    return [size for size, _ in frames]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="把 Logo 图片转换成多尺寸 app.ico")
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--target", default=str(DEFAULT_TARGET))
    parser.add_argument("--sizes", default=",".join(str(s) for s in DEFAULT_SIZES))
    args = parser.parse_args(argv)
    try:
        sizes = [int(piece) for piece in str(args.sizes).split(",") if piece.strip()]
    except ValueError:
        print("尺寸格式应为 16,32,48", file=sys.stderr)
        return 2
    try:
        used = build_ico(Path(args.source), Path(args.target), sizes)
    except Exception as exc:
        print(f"生成图标失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"已用 {args.source} 生成 {args.target}：{', '.join(str(s) for s in used)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
