# 知识库（词条）说明 —— 给组员

这是「译席」训练飞轮的第二步产物：把大家听不懂的地方，变成 AI 翻译和解说时能直接用的词条。

## 四步飞轮

1. **标记**：听课时在实时面板（7863）字幕句旁点 ❓ → 记入 `assets/marks.jsonl`（状态 open）
2. **审词**：跑 `python kb_review.py --port 7864` → 选一条标记 → 点「AI 起草」→ **组员修改后**点「批准入库」→ 记入本目录 `entries.jsonl`（状态 approved）
3. **AI 学习**：直播面板自动匹配正在讲的句子与本库词条，命中就注入翻译和解说的提示词（词条文件改完即生效，不用重启面板）
4. **实操修订**：`python tools/practice_eval.py --n 10` 出 A/B 对照报告，组员填评分 → `--ingest` 汇总 → 回到第 2 步修订词条

## 词条 schema（entries.jsonl，一行一条）

```json
{
  "term": "flat module",                       // 英文术语（主键，忽略大小写去重）
  "aliases": ["best module"],                  // 误听/变体形式，命中也注入；确认是误听的可在审词页同时入规则库
  "zh": "平坦模",                               // 组员确认的标准中译
  "domain": "algebra_number_theory",           // 所属词汇表域名（assets/glossary/ 里的文件名）
  "def_zh": "如果一个模与任何模作张量积都保持短正合列不破裂，就说它是平坦的。",  // 柯林斯式全句定义
  "examples": [                                // 按听者档位的例句（柯林斯思路：例句面向具体人群的理解方式）
    {"profile": "undergrad_lower",  "en": "...", "zh": "..."},
    {"profile": "undergrad_higher", "en": "...", "zh": "..."},
    {"profile": "grad_allied",      "en": "...", "zh": "..."},
    {"profile": "grad_expert",      "en": "...", "zh": "..."}
  ],
  "source_marks": ["m1732…"],                  // 来源标记 id（可追溯到哪节课哪一秒）
  "status": "approved",                        // approved=生效 / disabled=停用（保留历史）
  "updated": "2026-11-28"
}
```

## 注意

- `def_zh` 写成**完整句**（柯林斯风格："如果…，就说它是…"），不要写成词条式短语。
- 例句要贴合档位：低年级=大白话+比喻；高年级=已会群环模；非本方向研究生=可用范畴/同调语言；同方向=标准记号。
- 组员可以直接手改这个 jsonl 文件（一行一条 JSON），改完直播面板即时生效。
- 停用词条用 `status: "disabled"`，别删行——`source_marks` 是训练史留痕。
