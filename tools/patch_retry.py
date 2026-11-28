# -*- coding: utf-8 -*-
"""给 preprocess_talk.py 的 glm_numbered 加 429 分钟级重试（一次性补丁脚本）。"""
import io
import ast

p = 'preprocess_talk.py'
src = io.open(p, encoding='utf-8').read()
lines = src.split('\n')
start = next(i for i, l in enumerate(lines) if l.startswith('def glm_numbered'))
end = start + 7  # 原函数共 7 行（81-86 行 + 尾随空行由后文补）
assert lines[start + 6].startswith('    return out if out else items'), lines[start + 6]

new_fn = [
    'def glm_numbered(glm, model, temp, sys_prompt, items, waits=(0, 60, 120, 180)):',
    '    """批量翻译/纠错；429 分钟窗限流时按分钟级等待重试（免费档必需）。"""',
    '    user = "\\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))',
    '    for attempt, wait in enumerate(waits):',
    '        if wait:',
    '            print(f"  [glm] 429 rate-limited, wait {wait}s (attempt {attempt})", flush=True)',
    '            time.sleep(wait)',
    '        try:',
    '            r = glm.chat(model, temp, [{"role": "system", "content": sys_prompt},',
    '                                       {"role": "user", "content": user}], max_tokens=4096)',
    '        except Exception as e:  # noqa: BLE001',
    '            print(f"  [glm] attempt {attempt} failed: {str(e)[:80]}", flush=True)',
    '            continue',
    '        out = parse_numbered(r["text"], len(items))',
    '        if out:',
    '            return out',
    '    return items',
]
lines[start:end] = new_fn
out_src = '\n'.join(lines)
ast.parse(out_src)
io.open(p, 'w', encoding='utf-8').write(out_src)
print('retry patched + syntax OK')
