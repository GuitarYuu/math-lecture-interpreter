# -*- coding: utf-8 -*-
"""合并 demo_stage_full/<BV>/demo_data.js 为多讲次 demo_data.js 并拷音频。"""
import json
import glob
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "demo_stage_full")
OUT = r"D:\译席演示"

files = sorted(glob.glob(os.path.join(SRC, "*", "demo_data.js")))
talks = []
audio_copies = []
for fp in files:
    bv = os.path.basename(os.path.dirname(fp))
    s = open(fp, encoding='utf-8').read()
    d = json.loads(s[len('window.DEMO = '):].rstrip(';\n\r '))
    d['meta']['bv'] = bv
    talks.append(d)
    src_audio = os.path.join(os.path.dirname(fp), 'audio', 'talk.mp3')
    if os.path.exists(src_audio):
        audio_copies.append((src_audio, bv))

os.makedirs(os.path.join(OUT, 'audio'), exist_ok=True)
for i, (src_audio, bv) in enumerate(audio_copies):
    dst = os.path.join(OUT, 'audio', f'{bv}.mp3')
    shutil.copy2(src_audio, dst)

data = {'talks': talks}
js = 'window.DEMO = ' + json.dumps(data, ensure_ascii=False) + ';'
with open(os.path.join(OUT, 'demo_data.js'), 'w', encoding='utf-8') as f:
    f.write(js)
print(f'written {len(talks)} talks, {len(audio_copies)} audio files')
