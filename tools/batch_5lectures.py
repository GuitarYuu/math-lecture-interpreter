# -*- coding: utf-8 -*-
"""批量预处理 5 个 IWoAT 完整讲座：全时长转写+纠错+翻译+解说 → 多素材 demo_data。

选讲标准：内容分布广 + 术语密度高 + 有代表性误听场景。
产出：demo_stage_full/<BV>/demo_data.js（每讲独立）→ 合并为 D:\译席演示\demo_data.js
"""
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH = [
    ("BV18B4y1B7kA", "Chromatic L3「Spectra and Smash Products」"),
    ("BV1rW4y1t7dr", "Chromatic L10「Nilpotence & Thick Subcategory」"),
    ("BV1yt8161Eac", "Algebraic K-theory「Algebraic K-theory」"),
    ("BV1XW4y1h78A", "InfCat L1「∞-Category Theory」"),
    ("BV1qN4y1F7bS", "Chromatic L9「Thick Subcategories & Balmer Spectrum」"),
]

for bv, label in BATCH:
    outdir = os.path.join(ROOT, "demo_stage_full", bv)
    data_js = os.path.join(outdir, "demo_data.js")
    if os.path.exists(data_js):
        print(f"[skip] {bv} already done", flush=True)
        continue
    print(f"[run] {bv} {label}", flush=True)
    cmd = [
        sys.executable, "-u", "preprocess_link.py",
        "--url", f"https://www.bilibili.com/video/{bv}",
        "--blocks", "999",
        "--model", os.path.join(ROOT, "models", "large-v3"),
        "--out", outdir,
    ]
    ret = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if ret.returncode != 0:
        print(f"[FAIL] {bv}: {ret.stderr[-200:]}", flush=True)
    else:
        print(f"[OK] {bv}", flush=True)
    time.sleep(3)

print("\n=== BATCH DONE ===", flush=True)
