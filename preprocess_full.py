# -*- coding: utf-8 -*-
"""整讲（40~70 分钟）完整预处理：转写 → 规则纠错 → GLM 批量纠错 → 批量翻译 → 分块解说。

与 preprocess_link.py（为几分钟的演示片段设计）的区别：
  1) 转写结果单独落盘（segs.json），识别只做一次；
  2) 每个批次做完立刻存盘（progress.json），中断后从断点接着跑；
  3) 批量化：一次调用处理 BATCH 句，而不是每块 3 次调用——整讲调用量从 ~260 降到 ~70；
  4) 撞限流按分钟级等待，不放弃。
输出：<out>/demo_data.js（单讲格式，与现有播放器兼容）+ <out>/audio/talk.mp3

用法：
  python preprocess_full.py --bv BV18B4y1B7kA --lect "Chromatic L3「Spectra and Smash Products」" --series chromatic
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
BLOCK_S = 40.0
BATCH = 12          # 每次调用处理的句子数
EXPL_BATCH = 1      # 解说每块一次调用

CORRECT_SYS = ("You are fixing ASR output lines of a graduate mathematics lecture. Fix only clearly "
               "misheard technical terms/names using the glossary and mathematical context. Do not "
               "rephrase, do not add or remove content. Output the same number of lines in the same "
               "order, each prefixed with its index like '3. ...'. Output only the lines.")
TRANS_SYS = ("你是数学讲座字幕翻译。把编号行逐行译成简体中文：术语按词汇表，数学家人名保留英文，"
             "忠实原话、不增删内容。输出相同行数、相同顺序，每行前缀编号如 '3. ...'。只输出译文行。")


def parse_numbered(text, n):
    got = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(\d{1,3})\s*[.、:：)]\s*(.*)$", line.strip())
        if m:
            got[int(m.group(1))] = m.group(2).strip()
    if len(got) != n or sorted(got) != list(range(1, n + 1)):
        return None
    return [got[i] for i in range(1, n + 1)]


def glm_batch(glm, model, temp, sys_prompt, items, label):
    """批量调用；解析失败或限流则等待后重试，最终失败返回 None（调用方决定是否缩小批次）。"""
    user = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))
    waits = (0, 30, 90, 180, 300)
    for attempt, wait in enumerate(waits):
        if wait:
            print(f"    [{label}] 重试前等待 {wait}s（第 {attempt} 次）", flush=True)
            time.sleep(wait)
        try:
            r = glm.chat(model, temp, [{"role": "system", "content": sys_prompt},
                                       {"role": "user", "content": user}], max_tokens=4096)
        except Exception as e:  # noqa: BLE001
            print(f"    [{label}] 调用失败: {str(e)[:100]}", flush=True)
            continue
        out = parse_numbered(r["text"], len(items))
        if out:
            return out
        print(f"    [{label}] 返回格式不对，重试", flush=True)
    return None


def glm_batches(glm, model, temp, sys_prompt, items, label):
    """对整份 items 分批处理；某批反复失败则逐句缩小，最后兜底保留原文。"""
    result = list(items)
    for i in range(0, len(items), BATCH):
        chunk = items[i:i + BATCH]
        out = glm_batch(glm, model, temp, sys_prompt, chunk, f"{label} {i}-{i+len(chunk)}")
        if out is None and len(chunk) > 1:
            for j, t in enumerate(chunk):
                single = glm_batch(glm, model, temp, sys_prompt, [t], f"{label} single {i+j}")
                if single:
                    result[i + j] = single[0]
        elif out:
            result[i:i + len(chunk)] = out
        pct = 100 * min(i + BATCH, len(items)) / max(1, len(items))
        print(f"    [{label}] {min(i + BATCH, len(items))}/{len(items)} 句  ({pct:.0f}%)", flush=True)
    return result


def save_json(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--lect", required=True, help="讲次标签，例如 Chromatic L3「Spectra and Smash Products」")
    ap.add_argument("--series", default="chromatic")
    ap.add_argument("--model", default="D:/math-lecture-interpreter/models/large-v3")
    ap.add_argument("--outdir", default=os.path.join(ROOT, "demo_stage_full"))
    ap.add_argument("--audio", default=None, help="覆盖整场音频来源（仅测试用）")
    ap.add_argument("--asr-only", action="store_true",
                    help="只做转写落盘就退出（与 GLM 阶段错峰，GPU 空档时先跑）")
    args = ap.parse_args()

    out = os.path.join(args.outdir, args.bv)
    os.makedirs(os.path.join(out, "audio"), exist_ok=True)
    wav = os.path.join(out, "audio", "talk.wav")
    mp3 = os.path.join(out, "audio", "talk.mp3")
    segs_p = os.path.join(out, "segs.json")
    prog_p = os.path.join(out, "progress.json")

    full_wav = args.audio or os.path.join(ROOT, "media", "full", args.bv + ".wav")
    if not os.path.exists(full_wav):
        sys.exit(f"没有整场音频 {full_wav}，先下载：yt-dlp -f ba/b -o <out> <url> 再转 16k wav")
    if not os.path.exists(wav):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", full_wav, "-ar", "16000", "-ac", "1",
                        "-c:a", "pcm_s16le", wav], check=True)
    if not os.path.exists(mp3):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wav, "-q:a", "4", mp3], check=True)

    cfg = load()
    glm = GLM(cfg["api"])
    rules = gl.load_confusions()

    # ---- 1) 转写（只做一次，结果落盘）----
    if os.path.exists(segs_p):
        segs = json.load(open(segs_p, encoding="utf-8"))
        print(f"[asr] 复用已有转写 {len(segs)} 段", flush=True)
    else:
        from faster_whisper import WhisperModel
        prompt_path = os.path.join(ROOT, "assets", "prompts", f"{args.series}_asr.txt")
        prompt = (open(prompt_path, encoding="utf-8").read().strip()[:480]
                  if os.path.exists(prompt_path) else None)
        model = WhisperModel(args.model, device="cuda", compute_type="float16", local_files_only=True)
        raw, _ = model.transcribe(wav, language="en", vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 400},
                                  condition_on_previous_text=False, initial_prompt=prompt)
        # 过滤幻觉句：音频结束后模型会凭提示词"补"出一句（如 "Thank you."），
        # 时间戳凭空捏造、且 no_speech_prob 很高（实测 0.90，真实句约 0.05）。
        audio_dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav],
            capture_output=True, text=True, check=True).stdout.strip())
        segs, dropped = [], []
        for s in raw:
            t = s.text.strip()
            if not t:
                continue
            beyond = s.end > audio_dur + 0.5
            silent = (s.no_speech_prob or 0) > 0.5
            if beyond or silent:
                dropped.append((round(s.start, 1), round(s.end, 1), round(s.no_speech_prob or 0, 2), t[:50]))
                continue
            segs.append({"start": round(min(s.start, audio_dur), 2), "end": round(min(s.end, audio_dur), 2), "text": t})
        save_json(segs, segs_p)
        save_json(dropped, os.path.join(out, "dropped_hallucinations.json"))
        print(f"[asr] 转写完成 {len(segs)} 段，总时长 {segs[-1]['end']:.0f}s（音频 {audio_dur:.0f}s）；"
              f"丢弃疑似幻觉 {len(dropped)} 段", flush=True)
        for d in dropped[:5]:
            print(f"       丢弃 [{d[0]}-{d[1]}s no_speech={d[2]}] {d[3]}", flush=True)
    if args.asr_only:
        print(f"[asr-only] segs.json 已就绪，退出（GLM 阶段之后补跑同命令去掉 --asr-only）", flush=True)
        return

    # ---- 2) 组块（~40s 一块，全片覆盖）----
    blocks, cur = [], []
    for s in segs:
        cur.append(s)
        if s["end"] - cur[0]["start"] >= BLOCK_S:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    print(f"[blocks] {len(blocks)} 块，{len(segs)} 句", flush=True)

    # ---- 3) 纠错 + 翻译（断点续跑）----
    prog = json.load(open(prog_p, encoding="utf-8")) if os.path.exists(prog_p) else {}
    texts = [s["text"] for s in segs]
    det = [gl.apply_confusion_rules(t, rules)[0] for t in texts]

    if prog.get("stage", "") in ("", "correct") :
        print("[correct] GLM 批量纠错", flush=True)
        fixed = glm_batches(glm, cfg["api"]["model_correct"], cfg["api"]["temperature"]["correct"],
                            CORRECT_SYS, det, "correct")
        save_json({"stage": "corrected", "fixed": fixed}, prog_p)
    else:
        fixed = prog["fixed"]
    if prog.get("stage") != "translated":
        print("[translate] GLM 批量翻译", flush=True)
        cn = glm_batches(glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"],
                         TRANS_SYS, fixed, "translate")
        save_json({"stage": "translated", "fixed": fixed, "cn": cn}, prog_p)
    else:
        cn = prog["cn"]
    prog = json.load(open(prog_p, encoding="utf-8"))

    # ---- 4) 解说（每块一次；逐块存盘）----
    from src.explain import explain
    expl = prog.get("expl", {})
    for bi, block in enumerate(blocks):
        if str(bi) in expl:
            continue
        lo = segs.index(block[0])
        hi = lo + len(block)
        win = "\n".join(prog["fixed"][lo:hi])
        text = None
        for wait in (0, 30, 90, 180):
            if wait:
                time.sleep(wait)
            try:
                r = explain(glm, cfg["api"]["model_explain"], cfg["api"]["temperature"]["explain"],
                            "undergrad_lower", win, "")
                text = r["text"]
                break
            except Exception as e:  # noqa: BLE001
                print(f"    [explain {bi}] {str(e)[:80]}", flush=True)
        expl[str(bi)] = text or "（本段解说生成失败）"
        prog["expl"] = expl
        save_json(prog, prog_p)
        print(f"    [explain] {bi + 1}/{len(blocks)}", flush=True)

    # ---- 5) 输出 ----
    demo_blocks = []
    for bi, block in enumerate(blocks):
        lo = segs.index(block[0])
        hi = lo + len(block)
        demo_blocks.append({
            "block": bi + 1, "start": round(block[0]["start"], 2), "end": round(block[-1]["end"], 2),
            "explain_at": round(block[-1]["end"] + 1.0, 2), "explanation": expl[str(bi)],
            "segments": [{"start": s["start"], "end": s["end"], "en": f, "cn": c, "orig": s["text"]}
                         for s, f, c in zip(segs[lo:hi], prog["fixed"][lo:hi], prog["cn"][lo:hi])],
        })
    data = {"meta": {"url": f"https://www.bilibili.com/video/{args.bv}", "series": args.series,
                     "lect": args.lect},
            "audio": "audio/talk.mp3", "blocks": demo_blocks}
    with open(os.path.join(out, "demo_data.js"), "w", encoding="utf-8") as f:
        f.write("window.DEMO = " + json.dumps(data, ensure_ascii=False) + ";")
    print(f"[done] {out}/demo_data.js — {len(demo_blocks)} 块 {len(segs)} 句，"
          f"覆盖 {demo_blocks[-1]['end']:.0f}s", flush=True)


if __name__ == "__main__":
    main()
