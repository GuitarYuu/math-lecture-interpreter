# -*- coding: utf-8 -*-
"""补翻分段演示里"译文=英文原样"的行。

旧管线（preprocess_link.py）某行重试耗尽就把英文留在 cn 字段，播放器上中文行直接显示英文。
2026-12-03 查出 10 行（L3、L10 分段各 5 行）。这里只动这些行，其余译文不变；
术语对照用整讲全文生成，与整讲管线（preprocess_full.translate_sys）同一套规则。

用法：python tools/fix_untranslated.py [--dry-run]   改完跑 tools/merge_full.py + tools/sync_pages.py 上线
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

SOURCES = ["demo_stage", "demo_stage_l10", "demo_stage_kt_a", "demo_stage_kt_b"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只列出，不调用也不改")
    args = ap.parse_args()
    cfg = load()
    glm = GLM(cfg["api"])
    for name in SOURCES:
        path = os.path.join(ROOT, name, "demo_data.js")
        if not os.path.exists(path):
            continue
        raw = open(path, encoding="utf-8").read()
        data = json.loads(raw[len("window.DEMO = "):].rstrip(";\r\n "))
        segs = [s for b in data["blocks"] for s in b["segments"]]
        bad = [s for s in segs if s["en"].strip() == s["cn"].strip()]
        if not bad:
            continue
        print(f"{name}: {len(bad)} 行未译")
        if args.dry_run:
            for s in bad:
                print("   ", s["en"][:90])
            continue
        sys_prompt, _ = pf.translate_sys([s["en"] for s in segs])
        notes = {}
        cn = pf.glm_batches(glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"],
                            sys_prompt, [s["en"] for s in bad], name, check=pf.plausible, notes=notes)
        for s, c in zip(bad, cn):
            print(f"    EN {s['en'][:70]}\n    CN {c}")
        if notes:
            print(f"    需抽查：{notes}")
        if all(c.strip() != s["en"].strip() for s, c in zip(bad, cn)):
            for s, c in zip(bad, cn):
                s["cn"] = c
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write("window.DEMO = " + json.dumps(data, ensure_ascii=False) + ";")
            os.replace(tmp, path)
            print(f"    已写回 {path}")
        else:
            print("    仍有行没译出来，未改动文件")


if __name__ == "__main__":
    main()
