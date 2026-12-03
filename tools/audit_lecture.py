# -*- coding: utf-8 -*-
"""给已经处理完的讲次补做审校（管线后来才加的阶段），并把它依赖的译文、解说一并更新。

用法：
  python tools/audit_lecture.py --bv BV18B4y1B7kA --dry-run [--lo 176 --hi 200]
      只看审校会改什么，不写任何文件；不给范围就看全讲
  python tools/audit_lecture.py --bv BV18B4y1B7kA
      审校落盘 → 改过的行重译 → 受影响的块重做解说 → 重写 demo_data.js。
      之后跑 tools/merge_full.py + tools/sync_pages.py 上线（队列里下一讲完成时也会自动带上）。
注意：这一讲正在被队列处理时不要跑（两边会同时写 progress.json），等它出了 demo_data.js 再补审。
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.config import load
from src.llm import GLM
import preprocess_full as pf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--dry-run", action="store_true", help="只预览改动，不写文件")
    ap.add_argument("--lo", type=int, default=None)
    ap.add_argument("--hi", type=int, default=None)
    args = ap.parse_args()
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    prog_p = os.path.join(out, "progress.json")
    segs = pf.load_json(os.path.join(out, "segs.json"), None)
    prog = pf.load_json(prog_p, None)
    if not segs or not isinstance((prog or {}).get("fixed"), list):
        sys.exit("这一讲的纠错阶段还没做完，没有可审校的文本")
    cfg = load()
    glm = GLM(cfg["api"])
    temp = cfg["api"]["temperature"].get("audit", 0.3)
    check = lambda a, b: pf.word_edits(a, b) is not None  # noqa: E731
    notes = {}

    def show(part, res, base):
        k = 0
        for i, (a, b) in enumerate(zip(part, res)):
            if a == b:
                continue
            k += 1
            print(f"[{base + i}] " + "；".join(f"{x!r} → {y!r}" for x, y in (pf.word_edits(a, b) or [[a, b]])))
            print(f"       原 {a}\n       改 {b}")
        print(f"共 {k}/{len(part)} 行有改动；notes={notes}")

    items = prog["fixed"]
    if args.dry_run:
        lo, hi = args.lo or 0, min(args.hi or len(items), len(items))
        part = items[lo:hi]
        res = pf.glm_batches(glm, cfg["api"]["model_correct"], temp, pf.audit_sys(), part, "audit-dry",
                             check=check, reject_suspect=True, notes=notes)
        show(part, res, lo)
        return

    if os.path.exists(os.path.join(out, "asr.lock")) or not os.path.exists(os.path.join(out, "demo_data.js")):
        sys.exit("这一讲还没出 demo_data.js（可能正在被队列处理），等它完成后再补审")
    if prog.get("audited"):
        sys.exit("这一讲已经审校过；要重审先删掉 progress.json 里的 audited 字段")
    n = len(items)
    blocks = pf.make_blocks(segs)
    pre = list(items)
    print("[audit] 审校：专找漏网的误听", flush=True)
    audited = pf.stage(prog, prog_p, "audit", n, lambda r, d: pf.glm_batches(
        glm, cfg["api"]["model_correct"], temp, pf.audit_sys(), pre, "audit",
        done=d, result=r, check=check, reject_suspect=True, notes=notes), "audit")
    changed, edits, touched = pf.apply_audit(prog, blocks, pre, audited)
    pf.save_json(prog, prog_p)
    for e in edits:
        print(f"    [{e['line']}] " + "；".join(f"{a!r} → {b!r}" for a, b in e["edits"]))
    print(f"[audit] 改动 {len(changed)} 行，涉及 {len(touched)} 块解说", flush=True)

    fixed = prog["fixed"]
    trans_sys, n_terms = pf.translate_sys(fixed)
    pf.stage(prog, prog_p, "cn", n, lambda r, d: pf.glm_batches(
        glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"], trans_sys, fixed,
        "translate", done=d, result=r, check=pf.plausible,
        notes=prog.setdefault("cn_notes", {})), "translate")
    pf.run_explain(glm, cfg, blocks, prog, prog_p, fixed, only=touched)

    demo = os.path.join(out, "demo_data.js")
    raw = open(demo, encoding="utf-8").read()
    meta = json.loads(raw[len("window.DEMO = "):].rstrip(";\r\n "))["meta"]
    pf.write_demo(out, meta, segs, blocks, prog)


if __name__ == "__main__":
    main()
