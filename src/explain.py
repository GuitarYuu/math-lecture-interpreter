import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Listener profiles: the "根据听者水平" dial. Each says what may be assumed vs must be expanded.
LISTENER_PROFILES = {
    "undergrad_lower": {
        "label": "数学系低年级本科生（学过数学分析/高代，未学拓扑与同调代数）",
        "style": "从最基础讲起：每个术语第一次出现都要给一句大白话解释或一个具体例子；"
                 "少用记号；比喻只在确实有帮助时用，不要为每个概念硬造比喻；宁可讲得慢，不要跳步。",
    },
    "undergrad_higher": {
        "label": "数学系高年级本科生（学过点集拓扑/抽象代数，未系统学过同调代数与谱）",
        "style": "可以假定群、环、模、拓扑空间等基本概念；同调、谱、范畴类术语出现时给一句定义和动机；"
                 "重点解释『为什么需要这个概念』。",
    },
    "grad_allied": {
        "label": "非本方向研究生（熟悉范畴论与同调代数，不熟稳定同伦论）",
        "style": "可以自由使用范畴论与同调代数语言；只需对谱、广义同调、色层等本方向专有概念给出简要定位；"
                 "重点是本讲内容在同伦论版图中的位置。",
    },
    "grad_expert": {
        "label": "同方向研究生（稳定同伦论/色层方向）",
        "style": "直接用标准术语与记号，不解释教科书内容；只补充讲者没说清的技术细节、"
                 "证明的关键步骤、与其他文献的联系；指出讲者口误或非标准用法。",
    },
}


class RollingContext:
    """Rolling window of recent interpreted text + a periodically refreshed summary.

    This is what lets explanations say '呼应刚才的…' instead of treating each sentence in isolation.
    """

    def __init__(self, glm, model, temperature, summary_every_n=4, window_chars=2500):
        self.glm = glm
        self.model = model
        self.temperature = temperature
        self.summary_every_n = summary_every_n
        self.window_chars = window_chars
        self.summary = ""
        self.chunks_seen = 0
        self.window = []  # list of [start, end, corrected_en]

    def add(self, start, end, corrected_en):
        self.chunks_seen += 1
        self.window.append([start, end, corrected_en])
        while sum(len(w[2]) for w in self.window) > self.window_chars and len(self.window) > 1:
            self.window.pop(0)
        if self.chunks_seen % self.summary_every_n == 0:
            self._refresh_summary()

    def _window_text(self):
        return "\n".join(f"[{w[0]:.0f}-{w[1]:.0f}s] {w[2]}" for w in self.window)

    def _refresh_summary(self):
        # best-effort: a failed summary refresh degrades to the stale/empty summary,
        # it must never take down the live explanation pipeline
        try:
            sys = ("你是数学讲座实时记录员。把下面的讲座片段浓缩成不超过150字的中文进展摘要，"
                   "保留已出现的定义、定理名和关键术语。只输出摘要本身。")
            r = self.glm.chat(self.model, 0.2, [
                {"role": "system", "content": sys},
                {"role": "user", "content": f"已有摘要：{self.summary or '（无）'}\n\n新片段：\n{self._window_text()}"},
            ], max_tokens=512)
            self.summary = r["text"]
        except Exception as e:  # noqa: BLE001
            print(f"[rolling-summary] refresh failed, keeping previous: {e}")


def explain(glm, model, temperature, profile_key, window_text, summary, focus=None):
    profile = LISTENER_PROFILES[profile_key]
    # 记录来自语音识别，会有错。早先的提示词要求「指出讲者口误或 ASR 误听的正确说法」，结果每块解说都带一句
    # 「这里的 X 应该是 Y 的误听」——十有八九猜错（linear isometry 猜成 linear structure、two out of three 猜成
    # 短五引理），观众也不需要知道字幕是怎么错的。字幕的问题走人工修订（tools/family_fixes.py），解说不猜。
    sys = (
        "你是一位数学讲座的实时解说员，正在给一位特定背景的听众解释讲座最近这一段在讲什么。\n"
        f"听众背景：{profile['label']}\n"
        f"讲解方式：{profile['style']}\n"
        "要求：用中文，200~350字；先一句话概括这段在讲什么，再按听众水平补充必要的背景细节。"
        "记录来自语音识别，可能有错：不要评论识别错误、不要猜测讲者的口误、不要写『应为…的误听』之类的话；"
        "看不懂的句子直接跳过，只解释你能确定的内容；讲者没有说的结论和理由不要替他补。只输出解说正文。"
    )
    user = f"讲座此前进展（供参考）：{summary or '（讲座刚开始）'}\n\n最近片段逐句记录：\n{window_text}"
    if focus:
        user += f"\n\n听众特别追问了这一点，请优先展开：{focus}"
    return glm.chat(model, temperature, [
        {"role": "system", "content": sys},
        {"role": "user", "content": user},
    ])
