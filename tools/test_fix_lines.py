# -*- coding: utf-8 -*-
"""tools/fix_lines.py 的离线测试（不联网）：英文修订、人工给定译文、重复执行安全、--early、
pipeline_busy 在别的进程命令行带中文时也查得出管线在跑。

在临时目录里拿 K-理论那一讲的真实进度文件做实验（不动原文件），GLM 换成一调用就报错的桩：
这几种修订都不需要再调用模型。没有那讲的进度文件时跳过。

用法：python tools/test_fix_lines.py
"""
import contextlib
import json
import os
import shutil
import subprocess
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


class WindowGLM(NoGLM):
    """补译窗口用的桩：每行译成"机译<行号>"（带上下文的那些行也会被它盖掉）。"""

    def __init__(self, calls):
        self.calls = calls

    def chat(self, model, temperature, messages, max_tokens=None, thinking="disabled"):
        user = messages[1]["content"]
        lines = [l for l in user.splitlines() if ". " in l]
        self.calls.append(len(lines))
        return {"text": "\n".join(f"{k + 1}. 机译{k + 1}" for k in range(len(lines))), "usage": {}}


def load(path):
    return json.load(open(path, encoding="utf-8"))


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

    real = (fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv)
    explain_calls = []

    def fake_explain(glm_, cfg_, blocks_, prog_, prog_p_, fixed_, only=None):
        explain_calls.append(only)

    def setup(root, with_demo=True):
        """把那一讲复制到 root 下（fix_lines 以 root 为仓库根目录），返回 (讲目录, 进度文件, 日志文件)。"""
        dst = os.path.join(root, "demo_stage_full", BV)
        os.makedirs(os.path.join(root, "results"))
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("audio"))
        if not with_demo:
            os.remove(os.path.join(dst, "demo_data.js"))
        return dst, os.path.join(dst, "progress.json"), os.path.join(root, "results", f"fix_{BV}.log")

    def run(root, argv):
        """跑一次 fix_lines，返回它的输出（它把标准输出、标准错误都换成日志文件，所以读日志）。"""
        fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv = root, NoGLM, fake_explain, (lambda bv: False), \
            ["fix_lines.py", *argv]
        log = os.path.join(root, "results", f"fix_{BV}.log")
        before = os.path.getsize(log) if os.path.exists(log) else 0
        try:
            fl.main()
        finally:
            sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
            fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv = real
        with open(log, "rb") as fh:          # 按字节偏移切再解码（日志里有中文）
            fh.seek(before)
            return fh.read().decode("utf-8", errors="replace")

    def run_refused(root, argv, busy):
        """跑一次应当被拒绝（退出）的 fix_lines，返回退出信息。"""
        fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv = root, NoGLM, fake_explain, (lambda bv: busy), \
            ["fix_lines.py", *argv]
        try:
            with contextlib.redirect_stderr(sys.__stderr__):
                fl.main()
        except SystemExit as e:
            return str(e.code)
        finally:
            sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
            fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv = real
        return ""

    prog0 = load(os.path.join(src, "progress.json"))
    fixed0, cn0 = list(prog0["fixed"]), list(prog0["cn"])
    # 英文改动用"在原句后加标记"的方式构造，不依赖这一讲当时第 23 句的内容（它的真实修订可能已经生效）
    en23 = fixed0[23] + " (修订)"
    cn136, cn297 = "人工译文（第 136 句）", "人工译文（第 297 句）"
    fixes = [
        {"line": 23, "en": en23, "cn": "人工译文（第 23 句）", "note": "英文和译文都改"},
        {"line": 136, "en": fixed0[136], "cn": cn136, "note": "只改译文"},
        {"line": 297, "en": fixed0[297], "cn": cn297, "note": "只改译文"},
        {"line": 0, "en": fixed0[0], "note": "已生效，应跳过"},
    ]
    blocks = pf.make_blocks(load(os.path.join(src, "segs.json")))
    start = pf.block_starts(blocks)
    b23 = next(bi for bi in range(len(blocks)) if start[bi] <= 23 < start[bi] + len(blocks[bi]))

    with tempfile.TemporaryDirectory() as tmp:
        # ---- 已上线的讲：完整流程（不调用 GLM，因为这几行都不需要重译）----
        root = os.path.join(tmp, "done")
        dst, prog_p, _ = setup(root)
        json.dump(fixes, open(os.path.join(dst, "manual_fixes.json"), "w", encoding="utf-8"), ensure_ascii=False)
        log1 = run(root, ["--bv", BV])
        prog1 = load(prog_p)
        demo = json.loads(open(os.path.join(dst, "demo_data.js"), encoding="utf-8").read()
                         [len("window.DEMO = "):].rstrip(";\r\n "))
        segs = [s for b in demo["blocks"] for s in b["segments"]]
        log2 = run(root, ["--bv", BV])
        prog2 = load(prog_p)

        want_cn = list(cn0)
        want_cn[23], want_cn[136], want_cn[297] = "人工译文（第 23 句）", cn136, cn297
        check("英文改了指定的一行，其余行不动",
              prog1["fixed"][23] == en23
              and [i for i, (a, b) in enumerate(zip(prog1["fixed"], fixed0)) if a != b] == [23]
              and len(prog1["fixed"]) == len(fixed0))
        check("译文：改了的三行用人工给定的，其余行原样保留", prog1["cn"] == want_cn)
        check("译文重新合成了完整列表", isinstance(prog1["cn"], list) and "cn_part" not in prog1)
        check("英文没变的行不触发解说重做（只有第 23 句所在的块需要重做）",
              explain_calls == [None] and sorted(int(k) for k in prog0["expl"] if k not in prog1["expl"]) == [b23])
        check("已生效的条目被跳过", "没有需要改的行" not in log1 and log1.count("旧 ") == 3)
        check("demo_data.js 已重写", segs[23]["cn"] == "人工译文（第 23 句）" and segs[136]["cn"] == cn136)
        check("重复执行安全：第二次没有改动，进度不变",
              "没有需要改的行" in log2 and prog2["fixed"] == prog1["fixed"] and prog2["cn"] == prog1["cn"])

        # ---- 还没出 demo_data.js 的讲：默认被拒绝；管线在跑时 --early 也被拒绝 ----
        root = os.path.join(tmp, "early")
        dst, prog_p, _ = setup(root, with_demo=False)
        json.dump(fixes, open(os.path.join(dst, "manual_fixes.json"), "w", encoding="utf-8"), ensure_ascii=False)
        msg = run_refused(root, ["--bv", BV], busy=False)
        check("没出 demo_data.js 又没加 --early：拒绝，并提示怎么做", "还没出 demo_data.js" in msg and "--early" in msg)
        msg = run_refused(root, ["--bv", BV, "--early"], busy=True)
        check("管线进程还在跑：--early 也拒绝", "还在跑" in msg)
        check("被拒绝时进度文件没被碰", load(prog_p)["fixed"] == fixed0)

        # ---- 管线已停下：--early 只改进度文件，不写 demo、不调用模型 ----
        n_calls = len(explain_calls)
        log3 = run(root, ["--bv", BV, "--early"])
        prog3 = load(prog_p)
        check("--early：英文和人工译文写进了进度，待管线补齐",
              "等管线续跑时按新文本补齐" in log3 and prog3["fixed"][23] == en23
              and prog3.get("cn_part", {}).get("136") == cn136)
        check("--early：英文没改的行只是译文被覆盖；改了英文的行带人工译文、不再重译，对应的解说块失效",
              not isinstance(prog3.get("cn"), list) and prog3["cn_part"].get("23") == "人工译文（第 23 句）"
              and prog3["cn_part"].get("297") == cn297 and str(b23) not in prog3.get("expl", {})
              and sum(k not in prog3["cn_part"] for k in map(str, range(len(fixed0)))) == 0)
        check("--early：不写 demo_data.js、不调用解说", not os.path.exists(os.path.join(dst, "demo_data.js"))
              and len(explain_calls) == n_calls)

        # ---- 补译窗口会连带重译上下各行：人工给定的译文不能被盖掉 ----
        root = os.path.join(tmp, "window")
        dst, prog_p, _ = setup(root)
        prog = load(prog_p)
        for k in (22, 23, 24, 25):              # 这几行当作没译过的（英文刚改过）
            prog["cn"][k] = None
        json.dump(prog, open(prog_p, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump([
            {"line": 23, "en": en23, "note": "英文改了，要重译"},
            {"line": 24, "en": fixed0[24], "cn": "人工译文（第 24 句，紧挨着被改的行）", "note": "只改译文"},
        ], open(os.path.join(dst, "manual_fixes.json"), "w", encoding="utf-8"), ensure_ascii=False)
        calls = []
        fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv = root, (lambda api: WindowGLM(calls)), \
            fake_explain, (lambda bv: False), ["fix_lines.py", "--bv", BV]
        try:
            with contextlib.redirect_stderr(sys.__stderr__):
                fl.main()
        finally:
            sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
            fl.ROOT, fl.GLM, pf.run_explain, fl.pipeline_busy, sys.argv = real
        prog4 = load(prog_p)
        demo = json.loads(open(os.path.join(dst, "demo_data.js"), encoding="utf-8").read()
                         [len("window.DEMO = "):].rstrip(";\r\n "))
        segs4 = [s for b in demo["blocks"] for s in b["segments"]]
        check("英文改了的行被重译（缺失的行前后各带 3 行，这里就是第 19–28 句一批）",
              calls == [10] and all(str(prog4["cn"][k]).startswith("机译") for k in (19, 22, 23, 25, 28))
              and all(prog4["cn"][k] is not None for k in (22, 23, 24, 25)))
        check("紧挨着的人工译文没有被窗口重译盖掉", prog4["cn"][24] == "人工译文（第 24 句，紧挨着被改的行）"
              and segs4[24]["cn"] == "人工译文（第 24 句，紧挨着被改的行）")

        # ---- pipeline_busy 自己（前面的检查里它都被换成了桩）----
        # PowerShell 的输出是 GBK：别的进程命令行里带中文时，按 UTF-8 解码的读取线程一崩，查到的进程列表就是空的，
        # 旧写法在这种情况下等于没查（有管线在跑也报"没在跑"）。
        decoys = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)",
                                    r"D:\译席演示\演示 段.mp4"]),
                  subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)",
                                    r"D:\x\preprocess_full.py", "--bv", BV])]
        try:
            busy = real[3](BV)
        finally:
            for p in decoys:
                p.kill()
                p.wait()
        idle_now = real[3](BV)
        check("管线在跑、同时有别的进程命令行里带中文：pipeline_busy 仍查得出在跑", busy is True)
        check("那些进程结束后：不在跑", idle_now is False)
    print("ALL PASS" if ok else "有失败项")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
