# -*- coding: utf-8 -*-
"""整讲批量队列（无人值守，脱机后台跑）：5 讲逐讲过 GLM 阶段，GPU 预转写线程先行。

主线程：L3 → L10 → K-theory → InfCat L1 → Chromatic L9，逐讲跑 preprocess_full.py。
        已有 segs.json 就直接进 GLM 阶段；进度每批落盘，进程挂了就从断点续跑，一讲最多 6 次。
GPU 线程：对还没转写的讲依次跑 preprocess_full.py --asr-only（只转写落盘）。它比主线程快
        得多（一讲十来分钟，而 GLM 阶段一个多小时），主线程到达某一讲时转写基本已就绪；
        万一没好，preprocess_full.py 看到 asr.lock 会等它，不会两份任务抢显存。
每讲完成：merge_full.py 合并注册表 → sync_pages.py 上线 GitHub Pages（增量同步）。

日志：results/queue_full.log（总控）+ results/full_<BV>.log（每讲）+ results/merge_full.log / sync_pages.log
用法：
  python tools/run_full_queue.py          # 脱机启动（经 WMI 拉起，不随 ZCode 会话被杀）
  python tools/run_full_queue.py --status # 看进度
  python tools/run_full_queue.py --stop   # 停止（连同子进程）
  python tools/run_full_queue.py --foreground  # 就地运行（调试用）
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from detach import detach  # noqa: E402
from lectures import LECTURES as ALL  # noqa: E402
import preprocess_full as pf  # noqa: E402

LOG = os.path.join(ROOT, "results", "queue_full.log")
PID = os.path.join(ROOT, "results", "queue_full.pid")
MAX_TRIES = 6
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}   # 日志里有任意字符，不能按 GBK 写


def log(msg):
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    try:
        print(line, flush=True)
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run_logged(cmd, log_path, timeout):
    with open(log_path, "a", encoding="utf-8") as f:
        try:
            return subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT,
                                  timeout=timeout, env=ENV).returncode
        except subprocess.TimeoutExpired:
            return 124


def preprocess_cmd(bv, lect, series, asr_only=False):
    return [sys.executable, "-u", os.path.join(ROOT, "preprocess_full.py"),
            "--bv", bv, "--lect", lect, "--series", series] + (["--asr-only"] if asr_only else [])


def outdir(bv):
    return os.path.join(ROOT, "demo_stage_full", bv)


def segs_ready(bv):
    return os.path.exists(os.path.join(outdir(bv), "segs.json"))


def done(bv):
    return os.path.exists(os.path.join(outdir(bv), "demo_data.js"))


def read_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def stage_of(bv):
    """一讲现在走到哪：看落盘的进度文件，不看进程。"""
    if done(bv):
        return "✅ 完成"
    if not segs_ready(bv):
        return "待转写"
    prog = read_json(os.path.join(outdir(bv), "progress.json"), {})
    segs = read_json(os.path.join(outdir(bv), "segs.json"), [])
    n = len(segs)
    nb = len(pf.make_blocks(segs))
    expl = len(prog.get("expl", {}))
    if isinstance(prog.get("cn"), list):
        return f"解说 {expl}/{nb} 块"
    if prog.get("cn_part"):
        return f"翻译 {len(prog['cn_part'])}/{n} 句"
    if prog.get("audit_part") or (isinstance(prog.get("fixed"), list) and not prog.get("audited")):
        return f"审校 {len(prog.get('audit_part') or {})}/{n} 句"
    if isinstance(prog.get("fixed"), list):
        return f"翻译 0/{n} 句"
    return f"纠错 {len(prog.get('fixed_part') or {})}/{n} 句"


def running_pid():
    """队列还在跑就返回它的 PID；PID 文件过期或被别的进程复用则返回 None。
    必须是 python 进程、命令行里有本脚本、且不是 --status/--stop 这类查询进程。"""
    try:
        pid = int(open(PID).read().strip())
    except (OSError, ValueError):
        return None
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId={pid}'; "
                        "if ($p) { $p.Name + '|' + $p.CommandLine }"],
                       capture_output=True, text=True, timeout=60)
    name, _, cmd = (r.stdout or "").strip().partition("|")
    if (name.lower().startswith("python") and "run_full_queue" in cmd
            and "--status" not in cmd and "--stop" not in cmd):
        return pid
    return None


def merge_and_sync(tag):
    log(f"[{tag}] merge_full.py 合并注册表")
    run_logged([sys.executable, "-u", os.path.join(ROOT, "tools", "merge_full.py")],
               os.path.join(ROOT, "results", "merge_full.log"), 600)
    log(f"[{tag}] sync_pages.py 上线 GitHub Pages")
    for attempt in (1, 2):
        ret = run_logged([sys.executable, "-u", os.path.join(ROOT, "tools", "sync_pages.py")],
                         os.path.join(ROOT, "results", "sync_pages.log"), 1200)
        if ret == 0:
            log(f"[{tag}] 已上线 https://guitaryuu.github.io/yixi-demo/（Pages 生效 1~3 分钟）")
            return
        # 上线失败不该拖住后面的讲次：记一笔、隔一分钟再试一次，仍不行就等下一讲完成时一起同步
        # （同步是按内容差异的，漏掉的会在下次补上）。
        log(f"[{tag}] sync_pages 退出码 {ret}（第 {attempt} 次）" + ("" if attempt == 2 else "，60s 后重试"))
        time.sleep(60)
    log(f"[{tag}] 未上线：详见 results/sync_pages.log；下一讲完成时会再同步")


def gpu_pretranscribe():
    for bv, lect, series in ALL:
        if segs_ready(bv):
            continue
        log(f"[GPU] 预转写 {bv} {lect}")
        ret = run_logged(preprocess_cmd(bv, lect, series, asr_only=True),
                         os.path.join(ROOT, "results", f"full_{bv}.log"), 2 * 3600)
        log(f"[GPU] {bv} 转写{'完成' if segs_ready(bv) else '未完成（退出码 %d），留给主线程自己做' % ret}")


def status():
    pid = running_pid()
    print(f"队列进程：{'在跑，PID %d' % pid if pid else '没在跑'}")
    for bv, lect, _ in ALL:
        print(f"  {stage_of(bv):<22} {bv}  {lect}")
    if os.path.exists(LOG):
        print("\n-- queue_full.log 最后 8 行 --")
        for line in open(LOG, encoding="utf-8").read().splitlines()[-8:]:
            print(line)


def stop():
    pid = running_pid()
    if not pid:
        print("队列没在跑")
        return
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"])
    print(f"已停止队列及子进程（PID {pid}）；进度已落盘，重新启动会从断点续跑")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true", help="只看进度，不执行")
    ap.add_argument("--stop", action="store_true", help="停止正在跑的队列")
    ap.add_argument("--foreground", action="store_true", help="就地运行（默认脱机启动）")
    ap.add_argument("--detached", action="store_true", help=argparse.SUPPRESS)   # 脱机拉起的实例自带
    args = ap.parse_args()
    if args.status:
        status()
        return
    if args.stop:
        stop()
        return
    pid = running_pid()
    if pid:
        sys.exit(f"队列已经在跑（PID {pid}），要看进度用 --status，要重来先 --stop")
    # 脱机标记必须走命令行：WMI 创建的进程不继承调用方的环境变量，用环境变量传过去会丢，
    # 脱机实例就会以为自己是前台启动、再拉起下一个——无限自我重启（2026-12-03 踩过）。
    # PID 文件也只由脱机实例自己写：启动方提前写的话里面是中转程序的号，新实例会把自己当成"已在跑"。
    if not args.foreground and not args.detached:
        new_pid, parent = detach([sys.executable, "-u", os.path.abspath(__file__), "--detached"], cwd=ROOT)
        print(f"队列已脱机启动（中转进程 PID {new_pid}，父进程 {parent}）——不随本会话结束被杀。")
        print("进度：python tools/run_full_queue.py --status    停止：python tools/run_full_queue.py --stop")
        return

    # 脱机拉起的进程没有控制台输出可看，把 stdout/stderr 也落到文件
    if args.detached:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(ROOT, "results", "queue_full.out"), "a",
                                       encoding="utf-8", buffering=1)
    with open(PID, "w") as f:
        f.write(str(os.getpid()))

    threading.Thread(target=gpu_pretranscribe, daemon=True).start()
    log(f"队列启动（PID {os.getpid()}）：{len(ALL)} 讲，逐讲串行；GPU 预转写并行")
    failed = []
    for bv, lect, series in ALL:
        if not done(bv):
            for attempt in range(1, MAX_TRIES + 1):
                log(f"[{bv}] 开始整讲预处理：{lect}" + (f"（第 {attempt} 次）" if attempt > 1 else ""))
                ret = run_logged(preprocess_cmd(bv, lect, series),
                                 os.path.join(ROOT, "results", f"full_{bv}.log"), 6 * 3600)
                if ret == 0 and done(bv):
                    break
                if attempt < MAX_TRIES:
                    log(f"[{bv}] 退出码 {ret}，产物{'已' if done(bv) else '未'}生成，60s 后从断点续跑")
                    time.sleep(60)
            if not done(bv):
                log(f"[{bv}] {MAX_TRIES} 次后仍无产物，跳过")
                failed.append(bv)
                continue
        else:
            log(f"[{bv}] 已有产物")
        log(f"[{bv}] demo_data.js 就绪")
        merge_and_sync(bv)
    log(f"队列结束。失败讲次：{failed or '无'}")


if __name__ == "__main__":
    main()
