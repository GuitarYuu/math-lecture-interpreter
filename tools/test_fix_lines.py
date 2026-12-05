# -*- coding: utf-8 -*-
"""tools/fix_lines.py 的离线测试（不联网）：英文修订、人工给定译文、重复执行安全。

在临时目录里拿 K-理论那一讲的真实进度文件做实验（不动原文件），GLM 换成一调用就报错的桩：
这几种修订都不需要再调用模型。没有那讲的进度文件时跳过。

用法：python tools/test_fix_lines.py
"""
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fix_lines as fl  # noqa: E402
import preprocess_full as pf  # noqa: E402

BV = "BV1yt8161Eac"


class NoGLM:
    def __init__(self, api_cfg):
        pass

    def chat(self, *args, **kwargs):
        raise AssertionError("这些修订不应调用 GLM")


def main():
    src = os.path.join(ROOT, "demo_stage_full", BV)
    if not os.path.exists(os.path.join(src, "demo_data.js")):
        print(f"跳过：没有 {src} 的进度文件")
        return
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS  " if cond else "FAIL  ") + name)
        ok = ok and cond

    with tempfile.TemporaryDirectory() as tmp:
        dst = os.path.join(tmp, "demo_stage_full", BV)
        os.makedirs(os.path.join(tmp, "results"))
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("audio"))
        prog_p = os.path.join(dst, "progress.json")
        demo_p = os.path.join(dst, "demo_data.js")
        log_p = os.path.join(tmp, "results", f"fix_{BV}.log")
        prog0 = json.load(open(prog_p, encoding="utf-8"))
        fixed0, cn0 = list(prog0["fixed"]), list(prog0["cn"])
        json.dump([
            {"line": 23, "en": fixed0[23].replace("an exact category", "an exact functor"),
             "cn": "人工译文（第 23 句）", "note": "英文和译文都改"},
            {"line": 136, "en": fixed0[136], "cn": "关于局部化情形。", "note": "只改译文"},
            {"line": 297, "en": fixed0[297], "cn": "C 的非连通 K-理论的定义之中。", "note": "只改译文"},
            {"line": 0, "en": fixed0[0], "note": "已生效，应跳过"},
        ], open(os.path.join(dst, "manual_fixes.json"), "w", encoding="utf-8"), ensure_ascii=False)

        explain_calls = []
        real = (fl.ROOT, fl.GLM, pf.run_explain, sys.argv)

        def run():
            def fake_explain(glm_, cfg_, blocks_, prog_, prog_p_, fixed_, only=None):
                explain_calls.append(only)

            fl.ROOT, fl.GLM, pf.run_explain, sys.argv = tmp, NoGLM, fake_explain, ["fix_lines.py", "--bv", BV]
            try:
                fl.main()
            finally:
                sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__   # fix_lines 把两者都换成了日志
                fl.ROOT, fl.GLM, pf.run_explain, sys.argv = real

        run()
        log1 = open(log_p, encoding="utf-8").read()
        prog1 = json.load(open(prog_p, encoding="utf-8"))
        demo = json.loads(open(demo_p, encoding="utf-8").read()[len("window.DEMO = "):].rstrip(";\r\n "))
        segs = [s for b in demo["blocks"] for s in b["segments"]]
        run()
        log2 = open(log_p, encoding="utf-8").read()[len(log1):]
        prog2 = json.load(open(prog_p, encoding="utf-8"))

        want_cn = list(cn0)
        want_cn[23], want_cn[136], want_cn[297] = "人工译文（第 23 句）", "关于局部化情形。", "C 的非连通 K-理论的定义之中。"
        check("英文改了指定的一行，其余行不动",
              prog1["fixed"][23].endswith("an exact functor")
              and [i for i, (a, b) in enumerate(zip(prog1["fixed"], fixed0)) if a != b] == [23]
              and len(prog1["fixed"]) == len(fixed0))
        check("译文：改了的三行用人工给定的，其余行原样保留", prog1["cn"] == want_cn)
        check("译文重新合成了完整列表", isinstance(prog1["cn"], list) and "cn_part" not in prog1)
        blocks = pf.make_blocks(pf.load_json(os.path.join(dst, "segs.json"), []))
        start = pf.block_starts(blocks)
        b23 = next(bi for bi in range(len(blocks)) if start[bi] <= 23 < start[bi] + len(blocks[bi]))
        check("英文没变的行不触发解说重做（只有第 23 句所在的块需要重做）",
              explain_calls == [None] and sorted(int(k) for k in prog0["expl"] if k not in prog1["expl"]) == [b23])
        check("已生效的条目被跳过", "没有需要改的行" not in log1 and log1.count("旧 ") == 3)
        check("demo_data.js 已重写", segs[23]["cn"] == "人工译文（第 23 句）" and segs[136]["cn"] == "关于局部化情形。")
        check("重复执行安全：第二次没有改动，进度不变",
              "没有需要改的行" in log2 and prog2["fixed"] == prog1["fixed"] and prog2["cn"] == prog1["cn"])
    print("ALL PASS" if ok else "有失败项")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
