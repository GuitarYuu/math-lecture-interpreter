# -*- coding: utf-8 -*-
"""查看一讲的中间结果：原始识别 / 纠错后 / 译文 三栏对照，用于验收抽查。

用法：python tools/inspect_progress.py --bv BV18B4y1B7kA [--lo 176 --hi 190] [--changed] [--notes]
  --changed  只看纠错阶段改动过的行（原始识别 → 纠错后）
  --notes    只看 cn_notes 里记的可疑行
  不给范围时打印概况（行数、改动行数、各阶段进度）
"""
import argparse
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--lo", type=int, default=None)
    ap.add_argument("--hi", type=int, default=None)
    ap.add_argument("--changed", action="store_true")
    ap.add_argument("--notes", action="store_true")
    args = ap.parse_args()
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    segs = load(os.path.join(out, "segs.json"), None)
    if segs is None:
        raise SystemExit("这一讲还没有 segs.json")
    prog = load(os.path.join(out, "progress.json"), {})
    n = len(segs)

    def col(key):
        v = prog.get(key)
        if isinstance(v, list) and len(v) == n:
            return v
        part = prog.get(key + "_part") or {}
        return [part.get(str(i)) for i in range(n)]

    fixed, cn = col("fixed"), col("cn")
    if args.lo is None and not args.changed and not args.notes:
        print(f"{args.bv}: {n} 句，覆盖 {segs[-1]['end']:.0f}s")
        print(f"  纠错：{'完成' if all(x is not None for x in fixed) else str(sum(x is not None for x in fixed)) + ' 句已做'}，"
              f"改动 {sum(1 for s, f in zip(segs, fixed) if f is not None and s['text'] != f)} 行")
        print(f"  翻译：{'完成' if all(x is not None for x in cn) else str(sum(x is not None for x in cn)) + ' 句已做'}")
        print(f"  解说：{len(prog.get('expl', {}))} 块")
        for k in ("correct_notes", "cn_notes"):
            if prog.get(k):
                print(f"  {k}: {prog[k]}")
        return

    idx = range(args.lo or 0, min(args.hi or n, n))
    if args.changed:
        idx = [i for i in range(n) if fixed[i] is not None and segs[i]["text"] != fixed[i]]
    if args.notes:
        idx = sorted(set(sum((v for v in (prog.get("cn_notes") or {}).values()), [])))
    for i in idx:
        print(f"[{i}] {segs[i]['start']:.0f}s")
        print(f"   原 {segs[i]['text']}")
        if fixed[i] is not None and fixed[i] != segs[i]["text"]:
            print(f"   纠 {fixed[i]}")
        if cn[i] is not None:
            print(f"   译 {cn[i]}")


if __name__ == "__main__":
    main()
