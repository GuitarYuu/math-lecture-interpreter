# -*- coding: utf-8 -*-
"""统计若干触发短语在各讲字幕里命中多少句，用来挑速查词条的触发短语（子串匹配，不分大小写，
与播放器 matchKB 的做法一致）。

用法：python tools/kb_scan.py "stable homotopy" "fiber sequence" …
      默认读 D:\译席演示\demo_data.js（全部讲次）；--full 只看整讲。
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phrases", nargs="*")
    ap.add_argument("--data", default=r"D:\译席演示\demo_data.js")
    ap.add_argument("--full", action="store_true", help="只统计整讲（lect 带「·完整版」的讲次）")
    args = ap.parse_args()
    raw = open(args.data, encoding="utf-8").read()
    talks = json.loads(raw[len("window.DEMO = "):].rstrip(";\r\n "))["talks"]
    if args.full:
        talks = [t for t in talks if "完整版" in ((t.get("meta") or {}).get("lect") or "")]
    segs = [[s["en"] for b in t["blocks"] for s in b["segments"]] for t in talks]
    names = [((t.get("meta") or {}).get("lect") or "")[:22] for t in talks]
    phrases = [p.lower() for p in args.phrases]
    print("讲次句数: " + "  ".join(f"{n}={len(s)}" for n, s in zip(names, segs)))
    for p in phrases:
        hits = [sum(1 for en in s if p in en.lower()) for s in segs]
        print(f"{p!r:>28}: " + "  ".join(f"{h:>3}" for h in hits) + f"   合计 {sum(hits)}")


if __name__ == "__main__":
    main()
