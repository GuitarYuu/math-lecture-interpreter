# -*- coding: utf-8 -*-
"""知识库训练管线的数据层：队员标记（marks）+ 人工审定词条（entries）+ 运行时注入。

四步飞轮（流程与词条 schema 详见 assets/kb/README.md）：
  ① 听课时点 ❓ → assets/marks.jsonl（open）
  ② kb_review.py：AI 起草 + 组员审定 → assets/kb/entries.jsonl（approved）
  ③ 直播面板 match_kb + kb_block 注入翻译/解说提示词（KBCache 热加载，中途入库不重启）
  ④ tools/practice_eval.py A/B 实操 → 人工反馈 → 修订词条 → 循环

两个数据文件都是 jsonl（一行一条 JSON）：append 友好、git 可 diff、组员也可直接手改。
"""
import json
import os
import re
import threading
import time
from datetime import date

from src.explain import LISTENER_PROFILES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKS_PATH = os.path.join(ROOT, "assets", "marks.jsonl")
KB_DIR = os.path.join(ROOT, "assets", "kb")
KB_PATH = os.path.join(KB_DIR, "entries.jsonl")
CONFUSIONS_PATH = os.path.join(ROOT, "assets", "known_confusions.json")
RULE_SOURCES_PATH = os.path.join(ROOT, "assets", "rule_sources.json")

MAX_INJECT = 6            # 单次注入词条数上限（保护字幕 2-5s 延迟预算，README.md 路线图）
MAX_BLOCK_CHARS = 800     # 注入块字符上限，整行丢弃不截半句
MAX_DEF_CHARS = 100       # 单条定义注入上限
MAX_EX_CHARS = 120        # 单条例句注入上限

# 注入提示：纠错器只拿知识库消歧（英文提示词配英文说明），译者必须采用审定中译
KB_HINT_CORRECT = "\n\nKnowledge base (human-curated; use it only to disambiguate terms, never copy it into the output):\n"
KB_HINT_TRANSLATE = "\n\n知识库（人工审定）：译文必须采用「中译」；定义与例句只供理解，绝不能出现在译文里。\n"

_lock_marks = threading.Lock()
_lock_kb = threading.Lock()
_lock_rules = threading.Lock()


def _read_jsonl(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:  # noqa: BLE001 - 坏行跳过不炸文件
                print(f"[kb] 坏行跳过（{path}）：{e}", flush=True)
    return out


def _write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def profile_short(key):
    """画像简称：取 label 括号前的部分（"数学系低年级本科生（…）" → "数学系低年级本科生"）。"""
    return LISTENER_PROFILES.get(key, {}).get("label", key).split("（")[0]


# ---------------- 标记（第一步：队员点 ❓） ----------------

def append_mark(t0, en, cn, profile_key, note="", source=""):
    """新增一条 open 标记，返回该标记 dict。en/cn 是标记时刻的字幕快照，source 说明来自哪节课。"""
    mark = {
        "id": f"m{time.time_ns()}",
        "date": str(date.today()),
        "t0": round(float(t0), 1),
        "en": (en or "").strip(),
        "cn": (cn or "").strip(),
        "profile": profile_key,
        "note": (note or "").strip(),
        "source": (source or "").strip(),
        "status": "open",
    }
    with _lock_marks:
        with open(MARKS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(mark, ensure_ascii=False) + "\n")
    return mark


def load_marks(status=None):
    marks = _read_jsonl(MARKS_PATH)
    if status:
        marks = [m for m in marks if m.get("status") == status]
    return marks


def get_mark(mark_id):
    for m in _read_jsonl(MARKS_PATH):
        if m.get("id") == mark_id:
            return m
    return None


def set_mark_status(mark_id, status, **extra):
    """改标记状态（open→resolved/skipped），extra 一并写回该标记（如 resolution / entry / note）。"""
    with _lock_marks:
        marks = _read_jsonl(MARKS_PATH)
        hit = False
        for m in marks:
            if m.get("id") == mark_id:
                m["status"] = status
                m.update(extra)
                hit = True
        if hit:
            _write_jsonl(MARKS_PATH, marks)
    return hit


# ---------------- 词条（第二步：AI 起草 + 组员审定入库） ----------------

def save_entry(entry):
    """按 term（忽略大小写）去重入库：已存在则整条替换，不存在则追加。"""
    entry = dict(entry)
    entry["term"] = (entry.get("term") or "").strip()
    if not entry["term"]:
        raise ValueError("词条缺 term")
    entry.setdefault("aliases", [])
    entry.setdefault("examples", [])
    entry.setdefault("domain", "")
    entry.setdefault("def_zh", "")
    entry.setdefault("source_marks", [])
    entry.setdefault("status", "approved")
    entry["updated"] = str(date.today())
    with _lock_kb:
        rows = _read_jsonl(KB_PATH)
        key = entry["term"].lower()
        rows = [r for r in rows if (r.get("term") or "").lower() != key]
        rows.append(entry)
        _write_jsonl(KB_PATH, rows)
    return entry


def status_of(entry):
    """词条状态；缺 status 视为 approved（README 允许组员手改 jsonl，漏写不应让词条悄悄失效）。"""
    return entry.get("status") or "approved"


def load_kb(status="approved"):
    entries = _read_jsonl(KB_PATH)
    if status:
        entries = [e for e in entries if status_of(e) == status]
    return entries


def get_entry(term):
    key = (term or "").strip().lower()
    for e in _read_jsonl(KB_PATH):
        if (e.get("term") or "").strip().lower() == key:
            return e
    return None


def delete_entry(term):
    """整条删除（目前只用于审词页改 term 时清掉旧行；日常「不用了」请改 status=disabled）。"""
    with _lock_kb:
        rows = _read_jsonl(KB_PATH)
        key = (term or "").strip().lower()
        kept = [r for r in rows if (r.get("term") or "").strip().lower() != key]
        if len(kept) != len(rows):
            _write_jsonl(KB_PATH, kept)
        return len(rows) - len(kept)


def add_confusion_rule(bad, good):
    """alias → term 加入确定性误听规则库，并在 rule_sources.json 记来源 KB。

    规则是全局正则替换（无单词边界，src/glossary.py apply_confusion_rules）：
    理论上会误伤别的语境，调用方必须让组员显式勾选（RESUME.md 排障记录）。
    返回 (是否新增, 提示)。
    """
    bad, good = (bad or "").strip(), (good or "").strip()
    if not bad or not good or bad.lower() == good.lower():
        return False, f"跳过「{bad} → {good}」（空或两侧相同）"
    with _lock_rules:
        with open(CONFUSIONS_PATH, encoding="utf-8") as f:
            orig = f.read()
        data = json.loads(orig)
        for b, g in data["rules"]:
            if b.lower() == bad.lower():
                return False, (f"规则库已有「{b} → {g}」，未改动" if g.lower() == good.lower()
                               else f"规则库已有「{b} → {g}」且译法不同，拒绝覆盖")
        data["rules"].append([bad, good])
        # 文本插入而非整体重写：这个文件是手工排版的（一行一条规则、空行分组），
        # json.dump 会把每条拆成 5 行并抹掉分组空行
        with open(RULE_SOURCES_PATH, encoding="utf-8") as f:
            raw_src = f.read()
        tail = '\n  ]\n}\n'       # 末尾：最后一条规则行 + 闭合
        if not orig.endswith(tail):
            raise RuntimeError("known_confusions.json 排版变了（结尾不是 \\n  ]\\n}\\n），拒绝自动改写，请手动加规则")
        rules_text = (orig[:-len(tail)] + ',\n    ' + json.dumps([bad, good], ensure_ascii=False)
                      + '\n  ]\n}\n')
        check = json.loads(rules_text)
        assert len(check["rules"]) == len(data["rules"]) and check["rules"][-1] == [bad, good]

        src_tail = '\n  }\n}\n'
        sources_text, noted = raw_src, False
        if raw_src.endswith(src_tail):   # 在 sources 对象末尾追加一行，其余排版原样保留
            sources_text = (raw_src[:-len(src_tail)] + ',\n    ' + json.dumps(bad, ensure_ascii=False)
                            + ': ["KB"]' + src_tail)
            assert json.loads(sources_text)["sources"][bad] == ["KB"]
            noted = True
        # 两个文本都自检通过才落盘
        with open(CONFUSIONS_PATH, "w", encoding="utf-8", newline="\n") as f:
            f.write(rules_text)
        if noted:
            with open(RULE_SOURCES_PATH, "w", encoding="utf-8", newline="\n") as f:
                f.write(sources_text)
    msg = f"已加入规则库：{bad} → {good}（全局替换，注意误伤）"
    return True, msg if noted else msg + "；但 rule_sources.json 排版变了，来源未登记，请手动补一行"


# ---------------- 注入（第三步：AI 学习知识库 = 提示词注入） ----------------

def _variants(entry):
    """term + aliases 全部小写形式；term 自动兼容规则复数（flat module → flat modules）。"""
    vs = set()
    term = (entry.get("term") or "").strip().lower()
    if term:
        vs.update((term, term + "s", term + "es"))
    for a in entry.get("aliases") or []:
        a = (a or "").strip().lower()
        if a:
            vs.add(a)
    return sorted(vs, key=len, reverse=True)  # 长词优先，避免短语被其子串抢先


def match_kb(text, entries, max_inject=MAX_INJECT):
    """在英文稿里做词汇层匹配（单词边界、忽略大小写），命中按出现位置排序。"""
    hits = []
    for e in entries:
        pat = "|".join(re.escape(v) for v in _variants(e))
        if not pat:
            continue
        m = re.search(r"\b(?:" + pat + r")\b", text or "", re.IGNORECASE)
        if m:
            hits.append((m.start(), e))
    hits.sort(key=lambda x: x[0])
    return [e for _, e in hits[:max_inject]]


def _example(entry, profile_key):
    """优先取本档例句，没有就退到第一条例句。"""
    exs = entry.get("examples") or []
    for x in exs:
        if x.get("profile") == profile_key and (x.get("zh") or x.get("en")):
            return x
    return exs[0] if exs and (exs[0].get("zh") or exs[0].get("en")) else None


def kb_block(matched, profile_key):
    """把命中词条压成注入块，每条一行：中译 + 柯林斯式定义 + 贴合该听者档的一条例句。"""
    lines = []
    for e in matched:
        parts = [f"{e['term']} → 中译「{e.get('zh', '')}」"]
        if e.get("def_zh"):
            d = e["def_zh"].strip()
            parts.append("定义：" + (d[:MAX_DEF_CHARS] + "…" if len(d) > MAX_DEF_CHARS else d))
        x = _example(e, profile_key)
        if x:
            ex = (x.get("zh") or x.get("en")).strip()
            parts.append(f"例（{profile_short(x.get('profile'))}）：" + (ex[:MAX_EX_CHARS] + "…" if len(ex) > MAX_EX_CHARS else ex))
        lines.append("- " + "；".join(parts))
    block = ""
    for line in lines:          # 整行丢弃，不在句中间截断
        if block and len(block) + len(line) + 1 > MAX_BLOCK_CHARS:
            break
        block = line if not block else block + "\n" + line
    return block


class KBCache:
    """热加载缓存：组员在审词页入库后，直播面板下一句即用新词条，无需重启。

    按 (mtime, size) 判断文件是否变过；读取失败按「空库」处理，直播不中断。
    """

    def __init__(self, path=None):
        self.path = path or KB_PATH   # 调用时才取模块路径（测试可改 kb.KB_PATH 重定向）
        self._sig = None
        self._all = []

    def get(self):
        """返回 approved 词条列表。"""
        try:
            sig = (os.path.getmtime(self.path), os.path.getsize(self.path))
        except OSError:
            self._all, self._sig = [], None
            return []
        if sig != self._sig:
            self._all = _read_jsonl(self.path)
            self._sig = sig
        return [e for e in self._all if status_of(e) == "approved"]

    def stats(self):
        """状态行用：(approved 词条数, open 标记数)；标记文件小，每次直接读。"""
        self.get()
        return {
            "entries": sum(1 for e in self._all if status_of(e) == "approved"),
            "open_marks": sum(1 for m in _read_jsonl(MARKS_PATH) if m.get("status") == "open"),
        }


def domain_names():
    """词汇表域名 = assets/glossary/ 下的文件名（词条 domain 字段与审批页下拉一致）。"""
    from src import glossary as gl
    return list(gl.load_domains())
