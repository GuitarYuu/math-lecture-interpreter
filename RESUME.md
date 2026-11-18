# RESUME — math-lecture-interpreter

## 定位
创新创业导论课程项目「译席」的技术仓库 + 长期真实工具。独立 git 项目（D:\math-lecture-interpreter），
**不改** D:\MathVideoTranslator 与 D:\stream-translator-gpt-main 的任何文件，术语表为复制入库。
课程文档（项目书v0.5 / 必要性问卷v0.5 / 项目介绍）在 `C:\Users\25448\.zcode\workspace\default\实时数学讲座解释器\`。

## ✅ Phase 1 完成（2026-11-15）
全管线在真实讲座切片上端到端跑通，成果 = results/demo_report.md + demo_data.json：
- 素材：IWoAT 2022 Chromatic L8（BV1xT411w7kG）15:00–18:30 切片 210s（23 部中误听最重的一部）
- ASR：cuda/float16 turbo，15s 块平均 0.86s，实时因子 ×0.057
- LLM 纠错+翻译：12.9s/块（含 1 次 57s 偶发慢请求，典型 4~6s），实时因子 ×0.857
- 误听修复链四层可见：热词 activity→additivity → 确定性规则 ×4（actions→axioms 族）→ GLM 兜底（aty actions→exactness axioms）→ 中译全对
- 术语命中 52→54（弱指标，核心证据是修复链）；已知误听规则命中 3→4
- 分级解说两档生成成功且区分度明显（低年级=大白话+动机，研究生=定位到 MU*MU 余模结构）
- 静音段守卫生效（曾发现 GLM 对空段凭上下文编造 23 词，已修）

## 排障记录（复用必读）
1. **glm-4.5 系默认开 thinking**：单次 10s+ 且正文空；必须传 `thinking: {"type":"disabled"}`
2. **glm-4.5-air 已不免费**（429 code 1113 余额不足，2026-11-15 实测）；flash 仍免费——全部模型统一用 glm-4.5-flash
3. 429 退避链 0/3/10/25/50/50s；摘要/解说非致命降级，管线不死
4. 纠错增量缓存 results/corrections_cache.json（按 chunk 索引）；改了规则/代码要删缓存重跑
5. 静音段（<3 词）必须跳过 LLM，否则 GLM 凭上下文幻觉编造内容

## 跑通命令
```
cd /d/math-lecture-interpreter
python run_demo.py                # 全新跑
python run_demo.py --skip-asr results/asr_cache.json   # 复用 ASR 缓存
```

## ✅ Phase 3 完成（2026-11-19）：解说面板 panel.py
浏览器实测三项交互全通过（Gradio 6.20，127.0.0.1:7862）：
- 载入全部：15 行双语字幕 + 表格 + 自动解说（高年级档内容准确）
- 点字幕行：围绕该句按需展开（实测点 90s 行，解说正确聚焦张量积函子正合性→平坦模）
- 画像切换/提问：同 explain 链路（profile.change 改档，ask=focus 追问）
- 成品截图：results/panel_screenshot.png（答辩素材）
- 启动：`python panel.py --port 7862`；当前有孤儿实例在跑，重启先 kill python

**实测中抓到两条新误听并入库 known_confusions.json**（术语资产随使用增长的活例证）：
- `a billion groups`→`abelian groups`（chunk 90s，CN 曾错译"十亿个群"）
- `best module`→`flat module`（chunk 150s，平坦性语境；⚠️ 全局替换有理论误伤风险，数学语境外复用需复核）
- 注意：这两条只对未来 ASR 重跑生效，corrections_cache 是旧数据；要刷新须删缓存重跑 run_demo

Gradio 6 坑：launch() 无 show_api 参数；组件更新用返回组件实例（gr.Button(interactive=False)）而非 gr.update

## 下一步（按课程阶段规划）
1. 阶段二：问卷发放（问卷 v0.5 已在课程文件夹）+ 23 部讲座全量纠错率对照实验（扩 run_demo 的 term_hits 口径到全片）
2. 阶段三：解说面板 UI（Gradio mini 窗口）+ 真·实时输入（麦克风/系统声音，借鉴 stream-translator 采集层思路）
3. 工程优化：ASR/LLM 流水线重叠压延迟；词汇块按块选词降 token；LLM 慢请求超时重试
4. 复盘模式：讲座结束回流全文离线纠错出干净笔记

## 关键事实
- ct2 CUDA 可用（turbo 2.3GB 显存）
- GLM key（config.json，gitignored）
- 大陆网络：B 站 yt-dlp 直连 + --download-sections 可用；HuggingFace 必须 local_files_only（模型已缓存）
- 上次 429 持续的真相 = air 模型被收回免费资格，不是限流窗口（解除了对 key 的误判）
