# -*- coding: utf-8 -*-
"""人工修订某几行的英文（审校改错的、两轮都没修出来的误听），并把它依赖的译文、解说一并更新。

修订清单写在该讲目录下的 manual_fixes.json（UTF-8）：
  [
    {"line": 1, "en": "And today we'll be talking about the nilpotence theorem.",
     "note": "审校把 nilpotence 改成了 Noetherian；按讲座题目应为幂零定理"},
    {"line": 136, "en": "about the localizing case.", "cn": "关于局部化情形。",
     "note": "机器译文只剩一个句号（被上一行带跑）"}
  ]
line 是该句在整讲里的序号（用 tools/inspect_progress.py --bv <BV> 查，方括号里就是）。
可选的 cn 是人工给定的译文：有它的行不再调用 GLM，直接采用。清单可以用 tools/family_fixes.py 按词族生成。
已经修过的行（当前英文已等于 en，且给了 cn 时译文也相同）会跳过，所以这个清单重复执行是安全的，也留作修订记录。

用法：python tools/fix_lines.py --bv BV1rW4y1t7dr [--detach]
      --detach 脱机执行（修订多时重译、重做解说要跑几十分钟），日志 results/fix_<BV>.log。
      --early  这一讲还没出 demo_data.js 时用（管线正在跑或刚停下）：只改英文和译文半成品就返回，
               译文、解说等管线续跑时按新文本补齐（python tools/run_full_queue.py）。
               必须先 python tools/run_full_queue.py --stop，管线进程还在跑会被拒绝。
注意：这一讲正被队列处理时不能跑（两边会同时写 progress.json），等它出了 demo_data.js 再修。
      修完跑 tools/merge_full.py + tools/sync_pages.py 上线（队列里下一讲完成时也会自动带上）。
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src.llm import GLM
import preprocess_full as pf


def pipeline_busy(bv):
    """这一讲的管线子进程（preprocess_full.py … --bv <bv>）还在跑就返回 True。
    查询本身失败按"还在跑"处理（宁可多等）：PowerShell 的输出是 GBK，进程命令行里带中文时
    （比如并行会话跑的脚本路径）按 UTF-8 解码会抛异常，读取线程一死 stdout 就是空的，等于没查。"""
    ps = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
          "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | ForEach-Object { $_.CommandLine }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=60, check=True)
    except (OSError, subprocess.SubprocessError):
        return True
    return any("preprocess_full" in line and bv in line for line in (r.stdout or "").splitlines())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", required=True)
    ap.add_argument("--detach", action="store_true", help="脱机执行，日志 results/fix_<BV>.log")
    ap.add_argument("--early", action="store_true", help="这一讲还没出 demo_data.js：只改进度文件，译文解说等管线续跑时补")
    args = ap.parse_args()
    out = os.path.join(ROOT, "demo_stage_full", args.bv)
    prog_p = os.path.join(out, "progress.json")
    if args.detach:
        from detach import detach
        pid, parent = detach([sys.executable, "-u", os.path.abspath(__file__), "--bv", args.bv], cwd=ROOT)
        print(f"人工修订已脱机启动（中转进程 PID {pid}，父进程 {parent}），日志 results/fix_{args.bv}.log")
        return
    sys.stdout = sys.stderr = open(os.path.join(ROOT, "results", f"fix_{args.bv}.log"), "a", encoding="utf-8",
                                   buffering=1)
    fixes = pf.load_json(os.path.join(out, "manual_fixes.json"), None)
    prog = pf.load_json(prog_p, None)
    if fixes is None:
        sys.exit(f"没有 {out}\\manual_fixes.json")
    if not prog or not isinstance(prog.get("fixed"), list):
        sys.exit("这一讲的纠错阶段还没做完")
    if args.early:
        if pipeline_busy(args.bv):
            sys.exit("这一讲的管线进程还在跑（先 python tools/run_full_queue.py --stop），否则两边会同时写 progress.json")
    elif os.path.exists(os.path.join(out, "asr.lock")) or not os.path.exists(os.path.join(out, "demo_data.js")):
        sys.exit("这一讲还没出 demo_data.js（可能正在被队列处理），等它完成后再修；"
                 "确要现在修，先停队列再加 --early")
    segs = pf.load_json(os.path.join(out, "segs.json"), [])
    blocks = pf.make_blocks(segs)
    fixed = list(prog["fixed"])
    cn = prog.get("cn")
    cn_part = dict(prog.get("cn_part") or {})

    def cur_cn(i):
        return cn[i] if isinstance(cn, list) else cn_part.get(str(i))

    en_changed, cn_over, log = [], {}, []
    for f in fixes:
        i = f["line"]
        if not 0 <= i < len(fixed):
            sys.exit(f"line {i} 越界（共 {len(fixed)} 行）")
        cn_new = f.get("cn")              # 给了 cn 就直接采用这份译文，不调用 GLM
        if fixed[i] == f["en"] and (cn_new is None or cur_cn(i) == cn_new):
            continue                      # 已经修过
        log.append({"line": i, "old": fixed[i], "new": f["en"],
                    "old_cn": cur_cn(i), "new_cn": cn_new, "note": f.get("note", "")})
        if fixed[i] != f["en"]:
            fixed[i] = f["en"]
            en_changed.append(i)
        if cn_new is not None:
            cn_over[i] = cn_new
    if not log:
        print("没有需要改的行（清单里的修订都已生效）")
        return
    for e in log:
        print(f"[{e['line']}]\n   旧 {e['old']}\n   新 {e['new']}")
        if e["new_cn"] is not None:
            print(f"   译文 {e['old_cn']!r} → {e['new_cn']!r}")
    prog["fixed"] = fixed
    prog.setdefault("manual_fixes", []).extend(log)
    touched = pf.invalidate_dependents(prog, blocks, en_changed)
    # 英文没变的行不在 en_changed 里，要让译文生效就把完整列表拆回半成品，再写入人工给定的译文
    if cn_over and isinstance(prog.get("cn"), list):
        prog["cn_part"] = {str(k): t for k, t in enumerate(prog.pop("cn")) if t is not None}
    for i, t in cn_over.items():
        prog.setdefault("cn_part", {})[str(i)] = t
    pf.save_json(prog, prog_p)
    if args.early:
        print(f"改动 {len(log)} 行（英文 {len(en_changed)} 行，译文人工给定 {len(cn_over)} 行）；"
              f"这一讲还没出 demo_data.js，译文和解说等管线续跑时按新文本补齐", flush=True)
        return
    print(f"改动 {len(log)} 行（英文 {len(en_changed)} 行，译文人工给定 {len(cn_over)} 行），"
          f"涉及 {len(touched)} 块解说；重译、重做解说…", flush=True)

    cfg = load()
    glm = GLM(cfg["api"])
    n = len(fixed)
    if not isinstance(prog.get("cn"), list):
        trans_sys, _ = pf.translate_sys(fixed)
        pf.stage(prog, prog_p, "cn", n, lambda r, d: pf.glm_batches(
            glm, cfg["api"]["model_translate"], cfg["api"]["temperature"]["translate"], trans_sys, fixed,
            "translate", done=d, result=r, check=pf.plausible,
            notes=prog.setdefault("cn_notes", {})), "translate")
    # 补译是按"缺失的行前后各带 3 行"开窗口的，窗口里已有译文的行也会被重译，人工给定的译文可能被盖掉：
    # 翻译阶段结束后再写回一次（解说只依赖英文，不受影响）。
    for i, t in cn_over.items():
        if prog["cn"][i] != t:
            prog["cn"][i] = t
    pf.save_json(prog, prog_p)
    pf.run_explain(glm, cfg, blocks, prog, prog_p, fixed)
    demo = os.path.join(out, "demo_data.js")
    meta = json.loads(open(demo, encoding="utf-8").read()[len("window.DEMO = "):].rstrip(";\r\n "))["meta"]
    pf.save_json(prog, prog_p)
    pf.write_demo(out, meta, segs, blocks, prog)


if __name__ == "__main__":
    main()
