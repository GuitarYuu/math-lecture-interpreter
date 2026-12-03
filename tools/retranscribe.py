# -*- coding: utf-8 -*-
"""等 GPU 空出来后，把指定的讲次重新转写（只转写，--asr-only）。

用于转写规则改了之后重做：例如幻觉过滤放宽（2026-12-03：K-理论被旧规则误丢 8 句真话）。
同一时刻只能有一个 large-v3 在显卡上（两个会超 8GB），所以先等别的转写结束。
必须在队列的主线程到达这一讲之前跑完——转写只动 segs.json，主线程到了会直接用。

用法：python tools/retranscribe.py BV1yt8161Eac BV1XW4y1h78A
      加 --detach 脱机启动（长任务建议这样，不随 ZCode 会话被杀）。
之后要在队列里生效：这一讲若已出 demo_data.js，删掉它和 progress.json 让主线程/手动重跑 GLM 阶段。
"""
import argparse
import glob
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from detach import detach  # noqa: E402
from lectures import LECTURES  # noqa: E402
import preprocess_full as pf  # noqa: E402

ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def outdir(bv):
    return os.path.join(ROOT, "demo_stage_full", bv)


def someone_transcribing():
    """有活的转写进程（asr.lock 的持有者还在）就返回它所在的讲次目录。"""
    for lock in glob.glob(os.path.join(ROOT, "demo_stage_full", "*", "asr.lock")):
        try:
            holder = int(open(lock).read().strip())
        except (OSError, ValueError):
            holder = None
        if holder and pf.holder_transcribing(holder):
            return os.path.dirname(lock)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bvs", nargs="+")
    ap.add_argument("--detach", action="store_true", help="脱机启动")
    args = ap.parse_args()
    jobs = [x for x in LECTURES if x[0] in args.bvs]
    missing = set(args.bvs) - {x[0] for x in jobs}
    if missing:
        sys.exit(f"lectures.py 里没有这些讲次：{sorted(missing)}")
    if args.detach:
        pid, parent = detach([sys.executable, "-u", os.path.abspath(__file__), *args.bvs], cwd=ROOT)
        print(f"重转写已脱机启动（中转进程 PID {pid}，父进程 {parent}）：{' '.join(args.bvs)}")
        return

    # GPU 线程在一讲结束后一两秒内就会开下一讲，所以要求连续两次检查（隔 20 秒）都确认没人在转写，
    # 不能一看没锁就上——否则两个 large-v3 同时挤进显卡。
    quiet = 0
    while quiet < 2:
        who = someone_transcribing()
        quiet = 0 if who else quiet + 1
        if quiet < 2:
            print(f"[retranscribe] {who or '可能马上有新的转写'} —— 等 GPU 空出来…", flush=True)
            time.sleep(20)
    for bv, lect, series in jobs:
        d = outdir(bv)
        if os.path.exists(os.path.join(d, "demo_data.js")):
            print(f"[retranscribe] {bv} 已出 demo_data.js，跳过（重转会让它的译文、解说过期，需人工决定）", flush=True)
            continue
        for name in ("segs.json", "dropped_hallucinations.json", "asr.lock"):
            try:
                os.remove(os.path.join(d, name))
            except OSError:
                pass
        print(f"[retranscribe] 重新转写 {bv} {lect}", flush=True)
        with open(os.path.join(ROOT, "results", f"full_{bv}.log"), "a", encoding="utf-8") as f:
            subprocess.run([sys.executable, "-u", os.path.join(ROOT, "preprocess_full.py"),
                            "--bv", bv, "--lect", lect, "--series", series, "--asr-only"],
                           cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=ENV)
        segs = pf.load_json(os.path.join(d, "segs.json"), [])
        dropped = pf.load_json(os.path.join(d, "dropped_hallucinations.json"), [])
        print(f"[retranscribe] {bv} 完成：{len(segs)} 段，丢弃 {len(dropped)} 段 {dropped}", flush=True)
    print("[retranscribe] all done", flush=True)


if __name__ == "__main__":
    main()
