# -*- coding: utf-8 -*-
"""译席演示的本地服务器：和 python -m http.server 一样，但支持 HTTP Range 请求。

为什么要它：http.server 不支持 Range，浏览器拿到音频后"可拖动范围"是 0——58 分钟的整讲
只能从头播，没法把进度条拖到中段（几分钟的分段音频一下就缓冲完，所以以前没暴露）。
GitHub Pages 本身支持 Range，公网不受影响。

用法：python range_server.py [端口，默认 8020]     （在本文件夹里运行，主页 demo_player.html）
"""
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


class LimitedReader:
    """只放出前 limit 个字节的文件包装，供 copyfileobj 用。"""

    def __init__(self, f, limit):
        self.f, self.left = f, limit

    def read(self, n=-1):
        if self.left <= 0:
            return b""
        data = self.f.read(self.left if n is None or n < 0 else min(n, self.left))
        self.left -= len(data)
        return data


class RangeHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        # 页面和数据每次合并后都会变：让浏览器每次都回来核对（没变时回 304，不重传）
        self._revalidate = self.path.split("?")[0].endswith((".js", ".html"))
        path = self.translate_path(self.path)
        rng = self.headers.get("Range")
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip()) if rng else None
        if not m or os.path.isdir(path) or not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        start = int(m.group(1)) if m.group(1) else None
        end = int(m.group(2)) if m.group(2) else size - 1
        if start is None:                       # bytes=-N：只要末尾 N 个字节
            start, end = max(0, size - end), size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return None
        f = open(path, "rb")
        f.seek(start)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        return LimitedReader(f, end - start + 1)

    def end_headers(self):
        if getattr(self, "_revalidate", False):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        pass    # 上台时不往窗口里刷访问日志


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8020
    print(f"译席演示服务：http://127.0.0.1:{port}/demo_player.html  （关闭本窗口即停止）", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), RangeHandler).serve_forever()
