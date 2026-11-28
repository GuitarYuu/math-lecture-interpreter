# -*- coding: utf-8 -*-
"""译席 · 实时翻译+实时理解面板（真·实时管线）。

麦克风（或测试文件按实时节奏驱动）→ 15s 分块流式 ASR → 规则+GLM 纠错 → GLM 中译
→ 实时双语字幕流 + 滚动上下文 → 实时解说（每块自动刷新/手动/提问）。
panel.py（回放面板）保留不变，本文件是它的实时版。

Usage:
  python live_panel.py --port 7863                     # 麦克风实时
  python live_panel.py --port 7863 --testfile media/clip.wav --pacing 0.25
                                                       # 文件按实时节奏驱动（演示兜底/验证）
"""
import argparse
import os
import sys
import tempfile
import threading
import time
import wave

import gradio as gr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl
from src.asr_stream import StreamingASR
from src.llm import GLM
from src.explain import LISTENER_PROFILES, RollingContext, explain

ROOT = os.path.dirname(os.path.abspath(__file__))
CHUNK_S = 15
SR = 16000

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


class LiveState:
    def __init__(self, cfg, asr, testfile=None, pacing=1.0):
        self.cfg = cfg
        self.asr = asr
        self.glm = GLM(cfg["api"])
        self.rules = gl.load_confusions()
        self.gblock = gl.glossary_block(gl.load_domains(cfg["glossary_domains"]))
        self.rc = RollingContext(self.glm, cfg["api"]["model_explain"],
                                 cfg["api"]["temperature"]["explain"], summary_every_n=10**9)
        self.profile_key = "undergrad_lower"
        self.chunks = []          # [(t0, en_fixed, cn, err)]
        self.stop_flag = False
        self.testfile = testfile
        self.pacing = pacing
        self.lock = threading.Lock()
        self.n_chunks = 0

    def process_chunk(self, wav_path, t0):
        try:
            en_raw = self.asr.transcribe_chunk(wav_path)
        except Exception as e:  # noqa: BLE001
            with self.lock:
                self.n_chunks += 1
                self.chunks.append((t0, "", "", f"识别失败：{e}"))
            return
        det, _ = gl.apply_confusion_rules(en_raw, self.rules)
        en_fixed, cn, err = det, "", ""
        try:
            r = self.glm.chat(self.cfg["api"]["model_correct"], self.cfg["api"]["temperature"]["correct"], [
                {"role": "system", "content": CORRECT_SYS},
                {"role": "user", "content": f"Glossary:\n{self.gblock}\n\nASR text:\n{det}"},
            ], max_tokens=2048)
            en_fixed = r["text"].strip().strip('"')
            rt = self.glm.chat(self.cfg["api"]["model_translate"], self.cfg["api"]["temperature"]["translate"], [
                {"role": "system", "content": TRANS_SYS},
                {"role": "user", "content": en_fixed},
            ], max_tokens=2048)
            cn = rt["text"]
        except Exception as e:  # noqa: BLE001 - live pipeline must survive API hiccups
            err = f"纠错/翻译降级：{e}"
        with self.lock:
            self.rc.add(t0, t0 + CHUNK_S, en_fixed)
            self.n_chunks += 1
            self.chunks.append((t0, en_fixed, cn, err))

    def feed_md(self):
        with self.lock:
            lines = []
            for t0, fixed, cn, err in reversed(self.chunks[-6:]):
                note = f"　<span style='color:#B07A1F'>（{err}）</span>" if err else ""
                lines.append(f"**[{t0:.0f}s]** {fixed}{note}\n\n{cn}\n\n---")
        return "\n".join(lines) or "（等待音频…）"

    def explain_now(self, focus=None):
        with self.lock:
            win = list(self.rc.window) or [[0, CHUNK_S, "（还没有收到音频）"]]
        win_text = "\n".join(f"[{w[0]:.0f}-{w[1]:.0f}s] {w[2]}" for w in win)
        try:
            r = explain(self.glm, self.cfg["api"]["model_explain"],
                        self.cfg["api"]["temperature"]["explain"], self.profile_key, win_text, "", focus=focus)
            label = LISTENER_PROFILES[self.profile_key]["label"]
            return f"**【{label}】**\n\n{r['text']}"
        except Exception as e:  # noqa: BLE001
            return f"（解说生成失败：{e}）"

    def ask(self, question):
        if not question.strip():
            return "（请输入问题）"
        return self.explain_now(focus=question.strip())


def feed_generator(st):
    """Blocking generator: drives the source in real time and yields UI updates."""
    tmpdir = tempfile.mkdtemp(prefix="livecap_")
    wave_path = os.path.join(tmpdir, "chunk.wav")
    try:
        if st.testfile:
            wf = wave.open(st.testfile, "rb")
            total_frames, pos, t0, idx = wf.getnframes(), 0, 0.0, 0
            while not st.stop_flag and pos < total_frames:
                frames = wf.readframes(int(CHUNK_S * SR))
                if not frames:
                    break
                with wave.open(wave_path, "wb") as out:
                    out.setnchannels(1); out.setsampwidth(2); out.setframerate(SR)
                    out.writeframes(frames)
                st.process_chunk(wave_path, t0)
                t0 += CHUNK_S
                pos += len(frames)
                idx += 1
                yield st.feed_md(), st.explain_now(), gr.Button(interactive=True)
                time.sleep(CHUNK_S * max(0.05, st.pacing))
            yield st.feed_md(), st.explain_now(), gr.Button(interactive=True)
        else:
            import sounddevice as sd
            buf = []
            def callback(indata, frames, t_info, status):
                buf.append(bytes(indata))
            with sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=SR, callback=callback):
                t0, idx = 0.0, 0
                samples_needed = int(CHUNK_S * SR * 2)  # int16 = 2 bytes/sample
                while not st.stop_flag:
                    total = sum(len(b) for b in buf)
                    if total < samples_needed:
                        time.sleep(0.5)
                        continue
                    raw = b"".join(buf)
                    data, tail = raw[:samples_needed], raw[samples_needed:]
                    buf.clear()
                    if tail:
                        buf.append(tail)
                    with wave.open(wave_path, "wb") as out:
                        out.setnchannels(1); out.setsampwidth(2); out.setframerate(SR)
                        out.writeframes(data)
                    st.process_chunk(wave_path, t0)
                    t0 += CHUNK_S
                    idx += 1
                    yield st.feed_md(), st.explain_now(), gr.Button(interactive=True)
    finally:
        try:
            os.remove(wave_path)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7863)
    ap.add_argument("--testfile", default=None, help="用 wav 文件按实时节奏驱动（演示兜底/验证）")
    ap.add_argument("--pacing", type=float, default=1.0, help="文件驱动的时间倍率（0.25=4倍速）")
    args = ap.parse_args()

    cfg = load()
    asr = StreamingASR(cfg["asr"])
    st = LiveState(cfg, asr, testfile=args.testfile, pacing=args.pacing)
    print(f"[live] backend={asr.device_used}, source={'testfile' if args.testfile else 'mic'}", flush=True)

    labels = list(PROFILE_CHOICES.keys())

    with gr.Blocks(title="译席 · 实时面板") as demo:
        gr.Markdown("# 译席 · 实时翻译与理解\n麦克风接入 → 实时双语字幕（纠错+中译）→ 实时解说（按听者水平）")
        with gr.Row():
            src = gr.Radio(choices=["麦克风"] + (["测试文件"] if args.testfile else []),
                           value="测试文件" if args.testfile else "麦克风", label="音频来源", interactive=False)
            profile = gr.Radio(choices=labels, value=labels[0], label="听者画像（解说按此档）")
        start_btn = gr.Button("● 开始实时翻译" if not args.testfile else "▶ 开始实时处理（文件驱动）")
        stop_btn = gr.Button("■ 停止")
        sub_md = gr.Markdown(st.feed_md(), label="实时双语字幕")
        with gr.Row():
            with gr.Column(scale=3):
                explain_md = gr.Markdown("（解说区：每块自动刷新）", label="实时解说")
            with gr.Column(scale=2):
                ask = gr.Textbox(placeholder="向解说员提问…", label="实时提问")
                ask_btn = gr.Button("提问")
        def run_feed():
            yield from feed_generator(st)
        profile.change(lambda label: setattr(st, "profile_key", PROFILE_CHOICES.get(label, "undergrad_lower")),
                       inputs=profile, outputs=None)
        start_btn.click(run_feed, outputs=[sub_md, explain_md, start_btn])
        stop_btn.click(lambda: setattr(st, "stop_flag", True), outputs=None)
        ask_btn.click(st.ask, inputs=ask, outputs=explain_md)

    demo.launch(server_name="127.0.0.1", server_port=args.port, inbrowser=False)


if __name__ == "__main__":
    main()
