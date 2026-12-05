# -*- coding: utf-8 -*-
"""按词族生成某一讲的人工修订清单 manual_fixes.json（两遍审校之后仍成片残留的误听、审校改错的）。

规则写在 tools/families/<BV>.py 里，留作修订记录（每处带原因）：
  SPECIAL = {行号: [(正则, 替换, 说明), …]}   整句、跨行、把审校改错的改回；先于 RULES 应用
  RULES   = [(正则, 替换, 说明), …]           对每一行按顺序应用。替换是字符串模板（可带 \\1 反向引用）
                                             或 callable(match) -> str
  CN      = {行号: 译文}                       机器译文被相邻行带跑、需要人工给定的（英文不一定改）
每一行改动都打印出来人工过目。默认只预览；加 --write 才写该讲目录下的 manual_fixes.json
（已有的条目保留），之后跑 tools/fix_lines.py --bv <BV> --detach（这一讲正被队列处理时不能写）。

用法：python tools/family_fixes.py --bv BV1XW4y1h78A [--write]
"""
import argparse
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def load_rules(bv):
    path = os.path.join(ROOT, "tools", "families", f"{bv}.py")
    if not os.path.exists(path):
        sys.exit(f"没有 {path}")
    spec = importlib.util.spec_from_file_location(f"families.{bv}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SPECIAL, mod.RULES, getattr(mod, "CN", {})


def expand(rep):
    return rep if callable(rep) else (lambda m: m.expand(rep))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--write", action="store_true", help="写 manual_fixes.json（默认只预览）")
    args = ap.parse_args()
    special, rules, cn = load_rules(args.bv)
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    prog = json.load(open(os.path.join(out, "progress.json"), encoding="utf-8"))
    fixed = prog["fixed"]
    fixes, n_frag, untouched = [], 0, []
    for i, text in enumerate(fixed):
        new, notes, any_hit = text, [], False
        for pat, rep, note in special.get(i, []) + rules:
            hits = list(re.finditer(pat, new))
            if not hits:
                continue
            any_hit = True
            for m in hits:
                notes.append(f"{m.group(0)!r}→{expand(rep)(m)!r}")
            new = re.sub(pat, expand(rep), new)
        if any_hit and new != text:
            n_frag += len(notes)
            fixes.append({"line": i, "en": new, "note": "；".join(dict.fromkeys(notes))})
            print(f"[{i}] {'；'.join(dict.fromkeys(notes))}\n    旧 {text}\n    新 {new}")
        elif any_hit:
            untouched.append(i)
    if untouched:
        print(f"规则命中但文本已等于目标（已生效或被别的规则先改）：第 {untouched} 行")
    by_line = {f["line"]: f for f in fixes}
    for i, t in sorted(cn.items()):
        if i in by_line:
            by_line[i]["cn"] = t
        else:
            fixes.append(by_line.setdefault(i, {"line": i, "en": fixed[i], "note": "译文人工修订（机器译文被相邻行带跑）"}))
        by_line[i]["cn"] = t
        print(f"[{i}] 译文人工给定：{t}")
    fixes.sort(key=lambda f: f["line"])
    print(f"\n共 {len(fixes)} 行、{n_frag} 处英文改动、{len(cn)} 处译文")
    if not args.write:
        return
    p = os.path.join(out, "manual_fixes.json")
    old = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    keep = [f for f in old if f["line"] not in {x["line"] for x in fixes}]
    for f in keep:
        assert f["en"] == fixed[f["line"]], f"第 {f['line']} 行的既有修订已不生效"
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(keep + fixes, fh, ensure_ascii=False, indent=1)
    print(f"已写 {p}（保留已生效的 {len(keep)} 条）")


if __name__ == "__main__":
    main()
