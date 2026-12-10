# -*- coding: utf-8 -*-
r"""合并演示注册表 → D:\译席演示\demo_data.js。

内容 = 4 个分段演示（build_demo_registry 时代产物）+ demo_stage_full 下全部整讲（preprocess_full 产物）。
- 分段音频沿用旧名：audio/<BV>.mp3、audio/<BV>_A.mp3、audio/<BV>_B.mp3（源 = 各 stage 的 audio/talk.mp3）
- 整讲音频拷为 audio/<BV>_full.mp3，meta.lect 追加「·完整版」，与同名分段在下拉里区分
- 修复点：整讲的 audio 字段必须改写（preprocess_full 产出的是 audio/talk.mp3，按 BV 拷贝后原字段会 404）
- 守卫：没有任何可合并内容时不覆盖现有注册表（防止空注册表上线）
- demo_stage_kt_full 不并入：它只覆盖 0-320s（假"全片"），真整讲产出后即被取代
"""
import glob
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = r"D:\译席演示"

SEGMENTS = [   # (stage 相对路径, BV, 下拉标签, 包内音频文件名) —— 音频源都是该 stage 的 audio/talk.mp3
    ("demo_stage/demo_data.js", "BV18B4y1B7kA", "Chromatic L3「Spectra and Smash Products」", "BV18B4y1B7kA.mp3"),
    ("demo_stage_l10/demo_data.js", "BV1rW4y1t7dr", "Chromatic L10「Nilpotence Theorem & Thick Subcategory」", "BV1rW4y1t7dr.mp3"),
    ("demo_stage_kt_a/demo_data.js", "BV1yt8161Eac", "Alg. K-theory A「S-构造与加性定理」", "BV1yt8161Eac_A.mp3"),
    ("demo_stage_kt_b/demo_data.js", "BV1yt8161Eac", "Alg. K-theory B「Waldhausen 范畴与 K-理论空间」", "BV1yt8161Eac_B.mp3"),
]


def load(p):
    s = open(p, encoding="utf-8").read()
    return json.loads(s[len("window.DEMO = "):].rstrip(";\n\r "))


def main():
    talks, audio_map = [], {}   # audio_map: 包内相对路径 -> 源文件绝对路径

    # ---- 1) 分段演示 ----
    for rel, bv, lect, aud_name in SEGMENTS:
        fp = os.path.join(ROOT, rel)
        if not os.path.exists(fp):
            print(f"skip segment {rel}")
            continue
        d = load(fp)
        d["meta"]["bv"] = bv
        d["meta"]["lect"] = lect
        d["audio"] = "audio/" + aud_name
        src = os.path.join(ROOT, os.path.dirname(rel), "audio", "talk.mp3")
        if os.path.exists(src):
            audio_map["audio/" + aud_name] = src
        else:
            print(f"⚠️ segment 音频源缺失：{src}（注册表仍引用 {d['audio']}）")
        talks.append(d)
        print(f"segment: {lect} ({len(d['blocks'])} blocks, {d['audio']})")

    # ---- 2) 整讲完整版 ----
    full_files = sorted(glob.glob(os.path.join(ROOT, "demo_stage_full", "*", "demo_data.js")))
    if not full_files:
        print("demo_stage_full 下暂无整讲产物，注册表只含分段")
    for fp in full_files:
        bv = os.path.basename(os.path.dirname(fp))
        d = load(fp)
        d["meta"]["bv"] = bv
        if "完整版" not in d["meta"]["lect"]:
            d["meta"]["lect"] += "·完整版"
        d["audio"] = f"audio/{bv}_full.mp3"
        src = os.path.join(os.path.dirname(fp), "audio", "talk.mp3")
        if os.path.exists(src):
            audio_map[d["audio"]] = src
        talks.append(d)
        print(f"full:    {d['meta']['lect']} ({len(d['blocks'])} blocks, {d['audio']})")

    if not talks:
        raise SystemExit("没有任何可合并的讲次，放弃写出")

    os.makedirs(os.path.join(OUT, "audio"), exist_ok=True)
    for aud, src in audio_map.items():
        shutil.copy2(src, os.path.join(OUT, *aud.split("/")))

    data = {"talks": talks}
    js = "window.DEMO = " + json.dumps(data, ensure_ascii=False) + ";"
    with open(os.path.join(OUT, "demo_data.js"), "w", encoding="utf-8") as f:
        f.write(js)
    print(f"\nwritten {len(talks)} talks, {len(audio_map)} audio files -> {OUT}\\demo_data.js")


if __name__ == "__main__":
    main()
