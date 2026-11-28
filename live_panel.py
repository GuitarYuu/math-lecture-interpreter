# -*- coding: utf-8 -*-
"""译席 · 实时翻译+实时理解面板 v3（真·实时：上游 VAD 切句 + 流式识别 + GLM 理解层）。

与 7860（mini 窗口）同级的实时性：AudioSlicer 按停顿切句（非固定攒块）→
FasterWhisper 逐段识别 → 规则+GLM 纠错 → GLM 中译 → 实时字幕流；
每 3 段自动刷新低年级档解说，可实时提问。

采集源基于上游引擎：外部链接（yt-dlp）/ 系统声音（WASAPI loopback）/ 麦克风 / 测试文件。
LLM 统一 GLM（BigModel，ZCode 同源模型族），thinking 关闭 + 429 退避 + 非致命降级。

Usage:
  python live_panel.py --port 7863                                  # 系统声音
  python live_panel.py --port 7863 --source mic                     # 麦克风
  python live_panel.py --port 7863 --testfile media/clip.wav        # 文件驱动（演示兜底）
"""
import argparse
import faulthandler
import os
import queue
import re
import sys
import threading
import time
import wave

import gradio as gr
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl
from src import kb, kb_live
from src.explain import LISTENER_PROFILES, RollingContext, explain
from src.llm import GLM

ROOT = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(ROOT, "vendor", "stream-translator-gpt")
SR = 16000
CHUNK_TEST = 5.0

PROFILE_CHOICES = {
    "低年级本科生": "undergrad_lower",
    "高年级本科生": "undergrad_higher",
    "非本方向研究生": "grad_allied",
    "同方向研究生": "grad_expert",
}

CORRECT_SYS = ("You are fixing ASR output of a graduate mathematics lecture. Fix only clearly "
               "misheard technical terms/names using the glossary and context. Do not rephrase. "
               "Output only the corrected text.")
TRANS_SYS = ("你是数学讲座字幕翻译。译成简体中文：术语按词汇表，人名保留英文，忠实原话。只输出译文。")


def extract_url(text):
    """从任意粘贴文本中提取 URL（兼容 B 站分享的『标题+链接』整段格式）。"""
    m = re.search(r"https?://[^\s\u4e00-\u9fff【】（）()，,]+", text or "")
    return m.group(0).rstrip("）)") if m else ""


class LiveState:
    """GLM 理解层：规则+纠错+翻译+滚动上下文+分档解说（消费上游识别输出）。"""

    def __init__(self, cfg, model_path, pacing=1.0):
        self.cfg = dict(cfg)
        self.cfg["api"] = {**cfg["api"], "timeout": 45}  # 实时模式：单请求最多挂 45s
        self.model_path = model_path
        self.pacing = pacing
        self.glm = GLM(cfg["api"])
        self.rules = gl.load_confusions()
        self.gblock = gl.glossary_block(gl.load_domains(cfg["glossary_domains"]))
        self.rc = RollingContext(self.glm, cfg["api"]["model_explain"],
                                 cfg["api"]["temperature"]["explain"], summary_every_n=10**9)
        self.profile_key = "undergrad_lower"
        self.chunks = []          # [(t0, en_fixed, cn, err)]
        self.explain_slot = "（解说区：实时刷新）"
        self.stop_flag = False
        # 可重入锁：pipeline_generator 在 with st.lock 里还会调 st.feed_md()（内部再拿同一把锁），
        # 不可重入的 Lock 会让生成器线程第一次 yield 前就自锁死、字幕永远停在第一句
        self.lock = threading.RLock()
        self.n_segments = 0
        self.q_frames = queue.SimpleQueue()
        self.q_ui = queue.SimpleQueue()
        self.slicer = None
        self.transcriber = None
        # 知识库训练飞轮（src/kb.py 数据层，src/kb_live.py 字幕区 UI）
        self.kbc = kb.KBCache()  # 词条热加载缓存：审词页入库后下一句即生效，无需重启
        self.marked = set()      # 已标句的 chunks 下标（进程内判重）
        self.source_label = ""   # 当前音频来源说明，写进标记便于追溯
        self.last_kb_hits = []   # 最近一句命中的词条名（状态行展示）

    def ensure_transcriber(self):
        """懒加载上游切句+识别工人（GPU 模型 ~3-5s）。"""
        if self.slicer is not None:
            return
        sys.path.insert(0, VENDOR)
        from stream_translator_gpt.audio_slicer import AudioSlicer
        from stream_translator_gpt.audio_transcriber import FasterWhisper
        self.slicer = AudioSlicer(min_audio_length=0.5, max_audio_length=30.0,
                                  target_audio_length=5.0, continuous_no_speech_threshold=1.0,
                                  dynamic_no_speech_threshold=True, prefix_retention_length=0.5,
                                  vad_threshold=0.35, dynamic_vad_threshold=True)
        prompt_path = os.path.join(ROOT, "assets", "prompts", "chromatic_asr.txt")
        prompt = open(prompt_path, encoding="utf-8").read().strip()
        # FasterWhisper 通道的热词走 transcription_keywords（与历史上下文共享 500 字符预算）
        prompt = prompt[:480]
        self.transcriber = FasterWhisper(model=self.model_path, language="en", proxy="",
                                         transcription_filters="emoji_filter,repetition_filter",
                                         language_based_filter=False, print_result=True,
                                         output_timestamps=False, use_history_context=True,
                                         transcription_keywords=prompt)
        print("[live] upstream slicer + FasterWhisper ready", flush=True)

    def kb_suffix(self, hits, hint):
        """知识库注入段（命中词条的中译+柯林斯式定义+本档例句）；无命中返回空串。"""
        block = kb.kb_block(hits, self.profile_key)
        return hint + block if block else ""

    def kb_text(self, text):
        """解说用：在一段英文里找命中的词条，压成注入块。"""
        return kb.kb_block(kb.match_kb(text, self.kbc.get()), self.profile_key)

    def glm_understand(self, t0, seg):
        """规则 → 渐进式上屏（英文先出）→ GLM 纠错 → GLM 翻译 → 原位更新中文。"""
        seg = gl.apply_confusion_rules(seg, self.rules)[0]
        en_fixed, cn, err = seg, "", ""
        with self.lock:
            self.rc.add(t0, t0 + 10, seg)
            self.n_segments += 1
            self.chunks.append((t0, seg, "⏳ 翻译中…", ""))
            idx = len(self.chunks) - 1
            hits = kb.match_kb(seg, self.kbc.get())  # 命中的知识库词条先给纠错器当消歧上下文
            trigger = (self.n_segments % 3 == 0)
        self.q_ui.put("seg")  # 英文识别完成立即上屏，中文翻译完成后原位更新——不与 GLM 延迟耦合
        if trigger:  # 解说在后台线程刷新，不阻塞字幕
            threading.Thread(target=self._explain_bg, daemon=True).start()
        try:
            r = self.glm.chat(self.cfg["api"]["model_correct"], self.cfg["api"]["temperature"]["correct"], [
                {"role": "system", "content": CORRECT_SYS + self.kb_suffix(hits, kb.KB_HINT_CORRECT)},
                {"role": "user", "content": f"Glossary:\n{self.gblock}\n\nASR text:\n{seg}"},
            ], max_tokens=2048)
            en_fixed = r["text"].strip().strip('"')
            hits = kb.match_kb(en_fixed, self.kbc.get())  # 纠错改掉的术语此时才命中，以这次为准
            rt = self.glm.chat(self.cfg["api"]["model_translate"], self.cfg["api"]["temperature"]["translate"], [
                {"role": "system", "content": TRANS_SYS + self.kb_suffix(hits, kb.KB_HINT_TRANSLATE)},
                {"role": "user", "content": en_fixed},
            ], max_tokens=2048)
            cn = rt["text"]
        except Exception as e:  # noqa: BLE001 - live pipeline must survive API hiccups
            err = f"纠错/翻译降级：{e}"
        with self.lock:
            self.chunks[idx] = (t0, en_fixed, cn or "（翻译失败，见英文）", err)
            self.last_kb_hits = [e["term"] for e in hits]

    def _explain_bg(self):
        try:
            with self.lock:
                win = list(self.rc.window)
            win_text = "\n".join(f"[{w[0]:.0f}-{w[1]:.0f}s] {w[2]}" for w in win)
            r = explain(self.glm, self.cfg["api"]["model_explain"],
                        self.cfg["api"]["temperature"]["explain"], self.profile_key, win_text, "",
                        kb=self.kb_text(win_text))
            label = LISTENER_PROFILES[self.profile_key]["label"]
            with self.lock:
                self.explain_slot = f"**【{label}】**\n\n{r['text']}"
        except Exception as e:  # noqa: BLE001
            with self.lock:
                self.explain_slot = f"（解说生成失败：{e}）"

    def explain_slot_now(self):
        with self.lock:
            return self.explain_slot

    def ask(self, question):
        if not question.strip():
            return self.explain_slot_now()
        with self.lock:
            win = list(self.rc.window) or [[0, 10, "（还没有收到音频）"]]
        win_text = "\n".join(f"[{w[0]:.0f}-{w[1]:.0f}s] {w[2]}" for w in win)
        try:
            r = explain(self.glm, self.cfg["api"]["model_explain"],
                        self.cfg["api"]["temperature"]["explain"], self.profile_key, win_text, "",
                        focus=question.strip(), kb=self.kb_text(win_text))
            label = LISTENER_PROFILES[self.profile_key]["label"]
            out = f"**【{label}】**\n\n{r['text']}"
        except Exception as e:  # noqa: BLE001
            out = f"（解说生成失败：{e}）"
        with self.lock:
            self.explain_slot = out
        return out

    def feed_md(self):
        with self.lock:
            lines = []
            for t0, fixed, cn, err in reversed(self.chunks[-6:]):
                note = f"　<span style='color:#B07A1F'>（{err}）</span>" if err else ""
                lines.append(f"**[{t0:.0f}s]** {fixed}{note}\n\n{cn}\n\n---")
        return "\n".join(lines) or "⏳ 等待语音中（VAD 按停顿切句，说完一句出一句）…"


def source_frames(st, source, url):
    """按来源产出 512 帧 float32 16k（上游帧格式），推入 q_frames。"""
    sys.path.insert(0, VENDOR)
    from stream_translator_gpt.audio_getter import DeviceAudioGetter, StreamAudioGetter
    if source == "外部链接（直播/视频 URL）":
        getter = StreamAudioGetter(extract_url(url) or url, "bestaudio/best", "", "")
    elif source == "麦克风":
        getter = DeviceAudioGetter(device_index=None, use_mic=True, interval=0.5)
    else:
        getter = DeviceAudioGetter(device_index=None, use_mic=False, interval=0.5)
    def _safe_loop():
        try:
            getter.loop(st.q_frames)
        except Exception as e:  # noqa: BLE001 - 采集异常必须透传给人
            st.q_frames.put(("__ERROR__", f"{type(e).__name__}: {e}"))
    threading.Thread(target=_safe_loop, daemon=True).start()


def testfile_frames(st, path):
    """按上游帧格式（512 样本/帧 = 1024 字节，silero VAD 硬性要求）逐帧推送并按节奏模拟实时。"""
    wf = wave.open(path, "rb")
    total, pos = wf.getnframes(), 0
    frame_dur = 512 / SR  # 32ms
    while not st.stop_flag and pos < total:
        raw = wf.readframes(512)
        if len(raw) < 1024:  # 512 样本 × 2 字节
            break
        st.q_frames.put(np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0)
        pos += 512
        if (pos // 512) % 2000 == 0:
            print(f'[live][tf] pushed {pos//512} frames ({pos/SR:.0f}s)', flush=True)
        time.sleep(frame_dur * max(0.05, st.pacing))


def pipeline_generator(st, source, url, path):
    """启动上游工人链（getter→VAD 切句→流式识别）+ GLM 理解线程，轮询产 UI 更新。"""
    st.ensure_transcriber()
    st.stop_flag = False

    def glm_worker(q_asr):
        t0 = 0.0
        while True:
            task = q_asr.get()
            if task is None:  # 上游在异常/收尾时可能投递 None
                continue
            seg = (task.transcript or "").strip()
            if not seg:
                continue
            try:
                t0 = task.time_range[0] if getattr(task, "time_range", None) else t0
            except Exception:  # noqa: BLE001
                pass
            print(f'[live][glm] seg@{t0:.1f}s: {seg[:60]}', flush=True)
            st.glm_understand(t0, seg)
            t0 += 10
            st.q_ui.put("seg")

    # 工人链是常驻循环：整个进程只启动一次，重复点开始不叠加线程；
    # 识别工人输出（带 transcript 的任务）必须接到 GLM 消费队列上——
    # 接到临时队列等于整条链断流（v3 初版接错，字幕永远不出）。
    if not getattr(st, "workers_started", False):
        q_seg = queue.SimpleQueue()
        q_asr = queue.SimpleQueue()
        threading.Thread(target=st.slicer.loop,
                         args=(st.q_frames, q_seg), daemon=True).start()
        threading.Thread(target=st.transcriber.loop,
                         args=(q_seg, q_asr), daemon=True).start()
        threading.Thread(target=glm_worker, args=(q_asr,), daemon=True).start()
        st.workers_started = True

    print('[live] worker chain started', flush=True)
    if source == "测试文件":
        threading.Thread(target=testfile_frames, args=(st, path), daemon=True).start()
    else:
        source_frames(st, source, url)

    # UI 轮询：每 1s 扫一次字幕流，段数有变化才 yield——不依赖任何事件队列
    last_v = -1
    idle = 0
    while not st.stop_flag:
        time.sleep(1.0)
        with st.lock:
            v, feed, expl = st.n_segments, st.feed_md(), st.explain_slot
        if v != last_v:
            last_v = v
            idle = 0
            yield feed, expl, gr.Button(interactive=True)
            continue
        idle += 1
        if v == 0 and idle % 6 == 0:
            hint = {"外部链接（直播/视频 URL）": "链接解析/缓冲中（直播按实时出字幕，录播会连续快出）",
                    "系统声音（直播/播放器）": "需要电脑正在播放声音",
                    "麦克风": "需要对着麦克风说话",
                    "测试文件": "文件驱动中"}.get(source, "")
            yield f"⏳ {hint} · 已识别 {v} 段", expl, gr.Button(interactive=True)
        elif v > 0 and idle % 15 == 0:
            yield feed, expl, gr.Button(interactive=True)  # 解说后台刷新后补一次推送
    with st.lock:
        yield st.feed_md(), st.explain_slot, gr.Button(interactive=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7863)
    ap.add_argument("--source", choices=["system", "mic", "url", "testfile"], default="system")
    ap.add_argument("--testfile", default=None, help="wav 路径（--source testfile 时按实时节奏驱动）")
    ap.add_argument("--pacing", type=float, default=1.0, help="测试文件时间倍率（0.5=2倍速）")
    ap.add_argument("--model", default="D:/math-lecture-interpreter/models/turbo",
                    help="Faster-Whisper 模型路径或尺寸")
    ap.add_argument("--host", default="127.0.0.1",
                    help="绑 0.0.0.0 = 局域网共享（队友用自己设备打开页面一起标记）；默认仅本机")
    args = ap.parse_args()
    faulthandler.dump_traceback_later(30, repeat=True)  # 每 30s 转储全部线程栈（诊断）

    cfg = load()
    st = LiveState(cfg, model_path=args.model, pacing=args.pacing)
    print(f"[live] base=stream-translator-gpt workers (VAD slicer + FasterWhisper), "
          f"source={args.source}", flush=True)

    labels = list(PROFILE_CHOICES.keys())
    src_choices = ["外部链接（直播/视频 URL）", "系统声音（直播/播放器）", "麦克风", "测试文件"]

    with gr.Blocks(title="译席 · 实时面板") as demo:
        gr.Markdown("# 译席 · 实时翻译与理解\n上游 VAD 切句 + 流式识别 → 规则+GLM 纠错 → 中译 → 实时解说（按听者水平）")
        with gr.Row():
            src = gr.Radio(choices=src_choices,
                           value={"system": "系统声音（直播/播放器）", "mic": "麦克风",
                                  "url": "外部链接（直播/视频 URL）",
                                  "testfile": "测试文件"}[args.source], label="音频来源")
            profile = gr.Radio(choices=labels, value=labels[0], label="听者画像（解说按此档）")
        url_box = gr.Textbox(value="", label="外部链接（B 站/YouTube 直播或视频，可直接粘贴分享的『标题+链接』整段）",
                             placeholder="https://www.bilibili.com/video/BV… 或直播链接")
        testfile_path = gr.Textbox(value=args.testfile or "media/clip.wav",
                                   label="测试文件路径（仅'测试文件'源使用）")
        start_btn = gr.Button("● 开始实时翻译")
        stop_btn = gr.Button("■ 停止")
        # 知识库训练飞轮（字幕逐句 ❓ 标记 / 补标下拉 / 状态行）：组件与更新逻辑都在 src/kb_live.py
        kb_area = kb_live.build_area(st)
        with gr.Row():
            with gr.Column(scale=3):
                explain_md = gr.Markdown(st.explain_slot, label="实时解说")
            with gr.Column(scale=2):
                ask = gr.Textbox(placeholder="向解说员提问…", label="实时提问")
                ask_btn = gr.Button("提问")
        kb_area.bind()

        def run_feed(source, path, url):
            """把 pipeline_generator 的产出转成字幕区（kb_area）的更新。

            内层生成器放到独立线程里跑、经队列交接：它的收尾 yield 写在 with st.lock 里，
            暂停在 yield 期间锁不释放，直接 for 迭代会让本层读 st.lock 的刷新跟着卡死。"""
            seq = getattr(st, "run_seq", 0) + 1
            st.run_seq = seq
            kb_live.set_source(st, source, path, extract_url(url) or url)
            items = queue.SimpleQueue()

            def pump():
                try:
                    for item in pipeline_generator(st, source, url, path.strip() or "media/clip.wav"):
                        items.put(item)
                finally:
                    items.put(None)

            threading.Thread(target=pump, daemon=True).start()
            try:
                while True:
                    item = items.get()
                    if item is None or getattr(st, "run_seq", 0) != seq:
                        break       # 结束，或已被新的一轮「开始」取代
                    feed, expl, btn = item
                    # feed 是旧版整块字幕：只有 ⏳ 开头的待机提示有用（进状态行），槽位由 kb_area 自己渲染
                    yield *kb_area.feed_updates(feed), expl, kb_area.pick_update(), btn
            finally:
                if getattr(st, "run_seq", 0) == seq:
                    st.stop_flag = True   # 页面断开/本轮被关闭时也让内层生成器收尾，不留后台线程

        profile.change(lambda label: setattr(st, "profile_key", PROFILE_CHOICES.get(label, "undergrad_lower")),
                       inputs=profile, outputs=None)
        start_btn.click(run_feed, inputs=[src, testfile_path, url_box],
                        outputs=[*kb_area.feed_outputs, explain_md, *kb_area.side_outputs, start_btn])
        stop_btn.click(lambda: setattr(st, "stop_flag", True), outputs=None)
        ask_btn.click(st.ask, inputs=ask, outputs=explain_md)

    demo.launch(server_name=args.host, server_port=args.port, inbrowser=False)


if __name__ == "__main__":
    main()
