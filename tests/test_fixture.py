#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用本地模拟页面离线验证 zjy_auto_next.py 的完整流程。

模拟页面包含 4 个课件：视频 → 文档 → 文档 → 视频（最后一个）。
文档页内置 0/2、上一页、下一页的分页控件，用来验证：
  * 先自动翻到 2/2，再点「下一个课件」；
  * 最后一个视频要完整播放完才结束。
另外会再跑一次 lazy=1：页脚藏在长页面底部，必须滚动才会出现。
"""

from __future__ import annotations

import http.server
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_case(port: int, suffix: str, expect_scroll: bool, zoom: float) -> None:
    profile = tempfile.mkdtemp(prefix="zjy-test-profile-")
    url = f"http://127.0.0.1:{port}/fixture.html{suffix}"
    cmd = [
        sys.executable, str(ROOT / "zjy_auto_next.py"),
        "--url", url,
        "--headless",
        "--no-extension",
        "--finish-on-end",
        "--zoom", f"{zoom:g}",
        "--profile", profile,
        "--non-video-wait", "1",
        "--video-grace", "1",
        "--post-video-delay", "0.3",
        "--settle", "0.3",
        "--change-timeout", "8",
        "--progress-every", "5",
        "--log-file", "",
    ]

    print("运行：", " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd, cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180,
        )
    finally:
        shutil.rmtree(profile, ignore_errors=True)

    print(proc.stdout)
    if proc.stderr.strip():
        print("STDERR:", proc.stderr)

    assert proc.returncode == 0, f"脚本退出码 {proc.returncode}"
    assert "全部课件已处理完毕" in proc.stdout, "没有正常结束"
    assert proc.stdout.count("视频播放完毕") == 2, "视频结束检测次数不对"
    assert proc.stdout.count("非视频课件") == 2, "非视频课件检测次数不对"
    assert proc.stdout.count("文档翻页结束") == 2, "文档没有翻到最后一页"
    assert "最后一个视频课件" in proc.stdout, "最后一个视频没有播放完就结束了"
    if expect_scroll:
        assert "滚动后找到「下一个课件" in proc.stdout, "没有走滚动查找逻辑"


def main() -> int:
    port = free_port()
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(TESTS))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    try:
        print("=== 普通页面（33% 缩放） ===")
        run_case(port, "", expect_scroll=False, zoom=0.33)
        print("=== 需要滚动才能看到页脚（100% 缩放） ===")
        run_case(port, "?lazy=1", expect_scroll=True, zoom=1.0)
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
