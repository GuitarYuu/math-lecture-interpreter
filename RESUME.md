# RESUME — math-lecture-interpreter

## 定位
创新创业导论课程项目候选（当前首选）+ 长期真实工具。独立 git 项目（D:\math-lecture-interpreter），
**不改** D:\MathVideoTranslator 与 D:\stream-translator-gpt-main 的任何文件，术语表为复制入库。

## ⏸ 暂停点（2026-10-09 23:1x，用户要求暂停）
- 管线代码全部写完并验证到「纠错+翻译」一级；**只差最后一步：生成 results/demo_report.md + demo_data.json**
- 唯一阻碍：BigModel key 触发小时级 429 限流（当晚 ~60 次大词汇块调用打满 TPM 桶），摘要/解说调用全被拒
- **恢复时只需一条命令**（纠错有缓存，秒过；只剩 3 次解说调用）：
  ```
  cd /d/math-lecture-interpreter && python -u run_demo.py --skip-asr results/asr_cache.json
  ```
- 若仍 429：等限流窗口过了再跑（走错不开）；解说失败已改为非致命，报告总能写出，只是解说节会是占位符
- 跑完后：读 results/demo_report.md 核对解说质量 → 更新本文件「初步结果」节 → git commit

## 已完成
- [x] 骨架：git init、.gitignore（config.json/media 不入库）、README（架构+路线图）
- [x] 术语资产：assets/glossary/ 5 域 996 条（复制自 MVT）；assets/known_confusions.json 31 条误听规则（取自 23 部讲座修补史）
- [x] src/glossary.py：热词 prompt 构建、确定性纠错、LLM 词汇块
- [x] src/asr_stream.py：faster-whisper 分块流式（15s 块+1.5s 重叠去重）、逐块延迟统计、cuda→cpu 自动回退
- [x] src/llm.py：BigModel GLM 客户端；**thinking 强制 disabled**（glm-4.5 系默认开思考，单次 10s+ 且正文空）；429 指数退避（0/3/10/25/50/50s）
- [x] src/explain.py：4 档听者画像 + RollingContext；摘要刷新已改 best-effort（失败降级不死管线）
- [x] run_demo.py：两遍 ASR 对比 → 确定性+GLM 纠错（**增量缓存 corrections_cache.json**）→ 中译 → 分级解说（非致命）→ 报告
- [x] 测试素材：B 站 BV1xT411w7kG（Chromatic L8，ASR 误听最重的一部）15:00–18:30 切片 210s → media/clip.wav（gitignored）
- [x] **两遍 ASR 已跑完**：results/asr_cache.json（GPU turbo 生效，每块 ~0.9s/15s 语音，实时因子 ~0.06）
- [x] **15 块纠错+中译已跑完**：results/corrections_cache.json

## 初步数据（已到手，待写进报告）
- ASR 实时因子 ~0.06（GPU）；GLM 纠错+翻译每块 ~12-20s（无思考）
- 术语命中对比 baseline vs 热词：数字在 asr_cache.json，报告脚本自动统计（run_demo 里 term_hits）
- 纠错改动量：多数块 0-4 词，块 1=14w、块 4=21w、块 14=23w（待人工核对是否合理修正/过度改写）
- 分级解说：因 429 未产出 → 恢复后补

## 下一步（按序）
1. 恢复跑通报告（见暂停点命令）
2. 人工抽查纠错样例（防止 GLM 过度改写）
3. Phase 2：真·实时输入（麦克风/系统声音，借鉴 stream-translator 采集层）+ 解说面板 UI
4. ASR 与 LLM 流水线重叠压字幕延迟；限流对策：词汇块按块选词（只送命中片段相关的术语）、降低每块 token
5. 讲座结束回流全文离线纠错出干净笔记；板书截屏识别（Phase 4）

## 关键事实
- ct2 CUDA 本机可用（turbo 2.3GB 显存，跑通）
- GLM key（config.json，gitignored）当晚被 429 限流：触发原因是 ~60 次 × ~2.5k token 大词汇块调用；恢复后若复现，先缩词汇块
- 大陆网络：B 站 yt-dlp 直连 + --download-sections 可用；HuggingFace 必须 local_files_only（模型已缓存）
