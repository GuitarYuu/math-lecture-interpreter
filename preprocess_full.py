# -*- coding: utf-8 -*-
"""整讲（40~70 分钟）完整预处理：转写 → 规则纠错 → GLM 批量纠错 → 批量翻译 → 分块解说。

与 preprocess_link.py（为几分钟的演示片段设计）的区别：
  1) 转写结果单独落盘（segs.json），识别只做一次；别的进程正在转写同一讲时等它，不重复占显存；
  2) 每个批次做完立刻存盘（progress.json，原子写），被杀后从断点接着跑，已译的批次不丢；
  3) 批量化：一次调用处理 BATCH 句，而不是每块 3 次调用——整讲调用量从 ~260 降到 ~70；
  4) 撞限流/网络错误按分钟级等待，不放弃；
  5) ASR 常把一句话从中间切成两行，中文语序下这两半没法分开译，模型会把两行合成一行并重新
     编号（温度 0.25 下确定性复现，干等重试没用）。提示词里明令禁止合并；仍对不上就对半拆批
     （小批次里模型就肯逐行译了），直到单句。兜底一律不给上下文：试过"整句翻译后按切点切开"
     和"带前后行的单句"，flash 都会把整句塞进第一行、再凭空编出第二行。
输出：<out>/demo_data.js（单讲格式，与现有播放器兼容）+ <out>/audio/talk.mp3

用法：
  python preprocess_full.py --bv BV18B4y1B7kA --lect "Chromatic L3「Spectra and Smash Products」" --series chromatic
  加 --asr-only：只转写落盘就退出（GPU 预转写，GLM 阶段之后补跑同命令）
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl
from src.llm import GLM

ROOT = os.path.dirname(os.path.abspath(__file__))
BLOCK_S = 40.0
BATCH = 12          # 每次调用处理的句子数
ERR_WAITS = (30, 90, 180, 300, 300, 300)   # 调用出错（限流/网络）后的等待

CORRECT_SYS = ("You are fixing ASR output lines of a graduate mathematics lecture. Fix only clearly "
               "misheard technical terms/names using the glossary and mathematical context. Do not "
               "rephrase, do not add or remove content. Output the same number of lines in the same "
               "order, each prefixed with its index like '3. ...'. Output only the lines.")
TRANS_SYS = ("你是数学讲座的实时字幕翻译。输入是连续的字幕行，每行是一条独立字幕，有各自的时间轴，"
             "会在不同时刻单独显示。把每行译成简体中文：术语按词汇表，数学家人名保留英文，忠实原话、不增删内容。\n"
             "硬性规则：\n"
             "1. 逐行对译，输出行数必须与输入完全相同，每行以原编号开头，如 '3. 译文'。\n"
             "2. 有的行在句子中间被时间切断（行尾没有标点，意思在下一行接着）。遇到这种行：先看下一行、"
             "把整句想好通顺的译法，再在对应切点的位置分开，本行只写切点之前说到的部分。相邻两行接起来读"
             "必须是一句通顺的话。绝对不能把两行合成一行，也不能把一行拆成两行。\n"
             "3. 只输出译文行，不要解释。")

NUM_RE = re.compile(r"^\s*[*_`#>\s]*(?:\[|\(|【)?\s*(?:line\s*|第\s*)?(\d{1,3})\s*(?:行\s*)?"
                    r"(?:\.(?![\d.])|[、:：)）\]】—\-|])\s*(.*)$", re.IGNORECASE)


def parse_numbered(text, n):
    """把 '编号. 内容' 的多行输出解析成 n 条；容忍 markdown 装饰、各种编号符号与折行续行。
    行数或编号对不上返回 None。"""
    got, cur = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = NUM_RE.match(line)
        if m:
            cur = int(m.group(1))
            body = re.sub(r"^\*+\s*", "", m.group(2).strip())
            if cur in got:                      # 同一编号出现两次：当折行续行
                got[cur] = join_wrap(got[cur], body)
            else:
                got[cur] = body
        elif cur is not None and got[cur] and not re.search(r"[。！？.!?\*]$", got[cur]) \
                and not re.match(r"[（(【\[*#\-—]|注[:：]|note[:：]", line, re.IGNORECASE):
            got[cur] = join_wrap(got[cur], line)   # 没编号的折行续行并入上一条（带注释口吻的不并）
    if sorted(got) != list(range(1, n + 1)):
        return None
    out = [re.sub(r"\*+\s*$", "", got[i]).strip() for i in range(1, n + 1)]
    return out if all(out) else None


def join_wrap(a, b):
    return a + ("" if re.search(r"[\u4e00-\u9fff，。！？；：、）]", a) else " ") + b


def numbered(items):
    return "\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))


def plausible(en, cn):
    """译文长度闸门：中文通常只有英文的三分之一长（实测 81 行中位 0.33、最大 0.54），
    明显更长多半是把别行的内容也译进来了。只是软信号：长句译文翻倍才抓得住，抓不住的
    "轻微抢译下一行"只能靠人工抽查 notes["suspect"]。"""
    return len(cn) <= 0.7 * len(en) + 8


def glm_batch(glm, model, temp, sys_prompt, user, n, label):
    """一次调用。网络/限流出错按分钟级等待重试；返回与输入对不上最多再试一次
    （多半是确定性的合并，干等没用），再不行返回 None 交给调用方拆批。"""
    errors, bad = 0, 0
    while True:
        try:
            r = glm.chat(model, temp, [{"role": "system", "content": sys_prompt},
                                       {"role": "user", "content": user}], max_tokens=4096)
        except Exception as e:  # noqa: BLE001
            if errors >= len(ERR_WAITS):
                print(f"    [{label}] 多次调用失败，放弃这一批", flush=True)
                return None
            wait = ERR_WAITS[errors]
            errors += 1
            print(f"    [{label}] 调用失败（{str(e)[:80]}），{wait}s 后重试", flush=True)
            time.sleep(wait)
            continue
        out = parse_numbered(r["text"], n)
        if out:
            return out
        bad += 1
        print(f"    [{label}] 返回与输入对不上（要 {n} 行）：{r['text'][:110]!r}", flush=True)
        if bad >= 2:
            return None
        time.sleep(2)


def glm_batches(glm, model, temp, sys_prompt, items, label, done=None, result=None,
                check=None, notes=None):
    """对整份 items 分批处理，每批（或拆分后的子批）一成功就回调 done(i, lines) 存盘。

    某批行数对不上，或 check 判定其中有不可信的行 → 对半拆再试（保住上下文），直到单句。
      单句也解析不了 → 保留 items 原文，行号记进 notes["fallback"]；
      单句只是没过 check   → 照用，行号记进 notes["suspect"]（事后人工抽查）。
    """
    result = [None] * len(items) if result is None else list(result)
    notes = notes if notes is not None else {}
    queue = deque((i, min(i + BATCH, len(items))) for i in range(0, len(items), BATCH))
    while queue:
        a, b = queue.popleft()
        if all(result[k] is not None for k in range(a, b)):
            continue
        chunk = items[a:b]
        lab = f"{label} {a}-{b}"
        out = glm_batch(glm, model, temp, sys_prompt, numbered(chunk), len(chunk), lab)
        bad = [k for k in range(a, b) if out and check and not check(items[k], out[k - a])]
        if out is not None and not bad:
            pass                                   # 正常通过
        elif len(chunk) > 1:                       # 对不上 / 有可疑行 → 对半拆
            if out is not None:
                print(f"    [{lab}] 第 {bad[0]} 行与原文长短对不上，拆开重译", flush=True)
            mid = (a + b) // 2
            queue.appendleft((mid, b))
            queue.appendleft((a, mid))
            continue
        elif out is None:
            out = [items[a]]
            notes.setdefault("fallback", []).append(a)
        else:
            notes.setdefault("suspect", []).append(a)
        result[a:b] = out
        if done:
            done(a, out)
        print(f"    [{label}] {sum(t is not None for t in result)}/{len(items)} 句", flush=True)
    return result


def lecture_terms(texts, cap=130):
    """本讲实际出现的术语对照，按首次出现排序。词汇表各领域的术语 + 定义速查词条的中文译名，
    同一术语以速查为准（字幕和右侧面板要叫同一个名字；词汇表里 suspension spectrum 是"悬挂谱"，
    速查面板是"悬置谱"）。速查词条的 aliases 把相关词也拉齐（suspension → 悬置，不然同一句里
    "进行悬挂"和"悬置谱"混着出现）。"""
    low = "\n".join(texts).lower()
    found = {}   # 术语(小写) -> (首次位置, 原文, 中文)

    def where(en):
        return re.search(r"(?<![a-z])" + re.escape(en.lower()) + r"(?![a-z])", low)

    for g in gl.load_domains().values():
        for en, cn in g["terms"]:
            m = where(en)
            if m and (en.lower() not in found or len(en) > len(found[en.lower()][1])):
                found[en.lower()] = (m.start(), en, cn)
    kb = json.load(open(os.path.join(ROOT, "assets", "kb_definitions.json"), encoding="utf-8"))
    for key, d in kb.items():
        canon = key.replace("_", " ")
        m = where(canon)
        if m or any(t.lower() in low for t in d.get("triggers", [canon])):
            found[canon.lower()] = (m.start() if m else 0, canon, d["cn"])
        for en, cn in d.get("aliases", {}).items():
            m = where(en)
            if m:
                found[en.lower()] = (m.start(), en, cn)
    return [(en, cn) for _, en, cn in sorted(found.values())][:cap]


def translate_sys(texts):
    """翻译阶段的系统提示词：基础规则 + 本讲术语对照。"""
    terms = lecture_terms(texts)
    return TRANS_SYS + ("\n术语对照：" + "，".join(f"{en}={c}" for en, c in terms) if terms else ""), len(terms)


def save_json(obj, path):
    """原子写：先写临时文件再替换，被杀也不会留下半截 json 让断点续跑崩掉。"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def media_duration(path):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True).stdout.strip())


def ffmpeg_to(src, dst, opts):
    """转码到 dst；已存在就跳过。先写临时文件并核对时长，避免把上次被杀留下的半截文件当成品。"""
    if os.path.exists(dst):
        return
    tmp = dst + ".tmp" + os.path.splitext(dst)[1]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, *opts, tmp], check=True)
    if abs(media_duration(tmp) - media_duration(src)) > 2.0:
        os.remove(tmp)
        sys.exit(f"转码时长对不上：{src} -> {dst}")
    os.replace(tmp, dst)


def transcribe(wav, out, args, model_path):
    """整场转写并落盘。同一讲同时只允许一个进程占用 GPU：靠 asr.lock 互斥。"""
    segs_p = os.path.join(out, "segs.json")
    lock_p = os.path.join(out, "asr.lock")
    if os.path.exists(segs_p):
        return load_json(segs_p, None)
    while os.path.exists(lock_p) and time.time() - os.path.getmtime(lock_p) < 3 * 3600:
        print("[asr] 另一个进程正在转写这一讲，等它落盘…", flush=True)
        time.sleep(20)
        if os.path.exists(segs_p):
            return load_json(segs_p, None)
    from faster_whisper import WhisperModel
    prompt_path = os.path.join(ROOT, "assets", "prompts", f"{args.series}_asr.txt")
    prompt = (open(prompt_path, encoding="utf-8").read().strip()[:480]
              if os.path.exists(prompt_path) else None)
    open(lock_p, "w").write(str(os.getpid()))
    try:
        model = WhisperModel(model_path, device="cuda", compute_type="float16", local_files_only=True)
        raw, _ = model.transcribe(wav, language="en", vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 400},
                                  condition_on_previous_text=False, initial_prompt=prompt)
        # 过滤幻觉句：音频结束后模型会凭提示词"补"出一句（如 "Thank you."），
        # 时间戳凭空捏造、且 no_speech_prob 很高（实测 0.90，真实句约 0.05）。
        audio_dur = media_duration(wav)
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
        return segs
    finally:
        if os.path.exists(lock_p):
            os.remove(lock_p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--lect", required=True, help="讲次标签，例如 Chromatic L3「Spectra and Smash Products」")
    ap.add_argument("--series", default="chromatic")
    ap.add_argument("--model", default=os.path.join(ROOT, "models", "large-v3"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "demo_stage_full"))
    ap.add_argument("--audio", default=None, help="覆盖整场音频来源（仅测试用）")
    ap.add_argument("--asr-only", action="store_true",
                    help="只做转写落盘就退出（与 GLM 阶段错峰，GPU 空档时先跑）")
    args = ap.parse_args()

    out = os.path.join(args.outdir, args.bv)
    os.makedirs(os.path.join(out, "audio"), exist_ok=True)
    wav = os.path.join(out, "audio", "talk.wav")
    mp3 = os.path.join(out, "audio", "talk.mp3")
    prog_p = os.path.join(out, "progress.json")

    full_wav = args.audio or os.path.join(ROOT, "media", "full", args.bv + ".wav")
    if not os.path.exists(full_wav):
        sys.exit(f"没有整场音频 {full_wav}，先下载：yt-dlp -f ba/b -o <out> <url> 再转 16k wav")
    ffmpeg_to(full_wav, wav, ["-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le"])
    ffmpeg_to(wav, mp3, ["-q:a", "4"])

    # ---- 1) 转写（只做一次，结果落盘）----
    segs = transcribe(wav, out, args, args.model)
    if segs is None:
        sys.exit("转写没有产出任何句子")
    if args.asr_only:
        print(f"[asr-only] segs.json 已就绪，退出（GLM 阶段之后补跑同命令去掉 --asr-only）", flush=True)
        return

    cfg = load()
    glm = GLM(cfg["api"])
    rules = gl.load_confusions()
    n = len(segs)
    prog = load_json(prog_p, {})

    # ---- 2) 组块（~40s 一块，全片覆盖）----
    blocks, cur = [], []
    for s in segs:
        cur.append(s)
        if s["end"] - cur[0]["start"] >= BLOCK_S:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    print(f"[blocks] {len(blocks)} 块，{n} 句", flush=True)

    # ---- 3) 纠错 + 翻译（每批存盘，断点续跑）----
    # 进度里 *_part 是按句号存的半成品（"36": "…"），做完整批才换成列表 fixed / cn。
    def partial(key):
        if isinstance(prog.get(key), list) and len(prog[key]) == n:
            return list(prog[key])
        part = prog.get(key + "_part") or {}
        return [part.get(str(i)) for i in range(n)]

    def ckpt(key):
        def done(i, lines):
            part = prog.setdefault(key + "_part", {})
            for k, t in enumerate(lines):
                part[str(i + k)] = t
            prog["stage"] = key if key == "fixed" else "translating"
            save_json(prog, prog_p)
        return done

    texts = [s["text"] for s in segs]
    det = [gl.apply_confusion_rules(t, rules)[0] for t in texts]
    fixed = partial("fixed")
    if None in fixed:
        print("[correct] GLM 批量纠错", flush=True)
        notes = {}
        fixed = glm_batches(glm, cfg["api"]["model_correct"], cfg["api"]["temperature"]["correct"],
                            CORRECT_SYS, det, "correct", done=ckpt("fixed"), result=fixed, notes=notes)
        prog.update({"stage": "corrected", "fixed": fixed, "correct_notes": notes})
        prog.pop("fixed_part", None)
        save_json(prog, prog_p)

    cn = partial("cn")
    if None in cn:
        trans_sys, n_terms = translate_sys(fixed)
        print(f"[translate] GLM 批量翻译（本讲术语对照 {n_terms} 条）", flush=True)
        notes = {}
        cn = glm_batches(glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"],
                         trans_sys, fixed, "translate", done=ckpt("cn"), result=cn,
                         check=plausible, notes=notes)
        prog.update({"stage": "translated", "cn": cn, "cn_notes": notes})
        prog.pop("cn_part", None)
        save_json(prog, prog_p)
        if notes:
            print(f"[translate] 需要抽查的行：{notes}", flush=True)
    prog = load_json(prog_p, prog)

    # ---- 4) 解说（每块一次；逐块存盘）----
    from src.explain import explain
    base = [sum(len(b) for b in blocks[:bi]) for bi in range(len(blocks))]   # 每块首句在 segs 里的下标
    expl = prog.get("expl", {})
    for bi, block in enumerate(blocks):
        if str(bi) in expl:
            continue
        lo, hi = base[bi], base[bi] + len(block)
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
        lo, hi = base[bi], base[bi] + len(block)
        demo_blocks.append({
            "block": bi + 1, "start": round(block[0]["start"], 2), "end": round(block[-1]["end"], 2),
            "explain_at": round(block[-1]["end"] + 1.0, 2), "explanation": expl[str(bi)],
            "segments": [{"start": s["start"], "end": s["end"], "en": f, "cn": c, "orig": s["text"]}
                         for s, f, c in zip(segs[lo:hi], prog["fixed"][lo:hi], prog["cn"][lo:hi])],
        })
    data = {"meta": {"url": f"https://www.bilibili.com/video/{args.bv}", "series": args.series,
                     "lect": args.lect},
            "audio": "audio/talk.mp3", "blocks": demo_blocks}
    tmp = os.path.join(out, "demo_data.js.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.DEMO = " + json.dumps(data, ensure_ascii=False) + ";")
    os.replace(tmp, os.path.join(out, "demo_data.js"))
    print(f"[done] {out}/demo_data.js — {len(demo_blocks)} 块 {n} 句，"
          f"覆盖 {demo_blocks[-1]['end']:.0f}s", flush=True)


if __name__ == "__main__":
    main()
