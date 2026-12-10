# -*- coding: utf-8 -*-
"""播放器的真实渲染冒烟测试：无头浏览器打开演示包页面，把某个讲次按 0.5 秒一步"播"完，导出 DOM 检查。

tools/kb_stats.py 跑的是同一段逻辑，但 DOM 是假的；这里补上真实浏览器里的渲染（innerHTML / textContent / 显隐）。
不开窗口、不动鼠标（--headless + 独立的临时 user-data-dir），页面用临时副本，不动 D:\\译席演示。

用法：python tools/smoke_player.py [--talk 0] [--src D:\\译席演示]
                                   [--query "talk=0&t=120" --expect-deep 0|120]    # 测直达链接
页面里新加了按钮、面板之类的交互，就在 INJECT 末尾照样驱动一遍、把结果写进 data-* 属性，再在下面加检查。
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]

# 没有音频也能走渲染逻辑：把 currentTime 固定成想要的值，再手动派发 timeupdate
# （先记下页面载入时的直达链接状态——下面的 startTalk() 会把它冲掉）
INJECT = """
<script>
const deep0 = sel.value + "|" + pendingSeek;
sel.value = "%d"; startTalk();
Object.defineProperty(au, "currentTime", {value: 0, writable: true, configurable: true});
const seq = [], eseq = []; let lastE = "", lastK = KB_PICKER.current(), errors = [];
window.addEventListener("error", e => errors.push(String(e.message)));
const end = Math.max(...curBlocks.map(b => b.explain_at)) + LAG + 2;   // 播放器内部按 音频时间 − LAG 取字幕，要多播过滞后那几秒
const tick = t => {
  au.currentTime = t; au.dispatchEvent(new Event("timeupdate"));
  const k = KB_PICKER.current(); if (k !== lastK) { seq.push(k); lastK = k; }
  const e = $("explbody").textContent; if (e !== lastE) { eseq.push(e); lastE = e; }
};
for (let t = 0; t <= end; t += 0.5) tick(t);
// 直达链接与「全部词条」面板
let link = "", kbinfo = "";
try {
  link = deepLink(83).split("?")[1];
  $("kbbtn").click();
  const all = document.querySelectorAll("#kblist .kbitem").length;
  $("kbq").value = "brown"; $("kbq").dispatchEvent(new Event("input"));
  const hit = Array.from(document.querySelectorAll("#kblist .kbitem")).map(x => x.dataset.key).join(",");
  const key = Object.keys(KB).find(k => firstOccurrence(k));
  const at = key ? Math.round(firstOccurrence(key).start) : -1;
  const open = !$("kbmodal").hidden;
  closeKB();
  kbinfo = [all, hit, key, at, open + "/" + $("kbmodal").hidden].join("|");
} catch (e) { kbinfo = "ERR " + e.message; }
document.body.setAttribute("data-kb-seq", seq.join(","));
document.body.setAttribute("data-expl-seq", eseq.join("|"));
document.body.setAttribute("data-errors", errors.join("|"));
document.body.setAttribute("data-deep", deep0);
document.body.setAttribute("data-link", link);
document.body.setAttribute("data-kbinfo", kbinfo);
</script>
</body>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--talk", type=int, default=0, help="第几个讲次（下拉里的序号，从 0 起）")
    ap.add_argument("--src", default=r"D:\译席演示", help="演示包目录")
    ap.add_argument("--query", default=None,
                    help="页面地址后面带的查询串（测直达链接），例如 \"talk=0&t=120\"；默认不带")
    ap.add_argument("--expect-deep", default=None,
                    help="配合 --query：页面载入后应处的「讲次序号|定位秒数」，例如 0|120")
    args = ap.parse_args()
    browsers = [p for p in BROWSERS if os.path.exists(p)]
    if not browsers:
        sys.exit("没找到 Edge / Chrome")
    talks = json.loads(open(os.path.join(args.src, "demo_data.js"), encoding="utf-8").read()
                       [len("window.DEMO = "):].rstrip(";\r\n "))["talks"]
    talk = talks[args.talk]
    ok = True

    def check(name, cond):
        nonlocal ok
        print(("PASS  " if cond else "FAIL  ") + name)
        ok = ok and cond

    d = tempfile.mkdtemp(prefix="yixi_smoke_")
    try:
        for name in ("demo_data.js", "kb_definitions.js"):
            shutil.copy(os.path.join(args.src, name), d)
        page_html = open(os.path.join(args.src, "demo_player.html"), encoding="utf-8").read()
        page = os.path.join(d, "index.html")
        open(page, "w", encoding="utf-8").write(page_html.replace("</body>", INJECT % args.talk))
        dom = ""
        for i, browser in enumerate(browsers):
            r = subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--allow-file-access-from-files",
                                "--user-data-dir=" + os.path.join(d, "profile%d" % i), "--virtual-time-budget=8000",
                                "--dump-dom", "file:///" + page.replace("\\", "/") + ("?" + args.query if args.query else "")],
                               capture_output=True, timeout=180)
            dom = r.stdout.decode("utf-8", "replace")
            if dom.strip():
                break
            # 浏览器自身出问题时会什么都不输出、退出码还是 0（Edge 升级中途就这样）：换下一个
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if not dom.strip():
        sys.exit("无头浏览器没有返回页面内容（试过：" + "、".join(browsers) + "）")
    dom = dom.replace("\r\n", "\n")   # Windows 上 dump-dom 把换行输出成 CRLF

    def attr(name):
        m = re.search(r'%s="([^"]*)"' % name, dom)
        return html.unescape(m.group(1)) if m else None      # 属性值里的引号、& 在 DOM 里是转义过的

    kb_seq, expl_seq, errors = attr("data-kb-seq"), attr("data-expl-seq"), attr("data-errors")
    check("脚本无错跑完（没有音频文件、播到最后一块解说之后）", kb_seq is not None and not errors)
    check("下拉里的讲次数与注册表一致", len(re.findall(r"<option", dom)) == len(talks))
    check("页面里没有「本段讲完自动弹出」「没有收录的术语」",
          "本段讲完自动弹出" not in dom and "没有收录的术语" not in dom)
    check("解说卡片标题是「译席解说」", "<h3>译席解说</h3>" in dom)
    expls = (expl_seq or "").split("|")
    want = [b["explanation"] for b in talk["blocks"] if b["explanation"]]
    check("解说卡片依次显示了这一讲每一块的解说（%d 块）" % len(want), expls == want)
    if expls != want:
        print("   页面上 %d 段，数据里 %d 段" % (len(expls), len(want)))
        for i, (x, y) in enumerate(zip(expls, want)):
            if x != y:
                j = next((k for k, (c, d) in enumerate(zip(x, y)) if c != d), min(len(x), len(y)))
                print("   第 %d 段从第 %d 个字符起不同（长度 %d / %d）\n      页面上 %r\n      数据里 %r"
                      % (i + 1, j, len(x), len(y), x[max(0, j - 15):j + 15], y[max(0, j - 15):j + 15]))
                break
    style = re.search(r'<div class="explcard" id="explcard" style="([^"]*)"', dom)
    check("解说卡片现在是显示状态", bool(style and "block" in style.group(1)))
    m = re.search(r'<div[^>]*id="kbbody"[^>]*>(.*?)</div>\s*</div>', dom, re.S)
    kb = m.group(1) if m else ""
    check("速查卡片渲染出了词条和定义，没有「没有收录」", '<b>定义：</b>' in kb and "没有收录" not in kb)
    kb_js = open(os.path.join(args.src, "kb_definitions.js"), encoding="utf-8").read()
    kb_keys = set(json.loads(kb_js[len("window.KB_DEFINITIONS = "):].rstrip().rstrip(";")))
    cards = [k for k in (kb_seq or "").split(",") if k]
    check("这一讲弹出的速查卡片都是词库里的词条（%d 张）" % len(cards), bool(cards) and set(cards) <= kb_keys)
    caps = re.findall(r'<div class="capline (now|age\d|old)"', dom)
    check("字幕列表已渲染、当前句高亮", len(caps) > 5 and caps[0] == "now")

    # 直达链接与「全部词条」面板
    deep = attr("data-deep")
    if not deep:
        check("页面里有直达链接的状态（旧版播放器没有这两个按钮）", False)
    else:
        check("直达链接：不带参数打开不自动定位，带 talk / t 时选中讲次并记下定位时间",
              deep == (args.expect_deep if args.expect_deep else "0|0"))
        check("「复制此处链接」生成的链接指向本讲当前时刻", attr("data-link") == "talk=%d&t=83" % args.talk)
        info = (attr("data-kbinfo") or "").split("|")
        hit = set(filter(None, info[1].split(","))) if len(info) == 5 else set()
        check("「全部词条」面板：列出词库全部 %d 条、按关键字筛出的都是词库词条、能在本讲里定位词条、能关闭"
              % len(kb_keys),
              len(info) == 5 and info[0] == str(len(kb_keys)) and bool(hit) and hit <= kb_keys
              and info[2] in kb_keys and float(info[3]) >= 0 and info[4] == "true/true")
        if len(info) != 5:
            print("   data-kbinfo = %r" % attr("data-kbinfo"))
    print("讲次：%s｜速查卡片 %s" % (talk["meta"].get("lect"), " ".join(cards)))
    print("ALL PASS" if ok else "有失败项")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
