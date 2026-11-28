# -*- coding: utf-8 -*-
"""上台展示·假实时预处理：给定讲座链接，离线生成时间轴演示数据。

管线：yt-dlp 下载音频 → 热词转写（VAD 分段+时间戳）→ 规则+GLM 批量纠错 →
GLM 批量翻译 → 按 ~40s 块生成低年级档解说 → demo_data.js（播放器时间轴）。

硬规矩（上台展示）：字幕与解说的出现时刻全部绑定音频时间轴，绝不早于对应音频讲完。
真实时兜底说明：本项目为上台展示的预演数据，非现场拾音（项目书/方案中如实标注）。

Usage:
  python preprocess_talk.py --url "https://www.bilibili.com/video/BV..." \
      [--blocks 4] [--offset 0] [--download-sections 0-200] [--out demo_out]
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
GROUP = 14  # 每次批量纠错/翻译的行数


MANIFEST = os.path.join(ROOT, "assets", "iwoat_manifest.json")


def detect_series(url):
    """返回 (series, lect_label)：manifest 精确命中 > 标题关键词 > general。"""
    m = re.search(r"BV[0-9A-Za-z]{8,10}", url or "")
    if m:
        try:
            man = json.load(open(MANIFEST, encoding="utf-8"))
            for item in man["items"]:
                if item["bv"] == m.group(0):
                    return item["series"], item["lect"] + "「" + item["title"] + "」"
        except Exception:
            pass
    return None, None


def title_series(title):
    t = (title or "").lower()
    if "chromatic" in t or "色层" in t:
        return "chromatic"
    if "categor" in t or "范畴" in t or "infinity" in t:
        return "infcat"
    if "equivariant" in t or "等变" in t:
        return "equivariant"
    return None


def get_title(url):
    try:
        r = subprocess.run(["yt-dlp", "--print", "title", "--no-download", url],
                           capture_output=True, text=True, timeout=90)
        return (r.stdout or "").strip().splitlines()[-1] if r.stdout.strip() else ""
    except Exception:
        return ""


def synth_prompt_from_glossary(series, topic):
    """无现成提示词文件的系列：从术语表 EN 侧合成热词提示词（冷启动垫底层）。"""
    path = os.path.join(ROOT, "assets", "glossary", "00_equivariant_homotopy.json") \
        if series == "equivariant" else None
    terms = []
    if path and os.path.exists(path):
        d = json.load(open(path, encoding="utf-8"))
        terms = [en for en, _cn in d.get("terms", [])][:45]
    head = "A graduate mathematics lecture"
    if topic:
        head += " on " + topic
    return head + ". Technical terms: " + ", ".join(terms) + "." if terms else head + "."



def download_audio(url, out_wav, sections=None):
    if os.path.exists(out_wav) and os.path.getsize(out_wav) > 100_000:
        print("[dl] cached", flush=True)
        return
    tmp = out_wav.replace(".wav", ".raw")
    cmd = ["yt-dlp", "-f", "ba/b", "--no-playlist"]
    if sections:
        cmd += ["--download-sections", f"*{sections}"]
    cmd += ["-o", tmp, url]
    subprocess.run(cmd, check=True, cwd=os.path.dirname(out_wav) or ".")
    # yt-dlp 可能在模板名后追加自己的扩展名（.m4a/.webm），按前缀找产物
    cands = [p for p in glob_files(tmp.replace(".raw", "")) if not p.endswith(".wav")]
    if not cands:
        raise FileNotFoundError("下载产物未找到：" + tmp)
    src = max(cands, key=os.path.getsize)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ar", "16000", "-ac", "1",
                    "-c:a", "pcm_s16le", out_wav], check=True)


def glob_files(prefix):
    import glob as g
    return sorted(g.glob(prefix + "*"))


def transcribe(wav, model_path, prompt):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_path, device="auto", compute_type="auto")
    segments, _ = model.transcribe(wav, language="en", vad_filter=True,
                                   vad_parameters={"min_silence_duration_ms": 400},
                                   condition_on_previous_text=False,
                                   initial_prompt=prompt)
    out = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
           for s in segments if s.text.strip()]
    print(f"[asr] {len(out)} segments", flush=True)
    return out


def parse_numbered(text, n):
    got = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(\d{1,3})\s*[.、:：)]\s*(.*)$", line.strip())
        if m:
            got[int(m.group(1))] = m.group(2).strip()
    if len(got) != n or sorted(got) != list(range(1, n + 1)):
        return None
    return [got[i] for i in range(1, n + 1)]


def glm_numbered(glm, model, temp, sys_prompt, items, waits=(0, 60, 120, 180)):
    """批量翻译/纠错；429 分钟窗限流时按分钟级等待重试（免费档必需）。"""
    user = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))
    for attempt, wait in enumerate(waits):
        if wait:
            print(f"  [glm] 429 rate-limited, wait {wait}s (attempt {attempt})", flush=True)
            time.sleep(wait)
        try:
            r = glm.chat(model, temp, [{"role": "system", "content": sys_prompt},
                                       {"role": "user", "content": user}], max_tokens=4096)
        except Exception as e:  # noqa: BLE001
            print(f"  [glm] attempt {attempt} failed: {str(e)[:80]}", flush=True)
            continue
        out = parse_numbered(r["text"], len(items))
        if out:
            return out
    return items

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--blocks", type=int, default=4, help="生成多少个 ~40s 演示块")
    ap.add_argument("--offset", type=float, default=0, help="从音频第几秒开始取块")
    ap.add_argument("--download-sections", default=None, help="yt-dlp 只下载该区间，如 0-200")
    ap.add_argument("--out", default=os.path.join(ROOT, "demo_stage"))
    ap.add_argument("--model", default="D:/math-lecture-interpreter/models/turbo")
    ap.add_argument("--series", default="chromatic")
    args = ap.parse_args()
    args.out = os.path.abspath(args.out)

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(os.path.join(args.out, "audio"), exist_ok=True)
    cfg = load()
    glm = GLM(cfg["api"])
    series_det, lect_label = detect_series(args.url)
    if series_det and series_det != args.series:
        print(f"[detect] manifest 命中：系列 {series_det}（覆盖 CLI --series {args.series}）", flush=True)
        args.series = series_det
    elif not series_det:
        title = get_title(args.url)
        series_det = title_series(title)
        if series_det:
            print(f"[detect] 标题关键词判定系列：{series_det}（{title[:40]}）", flush=True)
            args.series = series_det
        else:
            series_det = "general"
            lect_label = "新主题讲座"
    if not lect_label:
        lect_label = args.series

    wav = os.path.join(args.out, "audio", "talk.wav")
    bv_m = re.search(r"BV[0-9A-Za-z]{8,10}", args.url or "")
    local_full = os.path.join(ROOT, "media", "full", bv_m.group(0) + ".wav") if bv_m else None
    need_len = args.blocks * 40.0
    if local_full and os.path.exists(local_full):
        print(f"[local] 整场音频已存在，ffmpeg 精确切割 {args.offset:.0f}s +{need_len:.0f}s", flush=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(args.offset),
                        "-t", str(need_len), "-i", local_full,
                        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav], check=True)
    else:
        download_audio(args.url, wav, args.download_sections)

    prompt_path = os.path.join(ROOT, "assets", "prompts", f"{args.series}_asr.txt")
    if os.path.exists(prompt_path):
        prompt = open(prompt_path, encoding="utf-8").read().strip()[:480]
    else:
        prompt = synth_prompt_from_glossary(args.series, lect_label)
        print(f"[detect] 无现成提示词文件，已从术语表合成（{len(prompt)} 字符）", flush=True)
    segs = transcribe(wav, args.model, prompt)
    cut0 = args.offset if (local_full and os.path.exists(local_full)) else 0.0

    rules_path = os.path.join(ROOT, "assets", "known_confusions.json")
    rules = json.load(open(rules_path, encoding="utf-8"))["rules"]
    gls_path = os.path.join(ROOT, "assets")
    gls = gl.load_domains(os.path.join(ROOT, "assets", "glossary"))
    gblock = gl.glossary_block(gls)

    CORRECT_SYS = ("You are fixing ASR output lines of a graduate mathematics lecture. Fix only "
                   "clearly misheard technical terms/names per the glossary and context. Do not "
                   "rephrase. Same number of lines, each prefixed with its index like '3. ...'.")
    TRANS_SYS = ("你是数学讲座字幕翻译。把编号行逐行译成简体中文：术语按词汇表，人名保留英文，"
                 "忠实原话。保持相同行数，每行前缀编号。只输出译文行。")

    # 组块：~40s 一块（片段下载时 VAD 时间戳是相对片段的；整段下载时才是绝对的）
    # 片段下载模式：VAD 时间戳天然相对片段起点，无需归一化
    blocks, cur = [], []
    for s in segs:
        if s["end"] <= 0 or s["start"] < 0:
            continue
        cur.append(s)
        if cur and s["end"] - cur[0]["start"] >= BLOCK_S:
            blocks.append(cur)
            cur = []
        if len(blocks) >= args.blocks:
            break
    if cur and len(blocks) < args.blocks:
        blocks.append(cur)
    print(f"[blocks] {len(blocks)} blocks", flush=True)

    demo_blocks = []
    for bi, block in enumerate(blocks, 1):
        t_start, t_end = block[0]["start"], block[-1]["end"]
        raw = [s["text"] for s in block]
        det = [gl.apply_confusion_rules(t, rules)[0] for t in raw]
        fixed = glm_numbered(glm, cfg["api"]["model_correct"], cfg["api"]["temperature"]["correct"],
                             CORRECT_SYS, det)
        cn = glm_numbered(glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"],
                          TRANS_SYS, fixed)
        print(f"[block {bi}] {len(block)} segs corrected+translated", flush=True)

        # 解说（低年级档）：块讲完之后才弹出
        from src.explain import explain
        win = "\n".join(fixed)
        r = explain(glm, cfg["api"]["model_explain"], cfg["api"]["temperature"]["explain"],
                    "undergrad_lower", win, "")
        demo_blocks.append({
            "block": bi, "start": round(t_start, 2), "end": round(t_end, 2),
            "explain_at": round(t_end + 1.0, 2),
            "explanation": r["text"],
            "segments": [{"start": round(s["start"], 2),
                          "end": round(s["end"], 2),
                          "en": f, "cn": c, "orig": s["text"]} for s, f, c in zip(block, fixed, cn)],
        })
        time.sleep(2)

    audio_name = "audio/talk.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", wav, "-q:a", "4",
                    os.path.join(args.out, audio_name)], check=True)

    data = {"meta": {"url": args.url, "series": args.series, "lect": lect_label}, "audio": audio_name, "blocks": demo_blocks}
    js = "window.DEMO = " + json.dumps(data, ensure_ascii=False) + ";"
    open(os.path.join(args.out, "demo_data.js"), "w", encoding="utf-8").write(js)
    print(f"[done] {args.out}/demo_data.js + {audio_name} · 总时长 {demo_blocks[-1]['end']:.0f}s · "
          f"{sum(len(b['segments']) for b in demo_blocks)} 段", flush=True)


if __name__ == "__main__":
    main()
