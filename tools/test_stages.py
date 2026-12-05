# -*- coding: utf-8 -*-
"""离线回归测试（不联网）：管线各阶段的输入必须是上一阶段的输出。

背景：apply_audit 换掉了 prog["fixed"]，而 glm_stages 里的局部变量还指着审校前的文本，
导致翻译、解说拿到的是审校前的英文（2026-12-05 发现）。这里用桩 GLM 跑一遍 glm_stages，
检查传给翻译、解说的文本确实是审校后的。同时覆盖"单遍强审校"（新讲次跳过弱纠错）。

用法：python tools/test_stages.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import preprocess_full as pf  # noqa: E402


class FakeGLM:
    """按阶段返回：审校把每个坏词改成好词；翻译返回 "<原文的词序列>"；记录每个阶段收到的输入。"""

    def __init__(self, fix):
        self.fix, self.seen = fix, []

    def chat(self, model, temperature, messages, max_tokens=None, thinking="disabled"):
        sys_prompt, user = messages[0]["content"], messages[1]["content"]
        lines = [l.split(". ", 1)[1] for l in user.splitlines() if ". " in l]
        if "校对" in sys_prompt:                      # 审校
            self.seen.append(("audit", lines))
            out = [self.fix(l) for l in lines]
        elif "字幕翻译" in sys_prompt:                # 翻译
            self.seen.append(("translate", lines))
            out = ["译:" + l for l in lines]
        else:                                         # 弱纠错（新讲次不应被调用）
            self.seen.append(("correct", lines))
            out = list(lines)
        return {"text": "\n".join(f"{i + 1}. {t}" for i, t in enumerate(out)), "usage": {}}


def main():
    segs = [{"start": i * 5.0, "end": i * 5.0 + 4.0, "text": f"line {i} has badword here"} for i in range(8)]
    explained = []
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "segs.json"), "w", encoding="utf-8").write(json.dumps(segs))
        prog_p = os.path.join(d, "progress.json")
        glm = FakeGLM(lambda l: l.replace("badword", "goodword"))
        cfg = {"api": {"model_correct": "m", "model_translate": "m", "model_explain": "m",
                       "temperature": {"correct": 0.1, "translate": 0.25, "explain": 0.5}}}
        blocks = pf.make_blocks(segs)

        def fake_explain(glm_, cfg_, blocks_, prog_, prog_p_, fixed_, only=None):
            explained.append(list(fixed_))

        real = pf.run_explain
        pf.run_explain = fake_explain
        try:
            pf.glm_stages(glm, cfg, segs, blocks, {}, prog_p, audit=True, lect="测试讲座")
        finally:
            pf.run_explain = real
        prog = json.load(open(prog_p, encoding="utf-8"))

    stages = [s for s, _ in glm.seen]
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS  " if cond else "FAIL  ") + name)
        ok = ok and cond

    check("新讲次跳过弱纠错（单遍强审校）", "correct" not in stages)
    check("审校的输入是规则纠错后的原始识别", all("badword" in l and "goodword" not in l
                                              for s, lines in glm.seen if s == "audit" for l in lines))
    check("fixed 已换成审校后的文本", all("goodword" in x for x in prog["fixed"]))
    check("翻译拿到的是审校后的文本", bool([1 for s, _ in glm.seen if s == "translate"])
          and all("goodword" in l and "badword" not in l
                  for s, lines in glm.seen if s == "translate" for l in lines))
    check("解说拿到的是审校后的文本", bool(explained)
          and all("goodword" in x for x in explained[0]))
    check("译文对应当前的 fixed", all(c == "译:" + f for c, f in zip(prog["cn"], prog["fixed"])))
    print("ALL PASS" if ok else "有失败项")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
