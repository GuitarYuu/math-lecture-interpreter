# -*- coding: utf-8 -*-
"""人工修订某几行的英文（审校改错的、两轮都没修出来的误听），并把它依赖的译文、解说一并更新。

修订清单写在该讲目录下的 manual_fixes.json（UTF-8）：
  [
    {"line": 1, "en": "And today we'll be talking about the nilpotence theorem.",
     "note": "审校把 nilpotence 改成了 Noetherian；按讲座题目应为幂零定理"}
  ]
line 是该句在整讲里的序号（用 tools/inspect_progress.py --bv <BV> 查，方括号里就是）。
已经修过的行（当前文本已等于 en）会跳过，所以这个清单重复执行是安全的，也留作修订记录。

用法：python tools/fix_lines.py --bv BV1rW4y1t7dr [--detach]
      --detach 脱机执行（修订多时重译、重做解说要跑几十分钟），日志 results/fix_<BV>.log。
注意：这一讲正被队列处理时不能跑（两边会同时写 progress.json），等它出了 demo_data.js 再修。
      修完跑 tools/merge_full.py + tools/sync_pages.py 上线（队列里下一讲完成时也会自动带上）。
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src.llm import GLM
import preprocess_full as pf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--detach", action="store_true", help="脱机执行，日志 results/fix_<BV>.log")
    args = ap.parse_args()
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    prog_p = os.path.join(out, "progress.json")
    if args.detach:
        from detach import detach
        pid, parent = detach([sys.executable, "-u", os.path.abspath(__file__), "--bv", args.bv], cwd=ROOT)
        print(f"人工修订已脱机启动（中转进程 PID {pid}，父进程 {parent}），日志 results/fix_{args.bv}.log")
        return
    sys.stdout = sys.stderr = open(os.path.join(ROOT, "results", f"fix_{args.bv}.log"), "a", encoding="utf-8",
                                   buffering=1)
    fixes = pf.load_json(os.path.join(out, "manual_fixes.json"), None)
    prog = pf.load_json(prog_p, None)
    if fixes is None:
        sys.exit(f"没有 {out}\\manual_fixes.json")
    if not prog or not isinstance(prog.get("fixed"), list):
        sys.exit("这一讲的纠错阶段还没做完")
    if os.path.exists(os.path.join(out, "asr.lock")) or not os.path.exists(os.path.join(out, "demo_data.js")):
        sys.exit("这一讲还没出 demo_data.js（可能正在被队列处理），等它完成后再修")
    segs = pf.load_json(os.path.join(out, "segs.json"), [])
    blocks = pf.make_blocks(segs)
    fixed = list(prog["fixed"])
    changed, log = [], []
    for f in fixes:
        i = f["line"]
        if not 0 <= i < len(fixed):
            sys.exit(f"line {i} 越界（共 {len(fixed)} 行）")
        if fixed[i] == f["en"]:
            continue                      # 已经修过
        log.append({"line": i, "old": fixed[i], "new": f["en"], "note": f.get("note", "")})
        fixed[i] = f["en"]
        changed.append(i)
    if not changed:
        print("没有需要改的行（清单里的修订都已生效）")
        return
    for e in log:
        print(f"[{e['line']}]\n   旧 {e['old']}\n   新 {e['new']}")
    prog["fixed"] = fixed
    prog.setdefault("manual_fixes", []).extend(log)
    touched = pf.invalidate_dependents(prog, blocks, changed)
    pf.save_json(prog, prog_p)
    print(f"改动 {len(changed)} 行，涉及 {len(touched)} 块解说；重译、重做解说…", flush=True)

    cfg = load()
    glm = GLM(cfg["api"])
    n = len(fixed)
    if not isinstance(prog.get("cn"), list):
        trans_sys, _ = pf.translate_sys(fixed)
        pf.stage(prog, prog_p, "cn", n, lambda r, d: pf.glm_batches(
            glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"], trans_sys, fixed,
            "translate", done=d, result=r, check=pf.plausible,
            notes=prog.setdefault("cn_notes", {})), "translate")
    pf.run_explain(glm, cfg, blocks, prog, prog_p, fixed)
    demo = os.path.join(out, "demo_data.js")
    meta = json.loads(open(demo, encoding="utf-8").read()[len("window.DEMO = "):].rstrip(";\r\n "))["meta"]
    pf.save_json(prog, prog_p)
    pf.write_demo(out, meta, segs, blocks, prog)


if __name__ == "__main__":
    main()
