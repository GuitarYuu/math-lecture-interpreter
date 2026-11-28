# -*- coding: utf-8 -*-
"""译席 · 实时翻译+实时理解面板（基于上游 stream-translator-gpt 采集引擎改编）。

采集（上游 DeviceAudioGetter：WASAPI loopback 系统声音 / 麦克风，或测试文件实时节奏驱动）
→ 15s 分块 ASR → 规则+GLM 纠错 → GLM 中译 → 实时双语字幕流 + 滚动上下文
→ 实时解说（按听者水平，每块自动刷新）+ 实时提问。

LLM 统一接 GLM（BigModel OpenAI 兼容端点，与 ZCode 同源模型族）：纠错/翻译/解说三用，
thinking 强制关闭 + 429 指数退避（见 src/llm.py）。

Usage:
  python live_panel.py --port 7863                       # 系统声音（看直播/播放器时开）
  python live_panel.py --port 7863 --source mic          # 麦克风
  python live_panel.py --port 7863 --testfile media/clip.wav --pacing 0.25   # 文件驱动（演示兜底）
"""
import argparse
import os
import queue
import re
import sys
import tempfile
import threading
import time
import wave

import gradio as gr
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl
from src.asr_stream import StreamingASR
from src.llm import GLM
from src.explain import LISTENER_PROFILES, RollingContext, explain

ROOT = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(ROOT, "vendor", "stream-translator-gpt")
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


def write_chunk_wav(path, pcm_int16):
    with wave.open(path, "wb") as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(SR)
        out.writeframes(pcm_int16)


def extract_url(text):
    """从任意粘贴文本中提取 URL（兼容 B 站分享的『标题+链接』整段格式）。"""
    m = re.search(r"https?://[^\s一-鿿【】（）()，,]+", text or "")
    return m.group(0).rstrip("）)") if m else ""


def _chunk_frames(frames, total_ref, samples_needed):
    """Pop samples_needed float32 samples from the deque; O(1) amortized per frame. Returns the chunk."""
    chunk = np.empty(samples_needed, dtype=np.float32)
    filled = 0
    while filled < samples_needed:
        f0 = frames[0]
        take = min(len(f0), samples_needed - filled)
        chunk[filled:filled + take] = f0[:take]
        filled += take
        if take < len(f0):
            frames[0] = f0[take:]
        else:
            frames.popleft()
        total_ref[0] -= take
    return chunk


def capture_generator(st, use_mic):
    """上游 DeviceAudioGetter 采集（系统声音 WASAPI loopback / 麦克风）→ 15s 块处理。"""
    from collections import deque
    sys.path.insert(0, VENDOR)
    from stream_translator_gpt.audio_getter import DeviceAudioGetter
    q = queue.SimpleQueue()
    getter = DeviceAudioGetter(device_index=None, use_mic=use_mic, interval=0.5)
    def _safe_loop():
        try:
            getter.loop(q)
        except Exception as e:  # noqa: BLE001 - 采集线程异常必须透传给人
            q.put(("__ERROR__", f"{type(e).__name__}: {e}"))
    threading.Thread(target=_safe_loop, daemon=True).start()
    tmpdir = tempfile.mkdtemp(prefix="livecap_")
    wave_path = os.path.join(tmpdir, "chunk.wav")
    samples_needed = CHUNK_S * SR
    frames, total = deque(), [0]
    t0 = 0.0
    waited = 0
    try:
        while not st.stop_flag:
            try:
                f = q.get(timeout=1.0)
                if isinstance(f, tuple) and f[0] == "__ERROR__":
                    yield st.feed_md(), f"❌ 采集失败：{f[1]}——请检查来源后重新开始", gr.Button(interactive=True)
                    return
                frames.append(f.astype(np.float32))
                total[0] += len(f)
                waited = 0
            except queue.Empty:
                waited += 1
                if waited % 5 == 0:
                    hint = "系统声音需要电脑正在播放声音" if not use_mic else "麦克风需要正常拾音"
                    yield f"⏳ 采集待机中：{waited}s · 已缓冲 {total[0]/SR:.0f}s · {hint}", f"⏳ 采集待机中（{waited}s）", gr.Button(interactive=True)
                continue
            if total[0] < samples_needed:
                continue
            chunk = _chunk_frames(frames, total, samples_needed)
            write_chunk_wav(wave_path, (np.clip(chunk, -1, 1) * 32767).astype(np.int16).tobytes())
            st.process_chunk(wave_path, t0)
            t0 += CHUNK_S
            yield st.feed_md(), st.explain_now(), gr.Button(interactive=True)
    finally:
        # 停止时关闭上游的音频流，避免 pyaudio 句柄泄漏
        try:
            if getattr(getter, "stream", None):
                getter.stream.stop_stream(); getter.stream.close()
            getter.pyaudio.terminate()
        except Exception:  # noqa: BLE001
            pass
        try:
            os.remove(wave_path)
        except OSError:
            pass


def url_generator(st, url):
    """上游 StreamAudioGetter（yt-dlp 直播/视频 URL）→ 15s 块处理。

    直播流按实时速率出帧；录播视频会全速灌入（yt-dlp 尽快下载），本循环
    用 deque 分块 O(1) 摊还，可全速消化并连续产出字幕。"""
    from collections import deque
    sys.path.insert(0, VENDOR)
    from stream_translator_gpt.audio_getter import StreamAudioGetter
    q = queue.SimpleQueue()
    getter = StreamAudioGetter(url, "bestaudio/best", "", "")
    def _safe_loop():
        try:
            getter.loop(q)
        except Exception as e:  # noqa: BLE001 - yt-dlp 失败必须透传给人
            q.put(("__ERROR__", f"yt-dlp 打开链接失败：{type(e).__name__}: {e}"))
    threading.Thread(target=_safe_loop, daemon=True).start()
    tmpdir = tempfile.mkdtemp(prefix="livecap_")
    wave_path = os.path.join(tmpdir, "chunk.wav")
    samples_needed = CHUNK_S * SR
    frames, total = deque(), [0]
    t0 = 0.0
    waited = 0
    try:
        while not st.stop_flag:
            try:
                f = q.get(timeout=1.0)
                if f is None:          # 上游在流结束时推 None
                    yield st.feed_md(), "（流已结束）", gr.Button(interactive=True)
                    break
                if isinstance(f, tuple) and f[0] == "__ERROR__":
                    yield st.feed_md(), f"❌ 打开链接失败：{f[1]}——检查链接是否有效（或链接地区限制）", gr.Button(interactive=True)
                    return
                frames.append(f.astype(np.float32))
                total[0] += len(f)
                waited = 0
            except queue.Empty:
                waited += 1
                if waited % 5 == 0:
                    yield f"⏳ 正在打开链接并缓冲：{waited}s · 已缓冲 {total[0]/SR:.0f}s 音频", f"⏳ 正在打开链接并缓冲（{waited}s）", gr.Button(interactive=True)
                continue
            if total[0] < samples_needed:
                continue
            chunk = _chunk_frames(frames, total, samples_needed)
            write_chunk_wav(wave_path, (np.clip(chunk, -1, 1) * 32767).astype(np.int16).tobytes())
            st.process_chunk(wave_path, t0)
            t0 += CHUNK_S
            yield st.feed_md(), st.explain_now(), gr.Button(interactive=True)
    finally:
        # 停止时必须杀掉上游拉流子进程，否则它们留在后台持续拉同一视频（触发网站风控）
        for attr in ("ffmpeg_process", "ytdlp_process"):
            proc = getattr(getter, attr, None)
            if proc is not None:
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        try:
            os.remove(wave_path)
        except OSError:
            pass


def testfile_generator(st, path):
    wave_path = os.path.join(tempfile.mkdtemp(prefix="livecap_"), "chunk.wav")
    try:
        wf = wave.open(path, "rb")
        total_frames, pos, t0 = wf.getnframes(), 0, 0.0
        while not st.stop_flag and pos < total_frames:
            frames = wf.readframes(int(CHUNK_S * SR))
            if not frames:
                break
            write_chunk_wav(wave_path, frames)
            st.process_chunk(wave_path, t0)
            t0 += CHUNK_S
            pos += len(frames)
            yield st.feed_md(), st.explain_now(), gr.Button(interactive=True)
            time.sleep(CHUNK_S * max(0.05, st.pacing))
    finally:
        try:
            os.remove(wave_path)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7863)
    ap.add_argument("--source", choices=["system", "mic"], default="system")
    ap.add_argument("--testfile", default=None, help="用 wav 文件按实时节奏驱动（演示兜底/验证）")
    ap.add_argument("--pacing", type=float, default=1.0, help="文件驱动的时间倍率（0.25=4倍速）")
    args = ap.parse_args()

    cfg = load()
    asr = StreamingASR(cfg["asr"])
    st = LiveState(cfg, asr, testfile=args.testfile, pacing=args.pacing)
    print(f"[live] backend={asr.device_used}, base=stream-translator-gpt, "
          f"source={'testfile' if args.testfile else args.source}", flush=True)

    labels = list(PROFILE_CHOICES.keys())
    src_choices = ["外部链接（直播/视频 URL）", "系统声音（直播/播放器）", "麦克风", "测试文件"]

    with gr.Blocks(title="译席 · 实时面板") as demo:
        gr.Markdown("# 译席 · 实时翻译与理解\n采集（基于 stream-translator-gpt 引擎）→ 实时双语字幕（纠错+中译）→ 实时解说（按听者水平）")
        with gr.Row():
            src = gr.Radio(choices=src_choices,
                           value=src_choices[0], label="音频来源")
            profile = gr.Radio(choices=labels, value=labels[0], label="听者画像（解说按此档）")
        url_box = gr.Textbox(value="", label="外部链接（B 站/YouTube 直播或视频，粘贴后点开始）",
                             placeholder="https://www.bilibili.com/video/BV… 或直播链接")
        testfile_path = gr.Textbox(value="media/clip.wav", label="测试文件路径（仅'测试文件'源使用）", visible=True)
        start_btn = gr.Button("● 开始实时翻译")
        stop_btn = gr.Button("■ 停止")
        sub_md = gr.Markdown(st.feed_md(), label="实时双语字幕")
        with gr.Row():
            with gr.Column(scale=3):
                explain_md = gr.Markdown("（解说区：每块自动刷新）", label="实时解说")
            with gr.Column(scale=2):
                ask = gr.Textbox(placeholder="向解说员提问…", label="实时提问")
                ask_btn = gr.Button("提问")

        def run_feed(source, path, url):
            if source == "外部链接（直播/视频 URL）":
                clean = extract_url(url)
                if not clean:
                    yield "❌ 没有识别到链接：请粘贴 B 站/YouTube 链接（可直接粘贴分享的『标题+链接』整段）", "❌ 没有识别到链接", gr.Button(interactive=True)
                    return
                yield from url_generator(st, clean)
            elif source == "测试文件":
                yield from testfile_generator(st, path.strip() or "media/clip.wav")
            else:
                yield from capture_generator(st, use_mic=(source == "麦克风"))

        profile.change(lambda label: setattr(st, "profile_key", PROFILE_CHOICES.get(label, "undergrad_lower")),
                       inputs=profile, outputs=None)
        start_btn.click(run_feed, inputs=[src, testfile_path, url_box], outputs=[sub_md, explain_md, start_btn])
        stop_btn.click(lambda: setattr(st, "stop_flag", True), outputs=None)
        ask_btn.click(st.ask, inputs=ask, outputs=explain_md)

    demo.launch(server_name="127.0.0.1", server_port=args.port, inbrowser=False)


if __name__ == "__main__":
    main()
