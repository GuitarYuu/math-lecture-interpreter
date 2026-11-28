# -*- coding: utf-8 -*-
"""用 Contents API 把演示文件逐个推进 GuitarYuu/yixi-demo（空仓库可用），再开 Pages。"""
import base64
import glob
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

tk = subprocess.run(['git', 'credential', 'fill'], input='protocol=https\nhost=github.com\n',
                    capture_output=True, text=True).stdout
TOKEN = next(line[len('password='):] for line in tk.splitlines() if line.startswith('password='))

API = 'https://api.github.com'
REPO = 'GuitarYuu/yixi-demo'
H = {'Authorization': 'token ' + TOKEN, 'Accept': 'application/vnd.github+json',
     'User-Agent': 'yixi-deployer', 'Content-Type': 'application/json'}
SRC = r'D:\yixi-pages'


def api(method, path, payload=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers=H)
    with urllib.request.urlopen(req) as r:
        return json.load(r)


files = {}
for p in ['index.html', 'demo_data.js', 'README.md']:
    files[p] = open(os.path.join(SRC, p), 'rb').read()
for mp3 in sorted(glob.glob(os.path.join(SRC, 'audio', '*.mp3'))):
    files['audio/' + os.path.basename(mp3)] = open(mp3, 'rb').read()

for path, data in sorted(files.items()):
    b64 = base64.b64encode(data).decode()
    payload = {'message': 'add ' + path, 'content': b64}
    done = False
    for attempt, wait in enumerate((0, 30, 60, 120)):
        if wait:
            print(f'  retry {path} in {wait}s', flush=True)
            time.sleep(wait)
        try:
            r = api('PUT', f'/repos/{REPO}/contents/{path}', payload)
            print('pushed', path, '->', r['commit']['sha'][:8], flush=True)
            done = True
            break
        except urllib.error.HTTPError as e:
            print(f'  {path} HTTP {e.code}: {e.read().decode("utf-8", "replace")[:120]}', flush=True)
        except Exception as e:  # noqa: BLE001
            print(f'  {path} ERR {str(e)[:100]}', flush=True)
    if not done:
        raise SystemExit('FAILED: ' + path)
    time.sleep(2)

# 开 Pages（若已开则 409，忽略）
try:
    api('POST', f'/repos/{REPO}/pages', {'source': {'branch': 'main', 'path': '/'}})
    print('pages enabled', flush=True)
except Exception as e:  # noqa: BLE001
    print('pages:', str(e)[:120], flush=True)

for _ in range(6):
    time.sleep(10)
    try:
        with urllib.request.urlopen('https://guitaryuu.github.io/yixi-demo/', timeout=15) as r:
            print('PAGE LIVE:', r.status, flush=True)
            break
    except Exception as e:
        print('not live yet:', str(e)[:60], flush=True)
