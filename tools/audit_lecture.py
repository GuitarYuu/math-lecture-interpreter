# -*- coding: utf-8 -*-
"""给已经处理完的讲次补做审校（管线后来才加的阶段，或当时管线只审了一遍），并更新它依赖的译文、解说。

用法：
  python tools/audit_lecture.py --bv BV18B4y1B7kA --dry-run [--lo 176 --hi 200]
      只看审校会改什么，不写任何文件；不给范围就看全讲
  python tools/audit_lecture.py --bv BV18B4y1B7kA --detach
      没审过的讲审第 1 遍；脱机执行（推荐）：审校落盘 → 改过的行重译 → 受影响的块重做解说
      → 重写 demo_data.js。每一步都有断点，中断后重跑同命令会接着补完（已审校过就只补后续）。
      日志 results/audit_<BV>.log。之后跑 tools/merge_full.py + tools/sync_pages.py 上线
      （队列里下一讲完成时也会自动带上）。
  python tools/audit_lecture.py --bv BV18B4y1B7kA --round 2 --detach
      审过一遍的讲再审第 2 遍（专找第 1 遍漏掉的误听）。2026-12-05 上午跑完的讲次出自只审
      一遍的管线，要这样补；之后的管线自己审两遍。
注意：这一讲正在被队列处理时不要跑（两边会同时写 progress.json），等它出了 demo_data.js 再补审。
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src.llm import GLM
import preprocess_full as pf
from detach import detach  # noqa: E402
from lectures import LECTURES  # noqa: E402

LOG = None


def say(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}" if not msg.startswith("    ") else msg
    try:
        print(line, flush=True)
    except (OSError, ValueError):
        pass
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    global LOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--dry-run", action="store_true", help="只预览改动，不写文件")
    ap.add_argument("--detach", action="store_true", help="脱机执行")
    ap.add_argument("--round", type=int, default=1,
                    help="1=首次审校；>=2 表示已审校过的讲再审一遍（用当前的提示词重审当前文本）")
    ap.add_argument("--lo", type=int, default=None)
    ap.add_argument("--hi", type=int, default=None)
    args = ap.parse_args()
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    LOG = os.path.join(ROOT, "results", f"audit_{args.bv}.log")
    if args.detach:
        extra = ["--round", str(args.round)] if args.round >= 2 else []
        pid, parent = detach([sys.executable, "-u", os.path.abspath(__file__), "--bv", args.bv, *extra],
                             cwd=ROOT)
        print(f"补审已脱机启动（中转进程 PID {pid}，父进程 {parent}），日志 {LOG}")
        return
    if not args.dry_run:
        sys.stdout = sys.stderr = open(LOG, "a", encoding="utf-8", buffering=1)

    prog_p = os.path.join(out, "progress.json")
    segs = pf.load_json(os.path.join(out, "segs.json"), None)
    prog = pf.load_json(prog_p, None)
    if not segs or not isinstance((prog or {}).get("fixed"), list):
        sys.exit("这一讲的纠错阶段还没做完，没有可审校的文本")
    cfg = load()
    glm = GLM(cfg["api"])
    temp = cfg["api"]["temperature"].get("audit", 0.3)
    lect = next((l for b, l, _s in LECTURES if b == args.bv), "")   # 题目要给审校：没有它会"修"成读得通的错词
    check = lambda a, b: pf.word_edits(a, b) is not None  # noqa: E731
    notes = prog.setdefault("audit_notes", {})
    items = prog["fixed"]

    if args.dry_run:
        lo, hi = args.lo or 0, min(args.hi or len(items), len(items))
        part = items[lo:hi]
        res = pf.glm_batches(glm, cfg["api"]["model_correct"], temp, pf.audit_sys(lect), part, "audit-dry",
                             check=check, reject_suspect=True, notes=notes)
        k = 0
        for i, (a, b) in enumerate(zip(part, res)):
            if a == b:
                continue
            k += 1
            print(f"[{lo + i}] " + "；".join(f"{x!r} → {y!r}" for x, y in (pf.word_edits(a, b) or [[a, b]])))
            print(f"       原 {a}\n       改 {b}")
        print(f"共 {k}/{len(part)} 行有改动；notes={notes}")
        return

    if os.path.exists(os.path.join(out, "asr.lock")) or not os.path.exists(os.path.join(out, "demo_data.js")):
        sys.exit("这一讲还没出 demo_data.js（可能正在被队列处理），等它完成后再补审")
    n = len(items)
    blocks = pf.make_blocks(segs)

    # 还没审过就先审第 1 遍（--round 给多大都一样）；审过了且 --round >= 2 就再审一遍。
    rnd = 1 if not prog.get("audited") else args.round
    if rnd == 1 or rnd >= 2:
        say(f"第 {rnd} 遍审校：" + ("专找漏网的误听" if rnd == 1 else "对当前文本重审，专找上一遍漏掉的"))
        changed, edits = pf.audit_round(glm, cfg, blocks, prog, prog_p, lect, rnd)
        for e in edits:
            say(f"    [{e['line']}] " + "；".join(f"{a!r} → {b!r}" for a, b in e["edits"]))
        say(f"第 {rnd} 遍审校改动 {len(changed)} 行；notes={notes}")
        if rnd >= 2 and prog.get("audit_handoff") != "fixed":
            # 这一遍改过的行在上面已经失效了。没有 audit_handoff 标记的讲次出自 2026-12-05 之前的
            # 管线：那时审校的改动没有传给翻译、解说（它们拿的是审校前的文本），第一遍改过的行
            # 也要重译、重做解说。
            old = sorted({e["line"] for e in prog.get("audit_edits", [])} - set(changed))
            if old:
                touched = pf.invalidate_dependents(prog, blocks, old)
                pf.save_json(prog, prog_p)
                say(f"这一讲出自旧管线：连同第一遍审校改过的 {len(old)} 行一起重译（涉及 {len(touched)} 块解说）")
    else:
        say(f"已经审校过（{len(prog.get('audit_edits', []))} 处改动），只补齐后续的译文、解说和输出")

    fixed = prog["fixed"]
    if not isinstance(prog.get("cn"), list):
        trans_sys, n_terms = pf.translate_sys(fixed)
        say(f"重译改过的行（本讲术语对照 {n_terms} 条）")
        pf.stage(prog, prog_p, "cn", n, lambda r, d: pf.glm_batches(
            glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"], trans_sys, fixed,
            "translate", done=d, result=r, check=pf.plausible,
            notes=prog.setdefault("cn_notes", {})), "translate")
    pf.run_explain(glm, cfg, blocks, prog, prog_p, fixed)

    demo = os.path.join(out, "demo_data.js")
    meta = json.loads(open(demo, encoding="utf-8").read()[len("window.DEMO = "):].rstrip(";\r\n "))["meta"]
    pf.save_json(prog, prog_p)
    pf.write_demo(out, meta, segs, blocks, prog)
    say(f"补审完成；cn_notes={prog.get('cn_notes', {})}")


if __name__ == "__main__":
    main()
