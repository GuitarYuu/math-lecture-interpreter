# -*- coding: utf-8 -*-
"""把 preprocess_talk.py 的断行 user 行合并，产出修复版 preprocess_link.py。"""
import io

src = io.open('preprocess_talk.py', encoding='utf-8', newline='').read()
lines = src.split('\n')
merged = '    user = "\\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))'
out = []
i = 0
while i < len(lines):
    l = lines[i]
    if l.strip('\r') == '    user = "':
        out.append(merged)
        i += 2
        continue
    out.append(l)
    i += 1
fixed = '\n'.join(out)
io.open('preprocess_link.py', 'w', encoding='utf-8', newline='').write(fixed)
print('merged line now:', repr([l for l in fixed.split('\n') if 'user = ' in l][0][:60]))
