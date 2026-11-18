# -*- coding: utf-8 -*-
"""译席 · 解说面板（阶段三最小版）。

回放缓存切片模拟直播：字幕区滚动 + 听者画像切换 + 手动/载入解说 + 点字幕展开/自由提问。
真·实时输入（麦克风/系统声音）在后续接入采集层后替换回放驱动即可，UI 不变。

Usage: python panel.py [--port 7862]
"""
import argparse
import json
import os
import sys
import threading
import time

import gradio as gr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src.llm import GLM
from src.explain import LISTENER_PROFILES, RollingContext, explain

ROOT = os.path.dirname(os.path.abspath(__file__))

PROFILE_CHOICES = {
    "低年级本科生": "undergrad_lower",
    "高年级本科生": "undergrad_higher",
    "非本方向研究生": "grad_allied",
    "同方向研究生": "grad_expert",
}


class PanelState:
    def __init__(self):
        self.cfg = load()
        self.glm = GLM(self.cfg["api"])
        self.events = self._load_events()
        self.rc = RollingContext(
            self.glm, self.cfg["api"]["model_explain"], self.cfg["api"]["temperature"]["explain"],
            summary_every_n=10**9,  # replay is short; keep token pressure low
        )
        self.profile_key = "undergrad_higher"
        self.lock = threading.Lock()
        self.played = 0  # events pushed into rolling context

    def _load_events(self):
        with open(os.path.join(ROOT, "results", "asr_cache.json"), encoding="utf-8") as f:
            boost = json.load(f)["boost"]
        with open(os.path.join(ROOT, "results", "corrections_cache.json"), encoding="utf-8") as f:
            corr = {c["chunk"]: c for c in json.load(f)}
        return [
            {"start": c["start"], "raw": c["text"], "en": corr[i]["llm_fixed"], "cn": corr[i]["cn"]}
            for i, c in enumerate(boost)
        ]

    def subtitle_md(self, upto):
        lines = [f"**[{e['start']:.0f}s]** {e['en']}\n\n{e['cn']}\n\n---"
                 for e in self.events[max(0, upto - 5):upto]]
        return "\n".join(lines) or "（等待回放…）"

    def df_rows(self, upto):
        return [[f"{e['start']:.0f}s", e["en"], e["cn"]] for e in self.events[:upto]]

    def push(self, idx):
        e = self.events[idx]
        with self.lock:
            self.rc.add(e["start"], e["start"] + 15, e["en"])
            self.played = idx + 1

    def _explain(self, focus=None):
        with self.lock:
            win = list(self.rc.window) or [[0, 15, "（尚未回放任何内容）"]]
        win_text = "\n".join(f"[{w[0]:.0f}-{w[1]:.0f}s] {w[2]}" for w in win)
        try:
            r = explain(self.glm, self.cfg["api"]["model_explain"], self.cfg["api"]["temperature"]["explain"],
                        self.profile_key, win_text, "", focus=focus)
            label = LISTENER_PROFILES[self.profile_key]["label"]
            return f"**【{label}】**\n\n{r['text']}"
        except Exception as e:  # noqa: BLE001 - panel must survive API hiccups
            return f"（解说生成失败：{e}）"

    def explain_now(self):
        return self._explain()

    def ask(self, question):
        if not question.strip():
            return "（请输入问题）"
        return self._explain(focus=question.strip())

    def ask_row(self, evt: gr.SelectData):
        idx = evt.index
        if isinstance(idx, (list, tuple)):
            idx = idx[0]
        e = self.events[idx]
        return self._explain(focus=f"听众点击了字幕「{e['en']}」（中文：{e['cn']}），请围绕这句展开定义/例子/为什么")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7862)
    args = ap.parse_args()
    st = PanelState()
    print(f"[panel] {len(st.events)} events loaded")

    def replay(speed):
        interval = 15.0 / max(1, int(speed))
        for i in range(len(st.events)):
            st.push(i)
            yield st.subtitle_md(i + 1), st.df_rows(i + 1), "（回放中…回放完自动出解说）", gr.Button(interactive=False)
            if i < len(st.events) - 1:
                time.sleep(interval)
        yield st.subtitle_md(len(st.events)), st.df_rows(len(st.events)), st._explain(), gr.Button(interactive=True)

    def load_all():
        for i in range(len(st.events)):
            st.push(i)
        return st.subtitle_md(len(st.events)), st.df_rows(len(st.events)), st._explain(), gr.Button(interactive=True)

    def set_profile(label):
        for name, key in PROFILE_CHOICES.items():
            if label.startswith(name):
                st.profile_key = key
                return
        st.profile_key = "undergrad_higher"

    profile_labels = list(PROFILE_CHOICES.keys())

    with gr.Blocks(title="译席 · 解说面板") as demo:
        gr.Markdown("# 译席 · 实时数学讲座解说面板\n回放演示：IWoAT 2022 Chromatic L8 切片 210s（缓存重放，模拟直播节奏）")
        with gr.Row():
            with gr.Column(scale=3):
                sub_md = gr.Markdown("（字幕区：点击「开始回放」或「载入全部」）")
                df = gr.Dataframe(
                    headers=["时间", "EN（纠错后）", "CN"],
                    value=[], interactive=False, label="逐句字幕（点击任意行 = 围绕该句展开解说）",
                )
            with gr.Column(scale=2):
                profile = gr.Radio(choices=profile_labels, value=profile_labels[1], label="听者画像（解说按此档生成）")
                btn_explain = gr.Button("解说最近这段")
                explain_md = gr.Markdown("（解说区）")
                q = gr.Textbox(placeholder="向解说员提问，例：为什么平坦模的条件太苛刻？", label="自由提问")
                btn_ask = gr.Button("提问")
        with gr.Row():
            speed = gr.Radio(choices=[1, 8, 30], value=8, label="回放倍速（×1=真实节奏）")
            btn_replay = gr.Button("▶ 开始回放")
            btn_load = gr.Button("⏩ 载入全部（不等播放）")

        profile.change(set_profile, inputs=profile, outputs=None)
        btn_replay.click(replay, inputs=[speed], outputs=[sub_md, df, explain_md, btn_replay])
        btn_load.click(load_all, outputs=[sub_md, df, explain_md, btn_replay])
        btn_explain.click(st.explain_now, outputs=explain_md)
        btn_ask.click(st.ask, inputs=q, outputs=explain_md)
        df.select(st.ask_row, outputs=explain_md)

    demo.launch(server_name="127.0.0.1", server_port=args.port, inbrowser=False)


if __name__ == "__main__":
    main()
