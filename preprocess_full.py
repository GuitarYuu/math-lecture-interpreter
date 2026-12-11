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
import difflib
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
CTX = 3             # 续跑补译时，每段缺失的行前后各带几行上下文
AUDIT_ROUNDS = 2    # 审校遍数：单遍总会漏，第二遍在更干净的文本上还能再抓一批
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
AUDIT_SYS = ("你在校对一场研究生数学讲座（稳定同伦论、谱、范畴论方向）的语音识别稿。稿子已经做过一轮纠错，"
             "但仍有漏网的误听：讲者带口音，识别模型把数学术语、人名听成了别的英文词或不像词的音节"
             "（例如 an operad 被听成 Alphared，Hurewicz 被听成 Hurwitz，graded 被听成 gradient）。\n"
             "逐行检查，把仍然明显是误听的术语、人名、记号改成正确的。要求：\n"
             "1. 只改误听的词，其余原样照抄；口语、语法错误、重复、不通顺一律不动，不增删内容。\n"
             "2. 改成的词必须是和讲座题目、上下文相符的数学术语或人名。不要把听错的词改成"
             "\"读起来像英文单词\"的东西：一场讲幂零定理（nilpotence theorem）的讲座里，"
             "被听成 Neotherian theorem 的就该是 nilpotence theorem，而不是 Noetherian theorem。\n"
             "3. 这份稿子之前经过的一轮自动纠错自己也会改错——把听错的词换成了另一个错的词"
             "（讲 nilpotents 的一句被改成了 neoproduct）。遇到不像术语的词，要回头想讲者实际说的是什么。\n"
             "4. 人名优先从下面给出的常见人名里找，并连同上下文里的其他人名一起核对"
             "（幂零定理是 Devinatz、Hopkins、Smith 三人的）；不在表里又拿不准的人名保留原样。\n"
             "5. 没把握就不改：拿不准讲者说的是什么时保留原样。\n"
             "6. 输出行数与输入相同，每行以原编号开头，如 '3. ...'。只输出这些行。")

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
                check=None, notes=None, reject_suspect=False):
    """对整份 items 分批处理，每批（或拆分后的子批）一成功就回调 done(i, lines) 存盘。

    某批行数对不上，或 check 判定其中有不可信的行 → 对半拆再试（保住上下文），直到单句。
      单句也解析不了 → 保留 items 原文，行号记进 notes["fallback"]；
      单句只是没过 check   → 默认照用、记进 notes["suspect"]；reject_suspect=True 时保留原文、
                             记进 notes["rejected"]（审校阶段用：改得面目全非的行不如不改）。
    """
    result = [None] * len(items) if result is None else list(result)
    notes = notes if notes is not None else {}
    # 续跑时只补缺的行：每段连续缺失的行前后各带 CTX 行上下文。按固定的整批重译既费调用，
    # 又会让已经没问题的译文跟着变；全新开始时（全缺）等价于按 BATCH 连续切批。
    n, spans, k = len(items), [], 0
    while k < n:
        if result[k] is None:
            j = k
            while j < n and result[j] is None:
                j += 1
            lo, hi = max(0, k - CTX), min(n, j + CTX)
            if spans and lo <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], hi)    # 两段缺的行挨得近，连成一段
            else:
                spans.append([lo, hi])
            k = j
        else:
            k += 1
    queue = deque((s, min(hi, s + BATCH)) for lo, hi in spans for s in range(lo, hi, BATCH))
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
        elif reject_suspect:
            out = [items[a]]
            notes.setdefault("rejected", []).append(a)
        else:
            notes.setdefault("suspect", []).append(a)
        result[a:b] = out
        if done:
            done(a, out)
        print(f"    [{label}] {sum(t is not None for t in result)}/{len(items)} 句", flush=True)
    return result


def word_edits(old, new):
    """一行改动前后的词级差异 [(错, 对), ...]；改动面太大（词序列相似度 < 0.6）返回 None，视为不可信。"""
    a, b = old.split(), new.split()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.ratio() < 0.6:
        return None
    return [(" ".join(a[i1:i2]), " ".join(b[j1:j2]))
            for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def audit_sys(lect=""):
    """审校阶段的系统提示词：专找漏网的误听，并附上本领域的英文术语表和人名表——
    识别听错的词，正确的那个多半就在表里（operad、Hurewicz 都在，但第一轮纠错没带词表）。
    人名表也必须给：不给的话模型会现猜（David Nance Hopkins 被改成 Daniel Hopkins，
    而幂零定理是 Devinatz–Hopkins–Smith 的）。"""
    seen, kept, names = set(), [], []
    for name in ("geometry_topology", "algebra_number_theory", "common"):
        for en, cn in gl.load_domains([name]).get(name, {"terms": []})["terms"]:
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9 \-/']*", en) and en.lower() not in seen:
                seen.add(en.lower())
                kept.append(en)
            if en == cn and re.fullmatch(r"[A-Z][A-Za-z.\- ]+", en) and en not in names:
                names.append(en)          # 通用词表里的纯人名条目（Hurewicz、Quillen…）
    names += [n for n in gl.NAMES + gl.AUDIT_EXTRA_NAMES if n not in names]
    # 讲座题目必须给：没有它，模型会把听错的词"修"成一个读得通的英文词
    # （讲 nilpotence theorem 的那一讲，Neotherian theorem 被改成了 Noetherian theorem）。
    return (AUDIT_SYS + (f"\n这场讲座的题目是：{lect}。" if lect else "")
            + "\n本领域常见人名（优先从中选）：" + ", ".join(names)
            + "\n本领域常见术语（供参照，不限于这些）：" + ", ".join(kept))


def lecture_terms(texts, cap=200):   # 上限 130 在词库扩到 87 条后不够用（K-理论整讲 137 条），超出的会被悄悄丢掉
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


def holder_transcribing(pid):
    """锁的持有者是否还活着、而且确实在跑 preprocess_full。
    只查 PID 存不存在不够：机器重启后 PID 可能被别的进程复用。查询本身失败按"还在"处理（宁可多等）。"""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                       capture_output=True, text=True, timeout=60)
    return r.returncode != 0 or "preprocess_full" in (r.stdout or "")


def transcribe(wav, out, args, model_path):
    """整场转写并落盘。同一讲同时只允许一个进程占用 GPU：靠 asr.lock 互斥。"""
    segs_p = os.path.join(out, "segs.json")
    lock_p = os.path.join(out, "asr.lock")
    if os.path.exists(segs_p):
        return load_json(segs_p, None)
    while os.path.exists(lock_p):
        # 锁里记着持有进程的 PID：进程还在就等它（不重复占显存）；进程已死（队列被杀）就清掉锁
        # 自己转写，不能傻等——锁的修改时间不会随转写进度刷新。
        try:
            holder = int(open(lock_p).read().strip())
        except (OSError, ValueError):
            holder = None
        fresh = time.time() - os.path.getmtime(lock_p) < 6 * 3600
        busy = fresh and (holder is None or holder_transcribing(holder))
        if not busy:
            print("[asr] asr.lock 的持有进程已不在，清掉锁自己转写", flush=True)
            os.remove(lock_p)
            break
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
        # 过滤幻觉句：音频结束后模型会凭提示词"补"出一句（如 "Thank you."），时间戳凭空捏造
        # （实测超出音频结尾 30 秒）、no_speech_prob 很高（0.90，多数真实句约 0.05）。两条线都放宽过：
        #  - "超出音频时长"留 5 秒余量：录音结尾真话的时间戳常略微溢出（L10 末句溢出 1.2 秒，曾被误杀）；
        #  - no_speech_prob 阈值从 0.5 提到 0.85：K-理论那一讲的讲者声音偏低，两段共 8 句真话
        #    （"a definition due to…"）落在 0.54~0.65，曾被整段丢掉。
        # 每段的 no_speech_prob 存进 segs.json（nsp），供事后分析或给低置信的字幕做标记。
        audio_dur = media_duration(wav)
        segs, dropped = [], []
        for s in raw:
            t = s.text.strip()
            if not t:
                continue
            beyond = s.end > audio_dur + 5.0
            silent = (s.no_speech_prob or 0) > 0.85
            if beyond or silent:
                dropped.append((round(s.start, 1), round(s.end, 1), round(s.no_speech_prob or 0, 2), t[:80]))
                continue
            segs.append({"start": round(min(s.start, audio_dur), 2), "end": round(min(s.end, audio_dur), 2),
                         "text": t, "nsp": round(s.no_speech_prob or 0, 2)})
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


def make_blocks(segs):
    """~40s 一块，全片覆盖。"""
    blocks, cur = [], []
    for s in segs:
        cur.append(s)
        if s["end"] - cur[0]["start"] >= BLOCK_S:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def block_starts(blocks):
    """每块首句在 segs 里的下标。"""
    return [sum(len(b) for b in blocks[:bi]) for bi in range(len(blocks))]


def stage(prog, prog_p, key, n, run, label):
    """某个 GLM 阶段的结果列表：做完了直接返回；没做完就用 run(result, done) 补齐。

    进度里 <key>_part 是按句号存的半成品（"36": "…"），做完整阶段才换成列表 <key>。
    每批经 done(i, lines) 落盘，被杀后已做的不丢。
    """
    if isinstance(prog.get(key), list) and len(prog[key]) == n:
        return prog[key]
    part = prog.get(key + "_part") or {}
    result = [part.get(str(i)) for i in range(n)]

    def done(i, lines):
        part = prog.setdefault(key + "_part", {})
        for k, t in enumerate(lines):
            part[str(i + k)] = t
        prog["stage"] = label
        save_json(prog, prog_p)

    result = run(result, done)
    prog[key] = result
    prog.pop(key + "_part", None)
    save_json(prog, prog_p)
    return result


def invalidate_dependents(prog, blocks, changed):
    """fixed 里的这些行变了：让依赖旧文本的译文、解说失效，之后各阶段只补这些行。
    返回受影响的解说块号。"""
    cn = prog.pop("cn", None)
    part = {str(i): t for i, t in enumerate(cn) if t is not None} if isinstance(cn, list) \
        else dict(prog.get("cn_part") or {})
    for i in changed:
        part.pop(str(i), None)
    if isinstance(cn, list) or part:
        prog["cn_part"] = part
    start = block_starts(blocks)
    touched = sorted({bi for bi in range(len(blocks)) for i in changed
                      if start[bi] <= i < start[bi] + len(blocks[bi])})
    for bi in touched:
        prog.get("expl", {}).pop(str(bi), None)
    return touched


def apply_audit(prog, blocks, pre, audited):
    """审校结果落盘：换掉 fixed，记下每处改动，并让依赖旧文本的译文、解说失效。"""
    changed = [i for i, (a, b) in enumerate(zip(pre, audited)) if a != b]
    edits = []
    for i in changed:
        e = word_edits(pre[i], audited[i])
        edits.append({"line": i, "edits": e if e is not None else [[pre[i], audited[i]]]})
    prog.update({"fixed": list(audited), "fixed_pre_audit": list(pre),
                 "audit_edits": edits, "audited": True,
                 # 标记：这一讲后续的翻译、解说拿到的都是审校后的文本（2026-12-05 之前的管线没有，
                 # 那时审校的改动传不到翻译，补审工具要据此刻把早先各轮改过的行重译）。
                 "audit_handoff": "fixed"})
    prog.pop("audit", None)
    return changed, edits, invalidate_dependents(prog, blocks, changed)


def audit_round(glm, cfg, blocks, prog, prog_p, lect, rnd):
    """对 prog["fixed"] 的当前文本做第 rnd 遍审校并落盘：换掉 fixed、记录每处词级改动、
    让依赖旧文本的译文与解说失效。返回 (changed, edits)。管线和 tools/audit_lecture.py 共用。

    为什么要审不止一遍：单遍总会漏（K-理论一遍改了 104 行，仍漏掉成片的 counter / join /
    function），同一份文本再审一遍还能再抓一批（L10 二轮又改对 14 行）。
    第 1 遍的改动记在 audit_edits，之后各遍记在 audit_edits_round<N>。
    """
    api = cfg["api"]
    n = len(prog["fixed"])
    flag = "audited" if rnd == 1 else f"audited_round{rnd}"
    key = "audit" if rnd == 1 else f"audit{rnd}"
    pre = list(prog["fixed"])
    audited = stage(prog, prog_p, key, n, lambda r, d: glm_batches(
        glm, api["model_correct"], api["temperature"].get("audit", 0.3), audit_sys(lect), pre, key,
        done=d, result=r, check=lambda a, b: word_edits(a, b) is not None, reject_suspect=True,
        notes=prog.setdefault("audit_notes", {})), key)
    if rnd == 1:
        changed, edits, _ = apply_audit(prog, blocks, pre, audited)
    else:
        changed = [i for i, (a, b) in enumerate(zip(pre, audited)) if a != b]
        edits = [{"line": i, "edits": word_edits(pre[i], audited[i]) or [[pre[i], audited[i]]]}
                 for i in changed]
        prog["fixed"] = list(audited)
        prog[flag] = True
        prog.pop(key, None)
        prog.setdefault(f"audit_edits_round{rnd}", []).extend(edits)
        invalidate_dependents(prog, blocks, changed)
    save_json(prog, prog_p)
    return changed, edits


def glm_stages(glm, cfg, segs, blocks, prog, prog_p, audit=True, lect=""):
    """规则纠错 → 审校（两遍）→ 翻译 → 解说，每个阶段都能断点续跑。返回 (fixed, cn)。

    新讲次走强审校，跳过弱纠错那一轮（CORRECT_SYS：不带词表、不知道讲座题目）。
    对照实验（L10 第 88–130 句）：强审校直接审原始识别文本，42 行改 17 处全对，还抓住了
    两遍流程都漏掉的 Neapolitan theorem → nilpotence theorem；而弱纠错会把听错的词改坏
    （neoprotons → neoproduct），信息丢了，后面的审校对着改坏的词很难救。
    """
    api = cfg["api"]
    n = len(segs)
    det = [gl.apply_confusion_rules(s["text"], gl.load_confusions())[0] for s in segs]

    if audit and not isinstance(prog.get("fixed"), list):
        prog.update({"fixed": list(det), "fixed_source": "rules+audit"})
        prog.pop("fixed_part", None)
        save_json(prog, prog_p)
    if not isinstance(prog.get("fixed"), list):
        fixed = stage(prog, prog_p, "fixed", n, lambda r, d: glm_batches(
            glm, api["model_correct"], api["temperature"]["correct"], CORRECT_SYS, det, "correct",
            done=d, result=r, notes=prog.setdefault("correct_notes", {})), "correct")

    for rnd in range(1, AUDIT_ROUNDS + 1):
        if not audit or prog.get("audited" if rnd == 1 else f"audited_round{rnd}"):
            continue
        print(f"[audit{'' if rnd == 1 else rnd}] 第 {rnd} 遍审校：专找漏网的误听", flush=True)
        changed, edits = audit_round(glm, cfg, blocks, prog, prog_p, lect, rnd)
        print(f"[audit{'' if rnd == 1 else rnd}] 改动 {len(changed)} 行：", flush=True)
        for e in edits:
            print(f"    [{e['line']}] " + "；".join(f"{a!r} → {b!r}" for a, b in e["edits"]), flush=True)

    # 必须从 prog 里取：审校各遍都会换掉 prog["fixed"]（新列表），不能沿用之前的局部变量。
    # 漏掉这一步时，审校的改动只进了英文，翻译和解说拿到的仍是审校前的文本
    # （L10 第 195 句英文已改成 Landweber exact theorem，译文还是"Lambert 波定理"）。
    fixed = prog["fixed"]

    trans_sys, n_terms = translate_sys(fixed)
    if not isinstance(prog.get("cn"), list):
        print(f"[translate] GLM 批量翻译（本讲术语对照 {n_terms} 条）", flush=True)
    cn = stage(prog, prog_p, "cn", n, lambda r, d: glm_batches(
        glm, api["model_translate"], api["temperature"]["translate"], trans_sys, fixed, "translate",
        done=d, result=r, check=plausible, notes=prog.setdefault("cn_notes", {})), "translate")
    if prog.get("cn_notes"):
        print(f"[translate] 需要抽查的行：{prog['cn_notes']}", flush=True)

    run_explain(glm, cfg, blocks, prog, prog_p, fixed)
    return fixed, cn


def run_explain(glm, cfg, blocks, prog, prog_p, fixed, only=None):
    """解说（每块一次；逐块存盘）。only 给了就只重做这些块。"""
    from src.explain import explain
    start = block_starts(blocks)
    expl = prog.setdefault("expl", {})
    for bi in (range(len(blocks)) if only is None else sorted(only)):
        if str(bi) in expl and only is None:
            continue
        lo, hi = start[bi], start[bi] + len(blocks[bi])
        win = "\n".join(fixed[lo:hi])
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
        save_json(prog, prog_p)
        print(f"    [explain] {len(expl)}/{len(blocks)}", flush=True)


def manual_explain_layer(out, expl, report=None):
    """解说的人工修订层：读该讲目录下的 manual_explain.json，套在模型生成的解说上（格式见 tools/fix_explain.py）。
    prog 里的解说保持模型原文，所以之后重做解说也不会把人工修订弄丢；每次写 demo_data.js 时在这里套用。
    重做之后措辞变了、旧片段找不到的条目不改动，只提示（要重新看过再改）。"""
    fixes = load_json(os.path.join(out, "manual_explain.json"), None) or []
    res = dict(expl)
    for f in fixes:
        k = str(f["block"] - 1)
        cur = res.get(k)
        if cur is None:
            state = "这块还没有解说，没套"
        elif f.get("old") is None:
            res[k] = f["new"]
            state = "整段替换"
        elif f["old"] in cur:
            res[k] = cur.replace(f["old"], f["new"])
            state = "套用"
        else:
            state = "套不上：解说已重新生成、旧片段找不到，要重新看过再改"
        if report is not None:
            report.append((f["block"], state))
        if state.startswith("套不上"):
            print(f"    [explain {k}] 第 {f['block']} 块解说的人工修订套不上（措辞已变，重新看过再改）", flush=True)
    return res


_TERMS = None


def normalize_terms(text):
    """字幕译文与解说里的术语写法归一：assets/term_normalize.json 里的 [旧写法, 新写法] 按顺序做子串替换。
    模型原文（progress.json）不动，只在写 demo_data.js 时套用——同一术语模型会用几种写法
    （无穷范畴 / ∞-范畴、群oid / 广群 / 群胚、smash积 / 压积、同调 / 同伦写错），逐块打补丁不如集中处理。
    只收不会有歧义的写法；有歧义的（比如单独的「无穷群」「同调代数」）不放进表里。"""
    global _TERMS
    if _TERMS is None:
        _TERMS = [(a, b) for a, b in (load_json(os.path.join(ROOT, "assets", "term_normalize.json"), []) or [])]
    for a, b in _TERMS:
        if a in text:
            text = text.replace(a, b)
    return text


# 模型解说里「对着字幕猜」的句子：评论识别本身的，或对字幕里一段英文猜「应该是 / 可能是指」什么。
# 早先的提示词要求解说指出误听的正确说法，结果每块都带一句，而且十有八九猜错；观众也不需要知道字幕是怎么错的
# （字幕的问题走人工修订）。只在写 demo_data.js 时删。人工修订过的块同样删，但只删原样来自模型原文的句子：
# 人工写进去的文字里常有「字幕里识别成了 ×」这类备注，要保留。
ASR_META = re.compile(r"误听|识别错误|语音识别|听错")
ASR_GUESS = re.compile(r"[\"“][^\"”]{1,70}[\"”][^。]{0,45}(应该是|可能是指|可能指的是|应为|应是)")


def clean_explanation(text, raw=None):
    """raw 是这块解说的模型原文：给了它，就只删「原样出自模型原文」的猜测句。"""
    parts = [p for p in re.split(r"(?<=。)", text) if p.strip()]
    kept = [p for p in parts
            if not ((ASR_META.search(p) or ASR_GUESS.search(p)) and (raw is None or p in raw))]
    return "".join(kept).strip() if kept else text      # 整块都是这种句子时保留原样，不留下空白卡片


def write_demo(out, meta, segs, blocks, prog):
    """写出播放器用的 demo_data.js（单讲格式）。"""
    start = block_starts(blocks)
    expl = manual_explain_layer(out, prog.get("expl", {}))
    raw_expl = prog.get("expl", {})
    manual = {str(f["block"] - 1) for f in (load_json(os.path.join(out, "manual_explain.json"), None) or [])}
    demo_blocks = []
    for bi, block in enumerate(blocks):
        lo, hi = start[bi], start[bi] + len(block)
        e = expl.get(str(bi), "")
        demo_blocks.append({
            "block": bi + 1, "start": round(block[0]["start"], 2), "end": round(block[-1]["end"], 2),
            "explain_at": round(block[-1]["end"] + 1.0, 2),
            "explanation": normalize_terms(clean_explanation(e, raw_expl.get(str(bi), "")) if str(bi) in manual
                                           else clean_explanation(e)),
            "segments": [{"start": s["start"], "end": s["end"], "en": f, "cn": normalize_terms(c), "orig": s["text"]}
                         for s, f, c in zip(segs[lo:hi], prog["fixed"][lo:hi], prog["cn"][lo:hi])],
        })
    data = {"meta": meta, "audio": "audio/talk.mp3", "blocks": demo_blocks}
    tmp = os.path.join(out, "demo_data.js.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("window.DEMO = " + json.dumps(data, ensure_ascii=False) + ";")
    os.replace(tmp, os.path.join(out, "demo_data.js"))
    print(f"[done] {out}/demo_data.js — {len(demo_blocks)} 块 {len(segs)} 句，"
          f"覆盖 {demo_blocks[-1]['end']:.0f}s", flush=True)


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
    ap.add_argument("--no-audit", action="store_true", help="跳过审校阶段（只做第一轮纠错）")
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
        print("[asr-only] segs.json 已就绪，退出（GLM 阶段之后补跑同命令去掉 --asr-only）", flush=True)
        return

    cfg = load()
    glm = GLM(cfg["api"])
    prog = load_json(prog_p, {})
    blocks = make_blocks(segs)
    print(f"[blocks] {len(blocks)} 块，{len(segs)} 句", flush=True)

    # ---- 2) 纠错 → 审校 → 翻译 → 解说 ----
    glm_stages(glm, cfg, segs, blocks, prog, prog_p, audit=not args.no_audit, lect=args.lect)

    # ---- 3) 输出 ----
    write_demo(out, {"url": f"https://www.bilibili.com/video/{args.bv}", "series": args.series,
                     "lect": args.lect}, segs, blocks, prog)


if __name__ == "__main__":
    main()
