# -*- coding: utf-8 -*-
"""冷启动假设验证：只给 topic + 正确术语，LLM 能否预测出 ASR 误听形态？

对 106 条真实误听规则（bad→good），让 LLM 仅根据 topic 与 good 侧术语生成
"语音近似的误听候选"，计算对真实 bad 侧的召回率（精确 + 模糊）。
召回高 => 未见主题讲座可以"从术语预测规则"冷启动；召回低 => 尾部必须靠
LLM 兜底 + 人工确认。Usage: python predict_mishear.py
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import glossary as gl
from src.llm import GLM

ROOT = os.path.dirname(os.path.abspath(__file__))
TOPIC = ("a graduate mathematics lecture on chromatic homotopy theory and higher "
         "categorical algebra, part of the IWoAT 2022 summer school")


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def editdist(a, b):
    if abs(len(a) - len(b)) > 3:
        return 99
    la, lb = len(a), len(b)
    d = list(range(lb + 1))
    for i in range(1, la + 1):
        prev, d[0] = d[0], i
        for j in range(1, lb + 1):
            cur = min(d[j] + 1, prev + (a[i - 1] != b[j - 1]), d[j - 1] + 1)
            prev, d[j] = d[j], cur
    return d[lb]


def main():
    cfg = load()
    glm = GLM(cfg["api"])
    rules = gl.load_confusions()

    # unique good-side terms (normalized key -> representative + linked rules)
    goods = {}
    for bad, good in rules:
        key = norm(good)
        goods.setdefault(key, {"good": good, "rules": []})["rules"].append((bad, good))
    terms = [v["good"] for v in goods.values()]
    print(f"[terms] {len(terms)} unique good-side terms")

    SYS = ("You are simulating a speech recognizer's errors on a graduate mathematics lecture "
           "given by a non-native speaker with an accent. For each technical term below, "
           "list 2-4 plausible ASR mishearings: phonetically similar English word sequences "
           "a recognizer might output instead of the true term. Respond one line per item, "
           "prefixed with its index like '3. laser ring | lazard ring | layser ring'. "
           "Output only the lines.")

    preds = {}
    for i in range(0, len(terms), 12):
        batch = terms[i:i + 12]
        user = f"Topic: {TOPIC}\n\n" + "\n".join(f"{j + 1}. {t}" for j, t in enumerate(batch))
        try:
            r = glm.chat(cfg["api"]["model_correct"], 0.4,
                         [{"role": "system", "content": SYS}, {"role": "user", "content": user}],
                         max_tokens=2048)
            for line in r["text"].splitlines():
                m = re.match(r"^\s*(\d{1,2})\s*[.、:：)]\s*(.*)$", line.strip())
                if m and 1 <= int(m.group(1)) <= len(batch):
                    idx = int(m.group(1)) - 1 + i
                    preds[terms[idx]] = [v.strip() for v in m.group(2).split("|") if v.strip()]
        except Exception as e:  # noqa: BLE001
            print(f"[batch {i}] failed: {e}")
        time_sleep = 1.5
        import time
        time.sleep(time_sleep)

    exact = fuzzy = n = 0
    details = []
    for key, v in goods.items():
        pset = preds.get(v["good"], [])
        pn = [norm(p) for p in pset]
        for bad, good in v["rules"]:
            n += 1
            nb = norm(bad)
            hit_e = any(p.lower() == bad.lower() for p in pset)
            hit_f = hit_e or any(nb == x or editdist(nb, x) <= 2 or nb in x or x in nb
                                 for x in pn if len(x) >= 4)
            exact += hit_e
            fuzzy += hit_f
            details.append({"bad": bad, "good": good, "predicted": pset,
                            "exact": bool(hit_e), "fuzzy": bool(hit_f)})
    agg = {"n_rules": n, "n_terms": len(terms),
           "recall_exact": round(100 * exact / max(1, n), 1),
           "recall_fuzzy": round(100 * fuzzy / max(1, n), 1),
           "avg_preds_per_term": round(sum(len(v) for v in preds.values()) / max(1, len(preds)), 1)}
    json.dump({"aggregate": agg, "details": details},
              open(os.path.join(ROOT, "results", "predict_mishear.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(agg, ensure_ascii=False))
    misses = [d for d in details if not d["fuzzy"]]
    print(f"[misses] {len(misses)} rules not predicted:")
    for d in misses[:12]:
        print(f"  {d['bad']}  ->  {d['good']}")


if __name__ == "__main__":
    main()
