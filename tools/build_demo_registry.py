# -*- coding: utf-8 -*-
"""合并所有预处理结果到一个统一的 talks 注册文件，供演示播放器使用。"""
import json
import os
import shutil

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = r'D:\译席演示'

SOURCES = [
    ('demo_stage/demo_data.js', 'BV18B4y1B7kA', 'Chromatic L3「Spectra and Smash Products」'),
    ('demo_stage_l10/demo_data.js', 'BV1rW4y1t7dr', 'Chromatic L10「Nilpotence Theorem & Thick Subcategory」'),
    ('demo_stage_kt_a/demo_data.js', 'BV1yt8161Eac', 'Alg. K-theory A「S-构造与加性公理」'),
    ('demo_stage_kt_b/demo_data.js', 'BV1yt8161Eac', 'Alg. K-theory B「紧对象与几何实现」'),
    ('demo_stage_kt_full/demo_data.js', 'BV1yt8161Eac', 'Alg. K-theory Full「全片 8 块」'),
]


def load(p):
    s = open(p, encoding='utf-8').read()
    return json.loads(s[len('window.DEMO = '):].rstrip(';\n\r '))


talks = []
audio_map = {}
for i, (rel, bv, lect) in enumerate(SOURCES):
    fp = os.path.join(ROOT, rel)
    if not os.path.exists(fp):
        print(f'skip {fp}')
        continue
    d = load(fp)
    d['meta']['bv'] = bv
    d['meta']['lect'] = lect
    aud_name = f'{bv}.mp3' if bv not in [t['meta']['bv'] for t in talks] else f'{bv}_{i}.mp3'
    d['audio'] = 'audio/' + aud_name
    audio_map[aud_name] = os.path.join(ROOT, rel.replace('demo_data.js', 'audio/talk.mp3'))
    talks.append(d)
    print(f'merged: {lect} ({len(d["blocks"])} blocks)')

os.makedirs(os.path.join(OUT, 'audio'), exist_ok=True)
for aud_name, src_path in audio_map.items():
    if os.path.exists(src_path):
        shutil.copy2(src_path, os.path.join(OUT, 'audio', aud_name))

data = {'talks': talks}
js = 'window.DEMO = ' + json.dumps(data, ensure_ascii=False) + ';'
with open(os.path.join(OUT, 'demo_data.js'), 'w', encoding='utf-8') as f:
    f.write(js)
print(f'\nwritten {len(talks)} talks')
for t in talks:
    print(f"  {t['meta']['lect']} ({len(t['blocks'])} blocks, {t['audio']})")
