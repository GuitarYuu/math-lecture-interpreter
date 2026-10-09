# math-lecture-interpreter

实时数学报告/讲座/课程解释器：实时转写 + 数学术语纠错 + 双语字幕 + 按听者水平生成解说与细节补充。

独立项目，不依赖修改任何既有项目；术语资产来自 MathVideoTranslator 的 23 部讲座人工修补经验（已复制入库）。

## 架构（四层）

1. **采集+ASR**：faster-whisper（large-v3-turbo，GPU）分块流式，`src/asr_stream.py`
2. **数学纠错**：热词 initial_prompt（术语库构建）+ 确定性误听规则 + GLM 上下文纠错，`src/glossary.py`
3. **翻译**：GLM 术语感知中译，`src/llm.py`
4. **解释层**：滚动上下文 + 听者画像（4 档）+ 按需细节展开，`src/explain.py`

## 运行

```bash
pip install -r requirements.txt
cp config.example.json config.json   # 填入 BigModel API key
ffmpeg -i talk.m4a -ar 16000 -ac 1 media/clip.wav
python run_demo.py                   # 出 results/demo_report.md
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
