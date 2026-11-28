# -*- coding: utf-8 -*-
"""飞轮第四步：AI 实操 + 人工反馈（知识库注入前后的 A/B 对照）。

同一句英文分别用「无知识库」(A) 和「注入知识库」(B) 的提示词各翻一遍、各解说一遍
（提示词与 live_panel 完全一致），生成 results/practice/report.md 供组员并排打分；
填完后 --ingest 回收评分，汇总每个词条「更好/持平/更差」，指出哪些需要修订。

样本池：results/corrections_cache.json（210s 演示切片）+ 队员标记过的句子（assets/marks.jsonl）。
只保留能命中知识库的句子（命不中的 A/B 提示词完全相同，没有对照意义）。
小样本人工对比，不构成统计结论（RESUME.md 措辞原则）。

Usage:
  python tools/practice_eval.py --n 10          # 生成 report.md（API 结果有缓存，不重复花钱）
  python tools/practice_eval.py --ingest        # 解析 report.md 里组员填的评分 → feedback.jsonl + summary.md
  python tools/practice_eval.py --summary       # 只重算汇总
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.config import load, save_json          # noqa: E402
from src import kb                              # noqa: E402
from src.explain import explain                 # noqa: E402
from src.llm import GLM                         # noqa: E402

OUT_DIR = os.path.join(ROOT, "results", "practice")
REPORT = os.path.join(OUT_DIR, "report.md")
RUNS = os.path.join(OUT_DIR, "runs.json")
FEEDBACK = os.path.join(OUT_DIR, "feedback.jsonl")
SUMMARY = os.path.join(OUT_DIR, "summary.md")
DEMO_CACHE = os.path.join(ROOT, "results", "corrections_cache.json")

TICKS = "xX✓✔☑√"
OPTIONS = ["B 更好", "持平", "B 更差"]


def sid(en):
    return hashlib.md5(en.encode("utf-8")).hexdigest()[:10]


def quote(text):
    return "\n".join("> " + l for l in (text or "").strip().splitlines()) or "> （空）"


# ---------------- 样本池 ----------------

def build_pool():
    """{en: 出处}，演示切片在前、队员标记在后（同句去重）。"""
    pool = {}
    if os.path.exists(DEMO_CACHE):
        with open(DEMO_CACHE, encoding="utf-8") as f:
            for c in json.load(f):
                en = (c.get("llm_fixed") or "").strip()
                if en:
                    pool.setdefault(en, f"演示切片 chunk {c.get('chunk')}")
    for m in kb.load_marks():
        en = (m.get("en") or "").strip()
        if en:
            pool.setdefault(en, f"队员标记 {m.get('id')} · {m.get('source') or '来源未记录'} · {m.get('t0')}s")
    return pool


def load_runs():
    if os.path.exists(RUNS):
        with open(RUNS, encoding="utf-8") as f:
            return json.load(f)
    return {}


def run_samples(glm, api, n, profile, with_explain, fresh):
    """返回 [样本 dict]；按 sid 缓存，词条改了（注入块变了）自动重跑该样本。"""
    entries = kb.load_kb()
    runs = load_runs()
    pool = build_pool()
    candidates = []
    for en, origin in pool.items():
        hits = kb.match_kb(en, entries)
        if hits:
            candidates.append((en, origin, hits))
    if not candidates:
        print(f"知识库里有 {len(entries)} 条生效词条，但样本池的 {len(pool)} 句里没有一句命中——"
              f"先去直播面板（7863）标几句、审词入库后再跑。")
        return []
    picked, skipped = candidates[:n], len(candidates) - min(n, len(candidates))
    print(f"样本池 {len(pool)} 句，命中知识库 {len(candidates)} 句，取 {len(picked)} 句"
          + (f"（另有 {skipped} 句未取，--n 可调）" if skipped else ""))
    out = []
    for i, (en, origin, hits) in enumerate(picked, 1):
        block = kb.kb_block(hits, profile)
        sig = hashlib.md5((profile + block + str(with_explain)).encode("utf-8")).hexdigest()[:8]
        s = runs.get(sid(en))
        if fresh or not s or s.get("sig") != sig or s.get("error"):
            print(f"  [{i}/{len(picked)}] 调用 GLM：{en[:60]}…", flush=True)
            s = {"sid": sid(en), "en": en, "origin": origin, "terms": [h["term"] for h in hits], "sig": sig,
                 "profile": profile, "date": str(date.today())}
            try:
                tr = api["temperature"]["translate"]
                msgs = lambda sys: [{"role": "system", "content": sys}, {"role": "user", "content": en}]  # noqa: E731
                from live_panel import TRANS_SYS   # 与直播面板共用同一句系统提示，避免口径漂移
                s["tr_a"] = glm.chat(api["model_translate"], tr, msgs(TRANS_SYS), max_tokens=2048)["text"]
                s["tr_b"] = glm.chat(api["model_translate"], tr, msgs(TRANS_SYS + kb.KB_HINT_TRANSLATE + block),
                                     max_tokens=2048)["text"]
                if with_explain:
                    te = api["temperature"]["explain"]
                    s["ex_a"] = explain(glm, api["model_explain"], te, profile, en, "")["text"]
                    s["ex_b"] = explain(glm, api["model_explain"], te, profile, en, "", kb=block)["text"]
            except Exception as e:  # noqa: BLE001 - 单个样本失败不该让整份报告作废
                s["error"] = f"{type(e).__name__}: {e}"
            runs[s["sid"]] = s
            save_json(runs, RUNS)      # 每个样本落一次盘，中途 429/断网不丢已完成的
        else:
            print(f"  [{i}/{len(picked)}] 用缓存：{en[:60]}…")
        out.append(runs[sid(en)])
    return out


# ---------------- 报告 ----------------

def parse_report(path=None):
    """→ {sid: {"verdict", "problem", "note"}}，只读每个样本块顶部那几行「- 」列表项。"""
    res = {}
    path = path or REPORT
    if not os.path.exists(path):
        return res
    cur, cur_sid = None, None
    for line in open(path, encoding="utf-8").read().splitlines():
        m = re.match(r"<!-- sample sid=([0-9a-f]+) -->", line.strip())
        if m:
            cur_sid, cur = m.group(1), {"verdict": None, "problem": "", "note": ""}
            res[cur_sid] = cur
            continue
        if cur is None:
            continue
        if line.startswith("**英文**"):          # 人工填写区到此为止，下面是模型原文
            cur = None
            continue
        if not line.startswith("- "):
            continue
        item = line[2:].strip()
        if item.startswith("评分"):
            cur["verdict"] = parse_verdict(item)
        elif item.startswith("问题词"):
            cur["problem"] = item.split("：", 1)[-1].strip() if "：" in item else ""
        elif item.startswith("备注"):
            cur["note"] = item.split("：", 1)[-1].strip() if "：" in item else ""
    return res


def parse_verdict(item):
    text = item.split("：", 1)[-1]
    for mark, label in re.findall(r"\[([^\]])\]\s*([^（(\[]+)", text):
        if mark in TICKS:
            t = label.replace(" ", "")
            return "worse" if "更差" in t else "better" if "更好" in t else "same"
    # 容错：没勾框、直接写了结论
    if "更差" in text:
        return "worse"
    if "更好" in text:
        return "better"
    if "持平" in text:
        return "same"
    return None


def write_report(samples):
    old = parse_report()
    n_hit = len(kb.load_kb())
    lines = [
        "# 知识库实操对照报告（训练飞轮第四步）", "",
        f"生成：{date.today()} · 样本 {len(samples)} · 解说档位：{kb.profile_short(samples[0]['profile']) if samples else '—'}"
        f" · 知识库 {n_hit} 条生效词条", "",
        "> **小样本人工对比，不是统计结论。** A/B 没有盲（你知道 B 是注入知识库的一方）；"
        "翻译/解说都是单次采样，措辞本身有随机波动——请只判断**术语口径、定义是否正确、例句是否贴合这一档听众**。", "",
        "## 怎么打分", "",
        "每个样本：把「评分」里对应选项的 `[ ]` 改成 `[x]`；「问题词」写 B 里帮了倒忙的词条（多个用「、」分开，"
        "不填则算作该样本命中的全部词条）；「备注」随意。填完运行 `python tools/practice_eval.py --ingest`。", "",
    ]
    for i, s in enumerate(samples, 1):
        filled = old.get(s["sid"], {})
        verdict = filled.get("verdict")
        score = "　".join(f"[{'x' if verdict == v else ' '}] {label}" for v, label in
                          zip(("better", "same", "worse"), OPTIONS))
        lines += [f"### 样本 {i}", f"<!-- sample sid={s['sid']} -->",
                  f"- 命中词条：{'、'.join(s['terms'])}",
                  f"- 评分：{score}",
                  f"- 问题词：{filled.get('problem', '')}",
                  f"- 备注：{filled.get('note', '')}",
                  f"- 出处：{s['origin']}",
                  "",
                  "**英文**", quote(s["en"]), "",
                  "**翻译 A（无知识库）**", quote(s.get("tr_a", "（失败）")), "",
                  "**翻译 B（注入知识库）**", quote(s.get("tr_b", "（失败）")), ""]
        if "ex_a" in s or "ex_b" in s:
            lines += [f"**解说 A（无知识库 · {kb.profile_short(s['profile'])}）**", quote(s.get("ex_a", "（失败）")), "",
                      f"**解说 B（注入知识库 · {kb.profile_short(s['profile'])}）**", quote(s.get("ex_b", "（失败）")), ""]
        if s.get("error"):
            lines += [f"> ⚠️ 这个样本调用 GLM 失败：{s['error']}（下次运行会自动重试）", ""]
        lines += ["---", ""]
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    kept = sum(1 for v in old.values() if v.get("verdict"))
    print(f"已生成 {REPORT}（{len(samples)} 个样本" + (f"，保留了之前填好的 {kept} 条评分" if kept else "") + "）")


# ---------------- 回收评分 + 汇总 ----------------

def ingest():
    filled = parse_report()
    scored = {k: v for k, v in filled.items() if v.get("verdict")}
    if not scored:
        print("report.md 里还没有任何评分：把某个样本「评分」行的 `[ ]` 改成 `[x]` 后再运行。")
        return
    runs = load_runs()
    old = []
    if os.path.exists(FEEDBACK):
        old = [json.loads(l) for l in open(FEEDBACK, encoding="utf-8") if l.strip()]
    old = [r for r in old if r["sid"] not in scored]        # 同一样本以最新评分为准
    names = {"better": "B 更好", "same": "持平", "worse": "B 更差"}
    for k, v in scored.items():
        s = runs.get(k, {})
        old.append({"sid": k, "date": str(date.today()), "en": s.get("en", ""), "terms": s.get("terms", []),
                    "verdict": v["verdict"], "problem": v.get("problem", ""), "note": v.get("note", "")})
    old.sort(key=lambda r: r["sid"])
    with open(FEEDBACK, "w", encoding="utf-8") as f:
        for r in old:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"已回收 {len(scored)} 条评分 → {FEEDBACK}（共 {len(old)} 条）")
    for k, v in scored.items():
        print(f"  {names[v['verdict']]}  {v.get('problem') or '、'.join(runs.get(k, {}).get('terms', []))}")


def attribute(rec):
    """问题词 → 命中词条；没填就算该样本命中的全部词条。"""
    words = [w.strip() for w in re.split(r"[、,，;；/]", rec.get("problem", "")) if w.strip()]
    if not words:
        return list(rec.get("terms", []))
    out = []
    for t in rec.get("terms", []):
        if any(w.lower() in t.lower() or t.lower() in w.lower() for w in words):
            out.append(t)
    return out


def write_summary():
    recs = []
    if os.path.exists(FEEDBACK):
        recs = [json.loads(l) for l in open(FEEDBACK, encoding="utf-8") if l.strip()]
    stat = {}
    for r in recs:
        for t in attribute(r):
            d = stat.setdefault(t, {"better": 0, "same": 0, "worse": 0, "notes": []})
            d[r["verdict"]] += 1
            if r.get("note") or r.get("problem"):
                d["notes"].append(f"{r['verdict']}：{r.get('problem', '')} {r.get('note', '')}".strip())
    entries = kb.load_kb(status=None)
    lines = ["# 知识库实操反馈汇总", "",
             f"更新：{date.today()} · 已评分样本 {len(recs)} 个 · 小样本人工对比，不是统计结论。", "",
             "结论列的含义：**需修订** = 至少一次被打「更差」，回审词页改定义/例句；**有效** = 有「更好」且没有「更差」；"
             "**无差别** = 只有「持平」（可考虑精简，省提示词）；**未覆盖** = 还没有任何样本命中过它。", "",
             "| 词条 | 更好 | 持平 | 更差 | 结论 |", "|---|---|---|---|---|"]
    rows = sorted(stat.items(), key=lambda kv: (-kv[1]["worse"], -kv[1]["better"], kv[0].lower()))
    for t, d in rows:
        if d["worse"]:
            concl = "⚠️ 需修订"
        elif d["better"]:
            concl = "✅ 有效"
        else:
            concl = "→ 无差别"
        lines.append(f"| {t} | {d['better']} | {d['same']} | {d['worse']} | {concl} |")
    seen = {e["term"] for e in entries}
    for t in sorted(t for t in stat if t not in seen):
        lines.append(f"| {t} | - | - | - | （词条已改名/删除） |")
    for e in sorted(entries, key=lambda e: e["term"].lower()):
        if e["term"] not in stat:
            lines.append(f"| {e['term']} | 0 | 0 | 0 | 未覆盖（状态 {kb.status_of(e)}） |")
    lines += ["", "## 逐条备注", ""]
    notes = [f"- **{t}**：{n}" for t, d in rows for n in d["notes"]]
    lines += notes or ["（还没有带备注的评分）"]
    with open(SUMMARY, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    need = [t for t, d in stat.items() if d["worse"]]
    print(f"已生成 {SUMMARY}" + (f"；需修订的词条：{'、'.join(need)}" if need else "；目前没有词条被打「更差」"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10, help="取多少句命中知识库的样本")
    ap.add_argument("--profile", default="undergrad_lower", help="解说档位（四个 LISTENER_PROFILES 的 key）")
    ap.add_argument("--no-explain", action="store_true", help="只对照翻译，不生成解说 A/B（省一半调用）")
    ap.add_argument("--fresh", action="store_true", help="忽略缓存，全部重新调用")
    ap.add_argument("--ingest", action="store_true", help="回收 report.md 里的评分并出汇总")
    ap.add_argument("--summary", action="store_true", help="只用现有 feedback.jsonl 重算汇总")
    args = ap.parse_args()
    if args.ingest:
        ingest()
        write_summary()
        return
    if args.summary:
        write_summary()
        return
    cfg = load()
    samples = run_samples(GLM(cfg["api"]), cfg["api"], args.n, args.profile, not args.no_explain, args.fresh)
    if samples:
        write_report(samples)


if __name__ == "__main__":
    main()
