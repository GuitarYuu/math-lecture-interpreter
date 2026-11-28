# -*- coding: utf-8 -*-
"""把 kb_definitions.json 转为 kb_definitions.js（播放器可直接 <script src> 引入）。"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = os.path.join(ROOT, "assets", "kb_definitions.json")
data = json.load(open(src, encoding='utf-8'))
js = 'window.KB_DEFINITIONS = ' + json.dumps(data, ensure_ascii=False) + ';'
out = os.path.join(ROOT, r'D:\译席演示', 'kb_definitions.js')
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, 'w', encoding='utf-8') as f:
    f.write(js)
print('kb_definitions.js written,', len(data), 'entries')
