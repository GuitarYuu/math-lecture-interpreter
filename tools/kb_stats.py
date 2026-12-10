# -*- coding: utf-8 -*-
r"""速查面板的密度统计 + 播放器脚本的冒烟测试，跑的都是 demo_player.html 里真实的那段逻辑。

把播放器的内联脚本原样放进 Node 执行：给它一个极简的假 DOM、demo_data.js 和 kb_definitions.js，
再按 0.25 秒一步把每个讲次从头"播"到尾，记录速查卡片在什么时候换成了哪个词条。
所以这里看到的节奏就是浏览器里的节奏（排版除外）。

除了"几分钟换一张"，更该看的是每张卡片在屏幕上停留多久：分段演示里词条密，卡片几乎总是一到最短停留时间
就被换掉，所以"最短停留"这个数直接决定观众看到的每张卡片能看多久。

用法：python tools/kb_stats.py [--hold 90] [--kb 别的词库.json] [--short 60] [--talk N] [--brief] [--verbose]
      --hold   只在模拟里覆盖卡片的最短停留秒数（不改文件）
      --kb     换一份词库 JSON 试效果（不动演示包里的 kb_definitions.js），加词条前先估密度
      --short  停留不足这么多秒的算「一闪而过」（默认 60）
      --brief  只打印分段演示 / 整讲两行汇总；--verbose 列出每张卡片的时刻和停留时长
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
global.document = { getElementById(id) { return byId[id] || (byId[id] = el(id)); }, createElement() { return el('anon'); },
                    addEventListener() {} };          // 页面顶层会给 document 挂键盘监听（词库面板的 Esc）
global.window = global;
global.location = { search: "", href: "file:///demo/index.html" };   // 解析直达链接用；这里不带参数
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
check("每张卡片都停留够了最短时间才换（最后一张留到讲完）",
      out.every(r => r.cards.every((c, i) => i === r.cards.length - 1 || r.cards[i + 1].t - c.t >= opt.hold - 0.5)));
check("同一场里每个词条只弹出一次", out.every(r => new Set(r.cards.map(c => c.key)).size === r.cards.length));
console.log(JSON.stringify(out));
process.exit(fail ? 1 : 0);
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hold", type=int, default=None, help="模拟里覆盖：一张卡片至少停留多少秒")
    ap.add_argument("--prefer", choices=["rare", "latest"], default="rare",
                    help="模拟里换卡时在候选词条里怎么挑：rare（默认，同播放器）最生僻的；latest 最新讲到的")
    ap.add_argument("--talk", type=int, default=-1, help="只模拟第几个讲次（默认全部）")
    ap.add_argument("--short", type=int, default=60, help="停留不足这么多秒的卡片算「一闪而过」（默认 60）")
    ap.add_argument("--brief", action="store_true", help="只打印分段演示 / 整讲两行汇总")
    ap.add_argument("--kb", default=None, help="换一份词库 JSON 来试（不动演示包里的 kb_definitions.js）")
    ap.add_argument("--verbose", action="store_true", help="列出每张卡片出现的时刻和停留时长")
    ap.add_argument("--data", default=r"D:\译席演示\demo_data.js")
    args = ap.parse_args()

    html = open(PLAYER, encoding="utf-8").read()
    inline = re.search(r"<script>\s*(.*?)</script>", html, re.S).group(1)
    pat = re.compile(r"const KB_PICKER = kbPicker\(KB_ITEMS, (\d+), kbRarity\(KB_ITEMS\)\);")
    m = pat.search(inline)
    if not m:
        sys.exit("播放器里找不到 KB_PICKER 的定义行")
    hold = args.hold if args.hold is not None else int(m.group(1))
    # --prefer latest：候选词条的生僻程度全设成相等，于是总是取最新讲到的（用来对比"生僻词优先"的效果）
    rare = "kbRarity(KB_ITEMS)" if args.prefer == "rare" else "{}"
    inline = inline.replace(m.group(0), f"const KB_PICKER = kbPicker(KB_ITEMS, {hold}, {rare});")
    kb_js = os.path.join(os.path.dirname(args.data), "kb_definitions.js")
    if args.kb:
        kb_js = "window.KB_DEFINITIONS = " + json.dumps(json.load(open(args.kb, encoding="utf-8")), ensure_ascii=False) + ";"
    else:
        kb_js = open(kb_js, encoding="utf-8").read()
    parts = [PRELUDE, open(args.data, encoding="utf-8").read(), kb_js, inline, DRIVER]
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    tmp = os.path.join(ROOT, "results", "_kb_sim.js")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    try:
        r = subprocess.run(["node", tmp, json.dumps({"never": ["本段讲完自动弹出", "没有收录的术语"], "html": html,
                                                     "talk": args.talk, "hold": hold})],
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
    print(f"最短停留 {hold} 秒，弹出过的词条一场内不再重复；词库 {len(json.loads(kb_js[len('window.KB_DEFINITIONS = '):].rstrip(';\r\n ')))} 条")

    def visible(cards, dur, hold):
        """每张卡片在屏幕上停留的秒数：被下一张换掉的按实际停留算；最后一张如果离讲完还很久，也按留到讲完算
        （讲完前最后几十秒才弹出的那张其实会一直留着，不算它）。"""
        if not cards:
            return []
        tail = dur - cards[-1]["t"]
        return sorted([round(b["t"] - a["t"]) for a, b in zip(cards, cards[1:])] + ([round(tail)] if tail >= hold else []))

    groups = {"分段演示": [], "整讲": []}
    for row in data:
        if not row:
            continue
        cards, dur = row["cards"], row["dur"]
        vis = visible(cards, dur, hold)
        med = vis[len(vis) // 2] if vis else 0
        again = len(cards) - len({c["key"] for c in cards})
        lost = sorted(set(row["hits"]) - {c["key"] for c in cards})
        busy = max((sum(1 for c in cards if lo <= c["t"] < lo + 60) for lo in range(0, int(dur), 15)), default=0)
        kind = "分段演示" if "完整版" not in row["name"] else "整讲"
        groups[kind].append((cards, dur, vis))
        if args.brief and not args.verbose:
            continue
        print(f"{row['name'][:30]:<30} {dur / 60:5.1f} 分钟 | 卡片 {len(cards):>2} 张（重复 {again}）"
              f" {60 * len(cards) / max(1, dur):4.2f} 张/分钟 | 每张停留 中位 {med:3.0f} 秒、最短 {vis[0] if vis else 0:3.0f} 秒、"
              f"不足 {args.short} 秒的 {sum(1 for v in vis if v < args.short)} 张 | 最密的一分钟 {busy} 张"
              f" | 命中过却没弹出的词条 {len(lost)} 个")
        if args.verbose:
            shown = {c["t"]: v for c, v in zip(cards, [round(b["t"] - a["t"]) for a, b in zip(cards, cards[1:])]
                                                + [round(dur - cards[-1]["t"])])}
            print("    " + "   ".join(f"{int(c['t'] // 60)}:{int(c['t'] % 60):02d} {c['key']}({shown[c['t']]:.0f}s)" for c in cards))
            print("    命中句数：" + "  ".join(f"{k}={v}" for k, v in sorted(row["hits"].items(), key=lambda kv: -kv[1])))
            if lost:
                print("    没弹出：" + "  ".join(lost))
    for kind, rows in groups.items():
        if not rows:
            continue
        cards = sum(len(c) for c, _, _ in rows)
        vis = sorted(v for _, _, vs in rows for v in vs)
        dur = sum(d for _, d, _ in rows)
        print(f"【{kind}】{len(rows)} 个讲次 共 {cards} 张，平均 {60 * cards / max(1, dur):.2f} 张/分钟；"
              f"每张停留 中位 {vis[len(vis) // 2]:.0f} 秒，最短 {vis[0]:.0f} 秒，不足 {args.short} 秒的 {sum(1 for v in vis if v < args.short)} 张"
              f"（{100 * sum(1 for v in vis if v < args.short) / len(vis):.0f}%）")
    for l in lines:
        if l.startswith(("PASS", "FAIL")):
            print(l)
    print("ALL PASS" if r.returncode == 0 else "有失败项")
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
