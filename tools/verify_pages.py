# -*- coding: utf-8 -*-
"""公网验证：guitaryuu.github.io/yixi-demo 上的内容是否与本地演示包 D:\\译席演示 一致（tools/sync_pages.py 之后跑）。

- 页面、注册表、词库：取回来与本地逐字节比较（带防缓存参数）
- 每个讲次的音频：HEAD 请求，核对 Content-Length 与本地文件大小、Accept-Ranges: bytes
文件清单与 sync_pages.py 的发布清单同一套规则。取文件用 curl（这台机器上它访问 github.io 最稳）。
Pages 生效通常要 1~3 分钟：加 --wait N 就每 30 秒重查一次，最多等 N 分钟。

用法：python tools/verify_pages.py [--wait 6]
"""
import argparse
import json
import os
import subprocess
import sys
import time

BASE = "https://guitaryuu.github.io/yixi-demo/"
SRC = r"D:\译席演示"
RENAME = {"demo_player.html": "index.html"}                      # 与 sync_pages.py 一致
SKIP_FILES = {"启动演示.bat", "使用说明.txt", "range_server.py"}


def published():
    """(公网路径, 本地文件) 列表，与 sync_pages.py 要发布的文件相同。"""
    local = {}
    for name in os.listdir(SRC):
        fp = os.path.join(SRC, name)
        if os.path.isfile(fp) and name not in SKIP_FILES and not name.endswith(".json"):
            local[RENAME.get(name, name)] = fp
    data = json.loads(open(os.path.join(SRC, "demo_data.js"), encoding="utf-8").read()
                      [len("window.DEMO = "):].rstrip(";\r\n "))
    for t in data["talks"]:
        local[t["audio"]] = os.path.join(SRC, *t["audio"].split("/"))
    return data["talks"], local


def curl(args, timeout):
    """返回响应正文，失败返回 None。github.io 在这台机器上偶尔 TLS 握手失败（curl 退出码 35），所以重试 3 次。"""
    for i in range(3):
        r = subprocess.run(["curl", "-s", "--max-time", str(timeout), *args], capture_output=True)
        if r.returncode == 0:
            return r.stdout
        if i < 2:
            time.sleep(3)
    return None


def once(talks, local):
    """返回 [(说明, 是否一致)]。「取不到」（网络问题）和「不一致」（内容不同）分开报。"""
    out = []
    for path, fp in sorted(local.items()):
        size = os.path.getsize(fp)
        if path.startswith("audio/"):
            h = curl(["-I", BASE + path + "?t=%.0f" % time.time()], 40)
            headers = dict((k.strip().lower(), v.strip()) for k, _, v in
                           (l.partition(":") for l in (h or b"").decode("latin-1").splitlines() if ":" in l))
            ok = headers.get("content-length") == str(size) and "bytes" in headers.get("accept-ranges", "")
            why = "" if ok else ("取不到" if h is None else "公网 %s 字节、Accept-Ranges=%r"
                                 % (headers.get("content-length", "?"), headers.get("accept-ranges")))
            out.append(("音频 %-28s %d 字节、支持 Range%s" % (path, size, "" if ok else "  ← " + why), ok))
        else:
            got = curl(["-H", "Cache-Control: no-cache", BASE + path + "?nocache=%.3f" % time.time()], 120)
            if got is None:
                out.append(("%-33s 取不到（curl 失败，网络问题）" % path, False))
                continue
            with open(fp, "rb") as f:
                same = got == f.read()
            out.append(("%-33s %s（本地 %d 字节）"
                        % (path, "与本地逐字节一致" if same else "与本地不一致：公网 %d 字节" % len(got), size), same))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=float, default=0.0, help="没全部一致时每 30 秒重查，最多等这么多分钟")
    args = ap.parse_args()
    talks, local = published()
    deadline = time.time() + args.wait * 60
    while True:
        res = once(talks, local)
        for name, ok in res:
            print(("PASS  " if ok else "FAIL  ") + name)
        if all(ok for _, ok in res):
            print(f"公网全部生效：{len(talks)} 个讲次，{len(res)} 个文件")
            return
        if time.time() >= deadline:
            print("有未生效项（刚 sync 完的话等 1~3 分钟再跑，或加 --wait）")
            sys.exit(1)
        print("…%.0f 秒后重查\n" % 30)
        time.sleep(30)


if __name__ == "__main__":
    main()
