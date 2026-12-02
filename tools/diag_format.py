# -*- coding: utf-8 -*-
"""干跑 preprocess_full.py 的批处理逻辑（不写 progress.json），看一批句子的实际译文与走了哪条路径。

用法：python tools/diag_format.py --bv BV18B4y1B7kA --lo 36 --hi 48 [--stage translate|correct]
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import load
from src.llm import GLM
import preprocess_full as pf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--lo", type=int, required=True)
    ap.add_argument("--hi", type=int, required=True)
    ap.add_argument("--stage", default="translate", choices=["translate", "correct"])
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(root, "demo_stage_full", args.bv)
    prog = json.load(open(os.path.join(out, "progress.json"), encoding="utf-8"))
    segs = json.load(open(os.path.join(out, "segs.json"), encoding="utf-8"))
    cfg = load()
    glm = GLM(cfg["api"])
    notes = {}
    if args.stage == "translate":
        items = prog["fixed"]
        sys_prompt, n_terms = pf.translate_sys(items)
        model, temp, check = cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"], pf.plausible
        print(f"[translate] 术语对照 {n_terms} 条", flush=True)
    else:
        items = [s["text"] for s in segs]
        sys_prompt, model, temp, check = pf.CORRECT_SYS, cfg["api"]["model_correct"], cfg["api"]["temperature"]["correct"], None

    part = items[args.lo:args.hi]
    t0 = time.time()
    res = pf.glm_batches(glm, model, temp, sys_prompt, part, "dry", check=check, notes=notes)
    print(f"\n耗时 {time.time() - t0:.0f}s，{len(part)} 行，notes={notes}")
    for i, (src, dst) in enumerate(zip(part, res)):
        mark = "  <-- 可疑" if args.lo + i in notes.get("suspect", []) else ""
        print(f"\n[{args.lo + i}] EN: {src}")
        print(f"      {'CN' if args.stage == 'translate' else 'FX'}: {dst}{mark}")


if __name__ == "__main__":
    main()
