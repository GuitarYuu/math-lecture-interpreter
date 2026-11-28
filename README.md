# math-lecture-interpreter

实时数学报告/讲座/课程解释器：实时转写 + 数学术语纠错 + 双语字幕 + 按听者水平生成解说与细节补充。

## 谱系：基于什么，干了什么

| 层级 | 基于什么 | 干了什么 |
|---|---|---|
| Level 0 · 行业基线 | YouTube 实时字幕 / 讯飞级通用转写（参照系，未实测） | —— |
| Level 1 · 成果一：实时管线 | **上游开源项目 [ionic-bond/stream-translator-gpt](https://github.com/ionic-bond/stream-translator-gpt)**（MIT，已 vendor 快照 `9bf2682`） | 上游提供：yt-dlp 直播流/设备音频/WASAPI loopback 采集、silero VAD、SimulStreaming 实时识别、OpenAI 兼容 LLM 翻译。我们的本地实例（D:\stream-translator-gpt-main，独立于本仓库）在其上做过 mini 置顶字幕窗、URL 提取、双模式采集子进程、Ollama 接入等改编——已跑通验证（字幕 2–5 秒） |
| Level 2 · 成果二：数学特化层 | 本仓库（GLM/BigModel，与 ZCode 同源模型族） | 106 条误听修正规则（25 讲人工校对提炼）+ LLM 上下文纠错 + 中译 + 四档听者画像解说 + 滚动上下文；25 讲对照实验（热词无效、纠错层清零、迁移 28.8%/43.6%）；术语资产 996 词条来自 MathVideoTranslator 的实战积累 |
| Level 3 · 进行中 | 本仓库 `live_panel.py` | **采集引擎改编自上游**（vendor 引入 DeviceAudioGetter：系统声音 WASAPI loopback / 麦克风），LLM 三用（纠错/翻译/解说）统一接 GLM，实时双语字幕流 + 实时理解面板。真人听测工具包就绪 |

**LLM 说明**：纠错、翻译、解说统一走 GLM（BigModel OpenAI 兼容端点；与 ZCode 同源模型族），thinking 强制关闭 + 429 指数退避 + 非致命降级，见 `src/llm.py`。

**致谢**：[ionic-bond/stream-translator-gpt](https://github.com/ionic-bond/stream-translator-gpt) 及其上游 fortypercnt（MIT License，快照见 `vendor/stream-translator-gpt`）。

## 架构（四层）

1. **采集+ASR**：faster-whisper（large-v3-turbo，GPU）分块流式，`src/asr_stream.py`
2. **数学纠错**：热词 initial_prompt（术语库构建）+ 确定性误听规则 + GLM 上下文纠错，`src/glossary.py`
3. **翻译**：GLM 术语感知中译，`src/llm.py`
4. **解释层**：滚动上下文 + 听者画像（4 档）+ 按需细节展开，`src/explain.py`

## 运行

```bash
pip install -r requirements.txt
cp config.example.json config.json   # 填入 BigModel API key
python live_panel.py                 # 系统声音（看直播/播放器时开）
python live_panel.py --source mic    # 麦克风
# 知识库训练飞轮（听课时点字幕旁的 ❓ 标记 → 审词入库 → 直播面板自动注入）：
python kb_review.py                  # 审词页 127.0.0.1:7864：AI 起草 + 组员审定
python tools/practice_eval.py --n 10 # 知识库注入前后的 A/B 对照，组员打分后 --ingest
# 听测对照实验：
python build_listening_test.py ...   # 见听测材料文件夹
```

**新队员/组员上手**：看 [队员指引.md](队员指引.md)（装环境 → 听课时点 ❓ → 交标记 → 可选：帮词条写"人话"定义）。

config.json 含 key，已被 .gitignore 排除。

## 做了什么（里程碑）

| 日期 | 里程碑 | 关键结果 |
|---|---|---|
| 11-15 | 全管线端到端跑通（真实讲座 210s 切片） | 热词→确定性规则→GLM 兜底→中译 四层误听修复链全部生效 |
| 11-19 | 解说面板（4 档听者画像） | 点任意字幕行按需展开解说，低年级=大白话+类比，研究生=结构定位 |
| 11-22 | 25 讲全量对照实验（IWoAT 2022 全套，22.3h 音频） | **热词层被证伪**（双模型零增益）；规则库 39→106 条；纠错层+LLM 兜底后已知误听全清 |
| 11-28 | 留出法迁移实验 | 规则约 28.8% 可跨讲泛化、七成本讲特异——三层架构的实证理由 |
| 11-28 | 真人听测工具包（v1.1 短版，每人约 4 分半） | 3 条件拉丁方设计 + 播放器直播感模拟 + 试卷答案钥，待执行 |
| 11-28 | 冷启动预测实验 | 从术语预测误听仅 5.7% 精确召回 → 飞轮按 (topic, speaker) 双键打包 |
| 11-28 | 实时面板 v3（live_panel.py） | 采集+识别层换上游工人链（VAD 按停顿切句 + FasterWhisper 流式），字幕 2–5 秒级；修复识别→GLM 断流接线和工人线程重复启动 |
| 11-28 | 知识库训练飞轮（原型） | 字幕逐句 ❓ 标记 → AI 起草 + 组员审定（柯林斯式定义 + 四档例句）→ 直播面板热加载注入翻译/纠错/解说 → A/B 实操打分修订。技术链路沙箱实测通过；**队员真实标记、审定与词条积累尚未开始** |

## 路线图（要做什么）

- [x] Phase 1：分块流式 ASR + 误听纠错 + 双语字幕 + 25 讲对照实验
- [x] Phase 2：解说面板（4 档画像、点行展开、实时提问）
- [ ] Phase 3：实时面板收尾——真人实测麦克风/系统声音采集、听测执行（招募 6–10 人、数据录入与回填）
- [ ] Phase 4：规则确认 UI（新误听人工确认后入规则库，形成按讲者口音积累的飞轮）——**部分落地**：审词页（`kb_review.py`）批准词条时可勾选把误听别名入规则库；专门的"新误听候选队列"待做
- [ ] 知识库训练飞轮：①字幕 ❓ 标记 → ②审词入库 → ③直播注入 → ④A/B 实操修订 的工具链已就绪（`src/kb.py`、`src/kb_live.py`、`kb_review.py`、`tools/practice_eval.py`，流程见 `assets/kb/README.md`）；待做 = 队员真实使用、按反馈修订词条、扩充样本池（目前只有 210s 演示切片 + 已标记句子）
- [ ] Phase 5：讲座结束回流出干净笔记；板书截屏识别（GLM-4.6V）并入上下文
- [ ] 其他：竞品实测（讯飞听见等，待扫码登录后自动化对比）、问卷发放、讲稿与预录视频

## 判定「实时」的三档延迟预算

| 档位 | 落后 | 内容 |
|---|---|---|
| 字幕 | 2–5s | 转写+纠错+中译 |
| 解说 | 15–60s | 分级解说（滚动摘要上下文） |
| 追问 | 按需 | 细节展开、回答提问 |
