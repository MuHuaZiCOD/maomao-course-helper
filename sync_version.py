#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版本号同步 / 校验：唯一来源是 gui_app.py 的 APP_VERSION。

    python sync_version.py                 # 校验（不一致时退出码 1）
    python sync_version.py --write         # 按 APP_VERSION 改写所有位置
    python sync_version.py --set 2.3.0     # 先改 APP_VERSION，再同步全部
    python sync_version.py --print-version

build_portable.ps1 会先跑一次校验，避免旧版 WebUI 被打进新包。
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GUI_APP = ROOT / "gui_app.py"
BUILD_SCRIPT = ROOT / "build_portable.ps1"
NEWLINE = chr(10)
BOM = bytes([0xEF, 0xBB, 0xBF])

VERSION_ASSIGN = re.compile(r'^(APP_VERSION = ")([0-9][0-9.]*)(")', re.MULTILINE)
VERSION_FORMAT = re.compile(r"^[0-9]+[.][0-9]+[.][0-9]+$")


@dataclass(frozen=True)
class Rule:
    label: str
    pattern: str
    expected: int = 1


@dataclass(frozen=True)
class Target:
    name: str
    path: Path
    rules: tuple[Rule, ...]


def read_text(path: Path) -> tuple[str, bool]:
    raw = path.read_bytes()
    if raw[:3] == BOM:
        return raw[3:].decode("utf-8"), True
    return raw.decode("utf-8"), False


def write_text(path: Path, text: str, bom: bool) -> None:
    data = text.encode("utf-8")
    path.write_bytes(BOM + data if bom else data)


def default_targets() -> list[Target]:
    return [
        Target("webui/index.html", ROOT / "webui" / "index.html", (
            Rule("顶栏版本",
                 r'(?P<pre><span id="version">)(?P<ver>v?[0-9][0-9.]*)(?P<post></span>)'),
            Rule("设置菜单版本",
                 r'(?P<pre><span id="settingsVersion">)(?P<ver>v?[0-9][0-9.]*)(?P<post></span>)'),
            Rule("关于窗口版本",
                 r'(?P<pre><div class="about-version" id="aboutVersion">)(?P<ver>v?[0-9][0-9.]*)(?P<post></div>)'),
            Rule("关于窗口程序版本",
                 r'(?P<pre><strong id="aboutProgramVersion">)(?P<ver>v?[0-9][0-9.]*)(?P<post></strong>)'),
            Rule("免责声明版本",
                 r'(?P<pre><span class="disclaimer-version">猫猫网课助手 v)(?P<ver>[0-9][0-9.]*)(?P<post></span>)'),
        )),
        Target("webui/app.js", ROOT / "webui" / "app.js", (
            Rule("前端兜底版本",
                 r'(?P<pre>state[.]version [|][|] ")(?P<ver>[0-9][0-9.]*)(?P<post>")',
                 expected=4),
        )),
        Target("README.md", ROOT / "README.md", (
            Rule("README 标题",
                 r'^(?P<pre>(?:# |<h1 align="center">)猫猫网课助手 v)(?P<ver>[0-9][0-9.]*)'),
            Rule("README 下载包名",
                 r'(?P<pre>MaoMaoHelper-v)(?P<ver>[0-9][0-9.]*)(?P<post>-win64[.]zip)'),
        )),
        Target("使用说明.txt", ROOT / "使用说明.txt", (
            Rule("使用说明标题",
                 r'^(?P<pre>猫猫网课助手 v)(?P<ver>[0-9][0-9.]*)(?P<post>（便携版）)'),
        )),
    ]


def apply_rules(text: str, rules: tuple[Rule, ...], version: str):
    issues: list[str] = []
    changes: list[tuple[int, str, str, str]] = []
    for rule in rules:
        matches = list(re.finditer(rule.pattern, text, re.MULTILINE))
        if len(matches) != rule.expected:
            issues.append(f"{rule.label}：期望 {rule.expected} 处，实际 {len(matches)} 处")
        for match in reversed(matches):
            old = match.group("ver")
            new = ("v" if old.startswith("v") else "") + version
            if old == new:
                continue
            line = text.count(NEWLINE, 0, match.start("ver")) + 1
            changes.append((line, rule.label, old, new))
            text = text[:match.start("ver")] + new + text[match.end("ver"):]
    return text, issues, changes[::-1]


def current_version() -> str:
    text, _ = read_text(GUI_APP)
    match = VERSION_ASSIGN.search(text)
    if not match:
        raise SystemExit("gui_app.py 中找不到 APP_VERSION")
    return match.group(2)


def set_version(version: str) -> None:
    text, bom = read_text(GUI_APP)
    text, count = VERSION_ASSIGN.subn(
        lambda m: m.group(1) + version + m.group(3), text, count=1)
    if count != 1:
        raise SystemExit("gui_app.py 中 APP_VERSION 写入失败")
    write_text(GUI_APP, text, bom)


def build_script_issues() -> list[str]:
    if not BUILD_SCRIPT.exists():
        return ["build_portable.ps1 不存在"]
    text, _ = read_text(BUILD_SCRIPT)
    issues: list[str] = []
    if re.search(r"猫猫网课助手-v[0-9][0-9.]*-win64[.]zip", text):
        issues.append("build_portable.ps1：仍写死 zip 版本号，应改为 v$version")
    if "sync_version.py" not in text:
        issues.append("build_portable.ps1：缺少 sync_version.py 版本校验")
    if "$version" not in text:
        issues.append("build_portable.ps1：没有读取 $version")
    if "MaoMaoHelper-v$version-win64.zip" not in text:
        issues.append("build_portable.ps1：zip 名应与发布资产一致（MaoMaoHelper-v$version-win64.zip）")
    return issues


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="同步 / 校验猫猫网课助手的版本号")
    parser.add_argument("--write", action="store_true", help="按 APP_VERSION 改写所有位置")
    parser.add_argument("--set", metavar="X.Y.Z", help="先更新 gui_app.py 的 APP_VERSION，再同步")
    parser.add_argument("--check", action="store_true", help="只校验（默认行为）")
    parser.add_argument("--print-version", action="store_true", help="只输出当前版本号")
    args = parser.parse_args(argv)

    if args.print_version:
        print(current_version())
        return 0

    if args.set:
        if not VERSION_FORMAT.match(args.set):
            print(f"版本号格式应为 X.Y.Z：{args.set}", file=sys.stderr)
            return 2
        set_version(args.set)

    version = current_version()
    writing = args.write or bool(args.set)
    print(f"版本来源 gui_app.py: {version}")

    targets = default_targets()
    if writing:
        print("写入模式：统一以下位置")
        for target in targets:
            if not target.path.exists():
                print(f"[NG] {target.name}：文件不存在")
                continue
            text, bom = read_text(target.path)
            new_text, issues, changes = apply_rules(text, target.rules, version)
            for line, label, old, new in changes:
                print(f"     {target.name}:{line} {label}: {old} -> {new}")
            for issue in issues:
                print(f"[NG] {target.name}：{issue}")
            if new_text != text:
                write_text(target.path, new_text, bom)
                print(f"[OK] {target.name}：已写入")
        if args.set:
            print(f"[OK] gui_app.py：APP_VERSION = {version}")

    print("校验：")
    problems = 0
    for target in targets:
        if not target.path.exists():
            print(f"[NG] {target.name}：文件不存在")
            problems += 1
            continue
        text, _ = read_text(target.path)
        _, issues, changes = apply_rules(text, target.rules, version)
        if issues:
            for issue in issues:
                print(f"[NG] {target.name}：{issue}")
            problems += len(issues)
        elif changes:
            for line, label, old, new in changes:
                print(f"[NG] {target.name}:{line} {label}：{old} != {new}")
            problems += len(changes)
        else:
            print(f"[OK] {target.name}")

    for issue in build_script_issues():
        print(f"[NG] {issue}")
        problems += 1

    if problems:
        hint = "" if writing else "，可运行 python sync_version.py --write 修正"
        print(f"结果：{problems} 处不一致{hint}")
        return 1
    print("结果：版本号一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
