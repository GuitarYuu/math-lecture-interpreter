# -*- coding: utf-8 -*-
"""译席 · 知识库审词页（训练飞轮第二步：AI 起草 + 组员审定 → 入库）。

Tab「待处理标记」：点表格一行选中队员的 ❓ 标记 → 「AI 起草」→ 组员逐项修改
                   → 「批准入库」（可勾选同时把别名加入误听规则库）或「跳过」
Tab「词条库」：浏览/搜索已入库词条，可修改、停用/启用
入库后直播面板（7863）下一句即生效（热加载，无需重启）。流程见 assets/kb/README.md。

Usage:
  python kb_review.py --port 7864
"""
import argparse
import json
import os
import re
import sys

import gradio as gr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import load
from src import kb
from src.explain import LISTENER_PROFILES
from src.llm import GLM

KEYS = list(LISTENER_PROFILES)                    # 四档例句的固定顺序
MARK_HEADERS = ["id", "日期", "时间(s)", "来源", "英文", "中文", "备注", "标记画像", "状态"]
ENTRY_HEADERS = ["term", "zh", "domain", "aliases", "例句数", "状态", "更新"]
CJK = re.compile(r"[\u4e00-\u9fff]")
CELL_MAX = 120                                    # 表格单元格里英文/中文的截断长度（全文在下方信息区）

DRAFT_SYS = """你是数学讲座翻译团队的知识库编辑。任务：根据队员标记的「听不懂的句子」，为其中最关键的术语起草一条柯林斯式词条。
只输出一个 JSON 对象（不要代码块、不要解释），字段如下：
- "term"：英文术语的标准写法（原句里若被语音识别听错，写正确写法）
- "aliases"：数组。原句中该术语的误听/变体形式；与 term 相同则给 []
- "zh"：规范的简体中文译名
- "domain"：从给定的领域列表里选一个
- "def_zh"：一句完整的中文定义，柯林斯风格（"如果…，就说它是…"或"…是指…"），不超过 80 字，要让「{profile}」也能读懂
- "examples"：数组，恰好四个对象，按顺序对应下面四档听众，每个对象含 "profile" / "en" / "zh"：
  "en" 是讲座里讲者可能说出的一句含该术语的英文例句；"zh" 是它的简体中文翻译。
  例句是给这一档听众「建立理解和思维」用的：用这一档已经学过的东西去接住这个术语，四档不要写成一样。"""


# ---------------- 词条表单（两个 Tab 共用） ----------------

def build_form():
    """建 10 个表单组件，顺序固定：term, zh, domain, aliases, def_zh, 四档例句。"""
    with gr.Row():
        term = gr.Textbox(label="term · 英文术语（主键。建议 ≥2 个单词或明确的专业词，短单词会到处误命中）", scale=2)
        zh = gr.Textbox(label="zh · 标准中译", scale=1)
        domain = gr.Dropdown(choices=kb.domain_names(), value=None, label="domain · 领域",
                             allow_custom_value=True, scale=1)
    aliases = gr.Textbox(label="aliases · 误听/变体（逗号分隔；原句里被听错的形式填这里，命中后同样会注入词条）")
    def_zh = gr.Textbox(label="def_zh · 柯林斯式完整句定义（「如果…，就说它是…」，≤80 字）", lines=2)
    ex = {}
    with gr.Row():
        for group in (KEYS[:2], KEYS[2:]):
            with gr.Column():
                for k in group:
                    ex[k] = gr.Textbox(label=f"例句 · {kb.profile_short(k)}（第 1 行英文，第 2 行起中文）", lines=3)
    return [term, zh, domain, aliases, def_zh] + [ex[k] for k in KEYS]


FORM_N = 9   # build_form() 的组件数：term/zh/domain/aliases/def_zh + 四档例句


def entry_to_form(e):
    by_profile = {x.get("profile"): x for x in e.get("examples") or [] if isinstance(x, dict)}
    vals = [e.get("term", ""), e.get("zh", ""), e.get("domain", ""),
            ", ".join(e.get("aliases") or []), e.get("def_zh", "")]
    for k in KEYS:
        x = by_profile.get(k) or {}
        vals.append("\n".join(p for p in [x.get("en", ""), x.get("zh", "")] if p))
    return vals


def form_to_entry(vals):
    term, zh, domain, aliases, def_zh = [(v or "") for v in vals[:5]]
    examples = []
    for k, v in zip(KEYS, vals[5:]):
        lines = [l.strip() for l in (v or "").splitlines() if l.strip()]
        if not lines:
            continue
        if CJK.search(lines[0]):     # 组员只写了中文：整框当中文例句
            en, z = "", "\n".join(lines)
        else:
            en, z = lines[0], "\n".join(lines[1:])
        if en or z:
            examples.append({"profile": k, "en": en, "zh": z})
    return {"term": term.strip(), "zh": zh.strip(), "domain": (domain or "").strip(),
            "aliases": [a.strip() for a in re.split(r"[,，;；\n]", aliases) if a.strip()],
            "def_zh": def_zh.strip(), "examples": examples}


def validate(e):
    if not e["term"]:
        return "term（英文术语）不能为空"
    if not e["zh"]:
        return "zh（中译）不能为空"
    if not e["def_zh"]:
        return "def_zh（定义）不能为空"
    if len(e["def_zh"]) > 160:
        return "def_zh 超过 160 字，直播注入时会被截断，请压缩"
    if len(e["term"].split()) == 1 and len(re.sub(r"[^A-Za-z]", "", e["term"])) < 4:
        return f"「{e['term']}」太短，会在每句话里误命中：请写完整的术语"
    return ""


def blank_form():
    return [gr.Textbox(value=""), gr.Textbox(value=""), gr.Dropdown(value=None),
            gr.Textbox(value=""), gr.Textbox(value="")] + [gr.Textbox(value="")] * len(KEYS)


# ---------------- 标记表 / 词条表 ----------------

def clip(s, n=CELL_MAX):
    s = (s or "").replace("\n", " ")
    return s if len(s) <= n else s[:n] + "…"


def mark_rows(show_done):
    marks = kb.load_marks() if show_done else kb.load_marks("open")
    order = {"open": 0, "resolved": 1, "skipped": 2}
    marks = sorted(sorted(marks, key=lambda m: m.get("id", "")), key=lambda m: order.get(m.get("status"), 9))
    return [[m.get("id"), m.get("date"), m.get("t0"), clip(m.get("source"), 40), clip(m.get("en")), clip(m.get("cn")),
             clip(m.get("note"), 60), kb.profile_short(m.get("profile")), m.get("status")] for m in marks]


def entry_rows(query, show_disabled):
    q = (query or "").strip().lower()
    rows = []
    for e in kb.load_kb(status=None):
        if kb.status_of(e) != "approved" and not show_disabled:
            continue
        hay = " ".join([e.get("term", ""), e.get("zh", "")] + list(e.get("aliases") or [])).lower()
        if q and q not in hay:
            continue
        rows.append([e.get("term"), e.get("zh", ""), e.get("domain", ""), ", ".join(e.get("aliases") or []),
                     len(e.get("examples") or []), kb.status_of(e), e.get("updated", "")])
    return sorted(rows, key=lambda r: (r[0] or "").lower())


def mark_info(m):
    if not m:
        return "（在上方表格点一行，选中一条标记）"
    return (f"**标记 `{m.get('id')}`** · {m.get('date')} · {m.get('t0')}s · 来源：{m.get('source') or '（未记录）'}"
            f" · 标记画像：{kb.profile_short(m.get('profile'))} · 状态：{m.get('status')}\n\n"
            f"- 英文：{m.get('en') or '（空）'}\n- 面板当时的译文：{m.get('cn') or '（无）'}\n"
            f"- 队员备注：{m.get('note') or '（无）'}")


# ---------------- AI 起草 ----------------

def draft_entry(glm, api, mark, hint=""):
    profiles = "\n".join(f"- {k}：{p['label']}。讲解风格：{p['style']}" for k, p in LISTENER_PROFILES.items())
    user = (f"可选领域：{', '.join(kb.domain_names())}\n\n四档听众：\n{profiles}\n\n"
            f"队员标记的句子（英文，识别+纠错后的字幕）：\n{mark.get('en', '')}\n\n"
            f"面板当时给的中文译文：\n{mark.get('cn') or '（无）'}\n\n"
            f"队员备注（哪个词没懂，可能为空）：{mark.get('note') or '（无）'}\n"
            f"标记时的听者档位：{kb.profile_short(mark.get('profile'))}\n"
            + (f"组员指定的术语：{hint.strip()}\n" if hint and hint.strip() else ""))
    model = api.get("model_draft") or api["model_correct"]
    r = glm.chat(model, 0.4, [
        {"role": "system", "content": DRAFT_SYS.replace("{profile}", kb.profile_short(mark.get("profile")))},
        {"role": "user", "content": user},
    ], max_tokens=1600)
    text = r["text"]
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError(f"起草结果里没有 JSON：{text[:200]}")
    d = json.loads(m.group(0))
    examples = [x for x in d.get("examples") or [] if isinstance(x, dict) and x.get("profile") in KEYS]
    return {"term": str(d.get("term") or "").strip(), "aliases": [str(a).strip() for a in d.get("aliases") or [] if str(a).strip()],
            "zh": str(d.get("zh") or "").strip(), "domain": str(d.get("domain") or "").strip(),
            "def_zh": str(d.get("def_zh") or "").strip(), "examples": examples}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7864)
    args = ap.parse_args()

    cfg = load()
    glm = GLM(cfg["api"])
    print(f"[kb_review] marks={len(kb.load_marks('open'))} open · entries={len(kb.load_kb())} approved", flush=True)

    with gr.Blocks(title="译席 · 知识库审词") as demo:
        gr.Markdown("# 译席 · 知识库审词页\n队员的 ❓ 标记 → AI 起草 → **组员审定** → 入库；入库后直播面板下一句即生效。"
                    "词条写法见 `assets/kb/README.md`")

        with gr.Tab("① 待处理标记 → 起草 → 审定"):
            with gr.Row():
                show_done = gr.Checkbox(value=False, label="显示已处理的标记")
                counts = gr.Markdown("")
            marks_df = gr.Dataframe(headers=MARK_HEADERS, value=mark_rows(False), interactive=False,
                                    label="点一行选中标记", wrap=True, max_height=280)
            sel = gr.State(None)
            info = gr.Markdown(mark_info(None))
            with gr.Row():
                hint = gr.Textbox(label="要起草的术语（可空：AI 自己从句子里判断）", scale=3)
                draft_btn = gr.Button("🤖 AI 起草", scale=1)
            f = build_form()
            add_rule = gr.Checkbox(value=False, label="同时把「别名 → 术语」加入确定性误听规则库", interactive=True)
            gr.Markdown("<sub>⚠️ 规则库是对全部后续识别结果做全局替换（不区分单词边界），可能误伤别的语境——"
                        "只有确定这个别名就是这个术语的固定误听时才勾。</sub>")
            msg = gr.Markdown("")
            with gr.Row():
                approve_btn = gr.Button("✅ 批准入库", variant="primary")
                skip_btn = gr.Button("跳过这条标记")

            def refresh_counts():
                ms = kb.load_marks()
                return (f"📚 知识库 **{len(kb.load_kb())}** 条生效词条 · "
                        f"❓ 待处理标记 **{sum(1 for m in ms if m.get('status') == 'open')}** · "
                        f"已入库 {sum(1 for m in ms if m.get('status') == 'resolved')} · "
                        f"已跳过 {sum(1 for m in ms if m.get('status') == 'skipped')}")

            def on_select_mark(evt: gr.SelectData):
                """点行选中标记。不用表格输入值（Gradio 6 会预处理成 pandas DataFrame），
                直接用事件自带的 row_value 第一列（mark id）查库——表格重排也不会拿错行。"""
                rid = (getattr(evt, "row_value", None) or [None])[0]
                m = kb.get_mark(rid)
                if not m:
                    return None, "（这条标记刚被处理过或已不存在，点「🔄 刷新」更新表格）", ""
                return m, mark_info(m), ""

            def on_draft(cur, h):
                if not cur:
                    return "⚠️ 先在表格里点一行选中标记", *[gr.skip()] * FORM_N
                m = kb.get_mark(cur.get("id")) or cur
                try:
                    e = draft_entry(glm, cfg["api"], m, h)
                except Exception as ex:  # noqa: BLE001 - 起草失败要让组员看到原因，页不能挂
                    return f"❌ 起草失败：{ex}", *[gr.skip()] * FORM_N
                return (f"🤖 已起草（{len(e['examples'])} 档例句）。**请逐项核对修改**后批准；"
                        f"原句：{clip(m.get('en'), 160)}"), *entry_to_form(e)

            def on_approve(cur, done, add, *vals):
                table = gr.Dataframe(value=mark_rows(done))
                keep = [gr.skip()] * FORM_N      # 出错时表单原样保留，组员改一改再点
                if not cur:
                    return "⚠️ 先在表格里点一行选中标记", table, *keep
                m = kb.get_mark(cur.get("id")) or cur
                if m.get("status") != "open":
                    return f"这条标记已处理过（{m.get('status')}），不重复入库", table, *keep
                e = form_to_entry(vals)
                err = validate(e)
                if err:
                    return f"⚠️ {err}", table, *keep
                e["source_marks"] = [m["id"]]
                kb.save_entry(e)
                notes = []
                if add:
                    for a in e["aliases"]:
                        if a.lower() != e["term"].lower():
                            notes.append(kb.add_confusion_rule(a, e["term"])[1])
                kb.set_mark_status(m["id"], "resolved", resolution="approved", entry=e["term"])
                return (f"✅ 已入库「{e['term']}」（直播面板下一句生效）" + ("；" + "；".join(notes) if notes else ""),
                        table, *blank_form())

            def on_skip(cur, done):
                table = gr.Dataframe(value=mark_rows(done))
                if not cur:
                    return "⚠️ 先在表格里点一行选中标记", table
                if cur.get("status") == "open":
                    kb.set_mark_status(cur["id"], "skipped")
                return f"已跳过 `{cur['id']}`（可在「显示已处理的标记」里回看）", table

            def on_toggle_done(done):
                return gr.Dataframe(value=mark_rows(done))

            marks_df.select(on_select_mark, inputs=None, outputs=[sel, info, msg])
            show_done.change(on_toggle_done, inputs=show_done, outputs=marks_df)
            draft_btn.click(on_draft, inputs=[sel, hint], outputs=[msg] + f)
            approve_btn.click(on_approve, inputs=[sel, show_done, add_rule] + f, outputs=[msg, marks_df] + f)
            skip_btn.click(on_skip, inputs=[sel, show_done], outputs=[msg, marks_df])

        with gr.Tab("② 词条库（浏览 / 修改 / 停用）"):
            with gr.Row():
                search = gr.Textbox(label="搜索（术语 / 中译 / 别名；空=全部）", scale=3)
                show_off = gr.Checkbox(value=False, label="显示已停用", scale=1)
            entries_df = gr.Dataframe(headers=ENTRY_HEADERS, value=entry_rows("", False), interactive=False,
                                      label="点一行载入下方修改", wrap=True, max_height=320)
            cur = gr.State(None)
            msg2 = gr.Markdown("")
            f2 = build_form()
            with gr.Row():
                save_btn = gr.Button("💾 保存修改", variant="primary")
                toggle_btn = gr.Button("停用 / 启用（切换状态）")

            def on_select_entry(evt: gr.SelectData):
                term = (getattr(evt, "row_value", None) or [None])[0]
                e = kb.get_entry(term)
                if not e:
                    return None, "（这条词条刚被删掉或已不存在，点「🔄 刷新」更新表格）", *[gr.skip()] * FORM_N
                return e, f"已载入「{e['term']}」· 状态 {kb.status_of(e)} · 来源标记 {e.get('source_marks') or '（无）'}", *entry_to_form(e)

            def on_save(c, q, off, *vals):
                table = gr.Dataframe(value=entry_rows(q, off))
                if not c:
                    return c, "⚠️ 先在表格里点一行选中词条", table
                old = kb.get_entry(c.get("term"))
                if not old:
                    return c, "这条词条已不存在", table
                e = form_to_entry(vals)
                err = validate(e)
                if err:
                    return c, f"⚠️ {err}", table
                renamed = e["term"].lower() != old["term"].lower()
                if renamed and kb.get_entry(e["term"]):
                    return c, f"⚠️ 改后的 term「{e['term']}」与已有词条重名", table
                e["source_marks"] = old.get("source_marks") or []
                e["status"] = kb.status_of(old)
                kb.save_entry(e)
                if renamed:
                    kb.delete_entry(old["term"])
                return e, f"✅ 已保存「{e['term']}」" + ("（term 已改名）" if renamed else "") + "，直播面板下一句生效", table

            def on_toggle(c, q, off):
                table = gr.Dataframe(value=entry_rows(q, off))
                if not c:
                    return "⚠️ 先在表格里点一行选中词条", table
                e = kb.get_entry(c.get("term"))
                if not e:
                    return "这条词条已不存在", table
                e["status"] = "disabled" if kb.status_of(e) == "approved" else "approved"
                kb.save_entry(e)
                return f"「{e['term']}」已{'停用（保留在库里，不再注入）' if e['status'] == 'disabled' else '重新启用'}", table

            def on_filter(q, off):
                return gr.Dataframe(value=entry_rows(q, off))

            entries_df.select(on_select_entry, inputs=None, outputs=[cur, msg2] + f2)
            search.change(on_filter, inputs=[search, show_off], outputs=entries_df)
            show_off.change(on_filter, inputs=[search, show_off], outputs=entries_df)
            save_btn.click(on_save, inputs=[cur, search, show_off] + f2, outputs=[cur, msg2, entries_df])
            toggle_btn.click(on_toggle, inputs=[cur, search, show_off], outputs=[msg2, entries_df])

        def refresh_all(done):
            return (refresh_counts(), gr.Dataframe(value=mark_rows(done)),
                    gr.Dataframe(value=entry_rows("", False)))

        refresh_btn = gr.Button("🔄 刷新（队员刚标了新的 / 另一个审词页改过）")
        refresh_btn.click(refresh_all, inputs=show_done, outputs=[counts, marks_df, entries_df])
        demo.load(refresh_counts, inputs=None, outputs=counts)

    demo.launch(server_name="127.0.0.1", server_port=args.port, inbrowser=False)


if __name__ == "__main__":
    main()
