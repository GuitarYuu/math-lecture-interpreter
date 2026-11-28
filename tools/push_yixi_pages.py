# -*- coding: utf-8 -*-
"""删除并重建 GuitarYuu/yixi-demo，经 Git Data API 推送演示页，并开启 Pages。"""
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
     'User-Agent': 'yixi-deployer'}
SRC = r'D:\yixi-pages'


def api(method, path, payload=None, ok404=False):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={**H, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if ok404 and e.code == 404:
            return None
        body = e.read().decode('utf-8', 'replace')[:200]
        raise RuntimeError(f'{method} {path} -> {e.code}: {body}')


# 1) 删除旧仓库（悬空状态）
try:
    api('DELETE', f'/repos/{REPO}')
    print('old repo deleted')
    time.sleep(3)
except RuntimeError as e:
    print('delete skip:', e)

# 2) 重建
api('POST', '/user/repos', {'name': 'yixi-demo', 'description': 'YiXi - real-time math lecture translation demo',
                            'private': False, 'auto_init': False})
print('repo created')

# 3) 推送内容
tree = []
files = {}
for p in ['index.html', 'demo_data.js', 'README.md']:
    files[p] = open(os.path.join(SRC, p), 'rb').read()
for mp3 in sorted(glob.glob(os.path.join(SRC, 'audio', '*.mp3'))):
    files['audio/' + os.path.basename(mp3)] = open(mp3, 'rb').read()

for path, data in files.items():
    b = api('POST', f'/repos/{REPO}/git/blobs',
            {'content': base64.b64encode(data).decode(), 'encoding': 'base64'})
    tree.append({'path': path, 'mode': '100644', 'type': 'blob', 'sha': b['sha']})
    print('blob', path, len(data), flush=True)

tree_sha = api('POST', f'/repos/{REPO}/git/trees', {'tree': tree})['sha']
commit = api('POST', f'/repos/{REPO}/git/commits', {
    'message': 'YiXi stage demo: multi-talk player + 4 lecture materials',
    'tree': tree_sha})
api('POST', f'/repos/{REPO}/git/refs', {'ref': 'refs/heads/main', 'sha': commit['sha']})
print('main ->', commit['sha'], flush=True)

# 4) 开启 Pages
for attempt in range(3):
    try:
        api('POST', f'/repos/{REPO}/pages', {'source': {'branch': 'main', 'path': '/'}})
        print('pages enabled')
        break
    except RuntimeError as e:
        print('pages enable retry:', str(e)[:100])
        time.sleep(5)
print('URL: https://guitaryuu.github.io/yixi-demo/')
