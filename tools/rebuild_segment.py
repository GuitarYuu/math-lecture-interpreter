# -*- coding: utf-8 -*-
"""从整讲定稿里重切一段分段演示：字幕、译文、解说直接用整讲的，音频按块边界裁。

分段演示最初的字幕来自早期管线（没有审校，也没有后来的人工修订），整讲验收完之后应以整讲定稿为准。
一段 = 整讲里连续的若干块。按块边界对齐，所以解说卡片就是整讲的那几张，不需要重新生成。

用法：
  python tools/rebuild_segment.py --bv BV1yt8161Eac --blocks 35-39 --out demo_stage_kt_b [--dry-run]
      --blocks 是整讲里的块号（播放器下拉里整讲的块号，从 1 起）
      新字幕和新音频都做好、时长核对过之后，旧的 demo_data.js 和音频才挪进 <out>/backup_<日期>/。
      当天的备份已经存在时直接拒绝运行（免得把最初的旧版盖掉）；确认不用回滚就先把备份目录改名或删掉
  python tools/rebuild_segment.py --out demo_stage_kt_b --refresh
      按已记的块号窗口从整讲重新取字幕和解说（整讲那边改了字幕后同步到分段）；音频和备份都不动
  python tools/rebuild_segment.py --out demo_stage_kt_b --audio-only
      只按 <out>/demo_data.js 里记的窗口补裁音频（裁音频那一步没成的时候用），不动备份
  之后跑 tools/merge_full.py（它按各 demo_stage* 目录的 demo_data.js 合并注册表、拷音频），再 sync_pages.py。
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import preprocess_full as pf  # noqa: E402


def load_demo(path):
    s = open(path, encoding="utf-8").read()
    return json.loads(s[len("window.DEMO = "):].rstrip(";\r\n "))


def full_wav(bv):
    return os.path.join(ROOT, "demo_stage_full", bv, "audio", "talk.wav")


def cut_audio(src, dst, s0, s1):
    """从整讲 wav 里裁出 [s0, s1] 转成 mp3，先写临时文件并按块范围核对时长。
    -ss / -to 都放在 -i 前面，按整讲的时间轴裁。pf.ffmpeg_to 是整文件转码用的（拿源文件的时长来核对），这里用不了。"""
    tmp = dst + ".cut.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s0:.3f}", "-to", f"{s1:.3f}", "-i", src, "-q:a", "4", tmp],
                   check=True)
    dur = pf.media_duration(tmp)
    if abs(dur - (s1 - s0)) > 0.5:
        os.remove(tmp)
        sys.exit(f"裁出来的音频时长 {dur:.1f} 秒，与块范围 {s1 - s0:.1f} 秒对不上")
    os.replace(tmp, dst)
    print(f"  音频 {dst} 时长 {dur:.1f} 秒（块范围 {s1 - s0:.1f} 秒）")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bv", help="整讲的 BV 号")
    ap.add_argument("--blocks", help="整讲里的块号范围，如 35-39")
    ap.add_argument("--out", required=True, help="分段演示的目录（相对仓库），如 demo_stage_kt_b")
    ap.add_argument("--dry-run", action="store_true", help="只看会切出什么，不写任何文件")
    ap.add_argument("--refresh", action="store_true", help="按已记的块号窗口重取整讲的字幕和解说；音频和备份都不动")
    ap.add_argument("--audio-only", action="store_true", help="只按 <out>/demo_data.js 里记的窗口补裁音频")
    args = ap.parse_args()
    out = os.path.join(ROOT, args.out)
    mp3 = os.path.join(out, "audio", "talk.mp3")
    data_p = os.path.join(out, "demo_data.js")

    if args.audio_only:
        meta = load_demo(data_p)["meta"] if os.path.exists(data_p) else {}
        if not meta.get("window"):
            sys.exit(f"{args.out}/demo_data.js 里没有记窗口（meta.window），不是重切出来的分段")
        os.makedirs(os.path.dirname(mp3), exist_ok=True)
        cut_audio(full_wav(meta["bv"]), mp3, *meta["window"])
        return
    if args.refresh:
        meta0 = load_demo(data_p)["meta"] if os.path.exists(data_p) else {}
        if not meta0.get("window_blocks"):
            sys.exit(f"{args.out}/demo_data.js 里没有记块号窗口（meta.window_blocks），不是重切出来的分段")
        args.bv, args.blocks = meta0["bv"], "-".join(str(x) for x in meta0["window_blocks"])
    if not (args.bv and args.blocks):
        sys.exit("需要 --bv 和 --blocks（或者用 --refresh / --audio-only）")
    a, b = (int(x) for x in args.blocks.split("-"))
    full = load_demo(os.path.join(ROOT, "demo_stage_full", args.bv, "demo_data.js"))
    blocks = full["blocks"]
    if not (1 <= a <= b <= len(blocks)):
        sys.exit(f"块号越界：这一讲共 {len(blocks)} 块")
    chosen = blocks[a - 1:b]
    s0, s1 = chosen[0]["start"], chosen[-1]["end"]
    n_seg = sum(len(blk["segments"]) for blk in chosen)
    print(f"{full['meta']['lect']}：第 {a}–{b} 块，整讲时间 {s0:.1f}–{s1:.1f} 秒（{s1 - s0:.0f} 秒，{len(chosen)} 块 {n_seg} 句）")
    print(f"  首句 {chosen[0]['segments'][0]['en'][:80]}")
    print(f"  末句 {chosen[-1]['segments'][-1]['en'][-80:]}")
    if any(not blk["explanation"] for blk in chosen):
        sys.exit("选中的块里有还没生成解说的块")
    if args.dry_run:
        return

    old_meta = load_demo(data_p).get("meta", {}) if os.path.exists(data_p) else {}
    new_blocks = []
    for i, blk in enumerate(chosen):
        segs = [{"start": round(s["start"] - s0, 2), "end": round(s["end"] - s0, 2), "en": s["en"], "cn": s["cn"],
                 "orig": s.get("orig", "")} for s in blk["segments"]]
        new_blocks.append({"block": i + 1, "start": round(blk["start"] - s0, 2), "end": round(blk["end"] - s0, 2),
                           "explain_at": round(blk["explain_at"] - s0, 2), "explanation": blk["explanation"],
                           "segments": segs})
    meta = dict(old_meta)
    meta.update({"bv": args.bv, "window": [round(s0, 3), round(s1, 3)], "window_blocks": [a, b],
                 "source": "整讲定稿（审校与人工修订之后）"})
    meta.setdefault("series", full["meta"].get("series", ""))
    if isinstance(meta.get("url"), str):        # 简介里记的窗口跟着变（"…433-833s：…"）
        meta["url"] = re.sub(r"\d+(\.\d+)?-\d+(\.\d+)?s", f"{s0:.0f}-{s1:.0f}s", meta["url"])
    data_new, mp3_new = data_p + ".new", mp3 + ".new.mp3"
    os.makedirs(os.path.join(out, "audio"), exist_ok=True)
    with open(data_new, "w", encoding="utf-8") as f:
        f.write("window.DEMO = " + json.dumps({"meta": meta, "audio": "audio/talk.mp3", "blocks": new_blocks},
                                              ensure_ascii=False) + ";")
    if args.refresh:
        old0 = old_meta.get("window") or [0, 0]
        if abs(s0 - old0[0]) > 0.05 or abs(s1 - old0[1]) > 0.05:
            sys.exit("整讲的块边界变了，分段音频对不上；去掉 --refresh 重新裁")
        os.replace(data_new, data_p)
        print(f"  已按整讲定稿刷新字幕和解说；窗口 {s0:.1f}–{s1:.1f} 秒，音频没动")
        return

    tag = "backup_" + datetime.date.today().strftime("%m%d")
    bak = os.path.join(out, tag)
    olds = [rel for rel in ("demo_data.js", os.path.join("audio", "talk.mp3")) if os.path.exists(os.path.join(out, rel))]
    for rel in olds:
        if os.path.exists(os.path.join(bak, rel)):
            sys.exit(f"{args.out}/{tag}/ 里已经有 {rel} 的备份：当天的旧版已经备份过，不再覆盖。"
                     "确认不需要回滚就先把备份目录改名或删掉，再跑。")
    cut_audio(full_wav(args.bv), mp3_new, s0, s1)

    for rel in olds:                       # 新的都做好了才动旧文件
        os.makedirs(os.path.dirname(os.path.join(bak, rel)), exist_ok=True)
        shutil.move(os.path.join(out, rel), os.path.join(bak, rel))
    os.replace(data_new, data_p)
    os.replace(mp3_new, mp3)
    print(f"  旧文件已挪到 {args.out}/{tag}/；写出 {args.out}/demo_data.js")


if __name__ == "__main__":
    main()
