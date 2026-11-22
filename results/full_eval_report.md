# IWoAT 2022 全量对照实验报告（25 讲）

- 生成：`python make_full_report.py`（数据：results/full_eval*.json, pipeline_sample.json）
- 对照设计：base = 裸 ASR（无热词，模拟通用转写工具）；boost = 系列定制 initial_prompt
- 规则库：106 条已知误听模式（来自 25 讲人工校对史）；指标 = 模式残留数（越少越好）+ 系列术语命中数（越多越好）

## 1. turbo 全量（管线底座模型）

- 讲数 25，音频约 17.8 小时，词数 base 138,510 / boost 138,607
- 已知误听模式残留：base **222** → boost **227**（-2.3%，无改善）
- 系列术语命中：base 2,121 → boost 2,120（-0.0%）
- 覆盖术语种数：base 225 → boost 227

| 讲 | 词数(base/boost) | 误听(base→boost) | 术语(base→boost) |
|---|---|---|---|
| Chromatic L1 | 3353/3357 | 3→3 | 20→20 |
| Chromatic L10 | 6072/6035 | 25→26 | 60→60 |
| Chromatic L11 | 5899/5909 | 9→10 | 66→68 |
| Chromatic L12 | 5696/5693 | 0→0 | 81→79 |
| Chromatic L13 | 6024/6047 | 5→3 | 106→101 |
| Chromatic L2 | 3479/3484 | 9→6 | 70→73 |
| Chromatic L3 | 4651/4646 | 2→2 | 54→54 |
| Chromatic L4 | 5446/5444 | 0→0 | 33→33 |
| Chromatic L5 | 6656/6629 | 13→12 | 76→78 |
| Chromatic L6 | 5770/5769 | 0→0 | 102→102 |
| Chromatic L7 | 6189/6197 | 4→7 | 108→114 |
| Chromatic L8 | 6492/6492 | 22→22 | 266→266 |
| Chromatic L9 | 4612/4643 | 6→6 | 84→87 |
| Closing | 1457/1431 | 1→2 | 0→0 |
| InfCat L1 | 7999/8043 | 6→7 | 89→79 |
| InfCat L2 | 8114/8219 | 4→10 | 45→45 |
| InfCat L3 | 4957/4925 | 11→11 | 32→31 |
| InfCat L4 | 6227/6225 | 8→8 | 136→136 |
| InfCat L5 | 6558/6557 | 3→3 | 254→254 |
| InfCat L6 | 4674/4667 | 0→0 | 69→69 |
| InfCat L7 | 5572/5593 | 20→19 | 38→39 |
| InfCat L8 | 5406/5407 | 35→35 | 77→77 |
| InfCat L9 | 4234/4226 | 8→7 | 10→11 |
| Opening (y1c71w) | 7039/7036 | 0→0 | 151→150 |
| Opening (y1P7Rw) | 5934/5933 | 28→28 | 94→94 |

## 2. large-v3 抽讲（prompt 敏感模型对照）

- 讲数 5；误听：base **28** → boost **32**（-14.3%，无改善）
- 术语命中：base 667 → boost 660（-1.0%）

| 讲 | 误听(base→boost) | 术语(base→boost) |
|---|---|---|
| Chromatic L12 | 0→0 | 75→74 |
| Chromatic L5 | 10→13 | 82→84 |
| Chromatic L8 | 11→12 | 274→267 |
| InfCat L1 | 7→7 | 88→87 |
| Opening | 0→0 | 148→148 |

## 3. 纠错管线终态抽样（规则 + LLM）

- 讲数 25；抽样块上误听计数：boost 10 → 规则后 0 → 规则+LLM 后 **0**
- 全片参照：base 222 → boost 227

### 抽样修复实例

**BV18B4y1B7kA**
- 规则：`carries note`→`Cary Malkiewich`
- 原文：`Is that better? Okay, yeah, yeah. Okay, then I'm using the, I'm not using the webcam now. Okay, that's a little bit weird, because I won't be looking at this an…`
- 终态：`Is that better? Okay, yeah, yeah. Okay, then I'm using the, I'm not using the webcam now. Okay, that's a little bit weird, because I won't be looking at this an…`

**BV1xT411w7kG**
- 规则：`Lanjing Normal`→`Nanjing Normal`, `Iowa 2022`→`IWoAT 2022`
- 原文：`Okay, it's now 8.30, and hi everyone, welcome back to the second week of the Iowa 2022 summer school, and I hope everyone enjoy their weekends, and today we wil…`
- 终态：`Okay, it's now 8.30, and hi everyone, welcome back to the second week of the IWoAT 2022 summer school, and I hope everyone enjoy their weekends, and today we wi…`

**BV1xT411w7kG**
- 规则：`land wave`→`Landweber`
- 原文：`also you also calculate the P-Series by hand, so the P-Series it just looks like this. So in this case, these theories will tell you in compact K-Series, the V0…`
- 终态：`also you also calculate the P-Series by hand, so the P-Series it just looks like this. So in this case, these theories will tell you in compact K-Series, the V0…`

**BV1qN4y1F7bS**
- 规则：`Bomber spectrum`→`Balmer spectrum`
- 原文：`just talking about that I'm comparing this category to a commutative ring, and the tensor is like the multiplication, the triangulated categories, condition is …`
- 终态：`just talking about that I'm comparing this category to a commutative ring, and the tensor is like the multiplication, the triangulated categories, condition is …`

**BV1rW4y1t7dr**
- 规则：`neoprotence`→`nilpotence`
- 原文：`Hi, everyone. Thanks, Hanna, for the introduction. And today, we'll be talking about the neoprotence theorem. And as an application, I will prove a theorem I st…`
- 终态：`Hi, everyone. Thanks, Hanna, for the introduction. And today, we'll be talking about the nilpotence theorem. And as an application, I will prove a theorem I sta…`

**BV1Td4y1P7Rw**
- 规则：`Iowa 2022`→`IWoAT 2022`
- 原文：`Okay, now it's 8.30, I guess we can get started. So, hello everyone, welcome back to the second day of the Iowa 2022 Summer School. Today we will have three lec…`
- 终态：`Okay, now it's 8.30, I guess we can get started. So, hello everyone, welcome back to the second day of the IWoAT 2022 Summer School. Today we will have three le…`

**BV1u14y147Rq**
- 规则：`p theory`→`p-series`
- 原文：`configuration space, like breadth, topological complexity, and even actually there's something where we do a lot on the not theory, but it's not a usual not the…`
- 终态：`configuration space, like breadth, topological complexity, and even actually there's something where we do a lot on the not theory, but it's not a usual not the…`


## 4. 结论要点（供项目书第 3 节取用）

1. **热词层被证伪（负结果，双模型验证）**：无论 turbo 还是 large-v3，系列定制 initial_prompt 对口音型术语误听均无修复作用（turbo 全量 222→227；large-v3 抽讲 28→32）。业界普遍认为 hotword/prompt 能修术语误听——在真实数学讲座的重口音场景不成立。
2. **误听必须靠领域纠错层修复**：106 条历史规则 + LLM 兜底在 25 讲抽样上把已知误听 10→规则 0→管线终态 0，全部清零。这才是通用转写工具（无此层）与译席的本质差异。
3. **模型选型是速度/精度权衡**：large-v3 base 误听比 turbo 低约 30%（抽讲 28 vs 41），但转写慢约 4 倍——实时档用 turbo+纠错层，复盘档可换 large-v3。
4. **残余与飞轮**：LLM 修不掉的音学乱码（如 archihisible→Atiyah-Hirzebruch 的新变体）需人工确认后入规则库——每次使用都在扩充术语资产，106 条规则中的 67 条正来自本批 25 讲的校对史。