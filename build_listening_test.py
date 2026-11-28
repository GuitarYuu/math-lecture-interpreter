# -*- coding: utf-8 -*-
"""构建高年级本科生听测材料（Chromatic L3 = Spectra and Smash Products）。

三段 × 三条件：
  A 纯听（无辅助）
  B 原始 ASR 双语字幕（未纠错，模拟通用转写工具）
  C 译席字幕（纠错后双语 + 高年级档解说卡）

产出（results/listening_test/）：
  windows.json          选中的三段窗口
  media/testseg/seg{n}.wav/.mp3
  seg{n}.base.json      条件B：带时间戳的原始转写行 + 译文
  seg{n}.boost.json     条件C：带时间戳的纠错后转写行 + 译文 + 解说
  data.js               播放器数据（拷到课程文件夹与播放器同目录）

断点：每步落盘，已存在即跳过。Usage:
  python build_listening_test.py            # 全流程
  python build_listening_test.py --windows "300-570,900-1170,1500-1770"   # 手动指定窗口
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
from src.llm import GLM

ROOT = os.path.dirname(os.path.abspath(__file__))
LT = os.path.join(ROOT, "results", "listening_test")
MEDIA_SEG = os.path.join(LT, "media")
BV = "BV18B4y1B7kA"          # Chromatic L3
SERIES = "chromatic"
SEG_S = 270                  # 每段 4.5 分钟
GROUP = 15                   # GLM 批大小（行数）


def ffmpeg_cut(wav, start, dur, out_wav):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(start), "-t", str(dur),
                    "-i", wav, "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", out_wav], check=True)
    out_mp3 = out_wav.replace(".wav", ".mp3")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", out_wav, "-q:a", "4", out_mp3], check=True)


def transcribe_ts(model, wav, prompt=None):
    segments, _ = model.transcribe(wav, language="en", beam_size=5, vad_filter=False,
                                   condition_on_previous_text=False, initial_prompt=prompt)
    return [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
            for s in segments if s.text.strip()]


def parse_numbered(text, n):
    """Parse '1. xxx' numbered lines; return list of n strings or None on mismatch."""
    got = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(\d{1,3})\s*[.、:：)]\s*(.*)$", line.strip())
        if m:
            got[int(m.group(1))] = m.group(2).strip()
    if len(got) != n or sorted(got) != list(range(1, n + 1)):
        return None
    return [got[i] for i in range(1, n + 1)]


def glm_numbered(glm, model, temp, sys_prompt, items, max_tokens=4096):
    """Send numbered lines, expect numbered lines back; fallback to originals."""
    user = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))
    r = glm.chat(model, temp, [{"role": "system", "content": sys_prompt},
                               {"role": "user", "content": user}], max_tokens=max_tokens)
    out = parse_numbered(r["text"], len(items))
    return out if out else items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--windows", default=None, help="手动指定三段窗口，秒：\"300-570,900-1170,1500-1770\"")
    args = ap.parse_args()
    os.makedirs(MEDIA_SEG, exist_ok=True)
    cfg = load()
    glm = GLM(cfg["api"])
    mcorr, mtrans = cfg["api"]["model_correct"], cfg["api"]["model_translate"]
    temp = cfg["api"]["temperature"]

    from faster_whisper import WhisperModel
    model = WhisperModel(cfg["asr"]["model"], device="cuda", compute_type="float16", local_files_only=True)

    # ---- 1. whole-lecture timestamped transcription (window selection) ----
    full_path = os.path.join(LT, "full_segments.json")
    wav = os.path.join(ROOT, "media", "full", f"{BV}.wav")
    if os.path.exists(full_path):
        segs = json.load(open(full_path, encoding="utf-8"))
        print("[full] cached")
    else:
        t0 = time.time()
        segs = transcribe_ts(model, wav)
        json.dump(segs, open(full_path, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"[full] {len(segs)} segments in {time.time()-t0:.0f}s")

    # ---- 2. window selection ----
    if args.windows:
        spans = [tuple(map(float, w.split("-"))) for w in args.windows.split(",")]
    else:
        dur = max(s["end"] for s in segs)
        spans = []
        for third in range(3):
            lo, hi = dur * third / 3, dur * (third + 1) / 3
            best, best_n = None, -1
            start = lo
            while start + SEG_S <= hi:
                n = sum(len(s["text"].split()) for s in segs if s["start"] >= start and s["end"] <= start + SEG_S)
                if n > best_n:
                    best, best_n = start, n
                start += 15
            spans.append((round(best, 1), round(best + SEG_S, 1)))
    json.dump(spans, open(os.path.join(LT, "windows.json"), "w", encoding="utf-8"))
    print("[windows]", spans)

    prompt = open(os.path.join(ROOT, "assets", "prompts", f"{SERIES}_asr.txt"), encoding="utf-8").read().strip()
    rules = gl.load_confusions()
    gls = gl.load_domains(cfg["glossary_domains"])
    gblock = gl.glossary_block(gls)

    CORRECT_SYS = ("You are fixing ASR output lines of a graduate mathematics lecture. "
                   "Fix only clearly misheard technical terms/names per the glossary and context. "
                   "Do not rephrase, add or remove content. Keep the same number of lines, "
                   "each prefixed with its index like '3. ...'. Output only the lines.")
    TRANS_SYS = ("你是数学讲座字幕翻译。把编号行逐行译成简体中文：术语按词汇表，数学家人名保留英文，"
                 "忠实原话不增删。保持相同行数，每行前缀编号如 '3. ...'。只输出译文行。")

    data = {"meta": {"bv": BV, "series": SERIES, "seg_s": SEG_S}, "segments": []}
    for n, (a, b) in enumerate(spans, 1):
        seg_id = f"seg{n}"
        out_wav = os.path.join(MEDIA_SEG, f"{seg_id}.wav")
        if not os.path.exists(out_wav):
            ffmpeg_cut(wav, a, b - a, out_wav)

        # base pass (condition B: raw ASR)
        base_p = os.path.join(LT, f"{seg_id}.base.json")
        if os.path.exists(base_p):
            base = json.load(open(base_p, encoding="utf-8"))
        else:
            base = transcribe_ts(model, out_wav)
            t0 = time.time()
            raw = [s["text"] for s in base]
            cn_raw = []
            for i in range(0, len(raw), GROUP):
                cn_raw += glm_numbered(glm, mtrans, temp["translate"], TRANS_SYS, raw[i:i + GROUP])
                time.sleep(1.5)
            for s, c in zip(base, cn_raw):
                s["cn_raw"] = c
            json.dump(base, open(base_p, "w", encoding="utf-8"), ensure_ascii=False)
            print(f"[{seg_id}] base {len(base)} lines, translate {time.time()-t0:.0f}s")

        # boost pass (condition C: hotword + correct)
        boost_p = os.path.join(LT, f"{seg_id}.boost.json")
        if os.path.exists(boost_p):
            boost = json.load(open(boost_p, encoding="utf-8"))
        else:
            boost = transcribe_ts(model, out_wav, prompt=prompt)
            raw = [s["text"] for s in boost]
            det = [gl.apply_confusion_rules(t, rules)[0] for t in raw]
            fixed = []
            for i in range(0, len(det), GROUP):
                fixed += glm_numbered(glm, mcorr, temp["correct"], CORRECT_SYS,
                                      det[i:i + GROUP])
                time.sleep(1.5)
            cn = []
            for i in range(0, len(fixed), GROUP):
                cn += glm_numbered(glm, mtrans, temp["translate"], TRANS_SYS, fixed[i:i + GROUP])
                time.sleep(1.5)
            for s, f, c in zip(boost, fixed, cn):
                s["fixed"], s["cn"] = f, c
            json.dump(boost, open(boost_p, "w", encoding="utf-8"), ensure_ascii=False)
            print(f"[{seg_id}] boost {len(boost)} lines done")

        # explanation (condition C card, undergrad_higher)
        expl_p = os.path.join(LT, f"{seg_id}.explain.txt")
        if not os.path.exists(expl_p):
            from src.explain import explain
            win = "\n".join(f"{s['fixed']}" for s in boost)
            r = explain(glm, cfg["api"]["model_explain"], cfg["api"]["temperature"]["explain"],
                        "undergrad_higher", win, "")
            open(expl_p, "w", encoding="utf-8").write(r["text"])
            time.sleep(2)
        expl = open(expl_p, encoding="utf-8").read()

        data["segments"].append({
            "id": seg_id, "start": a, "end": b, "audio": f"audio/{seg_id}.mp3", "explanation": expl,
            "base": [{"start": s["start"], "end": s["end"], "en": s["text"], "cn": s["cn_raw"]} for s in base],
            "boost": [{"start": s["start"], "end": s["end"], "en": s["fixed"], "cn": s["cn"]} for s in boost],
        })
        json.dump(data, open(os.path.join(LT, "data_build.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"[{seg_id}] assembled")

    js = "window.LT_DATA = " + json.dumps(data, ensure_ascii=False) + ";"
    open(os.path.join(LT, "data.js"), "w", encoding="utf-8").write(js)
    print("[done] data.js written;", len(data["segments"]), "segments")


if __name__ == "__main__":
    main()
