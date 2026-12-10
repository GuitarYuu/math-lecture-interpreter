# -*- coding: utf-8 -*-
r"""速查面板的密度统计 + 播放器脚本的冒烟测试，跑的都是 demo_player.html 里真实的那段逻辑。

把播放器的内联脚本原样放进 Node 执行：给它一个极简的假 DOM、demo_data.js 和 kb_definitions.js，
再按 0.25 秒一步把每个讲次从头"播"到尾，记录速查卡片在什么时候换成了哪个词条。
所以这里看到的节奏就是浏览器里的节奏（排版除外）。

用法：python tools/kb_stats.py [--hold 20] [--repeat 600] [--talk N] [--verbose]
      --hold / --repeat 只在模拟里覆盖卡片的最短停留秒数、同词条不重复弹出的秒数（不改文件）
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAYER = os.path.join(ROOT, "demo_stage", "demo_player.html")

# 极简假 DOM：只实现播放器脚本用到的那几个方法
PRELUDE = r"""
function el(id) {
  return { id, innerHTML: '', textContent: '', value: '', style: {}, dataset: {}, src: '', currentTime: 0,
           classList: { add() {}, remove() {} }, appendChild() {}, querySelectorAll() { return []; },
           querySelector() { return null; }, _l: {},
           addEventListener(type, fn) { this._l[type] = fn; }, fire(type) { if (this._l[type]) this._l[type](); },
           play() { return Promise.resolve(); } };
}
const byId = {};
global.document = { getElementById(id) { return byId[id] || (byId[id] = el(id)); }, createElement() { return el('anon'); } };
global.window = global;
"""

# 与播放器脚本拼在同一个作用域里跑，可以直接用它的变量和函数
DRIVER = r"""
const opt = JSON.parse(process.argv[2]);
let fail = 0;
function check(name, cond) { console.log((cond ? "PASS  " : "FAIL  ") + name); if (!cond) fail++; }
check("页面上没有要去掉的提示文字", opt.never.every(s => !opt.html.includes(s)));
check("解说卡片标题是「译席解说」", /<h3>译席解说<\/h3>/.test(opt.html));

function simulate(ti) {
  const talk = DEMO.talks[ti];
  sel.value = String(ti); startTalk();
  if (!segs.length) return null;
  const end = Math.max(...curBlocks.map(b => b.explain_at)) + 1;
  const cards = [];                 // {t, key}：卡片切换的时刻（音频时间）与词条
  const hits = {};                  // key -> 命中的句数
  let last = null, matched = 0, bad = 0, shown = 0;
  const items = kbItems(KB);
  segs.forEach(s => { const k = matchKB(items, s.en); if (k) { matched++; hits[k] = (hits[k] || 0) + 1; } });
  for (let t = 0; t <= end; t += 0.25) {
    au.currentTime = t; au.fire("timeupdate");
    const body = document.getElementById("kbbody").innerHTML;
    if (body.includes("没有收录")) bad++;
    if (body.includes("<b>定义：</b>")) shown++;
    const k = KB_PICKER.current();
    if (k && k !== last) { cards.push({ t: Math.round(t * 4) / 4, key: k }); last = k; }
  }
  return { name: (talk.meta.lect || talk.meta.series || ""), dur: end, n: segs.length, matched, hits, cards, bad, shown };
}

const want = opt.talk >= 0 ? [opt.talk] : DEMO.talks.map((_, i) => i);
const out = want.map(simulate).filter(Boolean);
out.forEach(r => { if (r.bad) { console.log(`FAIL  ${r.name}：播放中出现了"没有收录"的提示 ${r.bad} 次`); fail++; } });
check("播放中速查面板不再显示「没有收录」（换成保留上一张卡片）", out.every(r => !r.bad));
check("速查卡片确实渲染出词条和定义", out.some(r => r.shown > 0 && r.cards.length > 0));
console.log(JSON.stringify(out));
process.exit(fail ? 1 : 0);
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hold", type=int, default=None, help="模拟里覆盖：一张卡片至少停留多少秒")
    ap.add_argument("--repeat", type=int, default=None, help="模拟里覆盖：同一词条多少秒内不重复弹出")
    ap.add_argument("--talk", type=int, default=-1, help="只模拟第几个讲次（默认全部）")
    ap.add_argument("--verbose", action="store_true", help="列出每张卡片出现的时刻")
    ap.add_argument("--data", default=r"D:\译席演示\demo_data.js")
    args = ap.parse_args()

    html = open(PLAYER, encoding="utf-8").read()
    inline = re.search(r"<script>\s*(.*?)</script>", html, re.S).group(1)
    if args.hold is not None or args.repeat is not None:
        pat = re.compile(r"const KB_PICKER = kbPicker\(kbItems\(KB\), (\d+), (\d+)\);")
        m = pat.search(inline)
        if not m:
            sys.exit("播放器里找不到 KB_PICKER 的定义行")
        inline = inline.replace(m.group(0), "const KB_PICKER = kbPicker(kbItems(KB), %d, %d);"
                               % (args.hold if args.hold is not None else int(m.group(1)),
                                  args.repeat if args.repeat is not None else int(m.group(2))))
    kb_js = os.path.join(os.path.dirname(args.data), "kb_definitions.js")
    parts = [PRELUDE, open(args.data, encoding="utf-8").read(), open(kb_js, encoding="utf-8").read(),
             inline, DRIVER]
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    tmp = os.path.join(ROOT, "results", "_kb_sim.js")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    try:
        r = subprocess.run(["node", tmp, json.dumps({"never": ["本段讲完自动弹出", "没有收录的术语"],
                                                     "html": html, "talk": args.talk})],
                           capture_output=True, text=True, encoding="utf-8")
    finally:
        os.remove(tmp)
    if r.stderr.strip():
        print(r.stderr.strip())
    lines = (r.stdout or "").splitlines()
    data = next((json.loads(l) for l in lines if l.startswith("[")), None)
    if data is None:
        print(r.stdout)
        sys.exit("模拟没有产出结果")
    for row in data:
        if not row:
            continue
        cards, dur = row["cards"], row["dur"]
        gaps = sorted(b["t"] - a["t"] for a, b in zip(cards, cards[1:]))
        med = gaps[len(gaps) // 2] if gaps else 0
        busy = max((sum(1 for c in cards if lo <= c["t"] < lo + 60) for lo in range(0, int(dur), 15)), default=0)
        print(f"{row['name'][:34]:<34} {dur / 60:5.1f} 分钟 {row['n']:>3} 句 | 命中 {row['matched']:>3} 句"
              f"（{100 * row['matched'] / max(1, row['n']):3.0f}%） {len(row['hits']):>2} 个词条 | 卡片 {len(cards):>2} 张"
              f"  {60 * len(cards) / max(1, dur):4.2f} 张/分钟  间隔中位数 {med:3.0f} 秒  最密的一分钟 {busy} 张")
        if args.verbose:
            print("    " + "   ".join(f"{int(c['t'] // 60)}:{int(c['t'] % 60):02d} {c['key']}" for c in cards))
            print("    命中句数：" + "  ".join(f"{k}={v}" for k, v in sorted(row["hits"].items(), key=lambda kv: -kv[1])))
    for l in lines:
        if l.startswith(("PASS", "FAIL")):
            print(l)
    print("ALL PASS" if r.returncode == 0 else "有失败项")
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
