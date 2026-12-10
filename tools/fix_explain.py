# -*- coding: utf-8 -*-
"""解说（「译席解说」卡片）的人工修订：改某讲目录下的 manual_explain.json，然后跑这个命令重写 demo_data.js。

清单格式（UTF-8）：
  [
    {"block": 10, "old": "就像将一个圆环变成一个甜甜圈形状。", "new": "（例如圆周的悬置是二维球面）",
     "note": "圆周的悬置是球面 S²，不是环面"},
    {"block": 12, "old": null, "new": "整段新的解说……", "note": "……"}
  ]
block 是整讲里的块号（播放器里的编号，从 1 起；tools/rebuild_segment.py --blocks 用的是同一个编号）。
old 是解说里要换掉的那段原文，必须原样出现，同一块里出现几次就换几次；old 为 null 时整段替换。note 只是留档。

修订是写 demo_data.js 的时候套在模型原文上的（preprocess_full.manual_explain_layer），progress.json 里不动，
所以之后管线重做解说（比如改了英文字幕）也不会丢；重做之后措辞变了、旧片段找不到的条目会提示出来，要重新看过再改。

用法：python tools/fix_explain.py --bv BV18B4y1B7kA
      分段演示是从整讲切出来的：再跑 tools/rebuild_segment.py --out <分段目录> --refresh 同步，
      然后 tools/merge_full.py + tools/sync_pages.py。
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fix_lines as fl  # noqa: E402
import preprocess_full as pf  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    args = ap.parse_args()
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    fixes = pf.load_json(os.path.join(out, "manual_explain.json"), None)
    prog = pf.load_json(os.path.join(out, "progress.json"), None)
    if fixes is None:
        sys.exit(f"没有 {out}\\manual_explain.json")
    if not prog or not isinstance(prog.get("expl"), dict):
        sys.exit("这一讲的解说还没生成")
    if os.path.exists(os.path.join(out, "asr.lock")) or fl.pipeline_busy(args.bv):
        sys.exit("这一讲正被管线处理（两边会同时写文件），等它完成后再改")
    segs = pf.load_json(os.path.join(out, "segs.json"), [])
    blocks = pf.make_blocks(segs)
    bad = [f["block"] for f in fixes if not 1 <= f["block"] <= len(blocks)]
    if bad:
        sys.exit(f"块号越界：{bad}（这一讲共 {len(blocks)} 块）")
    report = []
    pf.manual_explain_layer(out, prog["expl"], report)
    for f, (_, state) in zip(fixes, report):
        print(f"第 {f['block']} 块：{state}" + (f"（{f['note']}）" if f.get("note") else ""))
    demo = os.path.join(out, "demo_data.js")
    meta = json.loads(open(demo, encoding="utf-8").read()[len("window.DEMO = "):].rstrip(";\r\n "))["meta"]
    pf.write_demo(out, meta, segs, blocks, prog)
    if any(s.startswith("套不上") for _, s in report):
        sys.exit("有套不上的条目：这段解说被重新生成过，对照现在的原文改 manual_explain.json 里的 old")


if __name__ == "__main__":
    main()
