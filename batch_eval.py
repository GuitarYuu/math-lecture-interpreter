# -*- coding: utf-8 -*-
"""IWoAT 2022 全量对照实验（25 讲）。

对每讲做两遍转写：
  base  = 裸 ASR（无 initial_prompt，模拟通用转写工具的行为）
  boost = 系列定制热词 prompt（chromatic/infcat，来自 MVT 实战校准）
统计（项目书第 3 节指标）：
  - 已知误听模式出现次数（107 条规则，base vs boost，下降=热词消除）
  - 系列术语命中数（从 prompt 的 Technical terms 列表解析）
  - 产出词数（完整性代理）
断点：每遍转写结果落盘 results/eval/<BV>/<variant>.txt，已有即跳过。
全部本地计算，无 LLM 调用（GLM 终态抽样另跑）。

Usage: python batch_eval.py [--only BV1xT411w7kG ...] [--limit N]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl

ROOT = os.path.dirname(os.path.abspath(__file__))
MEDIA = os.path.join(ROOT, "media", "full")
EVAL = os.path.join(ROOT, "results", "eval")


def download_audio(bv):
    """yt-dlp bestaudio -> 16k mono wav (idempotent on wav)."""
    wav = os.path.join(MEDIA, f"{bv}.wav")
    if os.path.exists(wav) and os.path.getsize(wav) > 100_000:
        return wav
    os.makedirs(MEDIA, exist_ok=True)
    raw = os.path.join(MEDIA, f"{bv}.m4a")
    if not os.path.exists(raw):
        subprocess.run(
            ["yt-dlp", "-f", "ba/b", "--no-playlist", "-o", raw,
             f"https://www.bilibili.com/video/{bv}"],
            check=True, cwd=MEDIA,
        )
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", raw, "-ar", "16000", "-ac", "1",
         "-c:a", "pcm_s16le", wav],
        check=True,
    )
    return wav


def transcribe_file(model, wav, initial_prompt=None):
    """Whole-file transcription (no VAD: Silero misjudges long tails on long lectures;
    both arms treated identically so the comparison stays fair)."""
    segments, _ = model.transcribe(
        wav, language="en", beam_size=5, vad_filter=False,
        condition_on_previous_text=False, initial_prompt=initial_prompt,
    )
    return " ".join(s.text.strip() for s in segments)


def parse_prompt_terms(prompt_path):
    """Extract the 'Technical terms:' list from a series prompt -> eval term list."""
    text = open(prompt_path, encoding="utf-8").read()
    m = re.search(r"Technical terms:\s*(.+?)(?:\. Names:|$)", text, re.S)
    terms = [t.strip() for t in m.group(1).split(",") if t.strip()]
    # drop only tokens too generic to carry signal
    stop = {"MU", "BP", "height", "unit", "counsit", "counit"}
    return [t for t in terms if t.lower() not in stop]


def count_hits(text, patterns):
    low = text.lower()
    return {p: len(re.findall(r"\b" + re.escape(p.lower()) + r"\b", low)) for p in patterns}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None, help="restrict to these BV ids")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--model", default=None, help="override asr model path (e.g. models/large-v3)")
    ap.add_argument("--tag", default=None, help="eval subdir tag (default: turbo run uses results/eval, else results/eval_<tag>)")
    args = ap.parse_args()

    global EVAL
    if args.tag:
        EVAL = os.path.join(ROOT, "results", f"eval_{args.tag}")

    cfg = load()
    if args.model:
        cfg["asr"]["model"] = args.model
    manifest = json.load(open(os.path.join(ROOT, "assets", "iwoat_manifest.json"), encoding="utf-8"))
    items = manifest["items"]
    if args.only:
        items = [i for i in items if i["bv"] in args.only]
    if args.limit:
        items = items[: args.limit]

    rules = gl.load_confusions()
    prompts = {
        s: open(os.path.join(ROOT, "assets", "prompts", f"{s}_asr.txt"), encoding="utf-8").read().strip()
        for s in ("chromatic", "infcat")
    }
    series_terms = {s: parse_prompt_terms(os.path.join(ROOT, "assets", "prompts", f"{s}_asr.txt"))
                    for s in ("chromatic", "infcat")}

    from faster_whisper import WhisperModel
    t0 = time.time()
    model = WhisperModel(cfg["asr"]["model"], device="cuda", compute_type="float16", local_files_only=True)
    print(f"[asr] model loaded in {time.time()-t0:.0f}s", flush=True)

    results = {}
    for item in items:
        bv, series = item["bv"], item["series"]
        out_dir = os.path.join(EVAL, bv)
        os.makedirs(out_dir, exist_ok=True)
        rec_path = os.path.join(out_dir, "rec.json")
        if os.path.exists(rec_path):
            results[bv] = json.load(open(rec_path, encoding="utf-8"))
            print(f"[{bv}] cached", flush=True)
            continue
        try:
            wav = download_audio(bv)
        except Exception as e:  # noqa: BLE001 - keep the batch alive, record failure
            results[bv] = {"error": f"download failed: {e}"}
            json.dump(results[bv], open(rec_path, "w", encoding="utf-8"), ensure_ascii=False)
            print(f"[{bv}] DOWNLOAD FAILED: {e}", flush=True)
            continue
        texts = {}
        for variant, prompt in (("base", None), ("boost", prompts[series])):
            tpath = os.path.join(out_dir, f"{variant}.txt")
            if os.path.exists(tpath):
                texts[variant] = open(tpath, encoding="utf-8").read()
                print(f"[{bv}] {variant} cached", flush=True)
                continue
            t0 = time.time()
            texts[variant] = transcribe_file(model, wav, initial_prompt=prompt)
            open(tpath, "w", encoding="utf-8").write(texts[variant])
            print(f"[{bv}] {variant} {len(texts[variant].split())}w in {time.time()-t0:.0f}s", flush=True)

        # metrics
        def mishear_hits(t):
            return sum(len(re.findall(re.escape(bad), t, re.IGNORECASE)) for bad, _ in rules)

        hits = {v: count_hits(texts[v], series_terms[series]) for v in ("base", "boost")}
        rec = {
            "lect": item["lect"], "series": series, "title": item["title"],
            "words": {v: len(texts[v].split()) for v in ("base", "boost")},
            "mishear_hits": {v: mishear_hits(texts[v]) for v in ("base", "boost")},
            "term_hits_total": {v: sum(hits[v].values()) for v in ("base", "boost")},
            "distinct_terms": {v: sum(1 for n in hits[v].values() if n > 0) for v in ("base", "boost")},
            "n_eval_terms": len(series_terms[series]),
        }
        # which known mishears were eliminated by the prompt arm
        found_base = [bad for bad, _ in rules if re.search(re.escape(bad), texts["base"], re.IGNORECASE)]
        found_boost = [bad for bad, _ in rules if re.search(re.escape(bad), texts["boost"], re.IGNORECASE)]
        rec["mishears_base_list"] = found_base
        rec["mishears_boost_list"] = found_boost
        rec["mishears_eliminated"] = sorted(set(found_base) - set(found_boost))
        results[bv] = rec
        json.dump(rec, open(rec_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"[{bv}] DONE mishear {rec['mishear_hits']['base']}->{rec['mishear_hits']['boost']} "
              f"terms {rec['term_hits_total']['base']}->{rec['term_hits_total']['boost']}", flush=True)

    # ---- summary ----
    ok = [r for r in results.values() if "error" not in r]
    if ok:
        agg = {
            "n_lectures": len(ok),
            "audio_hours": round(sum(r["words"]["boost"] / 6215 for r in ok), 1),  # measured pace: 138607 words over 22.3h (ffprobe)
            "words_base": sum(r["words"]["base"] for r in ok),
            "words_boost": sum(r["words"]["boost"] for r in ok),
            "mishear_base": sum(r["mishear_hits"]["base"] for r in ok),
            "mishear_boost": sum(r["mishear_hits"]["boost"] for r in ok),
            "term_hits_base": sum(r["term_hits_total"]["base"] for r in ok),
            "term_hits_boost": sum(r["term_hits_total"]["boost"] for r in ok),
            "distinct_terms_base": sum(r["distinct_terms"]["base"] for r in ok),
            "distinct_terms_boost": sum(r["distinct_terms"]["boost"] for r in ok),
        }
        agg["mishear_reduction_pct"] = round(100 * (agg["mishear_base"] - agg["mishear_boost"]) / max(1, agg["mishear_base"]), 1)
        agg["term_gain_pct"] = round(100 * (agg["term_hits_boost"] - agg["term_hits_base"]) / max(1, agg["term_hits_base"]), 1)
        out_name = "full_eval.json" if not args.tag else f"full_eval_{args.tag}.json"
        json.dump({"aggregate": agg, "per_lecture": results},
                  open(os.path.join(ROOT, "results", out_name), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print(json.dumps(agg, ensure_ascii=False, indent=1), flush=True)


if __name__ == "__main__":
    main()
