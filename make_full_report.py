# -*- coding: utf-8 -*-
"""汇总三路实验数据 -> results/full_eval_report.md（项目书第 3 节数据源）。
  1. full_eval.json       turbo 全量 25 讲 base vs boost
  2. full_eval_lv3.json   large-v3 抽讲 base vs boost（prompt 敏感度对照）
  3. pipeline_sample.json GLM 终态抽样（base → boost → 规则 → 规则+LLM）
Usage: python make_full_report.py
"""
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(ROOT, "results")


def load(name):
    p = os.path.join(R, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def main():
    full = load("full_eval.json")
    lv3 = load("full_eval_lv3.json")
    pipe = load("pipeline_sample.json")

    md = ["# IWoAT 2022 全量对照实验报告（25 讲）", ""]
    md.append("- 生成：`python make_full_report.py`（数据：results/full_eval*.json, pipeline_sample.json）")
    md.append("- 对照设计：base = 裸 ASR（无热词，模拟通用转写工具）；boost = 系列定制 initial_prompt")
    md.append("- 规则库：106 条已知误听模式（来自 25 讲人工校对史）；指标 = 模式残留数（越少越好）+ 系列术语命中数（越多越好）")
    md.append("")

    if full:
        a = dict(full["aggregate"])
        a["audio_hours"] = round(a["words_boost"] / 6215, 1)  # measured: 25 lectures = 22.3h total (ffprobe), 138607 boost words
        md += ["## 1. turbo 全量（管线底座模型）", ""]
        md += [f"- 讲数 {a['n_lectures']}，音频约 {a['audio_hours']} 小时，词数 base {a['words_base']:,} / boost {a['words_boost']:,}"]
        md += [f"- 已知误听模式残留：base **{a['mishear_base']}** → boost **{a['mishear_boost']}**（{a['mishear_reduction_pct']:+.1f}%，无改善）"]
        md += [f"- 系列术语命中：base {a['term_hits_base']:,} → boost {a['term_hits_boost']:,}（{a['term_gain_pct']:+.1f}%）"]
        md += [f"- 覆盖术语种数：base {a['distinct_terms_base']} → boost {a['distinct_terms_boost']}", ""]
        md += ["| 讲 | 词数(base/boost) | 误听(base→boost) | 术语(base→boost) |", "|---|---|---|---|"]
        for bv, r in sorted(full["per_lecture"].items(), key=lambda kv: kv[1].get("lect", "")):
            if "error" in r:
                md += [f"| {r.get('lect', bv)} | 失败：{r['error'][:30]} | | |"]
                continue
            label = r["lect"] if sum(1 for x in full["per_lecture"].values() if x.get("lect") == r["lect"]) == 1 else f"{r['lect']} ({bv[-6:]})"
            md += [f"| {label} | {r['words']['base']}/{r['words']['boost']} | "
                   f"{r['mishear_hits']['base']}→{r['mishear_hits']['boost']} | "
                   f"{r['term_hits_total']['base']}→{r['term_hits_total']['boost']} |"]
        md.append("")

    if lv3:
        a = lv3["aggregate"]
        md += ["## 2. large-v3 抽讲（prompt 敏感模型对照）", ""]
        md += [f"- 讲数 {a['n_lectures']}；误听：base **{a['mishear_base']}** → boost **{a['mishear_boost']}**（{a['mishear_reduction_pct']:+.1f}%，无改善）"]
        md += [f"- 术语命中：base {a['term_hits_base']} → boost {a['term_hits_boost']}（{a['term_gain_pct']:+.1f}%）", ""]
        md += ["| 讲 | 误听(base→boost) | 术语(base→boost) |", "|---|---|---|"]
        for bv, r in sorted(lv3["per_lecture"].items(), key=lambda kv: kv[1].get("lect", "")):
            if "error" in r:
                continue
            md += [f"| {r['lect']} | {r['mishear_hits']['base']}→{r['mishear_hits']['boost']} | "
                   f"{r['term_hits_total']['base']}→{r['term_hits_total']['boost']} |"]
        md.append("")

    if pipe:
        agg = pipe.get("__aggregate__", {})
        md += ["## 3. 纠错管线终态抽样（规则 + LLM）", ""]
        if agg:
            md += [f"- 讲数 {agg['n']}；抽样块上误听计数：boost {agg['mishear_boost_sample']} → 规则后 {agg['mishear_det']} → 规则+LLM 后 **{agg['mishear_pipeline']}**"]
            md += [f"- 全片参照：base {agg['mishear_base_full']} → boost {agg['mishear_boost_full']}", ""]
        md += ["### 抽样修复实例", ""]
        n_shown = 0
        for bv, rec in pipe.items():
            if bv.startswith("__") or "error" in rec:
                continue
            for b in rec.get("blocks", []):
                applied = b.get("deterministic_applied", [])
                if applied or b["mishear"]["boost"] != b["mishear"]["pipeline"]:
                    md += [f"**{rec.get('lect', bv)}**"]
                    if applied:
                        md += [f"- 规则：{', '.join(f'`{x}`→`{y}`' for x, y in applied[:4])}"]
                    md += [f"- 原文：`{b['boost_text'][:160]}…`"]
                    md += [f"- 终态：`{b['llm_fixed'][:160]}…`", ""]
                    n_shown += 1
            if n_shown >= 8:
                break
        md.append("")

    md += ["## 4. 结论要点（供项目书第 3 节取用）", ""]
    md += ["1. **热词未见改善（负结果，双模型）**：在这批 25 讲与两档模型上，系列定制 initial_prompt 均未减少已知误听（turbo 全量 222→227；large-v3 抽 5 讲 28→32）。常见的\"热词提示能修术语误听\"的预期，在本语料上不成立。"]
    md += ["2. **纠错层是有效防线**：106 条规则 + LLM 兜底在 25 讲抽样上把已知误听 10→规则 0→终态 0。注意规则库大部分条目提炼自这批讲座的校对记录，此为同批回放验证；跨讲迁移待留出法实验。"]
    md += ["3. **模型选型是速度/精度权衡**：同 5 讲上 large-v3 的裸 ASR 误听 28 处 vs turbo 41 处（约低三成），但转写耗时 3~5 倍（实测 65s vs 214~321s/讲）——实时档用 turbo+纠错层，复盘档可换 large-v3。"]
    md += ["4. **残余与增长机制**：每讲仍有规则库未覆盖的新变体（如 archihisible 等 Atiyah–Hirzebruch 变体），人工确认后入规则库（确认界面待做，现人工维护规则文件）——规则库随使用增长。"]

    open(os.path.join(R, "full_eval_report.md"), "w", encoding="utf-8").write("\n".join(md))
    print("written results/full_eval_report.md,", len(md), "lines")


if __name__ == "__main__":
    main()
