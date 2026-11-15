# -*- coding: utf-8 -*-
"""End-to-end Phase-1 demo: chunked-stream ASR (baseline vs hotword-boosted),
deterministic + LLM mishear correction, CN translation, level-adaptive explanation.

Usage: python run_demo.py [--wav media/clip.wav] [--skip-asr run_cache.json]
"""
import argparse
import difflib
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load, save_json
from src import glossary as gl
from src.asr_stream import StreamingASR
from src.llm import GLM
from src.explain import RollingContext, LISTENER_PROFILES, explain

EVAL_TERMS = [
    # passage-relevant: this clip reviews the axioms of generalized homology theories, then MU
    "axiom", "homology", "homotopy", "suspension", "additivity", "exactness",
    "graded", "tensor", "functor", "CW", "MU", "cohomology", "Whitehead",
    "spectrum", "category", "natural transformation",
]

CORRECT_SYS = (
    "You are fixing automatic speech recognition (ASR) output of a graduate mathematics lecture. "
    "Fix only words that are clearly mishearings of technical terms or names, using the glossary below "
    "and mathematical context. Do not rephrase, do not add or remove content, keep the speaker's style. "
    "Output ONLY the corrected text, nothing else."
)

TRANSLATE_SYS = (
    "你是数学讲座字幕翻译。把英文逐句翻译成简体中文：使用标准中文数学术语（按词汇表），"
    "数学家人名保留英文原文，句子通顺但忠实原话，不增删内容。只输出译文。"
)


def word_diff_count(a, b):
    sm = difflib.SequenceMatcher(None, a.split(), b.split())
    return sum((i2 - i1) + (j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal")


def term_hits(text):
    low = text.lower()
    return {t: len(re.findall(r"\b" + re.escape(t.lower()) + r"\b", low)) for t in EVAL_TERMS}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", default=os.path.join("media", "clip.wav"))
    ap.add_argument("--skip-asr", default=None, help="json with cached ASR passes to skip transcription")
    args = ap.parse_args()

    cfg = load()
    gls = gl.load_domains(cfg["glossary_domains"])
    hotword_prompt = gl.build_hotword_prompt(gls, cfg["hotword_prompt_max_terms"])
    rules = gl.load_confusions()
    glm = GLM(cfg["api"])
    mcorr = cfg["api"]["model_correct"]
    mtrans = cfg["api"]["model_translate"]
    mexpl = cfg["api"]["model_explain"]
    temp = cfg["api"]["temperature"]

    if args.skip_asr:
        with open(args.skip_asr, encoding="utf-8") as f:
            cached = json.load(f)
        base_chunks, boost_chunks = cached["base"], cached["boost"]
        asr_info = cached["asr_info"]
    else:
        asr = StreamingASR(cfg["asr"])
        asr_info = {"backend": asr.device_used, "load_seconds": round(asr.load_seconds, 1)}
        print(f"[asr] backend={asr.device_used} load={asr.load_seconds:.1f}s")
        t0 = time.time()
        base_chunks = list(asr.stream_file(args.wav, cfg["stream"]["chunk_s"], cfg["stream"]["overlap_s"]))
        base_wall = round(time.time() - t0, 1)
        t0 = time.time()
        boost_chunks = list(asr.stream_file(args.wav, cfg["stream"]["chunk_s"], cfg["stream"]["overlap_s"],
                                            initial_prompt=hotword_prompt))
        boost_wall = round(time.time() - t0, 1)
        asr_info.update({"baseline_wall_s": base_wall, "boosted_wall_s": boost_wall})
        save_json({"base": base_chunks, "boost": boost_chunks, "asr_info": asr_info},
                  os.path.join("results", "asr_cache.json"))

    base_text = " ".join(c["text"] for c in base_chunks)
    boost_text = " ".join(c["text"] for c in boost_chunks)

    # ---- ASR quality comparison ----
    hb, hh = term_hits(base_text), term_hits(boost_text)
    rule_hits_base, rule_hits_boost = [], []
    for bad, good in rules:
        if re.search(re.escape(bad), base_text, re.IGNORECASE):
            rule_hits_base.append(bad)
        if re.search(re.escape(bad), boost_text, re.IGNORECASE):
            rule_hits_boost.append(bad)

    # ---- correction pipeline on boosted chunks (incremental cache: results/corrections_cache.json) ----
    cache_path = os.path.join("results", "corrections_cache.json")
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            cache = {c["chunk"]: c for c in json.load(f)}
    gblock = gl.glossary_block(gls)
    corrected, translate_cn, corrections = [], [], []
    prev_en = ""
    for i, c in enumerate(boost_chunks):
        if i in cache:
            e = cache[i]
            corrected.append(e["llm_fixed"])
            translate_cn.append(e["cn"])
            corrections.append(e)
            print(f"[chunk {i}] cached")
            prev_en = e["llm_fixed"]
            continue
        if len(c["text"].split()) < 3:
            # silent/tail chunk: LLM would fabricate content from context, so pass through untouched
            corrected.append(c["text"])
            translate_cn.append("（静音段）")
            corrections.append({
                "chunk": i, "raw": c["text"], "deterministic": [],
                "llm_fixed": c["text"], "llm_seconds": 0.0, "cn": "（静音段）", "cn_seconds": 0.0,
                "words_changed": 0, "skipped_silent": True,
            })
            cache[i] = corrections[-1]
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(list(cache.values()), f, ensure_ascii=False, indent=1)
            print(f"[chunk {i}] silent, skip LLM")
            continue
        det_text, det_applied = gl.apply_confusion_rules(c["text"], rules)
        r = glm.chat(mcorr, temp["correct"], [
            {"role": "system", "content": CORRECT_SYS},
            {"role": "user", "content": f"Glossary (EN terms):\n{gblock}\n\nPrevious sentence (context):\n{prev_en or '(start)'}\n\nASR text:\n{det_text}"},
        ])
        fixed = r["text"].strip().strip('"')
        prev_en = fixed
        rt = glm.chat(mtrans, temp["translate"], [
            {"role": "system", "content": TRANSLATE_SYS},
            {"role": "user", "content": f"Glossary:\n{gblock}\n\nEnglish:\n{fixed}"},
        ])
        cn = rt["text"]
        corrected.append(fixed)
        translate_cn.append(cn)
        corrections.append({
            "chunk": i, "raw": c["text"], "deterministic": det_applied,
            "llm_fixed": fixed, "llm_seconds": r["seconds"], "cn": cn, "cn_seconds": rt["seconds"],
            "words_changed": word_diff_count(c["text"], fixed),
        })
        cache[i] = corrections[-1]
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(list(cache.values()), f, ensure_ascii=False, indent=1)
        print(f"[chunk {i}] asr={c['asr_seconds']}s llm={r['seconds']}+{rt['seconds']}s changed={corrections[-1]['words_changed']}w")

    # ---- rolling context + level-adaptive explanation on the second half ----
    rc = RollingContext(glm, mexpl, temp["explain"], summary_every_n=10**9)  # summaries off: rate-limit pressure
    for c, fixed in zip(boost_chunks, corrected):
        rc.add(c["start"], c["end"], fixed)
    half = boost_chunks[len(boost_chunks) // 2]["start"]
    win = [w for w in rc.window if w[0] >= half] or rc.window[-3:]
    win_text = "\n".join(f"[{w[0]:.0f}-{w[1]:.0f}s] {w[2]}" for w in win)

    joined = " ".join(corrected).lower()
    focus_candidates = [
        ("Lubin-Tate", "Lubin–Tate 普适形变和 Morava E 理论的关系"),
        ("Conner", "Conner–Floyd 定理说了什么，为什么 KU 的形式群是乘法形式群"),
        ("Landweber", "Landweber 正合函子定理的判据到底怎么用"),
        ("Morava", "Morava K 理论的 K(n) 具体是什么"),
        ("formal group", "形式群律在这里为什么重要"),
    ]
    focus = next((f for key, f in focus_candidates if key.lower() in joined), None)

    explanations = {}
    for level in ["undergrad_lower", "grad_allied"]:
        try:
            r = explain(glm, mexpl, temp["explain"], level, win_text, rc.summary)
            explanations[level] = {"label": LISTENER_PROFILES[level]["label"], "text": r["text"], "seconds": r["seconds"]}
            print(f"[explain:{level}] {r['seconds']}s")
        except Exception as e:  # noqa: BLE001 - keep the report alive, explanation is supplementary
            explanations[level] = {"label": LISTENER_PROFILES[level]["label"], "text": f"（生成失败：{e}）", "seconds": None}
            print(f"[explain:{level}] FAILED: {e}")
        time.sleep(15)
    if focus:
        try:
            r = explain(glm, mexpl, temp["explain"], "grad_allied", win_text, rc.summary, focus=focus)
            explanations["focus_detail"] = {"focus": focus, "text": r["text"], "seconds": r["seconds"]}
            print(f"[explain:focus] {r['seconds']}s")
        except Exception as e:  # noqa: BLE001
            explanations["focus_detail"] = {"focus": focus, "text": f"（生成失败：{e}）", "seconds": None}
            print(f"[explain:focus] FAILED: {e}")

    # ---- report ----
    asr_rt = sum(c["asr_seconds"] for c in boost_chunks) / max(1, len(boost_chunks)) / cfg["stream"]["chunk_s"]
    llm_rt = sum((c["llm_seconds"] + c["cn_seconds"]) for c in corrections) / max(1, len(corrections)) / cfg["stream"]["chunk_s"]

    data = {
        "asr_info": asr_info,
        "latency": {
            "chunk_s": cfg["stream"]["chunk_s"],
            "avg_asr_seconds_per_chunk": round(sum(c["asr_seconds"] for c in boost_chunks) / max(1, len(boost_chunks)), 2),
            "asr_realtime_factor": round(asr_rt, 3),
            "avg_llm_seconds_per_chunk": round(sum((c["llm_seconds"] + c["cn_seconds"]) for c in corrections) / max(1, len(corrections)), 2),
            "llm_realtime_factor": round(llm_rt, 3),
        },
        "asr_comparison": {
            "term_hits_baseline": hb, "term_hits_boosted": hh,
            "total_baseline": sum(hb.values()), "total_boosted": sum(hh.values()),
            "confusion_rule_hits_baseline": rule_hits_base,
            "confusion_rule_hits_boosted": rule_hits_boost,
        },
        "corrections": corrections,
        "rolling_summary": rc.summary,
        "explanations": explanations,
        "chunks": [{"start": c["start"], "end": c["end"], "en": fixed, "cn": cn}
                   for c, fixed, cn in zip(boost_chunks, corrected, translate_cn)],
    }
    save_json(data, os.path.join("results", "demo_data.json"))

    md = []
    md.append(f"# 实时数学讲座解释器 — 第一阶段初步结果\n")
    md.append(f"- 素材：IWoAT 2022 Chromatic Lecture 8（BV1xT411w7kG）15:00–18:30 切片，210s")
    md.append(f"- ASR 后端：`{asr_info['backend']}`（加载 {asr_info['load_seconds']}s），分块 {cfg['stream']['chunk_s']}s")
    md.append(f"- 术语库：{len(gls)} 个领域文件，热词 prompt {len(hotword_prompt.split())} 词\n")
    md.append(f"## 1. 延迟（实时可行性）\n")
    md.append(f"| 环节 | 每块平均耗时 | 相对块长（15s） |")
    md.append(f"|---|---|---|")
    md.append(f"| ASR | {data['latency']['avg_asr_seconds_per_chunk']}s | ×{data['latency']['asr_realtime_factor']} |")
    md.append(f"| GLM 纠错+翻译 | {data['latency']['avg_llm_seconds_per_chunk']}s | ×{data['latency']['llm_realtime_factor']} |")
    md.append(f"\nASR+LLM 合计 ≈ 15s 语音约需 {round(data['latency']['asr_realtime_factor']*15 + data['latency']['llm_realtime_factor']*15, 1)}s 处理"
              f"（模拟串行；真实流式下 ASR 与 LLM 可流水线重叠）。\n")
    md.append(f"## 2. ASR 质量：无热词 vs 热词增强\n")
    md.append(f"| 指标 | baseline | 热词增强 |")
    md.append(f"|---|---|---|")
    md.append(f"| 评估术语命中总数 | {data['asr_comparison']['total_baseline']} | **{data['asr_comparison']['total_boosted']}** |")
    md.append(f"| 已知误听模式命中 | {len(rule_hits_base)} 处 {rule_hits_base[:6]} | {len(rule_hits_boost)} 处 |")
    md.append(f"\n<details><summary>逐术语命中</summary>\n\n| 术语 | baseline | 热词 |\n|---|---|---|")
    for t in EVAL_TERMS:
        md.append(f"| {t} | {hb[t]} | {hh[t]} |")
    md.append("\n</details>\n")
    md.append(f"## 3. 纠错样例（确定性规则 + GLM）\n")
    big = sorted(corrections, key=lambda c: -c["words_changed"])[:4]
    for c in big:
        md.append(f"**块 {c['chunk']}（改动 {c['words_changed']} 词）**")
        md.append(f"- ASR 原文：`{c['raw']}`")
        if c["deterministic"]:
            md.append(f"- 确定性规则：{c['deterministic']}")
        md.append(f"- GLM 修正：`{c['llm_fixed']}`")
        md.append(f"- 中文：{c['cn']}\n")
    md.append(f"## 4. 分级解说（同一片段，两种听者）\n")
    md.append(f"- 滚动摘要：{rc.summary}\n")
    for key in ["undergrad_lower", "grad_allied"]:
        e = explanations[key]
        md.append(f"### {e['label']}\n\n{e['text']}\n")
    if "focus_detail" in explanations:
        f = explanations["focus_detail"]
        md.append(f"### 追问补细节（grad_allied）：{f['focus']}\n\n{f['text']}\n")
    md.append(f"## 5. 双语字幕样例（前 4 块）\n")
    for ch in data["chunks"][:4]:
        md.append(f"> **[{ch['start']:.0f}s]** {ch['en']}\n>\n> {ch['cn']}\n")
    with open(os.path.join("results", "demo_report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))
    print("\n[done] results/demo_report.md, results/demo_data.json")
    print(f"[summary] term hits {data['asr_comparison']['total_baseline']} -> {data['asr_comparison']['total_boosted']}; "
          f"ASR ×{data['latency']['asr_realtime_factor']}, LLM ×{data['latency']['llm_realtime_factor']} realtime")


if __name__ == "__main__":
    main()
