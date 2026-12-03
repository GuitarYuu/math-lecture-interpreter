# -*- coding: utf-8 -*-
"""把 D:\\译席演示 完整同步到 GuitarYuu/yixi-demo（GitHub Pages 源仓库）。

走 Contents API（本地 git push 被全局 URL 重写拦住）。
- 已存在的文件：内容变化才更新（按 git blob sha 比较，不重传没变的大音频）
- 远端有而本地没有的文件：删除，保证公网与本地演示包一致
用法：python tools/sync_pages.py [--dry-run]
"""
import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = 'GuitarYuu/yixi-demo'
SRC = r'D:\译席演示'
API = 'https://api.github.com'
RENAME = {'demo_player.html': 'index.html'}   # Pages 根目录的播放器必须叫 index.html
KEEP_REMOTE = {'README.md'}
SKIP_FILES = {'启动演示.bat', '使用说明.txt', 'range_server.py'}   # 本地使用的东西，不上传


def github_token():
    # 必须带超时：这个调用没有超时的话，凭据管理器一旦卡住（比如想弹窗确认），
    # 整个上线步骤会永远挂起，队列主线程也跟着停。
    tk = subprocess.run(['git', 'credential', 'fill'], input='protocol=https\nhost=github.com\n',
                        capture_output=True, text=True, encoding='utf-8', timeout=60).stdout
    return next(line[len('password='):] for line in tk.splitlines() if line.startswith('password='))


H = {'Authorization': 'token ' + github_token(), 'Accept': 'application/vnd.github+json',
     'User-Agent': 'yixi-deployer', 'Content-Type': 'application/json'}


def api(method, path, payload=None, tries=1):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(payload).encode('utf-8') if payload is not None else None,
                                 headers=H)
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise RuntimeError(f'{method} {path} -> {e.code}: {e.read().decode("utf-8", "replace")[:160]}')
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # 网络卡住（连接建立了但对端不回）或超时：等一会儿再试，最后把错误抛出去
            if i == tries - 1:
                raise RuntimeError(f'{method} {path} -> 网络错误: {e}') from e
            print(f'   {method} {path}: 网络错误（{str(e)[:60]}），{20 * (i + 1)}s 后重试', flush=True)
            time.sleep(20 * (i + 1))


def blob_sha(data):
    """git 的 blob 对象 sha1，和 GitHub tree 里记录的一致。"""
    h = hashlib.sha1()
    h.update(f'blob {len(data)}\0'.encode())
    h.update(data)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    # ---- 本地要发布的文件 ----
    local = {}   # repo path -> 本地路径
    for name in os.listdir(SRC):
        fp = os.path.join(SRC, name)
        if os.path.isfile(fp) and name not in SKIP_FILES and not name.endswith('.json'):
            local[RENAME.get(name, name)] = fp

    data = json.loads(open(os.path.join(SRC, 'demo_data.js'), encoding='utf-8').read()
                      [len('window.DEMO = '):].rstrip().rstrip(';'))
    for t in data['talks']:
        rel = t['audio'].replace('\\', '/')
        fp = os.path.join(SRC, *rel.split('/'))
        if not os.path.exists(fp):
            sys.exit(f'!! 缺少音频文件 {rel}（讲次 {t["meta"].get("lect")}），先补齐再同步')
        local[rel] = fp

    remote = {e['path']: e['sha'] for e in
              api('GET', f'/repos/{REPO}/git/trees/main?recursive=1', tries=4)['tree'] if e['type'] == 'blob'}

    to_put, unchanged = [], 0
    for p, fp in sorted(local.items()):
        with open(fp, 'rb') as f:
            if blob_sha(f.read()) == remote.get(p):
                unchanged += 1
            else:
                to_put.append(p)
    to_delete = sorted(p for p in remote if p not in local and p not in KEEP_REMOTE)

    print(f'讲次 {len(data["talks"])} 个；文件：未变化 {unchanged}，待上传/更新 {len(to_put)}，待删除 {len(to_delete)}',
          flush=True)   # 队列里日志是重定向来的，不 flush 就要等进程退出才看得到
    for p in to_put:
        print(f'   + {p}  ({os.path.getsize(local[p])} bytes)')
    for p in to_delete:
        print(f'   - {p}')
    if args.dry_run:
        return

    for p in to_delete:
        r = api('DELETE', f'/repos/{REPO}/contents/{p}', {'message': f'remove {p}', 'sha': remote[p]})
        print('deleted', p, r['commit']['sha'][:8], flush=True)

    for p in to_put:
        with open(local[p], 'rb') as f:
            payload = {'message': f'sync {p}', 'content': base64.b64encode(f.read()).decode('ascii')}
        if p in remote:
            payload['sha'] = remote[p]
        for wait in (0, 20, 60, 120):
            if wait:
                print(f'   {p}: 等待 {wait}s 后重试', flush=True)
                time.sleep(wait)
            try:
                r = api('PUT', f'/repos/{REPO}/contents/{p}', payload)
                print('pushed', p, r['commit']['sha'][:8], flush=True)
                break
            except RuntimeError as e:
                last = e
        else:
            sys.exit(f'FAILED {p}: {last}')

    print('\n同步完成，Pages 生效通常需要 1~3 分钟：https://guitaryuu.github.io/yixi-demo/')


if __name__ == '__main__':
    main()
