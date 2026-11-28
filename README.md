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
# 真·实时（系统声音/麦克风，采集引擎基于上游项目）：
python live_panel.py                 # 系统声音（看直播/播放器时开）
python live_panel.py --source mic    # 麦克风
# 听测对照实验：
python build_listening_test.py ...   # 见听测材料文件夹
```

config.json 含 key，已被 .gitignore 排除。

## 路线图

- [x] Phase 1：分块流式 ASR + 热词增强 + 纠错 + 双语字幕（离线模拟实时）
- [ ] Phase 2：真·实时输入（麦克风/系统声音，接 stream-translator 的采集层思路）+ 解说面板
- [ ] Phase 3：按需问答、讲座结束回流出干净笔记
- [ ] Phase 4：板书截屏识别（GLM-4.6V）并入上下文

## 判定「实时」的三档延迟预算

| 档位 | 落后 | 内容 |
|---|---|---|
| 字幕 | 2–5s | 转写+纠错+中译 |
| 解说 | 15–60s | 分级解说（滚动摘要上下文） |
| 追问 | 按需 | 细节展开、回答提问 |
