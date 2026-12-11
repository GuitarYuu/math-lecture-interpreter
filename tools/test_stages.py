# -*- coding: utf-8 -*-
"""离线回归测试（不联网）：管线各阶段的输入必须是上一阶段的输出，审校要审两遍，续跑不重做。

背景一：apply_audit 换掉了 prog["fixed"]，而 glm_stages 里的局部变量还指着审校前的文本，
导致翻译、解说拿到的是审校前的英文（2026-12-05 发现）。
背景二：审校只审一遍会漏（K-理论一遍改了 104 行，仍漏掉成片的 counter / join / function），
第二遍要接着审第一遍的输出。

这里用桩 GLM 跑一遍 glm_stages：第一遍审校把 badword 改成 goodword，第二遍把 badtwo 改成
goodtwo，翻译返回 "译:<原文>"，并记录每个阶段收到的输入。再模拟第二遍审校做到一半被杀后续跑。
最后测解说的人工修订层（manual_explain.json 是写出 demo_data.js 时套上的，见 tools/fix_explain.py）。

用法：python tools/test_stages.py
"""
import contextlib
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import preprocess_full as pf  # noqa: E402


def fix(line):
    """第一遍审校时每句还有 badword：只改它；第二遍时 badword 已经没有了：改 badtwo。"""
    return line.replace("badword", "goodword") if "badword" in line else line.replace("badtwo", "goodtwo")


class FakeGLM:
    """按阶段返回并记录每个阶段收到的输入：审校按 fix 改词；翻译返回 "译:<原文的词序列>"。"""

    def __init__(self):
        self.seen = []

    def chat(self, model, temperature, messages, max_tokens=None, thinking="disabled"):
        sys_prompt, user = messages[0]["content"], messages[1]["content"]
        lines = [l.split(". ", 1)[1] for l in user.splitlines() if ". " in l]
        if "校对" in sys_prompt:                      # 审校
            self.seen.append(("audit", lines))
            out = [fix(l) for l in lines]
        elif "字幕翻译" in sys_prompt:                # 翻译
            self.seen.append(("translate", lines))
            out = ["译" + l.split(" has ", 1)[1] for l in lines]     # 够短，不触发行长闸门
        else:                                         # 弱纠错（新讲次不应被调用）
            self.seen.append(("correct", lines))
            out = list(lines)
        return {"text": "\n".join(f"{i + 1}. {t}" for i, t in enumerate(out)), "usage": {}}


def main():
    segs = [{"start": i * 5.0, "end": i * 5.0 + 4.0, "text": f"line {i} has badword and badtwo here"}
            for i in range(8)]
    explained = []
    cfg = {"api": {"model_correct": "m", "model_translate": "m", "model_explain": "m",
                   "temperature": {"correct": 0.1, "translate": 0.25, "explain": 0.5}}}
    blocks = pf.make_blocks(segs)

    def fake_explain(glm_, cfg_, blocks_, prog_, prog_p_, fixed_, only=None):
        explained.append(list(fixed_))

    def run(glm, prog, prog_p):
        real = pf.run_explain
        pf.run_explain = fake_explain
        try:
            pf.glm_stages(glm, cfg, segs, blocks, prog, prog_p, audit=True, lect="测试讲座")
        finally:
            pf.run_explain = real

    glm = FakeGLM()
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "segs.json"), "w", encoding="utf-8").write(json.dumps(segs))
        prog_p = os.path.join(d, "progress.json")
        run(glm, {}, prog_p)
        prog = json.load(open(prog_p, encoding="utf-8"))
        first_run = list(glm.seen)

        # 全部做完后再跑一遍（比如重启后恢复）：不该再调用 GLM
        glm.seen.clear()
        run(glm, prog, prog_p)
        idle = not glm.seen

        # 第二遍审校做到一半被杀（前 4 句已落盘）后续跑
        prog2 = dict(prog)
        prog2["fixed"] = [x.replace("goodtwo", "badtwo") for x in prog["fixed"]]   # 第一遍审校后的文本
        for k in ("audited_round2", "audit_edits_round2", "cn"):
            prog2.pop(k, None)
        prog2["audit2_part"] = {str(i): prog["fixed"][i] for i in range(4)}
        prog2["cn_part"] = {str(i): prog["cn"][i] for i in range(4)}
        prog_p2 = os.path.join(d, "progress2.json")
        glm.seen.clear()
        run(glm, prog2, prog_p2)
        calls = [(s, len(lines)) for s, lines in glm.seen]

        # 解说的人工修订层（该讲目录下的 manual_explain.json）：写 demo_data.js 时套上，
        # 进度里的解说保持模型原文；旧片段找不到（解说被重新生成过）的条目不改、只报告
        b2 = [segs[:2], segs[2:4]]
        prog_e = {"fixed": ["line a", "line b", "line c", "line d"], "cn": ["甲", "乙", "这里的 smash积 是广群", "丁"],
                  "expl": {"0": "圆周的悬挂是环面。这里的\"S\"应该是\"球面\"的简写。", "1": "原样的一段。"}}
        json.dump([{"block": 1, "old": "是环面", "new": "是球面", "note": ""},
                   {"block": 1, "old": "重新生成后才有的措辞", "new": "x", "note": ""},
                   {"block": 2, "old": None, "new": "整段替换的新解说，这里的\"x\"应该是\"y\"的误听。", "note": ""},
                   {"block": 3, "old": "x", "new": "y", "note": ""}],
                  open(os.path.join(d, "manual_explain.json"), "w", encoding="utf-8"), ensure_ascii=False)
        report = []
        with contextlib.redirect_stdout(io.StringIO()):
            pf.manual_explain_layer(d, prog_e["expl"], report)
            pf.write_demo(d, {}, segs, b2, prog_e)
        data_e = json.loads(open(os.path.join(d, "demo_data.js"), encoding="utf-8").read()
                            [len("window.DEMO = "):].rstrip(";\r\n "))["blocks"]
        expl_layered = [b["explanation"] for b in data_e]
        cn_layered = [s["cn"] for b in data_e for s in b["segments"]]

    stages = [s for s, _ in first_run]
    audits = [lines for s, lines in first_run if s == "audit"]
    translated = [l for s, lines in first_run if s == "translate" for l in lines]
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS  " if cond else "FAIL  ") + name)
        ok = ok and cond

    first, second = (audits + [[]] * 2)[:2]
    check("新讲次跳过弱纠错（单遍强审校）", "correct" not in stages)
    check("审校两遍", len(audits) == 2)
    check("第一遍审校的输入是规则纠错后的原始识别",
          len(first) == 8 and all("badword" in l and "badtwo" in l for l in first))
    check("第二遍审校的输入是第一遍的输出",
          len(second) == 8 and all("goodword" in l and "badword" not in l and "badtwo" in l for l in second))
    check("fixed 已换成两遍审校后的文本",
          all("goodword" in x and "goodtwo" in x and "bad" not in x for x in prog["fixed"]))
    check("两遍的改动分别记录，并留下「翻译拿到的是审校后文本」的标记",
          bool(prog.get("audited")) and bool(prog.get("audited_round2"))
          and prog.get("audit_handoff") == "fixed"
          and len(prog.get("audit_edits", [])) == 8 and len(prog.get("audit_edits_round2", [])) == 8)
    check("翻译拿到的是两遍审校后的文本",
          len(translated) == 8 and all("goodword" in l and "goodtwo" in l and "bad" not in l
                                       for l in translated))
    check("解说拿到的是两遍审校后的文本",
          bool(explained) and all("goodword" in x and "goodtwo" in x for x in explained[0]))
    check("译文对应当前的 fixed",
          all(c == "译" + f.split(" has ", 1)[1] for c, f in zip(prog["cn"], prog["fixed"])))
    check("全部做完后再跑一遍不调用 GLM", idle)
    check("第二遍审校中途被杀后只补没做的句（前后各带 3 句上下文）",
          calls == [("audit", 7), ("translate", 7)])
    check("续跑的结果与一次跑完的一致",
          prog2["fixed"] == prog["fixed"] and prog2["cn"] == prog["cn"])
    check("解说的人工修订：写 demo_data.js 时套上，进度里的解说保持模型原文",
          expl_layered == ["圆周的悬置是球面。", "整段替换的新解说，这里的\"x\"应该是\"y\"的误听。"]
          and prog_e["expl"] == {"0": "圆周的悬挂是环面。这里的\"S\"应该是\"球面\"的简写。", "1": "原样的一段。"})
    check("术语写法归一：写 demo_data.js 时套到译文和解说上，进度文件里保持原文",
          cn_layered == ["甲", "乙", "这里的 压积 是群胚", "丁"] and prog_e["cn"][2] == "这里的 smash积 是广群"
          and expl_layered[0] == "圆周的悬置是球面。")
    check("解说里对着字幕猜的句子写出时删掉；整块都是时不留空；人工写的文字里有这类字眼也保留（上面第 2 块原样）",
          pf.clean_explanation("第一句。这里的\"K\"应该是\"K(n)\"的简写，是常见概念。这里的\"x\"是\"y\"的误听。最后一句。")
          == "第一句。最后一句。"
          and pf.clean_explanation("这里的\"x\"是\"y\"的误听。") == "这里的\"x\"是\"y\"的误听。"
          and "误听" in expl_layered[1])
    check("人工修订过的块里，模型原文遗留的猜测句照样删，人工写的句子不动（第 1 块只剩修订后的那一句）",
          expl_layered[0] == "圆周的悬置是球面。"
          and pf.clean_explanation("甲。这里的\"S\"应该是\"T\"。乙。", raw="甲。这里的\"S\"应该是\"T\"。乙。") == "甲。乙。"
          and pf.clean_explanation("甲。这里的\"S\"应该是\"T\"。乙。", raw="别的。") == "甲。这里的\"S\"应该是\"T\"。乙。")
    check("解说的人工修订：旧片段找不到（解说被重新生成过）就不改并报告，没有解说的块也报告",
          [s for _, s in report] == ["套用", "套不上：解说已重新生成、旧片段找不到，要重新看过再改",
                                     "整段替换", "这块还没有解说，没套"])
    print("ALL PASS" if ok else "有失败项")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
