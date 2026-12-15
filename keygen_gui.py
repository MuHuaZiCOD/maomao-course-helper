#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 扩展密钥生成器（图形化 · 一次性密钥）。

    python keygen_gui.py                      # 打开图形界面
    python keygen_gui.py --cli --kind trial   # 命令行直接输出一枚试用密钥
    python keygen_gui.py --cli --kind permanent --count 3

生成的每一枚密钥都是一次性密钥（v2）：激活一次后即被程序记录并拒绝重用。
密钥由 license_core.generate_key 加密生成，程序内的 license_core.consume_key
负责反向解密校验并占用。本文件只用于生成密钥，不随程序打包。
"""

from __future__ import annotations

import argparse
import sys
import time

import license_core

BG = "#f4f5f7"
CARD = "#ffffff"
INK = "#17191e"
INK_2 = "#3d434c"
MUTED = "#6b727c"
LINE = "#dfe2e8"
ACCENT = "#2f5fe0"
ACCENT_TEXT = "#ffffff"
SOFT = "#eaeffc"


def format_expiry(expires_at: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(expires_at))


def cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="生成猫猫网课助手 AI 扩展密钥")
    parser.add_argument("--kind", choices=[license_core.KIND_PERMANENT, license_core.KIND_TRIAL],
                        default=license_core.KIND_TRIAL)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--days", type=float, default=None, help="试用天数，默认 1 天")
    parser.add_argument("--verify", metavar="KEY", default=None, help="校验一枚密钥")
    args = parser.parse_args(argv)

    if args.verify:
        try:
            info = license_core.verify_key(args.verify)
        except license_core.LicenseError as exc:
            print(f"无效：{exc}")
            return 1
        print(f"有效：{license_core.describe(info)} | {info}")
        return 0

    seconds = int(args.days * 86400) if args.days else None
    count = max(1, min(50, int(args.count)))
    for _ in range(count):
        key = license_core.generate_key(args.kind, seconds=seconds)
        note = "永久有效" if args.kind == license_core.KIND_PERMANENT else (
            "有效期至 " + format_expiry(license_core.parse_key(key)["expires_at"]))
        print(f"{key}    # {license_core.KIND_LABELS[args.kind]} · {note} · 一次性，使用后失效")
    return 0


def run_gui() -> int:
    import tkinter as tk
    from tkinter import font as tkfont

    root = tk.Tk()
    root.title("猫猫网课助手 · 密钥生成器")
    root.configure(bg=BG)
    root.resizable(False, False)

    ui_font = tkfont.Font(family="Microsoft YaHei UI", size=10)
    title_font = tkfont.Font(family="Microsoft YaHei UI", size=14, weight="bold")
    mono_font = tkfont.Font(family="Consolas", size=11)

    wrap = tk.Frame(root, bg=BG, padx=24, pady=20)
    wrap.pack(fill="both", expand=True)

    tk.Label(wrap, text="密钥生成器", bg=BG, fg=INK, font=title_font, anchor="w").pack(fill="x")
    tk.Label(wrap, text="猫猫网课助手 · AI 扩展授权密钥（一次性 · 离线生成）", bg=BG, fg=MUTED,
             font=ui_font, anchor="w").pack(fill="x", pady=(0, 16))

    card = tk.Frame(wrap, bg=CARD, highlightbackground=LINE, highlightthickness=1, padx=18, pady=16)
    card.pack(fill="x")

    tk.Label(card, text="密钥类型", bg=CARD, fg=INK_2, font=ui_font, anchor="w").pack(fill="x")

    labels = {
        license_core.KIND_PERMANENT: "永久密钥（一次性）",
        license_core.KIND_TRIAL: "试用密钥（1 天 · 一次性）",
    }
    choice = tk.StringVar(value=license_core.KIND_TRIAL)
    row = tk.Frame(card, bg=CARD)
    row.pack(fill="x", pady=(10, 14))
    choice_buttons: dict[str, tk.Button] = {}

    def paint_choice() -> None:
        for value, button in choice_buttons.items():
            active = choice.get() == value
            button.configure(
                bg=SOFT if active else CARD,
                fg=ACCENT if active else INK_2,
                activebackground=SOFT if active else BG,
                activeforeground=ACCENT if active else INK_2,
                highlightbackground=ACCENT if active else LINE,
                text=("● " if active else "○ ") + labels[value],
            )

    def pick(value: str) -> None:
        choice.set(value)
        paint_choice()

    for value in (license_core.KIND_PERMANENT, license_core.KIND_TRIAL):
        button = tk.Button(row, command=lambda v=value: pick(v), font=ui_font,
                           padx=16, pady=8, relief="flat", bd=0, highlightthickness=1,
                           cursor="hand2")
        button.pack(side="left", padx=(0, 10))
        choice_buttons[value] = button
    paint_choice()

    entry_var = tk.StringVar()
    status_var = tk.StringVar(value="选择类型后点击「生成密钥」。")

    def generate() -> None:
        key = license_core.generate_key(choice.get())
        entry_var.set(key)
        entry.configure(state="normal")
        entry.icursor(0)
        entry.configure(state="readonly")
        info = license_core.parse_key(key)
        if info["kind"] == license_core.KIND_PERMANENT:
            status_var.set("已生成永久一次性密钥，使用后失效。")
        else:
            status_var.set(f"已生成试用一次性密钥，有效期至 {format_expiry(info['expires_at'])}，使用后失效。")

    def copy_key() -> None:
        key = entry_var.get().strip()
        if not key:
            status_var.set("还没有生成密钥。")
            return
        root.clipboard_clear()
        root.clipboard_append(key)
        root.update()
        status_var.set("已复制到剪贴板。")

    def verify_current() -> None:
        key = entry_var.get().strip()
        if not key:
            status_var.set("还没有生成密钥。")
            return
        try:
            info = license_core.verify_key(key)
        except license_core.LicenseError as exc:
            status_var.set(f"校验失败：{exc}")
            return
        status_var.set(f"校验通过：{license_core.describe(info)}")

    action_row = tk.Frame(card, bg=CARD)
    action_row.pack(fill="x")
    tk.Button(action_row, text="生成密钥", command=generate, bg=ACCENT, fg=ACCENT_TEXT,
              activebackground="#244fc4", activeforeground=ACCENT_TEXT, relief="flat",
              bd=0, padx=18, pady=8, font=ui_font, cursor="hand2").pack(side="left")
    tk.Button(action_row, text="校验当前密钥", command=verify_current, bg=CARD, fg=INK_2,
              activebackground=BG, relief="flat", bd=0, highlightthickness=1,
              highlightbackground=LINE, padx=14, pady=8, font=ui_font,
              cursor="hand2").pack(side="left", padx=(10, 0))

    output_card = tk.Frame(wrap, bg=CARD, highlightbackground=LINE, highlightthickness=1,
                           padx=18, pady=16)
    output_card.pack(fill="x", pady=(14, 0))
    tk.Label(output_card, text="生成结果", bg=CARD, fg=INK_2, font=ui_font, anchor="w").pack(fill="x")
    out_row = tk.Frame(output_card, bg=CARD)
    out_row.pack(fill="x", pady=(10, 0))
    entry = tk.Entry(out_row, textvariable=entry_var, font=mono_font, bg=BG, fg=INK,
                     width=38, relief="flat", highlightthickness=1,
                     highlightbackground=LINE, highlightcolor=ACCENT)
    entry.configure(state="readonly", readonlybackground=BG)
    entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 10))
    tk.Button(out_row, text="复制", command=copy_key, bg=CARD, fg=INK_2, activebackground=BG,
              relief="flat", bd=0, highlightthickness=1, highlightbackground=LINE,
              padx=16, pady=8, font=ui_font, cursor="hand2").pack(side="left")

    tk.Label(wrap, textvariable=status_var, bg=BG, fg=MUTED, font=ui_font,
             anchor="w", wraplength=440, justify="left").pack(fill="x", pady=(14, 0))

    # 按内容所需尺寸定窗口大小，避免高 DPI 下被裁切
    root.update_idletasks()
    width = max(500, root.winfo_reqwidth())
    height = root.winfo_reqheight()
    root.geometry(f"{width}x{height}")
    root.minsize(width, height)
    root.mainloop()
    return 0


def main() -> int:
    # 打包成窗口程序（--windowed）后没有控制台，命令行模式直接跳过输出
    if "--cli" in sys.argv or any(item in ("-h", "--help") for item in sys.argv[1:]):
        if sys.stdout is None:
            return 2
        argv = [item for item in sys.argv[1:] if item != "--cli"]
        return cli(argv)
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
