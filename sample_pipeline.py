# -*- coding: utf-8 -*-
"""GLM 纠错终态抽样：对每讲中段抽 N 块，跑 规则+GLM 纠错，
量化三态误听：base → boost(热词) → pipeline(规则+LLM) 终态。
调用量 = 讲数 × 块数 × 1（只纠错），25×2=50 次，限流安全。

Usage: python sample_pipeline.py [--blocks 2]
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl
from src.llm import GLM

ROOT = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.join(ROOT, "results", "eval")

CORRECT_SYS = (
    "You are fixing automatic speech recognition (ASR) output of a graduate mathematics lecture. "
    "Fix only words that are clearly mishearings of technical terms or names, using the glossary below "
    "and mathematical context. Do not rephrase, do not add or remove content, keep the speaker's style. "
    "Output ONLY the corrected text, nothing else."
)


def mishear_count(text, rules):
    return sum(len(re.findall(re.escape(bad), text, re.IGNORECASE)) for bad, _ in rules)


def slice_blocks(text, n_blocks, block_words=120):
    words = text.split()
    if len(words) <= n_blocks * block_words:
        return [" ".join(words)]
    span = len(words) // n_blocks
    return [" ".join(words[i * span : i * span + block_words]) for i in range(n_blocks)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blocks", type=int, default=2)
    args = ap.parse_args()

    cfg = load()
    gls = gl.load_domains(cfg["glossary_domains"])
    gblock = gl.glossary_block(gls)
    rules = gl.load_confusions()
    glm = GLM(cfg["api"])

    manifest = json.load(open(os.path.join(ROOT, "assets", "iwoat_manifest.json"), encoding="utf-8"))
    out_path = os.path.join(ROOT, "results", "pipeline_sample.json")
    out = json.load(open(out_path, encoding="utf-8")) if os.path.exists(out_path) else {}

    for item in manifest["items"]:
        bv = item["bv"]
        if bv in out:
            print(f"[{bv}] cached", flush=True)
            continue
        base_txt = os.path.join(EVAL, bv, "base.txt")
        if not os.path.exists(base_txt):
            print(f"[{bv}] no base.txt yet, skip", flush=True)
            continue
        base = open(base_txt, encoding="utf-8").read()
        boost = open(os.path.join(EVAL, bv, "boost.txt"), encoding="utf-8").read()
        blocks = slice_blocks(boost, args.blocks)
        rec = {"blocks": [], "mishear": {"base": mishear_count(base, rules),
                                         "boost_full": mishear_count(boost, rules)}}
        for i, b in enumerate(blocks):
            base_mb = mishear_count(b, rules)
            det, applied = gl.apply_confusion_rules(b, rules)
            det_m = mishear_count(det, rules)
            try:
                r = glm.chat(cfg["api"]["model_correct"], cfg["api"]["temperature"]["correct"], [
                    {"role": "system", "content": CORRECT_SYS},
                    {"role": "user", "content": f"Glossary (EN terms):\n{gblock}\n\nASR text:\n{det}"},
                ])
                fixed = r["text"].strip().strip('"')
            except Exception as e:  # noqa: BLE001
                fixed = det
                print(f"[{bv} b{i}] LLM failed: {e}", flush=True)
            rec["blocks"].append({
                "boost_text": b, "deterministic_applied": applied, "llm_fixed": fixed,
                "mishear": {"boost": base_mb, "det": det_m, "pipeline": mishear_count(fixed, rules)},
            })
            print(f"[{bv} b{i}] mishear {base_mb}->{det_m}->{mishear_count(fixed, rules)}", flush=True)
        out[bv] = rec
        json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # aggregate
    agg = {"n": 0, "mishear_base_full": 0, "mishear_boost_full": 0,
           "mishear_boost_sample": 0, "mishear_det": 0, "mishear_pipeline": 0}
    for rec in out.values():
        agg["n"] += 1
        agg["mishear_base_full"] += rec["mishear"]["base"]
        agg["mishear_boost_full"] += rec["mishear"]["boost_full"]
        for b in rec["blocks"]:
            agg["mishear_boost_sample"] += b["mishear"]["boost"]
            agg["mishear_det"] += b["mishear"]["det"]
            agg["mishear_pipeline"] += b["mishear"]["pipeline"]
    out["__aggregate__"] = agg
    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(agg, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
