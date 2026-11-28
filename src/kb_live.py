# -*- coding: utf-8 -*-
"""实时面板里的知识库训练飞轮 UI：第一步「逐句 ❓ 标记」+ 第三步的状态行。

为了让 live_panel.py 的改动最小，字幕区/补标下拉/状态行的建组件、更新和点击处理
全在本文件；live_panel.main() 只需三处：
    kb_area = kb_live.build_area(st)             # 建字幕区（代替原来的单块 sub_md）
    每个 yield 前   kb_area.feed_updates(feed)   # 刷状态行 + 6 个槽位
    kb_area.bind()                               # 绑 ❓ / 补标按钮
槽位 0 = 最新一句（与旧 feed_md 的倒序一致）；标记以 st.chunks 的下标为句 id。
"""
import re
import time

import gradio as gr

from src import kb

FEED_ROWS = 6          # 字幕区固定槽位数（= 旧 feed_md 的最近 6 句）
DROPDOWN_ROWS = 30     # 补标下拉可回溯的句数
FLASH_S = 8            # 标记结果提示在状态行停留的秒数
WAITING = "⏳ 等待语音中（VAD 按停顿切句，说完一句出一句）…"
MARKED, UNMARKED = "✓ 已标", "❓"


def source_label(source, detail):
    """标记的来源说明：链接/文件能定位到哪节课；系统声音/麦克风没有细节，只记类型。"""
    return (detail or "").strip() or source


def set_source(st, source, path, url):
    st.source_label = source_label(source, path if source == "测试文件" else url)


class KBArea:
    """字幕区：状态行 + 6 行（字幕 | ❓）+ 补标下拉/备注；所有更新都从这里出。"""

    def __init__(self, st):
        self.st = st
        self._dd_sig = None     # 上次下发补标下拉选项时的内容签名（没变就不动下拉，免得打断正在选的人）
        self._flash = ("", 0.0)  # (提示, 写入时刻)，短暂显示在状态行
        self.status = gr.Markdown(self.status_text())
        # 每个槽位当前显示的句 id：点击时按它取句，新句顶上来也不会标错
        self.slot_ids = gr.State([None] * FEED_ROWS)
        self.rows = []
        for i in range(FEED_ROWS):
            with gr.Row():
                md = gr.Markdown(WAITING if i == 0 else "", visible=(i == 0))
                btn = gr.Button(UNMARKED, scale=0, min_width=44, visible=False)
            self.rows.append((md, btn))
        with gr.Row():
            self.pick = gr.Dropdown(choices=None, value=None, scale=4,
                                    label="补标更早的句子（选一句，可写备注，点「标记」）")
            self.note = gr.Textbox(placeholder="哪个词没懂？（可空）", label="备注", scale=3)
            self.pick_btn = gr.Button("标记选中句", scale=1, min_width=120)
        # 多人同看：每个打开页面的人（队友设备上的浏览器）靠这个定时器收字幕流，
        # 不需要每人点「开始」——只有发起人点一次，采集只跑一份（重复拉同一 URL 会触发网站风控）
        self.timer = gr.Timer(2.0)
        self.feed_outputs = [self.status, self.slot_ids] + [c for row in self.rows for c in row]
        self.side_outputs = [self.pick]

    # ---- 渲染 ----

    def status_text(self, idle="", hits=None):
        s = self.st.kbc.stats()
        parts = [f"📚 知识库 {s['entries']} 词条", f"❓ 待处理标记 {s['open_marks']}"]
        if hits:
            parts.append("最近一句命中：" + "、".join(hits))
        if idle:
            parts.append(idle)
        if self._flash[0] and time.time() - self._flash[1] < FLASH_S:
            parts.append(self._flash[0])
        return "**实时双语字幕** · " + " · ".join(parts)

    def _hidden(self):
        return [gr.Markdown("", visible=False), gr.Button(UNMARKED, visible=False)]

    def feed_updates(self, legacy_feed=""):
        """生成器每次 yield 时调用。legacy_feed 是 pipeline_generator 原来的整块字幕值：
        以 ⏳ 开头的是待机提示（放进状态行），否则是旧版字幕块（弃用，槽位自己渲染）。"""
        st = self.st
        with st.lock:
            n = len(st.chunks)
            recent = list(st.chunks[-FEED_ROWS:])
            marked = set(st.marked)
            hits = list(st.last_kb_hits)
        idle = legacy_feed if str(legacy_feed).startswith("⏳") else ""
        out = [gr.Markdown(self.status_text(idle, hits)), list(range(n - len(recent), n))[::-1]]
        if not recent:
            return (out + [gr.Markdown(idle or WAITING, visible=True), gr.Button(UNMARKED, visible=False)]
                    + [c for _ in range(FEED_ROWS - 1) for c in self._hidden()])
        for k, (t0, en, cn, err) in enumerate(reversed(recent)):
            i = n - 1 - k
            note = f"　<span style='color:#B07A1F'>（{err}）</span>" if err else ""
            text = f"**[{t0:.0f}s]** {en}{note}" + (f"\n\n{cn}" if cn else "")
            out += [gr.Markdown(text, visible=True),
                    gr.Button(MARKED if i in marked else UNMARKED, visible=True)]
        return out + [c for _ in range(FEED_ROWS - len(recent)) for c in self._hidden()]

    def _dd_signature(self):
        """补标下拉的内容签名：[(句 id, 是否已标, 时间, 英文前 50 字)]，最新在前。"""
        st = self.st
        with st.lock:
            n, recent, marked = len(st.chunks), list(st.chunks[-DROPDOWN_ROWS:]), set(st.marked)
        out = []
        for k in range(len(recent)):                 # 最新在前
            t0, en = recent[len(recent) - 1 - k][:2]
            i = n - 1 - k
            out.append((i, i in marked, t0, en[:50]))
        return out

    def _dropdown(self, clear=False):
        sig = self._dd_signature()
        self._dd_sig = sig
        choices = [f"{'✓ ' if tick else ''}#{i} [{t0:.0f}s] {en}{'…' if len(en) == 50 else ''}"
                   for i, tick, t0, en in sig]
        return gr.Dropdown(choices=choices, **({"value": None} if clear else {}))

    def pick_update(self):
        """选项只在内容真变了时才重发（新句到达，或渐进式上屏把英文原地改写成纠错稿），
        没变就跳过，免得打断正在选的人。"""
        if self._dd_signature() == self._dd_sig:
            return gr.skip()
        return self._dropdown()

    # ---- 标记 ----

    def _mark(self, i, note):
        """给 st.chunks[i] 落一条标记，同一句只标一次；返回要显示的提示（成功为空）。"""
        st = self.st
        if i is None:
            return "先在下拉里选一句再标记"
        with st.lock:
            if not 0 <= i < len(st.chunks):
                return "这句已不在记录里（面板重启过），没法标"
            if i in st.marked:
                return "这句已经标过了"
            t0, en, cn, _ = st.chunks[i]
            st.marked.add(i)
            source = st.source_label
        # 渐进式上屏：中文还没翻完时点 ❓，快照里不存「⏳ 翻译中…」占位符
        if cn.startswith("⏳"):
            cn = ""
        kb.append_mark(t0, en, cn, st.profile_key, note, source=source)
        return ""

    def _mark_return(self, msg):
        self._flash = (msg, time.time())
        return self.feed_updates()

    def mark_slot(self, ids, k, note):
        """字幕行旁的 ❓：按槽位里**显示的那句**标，不受新句顶替影响。"""
        i = ids[k] if isinstance(ids, list) and k < len(ids) else None
        return [*self._mark_return(self._mark(i, note)), gr.Textbox(value="")]

    def mark_picked(self, choice, note):
        m = re.search(r"#(\d+)", choice or "")       # 按句 id 取句：选项文字被原地改写过也不影响
        return [*self._mark_return(self._mark(int(m.group(1)) if m else None, note)),
                gr.Textbox(value=""), self._dropdown(clear=True)]

    def bind(self):
        outs = self.feed_outputs + [self.note]
        for k, (_, btn) in enumerate(self.rows):
            btn.click(lambda ids, note, k=k: self.mark_slot(ids, k, note),
                      inputs=[self.slot_ids, self.note], outputs=outs)
        self.pick_btn.click(self.mark_picked, inputs=[self.pick, self.note],
                            outputs=outs + [self.pick])
        # 定时器：所有人（含没点「开始」的队友页面）每 2s 拉一次字幕区 + 补标下拉
        self.timer.tick(lambda: (*self.feed_updates(), self.pick_update()),
                        outputs=self.feed_outputs + self.side_outputs)


def build_area(st):
    """必须在 with gr.Blocks() 上下文里、原 sub_md 的位置调用。"""
    return KBArea(st)
