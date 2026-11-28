# -*- coding: utf-8 -*-
"""留出法迁移实验：规则库是否跨讲泛化？

Part A 跨讲命中矩阵：每条有来源归因的规则，在来源讲之外的其他讲转写中命中多少次
        （规则从讲 A 学到、在讲 B/C/... 的 ASR 输出中也出现 = 直接的迁移证据）。
Part B 留出检验：5 个测试讲删掉"自己的规则"后，其余讲次+语料外规则仍能修掉多少
        已知误听实例（确定性层，span 去重计数）。

全部本地计算，无 LLM 调用。Usage: python holdout_eval.py
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl

ROOT = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.join(ROOT, "results", "eval")

TEST_LECTS = ["C5", "C8", "I1", "I8", "OG"]


def merged_span_count(text, bads):
    """Count mishear instances as deduplicated spans (overlapping patterns count once)."""
    spans = []
    for bad in bads:
        for m in re.finditer(re.escape(bad), text, re.IGNORECASE):
            spans.append((m.start(), m.end()))
    spans.sort()
    merged, last_end = 0, -1
    for s, e in spans:
        if s >= last_end:
            merged += 1
            last_end = e
        elif e > last_end:
            last_end = e
    return merged


def rule_fires(text, bad):
    return len(re.findall(re.escape(bad), text, re.IGNORECASE))


def main():
    cfg = load()
    rules = gl.load_confusions()
    src = json.load(open(os.path.join(ROOT, "assets", "rule_sources.json"), encoding="utf-8"))
    code2bv = {k: v for k, v in src.items() if not k.startswith("_") and k != "sources"}
    bv2code = {v: k for k, v in code2bv.items() if not v.startswith("(")}
    manifest = {i["bv"]: i["lect"] for i in
                json.load(open(os.path.join(ROOT, "assets", "iwoat_manifest.json"), encoding="utf-8"))["items"]}

    texts = {}  # code -> {variant: text}
    for bv, code in bv2code.items():
        d = os.path.join(EVAL, bv)
        texts[code] = {v: open(os.path.join(d, f"{v}.txt"), encoding="utf-8").read()
                       for v in ("base", "boost")
                       if os.path.exists(os.path.join(d, f"{v}.txt"))}

    bads = [bad for bad, _ in rules]
    rule_map = dict(rules)

    # ---- Part A: cross-lecture fire matrix (on boost transcripts; base as sanity) ----
    per_rule, fires_own, fires_other, rules_cross, fires_ext = [], 0, 0, 0, 0
    for bad, _ in rules:
        ss = src["sources"].get(bad, ["?"])
        own = sum(rule_fires(t, bad) for c in ss if c in texts for t in [texts[c].get("boost", "")])
        other = sum(rule_fires(t["boost"], bad) for c, t in texts.items() if c not in ss)
        own_b = sum(rule_fires(t, bad) for c in ss if c in texts for t in [texts[c].get("base", "")])
        other_b = sum(rule_fires(t["base"], bad) for c, t in texts.items() if c not in ss)
        is_ext = ss == ["EXT"]
        if not is_ext:
            fires_own += own
            fires_other += other
            if other > 0:
                rules_cross += 1
        else:
            fires_ext += other + own
        lect_names = [manifest.get(code2bv.get(c, ""), c) for c in ss]
        cross_lects = sorted({manifest[bv] for bv, code in bv2code.items()
                              if code not in ss and rule_fires(texts[code]["boost"], bad) > 0})
        per_rule.append({"rule": bad, "src": ss, "src_lects": lect_names,
                         "own": own, "other": other, "own_base": own_b, "other_base": other_b,
                         "cross_lects": cross_lects if len(cross_lects) <= 6 else cross_lects[:6] + ["..."]})

    # ---- Part B: held-out deterministic test ----
    heldout = []
    tot = {"base": 0, "full": 0, "hold": 0, "own_inst": 0}
    for code in TEST_LECTS:
        t = texts[code]["boost"]
        own_rules = [(b, g) for b, g in rules if code in src["sources"].get(b, [])]
        hold_rules = [(b, g) for b, g in rules if code not in src["sources"].get(b, [])]
        base_n = merged_span_count(t, bads)
        fixed_full, _ = gl.apply_confusion_rules(t, rules)
        full_n = merged_span_count(fixed_full, bads)
        fixed_hold, hold_applied = gl.apply_confusion_rules(t, hold_rules)
        hold_n = merged_span_count(fixed_hold, bads)
        own_inst = merged_span_count(t, [b for b, _ in own_rules])
        heldout.append({"lect": code, "lect_name": manifest[code2bv[code]],
                        "n_own_rules": len(own_rules), "own_instances": own_inst,
                        "baseline": base_n, "after_full_rules": full_n,
                        "after_holdout_rules": hold_n,
                        "fixed_full": base_n - full_n, "fixed_holdout": base_n - hold_n})
        for k, key in zip(tot, ["base", "full", "hold", "own_inst"]):
            tot[k] += {"base": base_n, "full": full_n, "hold": hold_n, "own_inst": own_inst}[key]

    agg = {
        "n_rules": len(rules),
        "n_attributed": sum(1 for bad, _ in rules if bad in src["sources"]),
        "cross_fires_other": fires_other,
        "cross_fires_own": fires_own,
        "cross_share_other_pct": round(100 * fires_other / max(1, fires_own + fires_other), 1),
        "rules_firing_outside_source": rules_cross,
        "ext_rule_fires_in_corpus": fires_ext,
        "heldout": {
            "test_lects": TEST_LECTS,
            "baseline_instances": tot["base"],
            "fixed_by_full_rules": tot["base"] - tot["full"],
            "fixed_by_holdout_rules": tot["base"] - tot["hold"],
            "holdout_transfer_share_pct": round(100 * (tot["base"] - tot["hold"]) / max(1, tot["base"] - tot["full"]), 1),
            "own_rule_instances_total": tot["own_inst"],
        },
    }
    out = {"aggregate": agg, "per_rule": per_rule, "heldout_detail": heldout}
    json.dump(out, open(os.path.join(ROOT, "results", "holdout.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(agg, ensure_ascii=False, indent=1))
    for h in heldout:
        print(f"[{h['lect']} {h['lect_name']}] own_rules={h['n_own_rules']} own_inst={h['own_instances']} "
              f"base={h['baseline']} full->{h['after_full_rules']} holdout->{h['after_holdout_rules']}")


if __name__ == "__main__":
    main()
