// 译席·答辩 PPT 生成器 —— 黑板绿×粉笔琥珀，oversized-number 母题
const pptxgen = require("pptxgenjs");

const W = 13.33, H = 7.5, M = 0.6;
const BG_DARK = "17332A";   // 黑板绿（封面/结尾）
const PRIMARY = "1E4D3B";   // 板绿
const PRIMARY_L = "2E6B52"; // 浅板绿
const ACCENT = "E8A93B";    // 粉笔琥珀（大元素）
const ACCENT_D = "C98A1E";  // 深琥珀（白底小字，投影对比度）
const BG = "FFFFFF";
const TEXT = "1A2E26";
const MUTED = "6F8179";
const FONT = "Microsoft YaHei";

const p = new pptxgen();
p.layout = "LAYOUT_WIDE";
p.author = "译席团队";
p.title = "译席——实时数学讲座解释器";

const shadow = () => ({ type: "outer", color: "1A2E26", blur: 7, offset: 2, angle: 45, opacity: 0.18 });
const bu = () => ({ code: "25B8", indent: 12 });

// 页眉小标（内容页统一）
function header(s, kicker, title) {
  s.addText(kicker, { x: M, y: 0.42, w: 9, h: 0.34, fontFace: FONT, fontSize: 13, color: ACCENT_D, bold: true, charSpacing: 3, margin: 0 });
  s.addText(title, { x: M, y: 0.74, w: 11.5, h: 0.72, fontFace: FONT, fontSize: 30, color: TEXT, bold: true, margin: 0 });
}

/* ---------- 1 封面 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG_DARK };
  // 粉笔感装饰：公式水印（低调，右下）
  s.addText("π₁(S¹)≅ℤ    Ext_{MU*MU}^{*,*}(MU*X, MU*X)    L_K(n)S", {
    x: M, y: 6.55, w: W - 2 * M, h: 0.5, fontFace: "Cambria Math", fontSize: 14, color: "3D5F4F", align: "right", margin: 0,
  });
  s.addText("创新创业导论 · 团队项目答辩", { x: M, y: 1.5, w: 8, h: 0.4, fontFace: FONT, fontSize: 15, color: "9DB8AA", charSpacing: 2, margin: 0 });
  s.addText("译席", { x: M, y: 2.05, w: 4.2, h: 1.7, fontFace: FONT, fontSize: 88, color: "FFFFFF", bold: true, margin: 0 });
  s.addText("实时数学讲座解释器", { x: M, y: 3.85, w: 9, h: 0.75, fontFace: FONT, fontSize: 34, color: ACCENT, bold: true, margin: 0 });
  s.addText("给每一场数学讲座，配一个听得懂的译员席", { x: M, y: 4.75, w: 9, h: 0.5, fontFace: FONT, fontSize: 18, color: "C9D8D0", margin: 0 });
  s.addText("团队：袁一凡（管线与术语工程） · 队员待补    2026-11", { x: M, y: 5.9, w: 9, h: 0.4, fontFace: FONT, fontSize: 13, color: "7E968B", margin: 0 });
})();

/* ---------- 2 问题 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "01 · 问题", "英文数学讲座，听众卡在两堵墙上");
  // 左：两痛点
  const pains = [
    ["术语听错", "低年级 / 跨方向听众 / 留学生听不出术语，\n通用转写工具错得离谱且无人纠正"],
    ["缺背景解释", "一句定义跟丢，后半场报废；\n转写给了文字，却给不了理解"],
  ];
  pains.forEach((it, i) => {
    s.addText([
      { text: it[0], options: { fontSize: 22, bold: true, color: PRIMARY, breakLine: true } },
      { text: it[1], options: { fontSize: 15, color: MUTED } },
    ], { x: M, y: 1.85 + i * 1.55, w: 4.7, h: 1.4, fontFace: FONT, margin: 0, paraSpaceAfter: 6, valign: "top" });
  });
  s.addText("讲座一半信息在黑板上、一半在术语里——这正是通用工具的盲区。", {
    x: M, y: 5.15, w: 4.9, h: 1.0, fontFace: FONT, fontSize: 15, color: TEXT, italic: true, margin: 0,
  });
  // 右：三个真实误听对照（焦点区）
  s.addText("真实误听 · 我们在这 25 讲里亲手修过的", { x: 6.0, y: 1.8, w: 6.7, h: 0.4, fontFace: FONT, fontSize: 14, color: MUTED, margin: 0 });
  const mis = [
    ["“laser ring”", "Lazard 环"],
    ["“atom sp sequence”", "Adams 谱序列"],
    ["“looping tape theorem”", "Lubin–Tate 定理"],
  ];
  mis.forEach((m, i) => {
    const y = 2.3 + i * 1.35;
    s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: 6.0, y, w: 6.75, h: 1.12, rectRadius: 0.07, fill: { color: "F2F6F4" }, line: { color: "DEE8E2", width: 0.75 }, shadow: shadow() });
    s.addText(m[0], { x: 6.35, y: y + 0.13, w: 3.1, h: 0.86, fontFace: "Cambria", fontSize: 17, color: "9A3B3B", margin: 0, valign: "middle" });
    s.addText("→", { x: 9.42, y: y + 0.13, w: 0.5, h: 0.86, fontFace: FONT, fontSize: 20, color: MUTED, margin: 0, valign: "middle", align: "center" });
    s.addText(m[1], { x: 9.95, y: y + 0.13, w: 2.7, h: 0.86, fontFace: FONT, fontSize: 17, bold: true, color: PRIMARY, margin: 0, valign: "middle" });
  });
})();

/* ---------- 3 实证必要性 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "02 · 必要性", "痛点不是问卷想象的，是亲手攒出来的");
  const stats = [
    ["25", "讲英文数学讲座\n（IWoAT 2022，团队处理过的全部）"],
    ["≈2000", "处人工修订\n误听 · 误译 · 字幕错位"],
    ["60", "处 / 讲（中位数）\n最多的一讲 220 处"],
  ];
  stats.forEach((st, i) => {
    const x = M + i * 4.15;
    s.addText(st[0], { x, y: 2.1, w: 3.8, h: 1.55, fontFace: FONT, fontSize: 72, bold: true, color: i === 1 ? ACCENT : PRIMARY, margin: 0 });
    s.addText(st[1], { x, y: 3.75, w: 3.7, h: 0.9, fontFace: FONT, fontSize: 15, color: MUTED, margin: 0, lineSpacingMultiple: 1.15 });
  });
  s.addShape(p.shapes.LINE, { x: M, y: 5.05, w: W - 2 * M, h: 0, line: { color: "DEE8E2", width: 1 } });
  s.addText([
    { text: "离线能靠人工修好；我们没找到做这件事的实时工具。", options: { bold: true, color: TEXT, breakLine: true } },
    { text: "现有实时转写不面向数学做纠错与解释；人工同传贵且稀缺——这是空档。", options: { color: MUTED } },
  ], { x: M, y: 5.35, w: 11.9, h: 1.2, fontFace: FONT, fontSize: 18, margin: 0, paraSpaceAfter: 6 });
})();

/* ---------- 4 产品形态 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "03 · 产品", "三层输出 + 一个闭环");
  const steps = [
    ["实时双语字幕", "块末后约 6–14 秒", "术语感知识别\n+ 逐句纠错 + 中译"],
    ["延迟解说", "按段生成", "按听者水平四档\n“这段在讲什么、为什么”"],
    ["按需展开", "随时点", "点任意一句字幕\n展开定义 / 例子 / 追问"],
    ["复盘笔记 · 规划", "讲座后", "回流离线管线\n产出干净双语笔记"],
  ];
  const bw = 2.78, gap = 0.24, y0 = 2.0, bh = 2.6;
  steps.forEach((st, i) => {
    const x = M + i * (bw + gap);
    s.addShape(p.shapes.ROUNDED_RECTANGLE, { x, y: y0, w: bw, h: bh, rectRadius: 0.08, fill: { color: i === 3 ? "F8F1E2" : "F2F6F4" }, line: { color: i === 3 ? ACCENT : "DEE8E2", width: 1 }, shadow: shadow() });
    s.addText(String(i + 1), { x: x + 0.22, y: y0 + 0.18, w: 0.8, h: 0.62, fontFace: FONT, fontSize: 30, bold: true, color: ACCENT, margin: 0 });
    s.addText(st[0], { x: x + 0.22, y: y0 + 0.82, w: bw - 0.44, h: 0.45, fontFace: FONT, fontSize: 17, bold: true, color: PRIMARY, margin: 0 });
    s.addText(st[1], { x: x + 0.22, y: y0 + 1.26, w: bw - 0.44, h: 0.36, fontFace: FONT, fontSize: 13, color: ACCENT_D, bold: true, margin: 0 });
    s.addText(st[2], { x: x + 0.22, y: y0 + 1.66, w: bw - 0.44, h: 0.85, fontFace: FONT, fontSize: 12.5, color: MUTED, margin: 0, lineSpacingMultiple: 1.15 });
    if (i < 3) s.addText("→", { x: x + bw - 0.06, y: y0 + bh / 2 - 0.3, w: 0.4, h: 0.6, fontFace: FONT, fontSize: 18, color: MUTED, margin: 0, align: "center", valign: "middle" });
  });
  s.addText("现状：数学层已做出原型（字幕按离线音频实时流处理，解说面板为缓存回放）；成果一的实时采集管线已跑通（字幕 2–5 秒），两者的现场对接待做。", { x: M, y: 5.15, w: 11.9, h: 0.5, fontFace: FONT, fontSize: 14, color: TEXT, margin: 0 });
  s.addText("弱网降级（规划）：本地识别 + 规则纠错保底出英文字幕", { x: M, y: 5.7, w: 11.9, h: 0.4, fontFace: FONT, fontSize: 13, color: MUTED, margin: 0 });
})();

/* ---------- 5 Demo 截图 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "04 · 演示", "解说面板原型 · 回放真实讲座的处理结果");
  // 截图按 1280x720 比例
  const iw = 8.35, ih = iw * (720 / 1280);
  s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: M, y: 1.95, w: iw + 0.16, h: ih + 0.16, rectRadius: 0.06, fill: { color: "E7EEE9" }, line: { color: "DEE8E2", width: 1 }, shadow: shadow() });
  s.addImage({ path: "D:/math-lecture-interpreter/results/panel_screenshot.png", x: M + 0.08, y: 2.03, w: iw, h: ih });
  const feats = [
    ["四档听者画像", "低年级 / 高年级 /\n研究生 / 同行"],
    ["点句即问", "点任意字幕行，\n围绕该句展开解说"],
    ["自由追问", "“为什么平坦模\n条件太苛刻？”"],
  ];
  feats.forEach((f, i) => {
    s.addText([
      { text: f[0], options: { fontSize: 15.5, bold: true, color: PRIMARY, breakLine: true } },
      { text: f[1], options: { fontSize: 12.5, color: MUTED } },
    ], { x: 9.45, y: 2.15 + i * 1.28, w: 3.3, h: 1.2, fontFace: FONT, margin: 0, paraSpaceAfter: 4, valign: "top" });
  });
  s.addText("素材：IWoAT 2022 色层同伦论第 8 讲 210 秒切片（人工修订最多的一讲）· 回放的是管线处理后的缓存，非现场拾音", { x: M, y: 6.75, w: 11.9, h: 0.35, fontFace: FONT, fontSize: 12, color: MUTED, margin: 0 });
})();

/* ---------- 6 技术架构 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "05 · 技术", "在通用实时字幕基线上的两级提升");
  const nodes = [
    ["讲座音频", "B 站 / 麦克风\n实时流", "E9F0EC"],
    ["语音识别", "Whisper turbo\nGPU 本地 ×0.057 实时", "E9F0EC"],
    ["规则纠错", "106 条误听规则\n历史校对积累", "F8F1E2"],
    ["LLM 纠错+翻译", "GLM 上下文推理\n术语感知中译", "F8F1E2"],
    ["三层输出", "字幕 / 解说 / 追问", "E9F0EC"],
  ];
  const bw = 2.28, bh = 1.5, gap = 0.32, y0 = 2.15;
  nodes.forEach((n, i) => {
    const x = M + i * (bw + gap);
    s.addShape(p.shapes.ROUNDED_RECTANGLE, { x, y: y0, w: bw, h: bh, rectRadius: 0.07, fill: { color: n[2] }, line: { color: n[2] === "F8F1E2" ? ACCENT : "DEE8E2", width: 1 }, shadow: shadow() });
    s.addText(n[0], { x: x + 0.16, y: y0 + 0.16, w: bw - 0.32, h: 0.42, fontFace: FONT, fontSize: 15, bold: true, color: PRIMARY, margin: 0 });
    s.addText(n[1], { x: x + 0.16, y: y0 + 0.62, w: bw - 0.32, h: 0.8, fontFace: FONT, fontSize: 11.5, color: MUTED, margin: 0, lineSpacingMultiple: 1.1 });
    if (i < 4) s.addText("→", { x: x + bw - 0.03, y: y0 + bh / 2 - 0.28, w: 0.4, h: 0.56, fontFace: FONT, fontSize: 17, color: MUTED, align: "center", valign: "middle", margin: 0 });
  });
  s.addText([
    { text: "Level 0 行业基线", options: { fontSize: 12.5, bold: true, color: MUTED } },
    { text: "：YouTube / 讯飞级通用实时字幕——无数学纠错、无解释（据公开功能）", options: { fontSize: 12.5, color: MUTED } },
  ], { x: M, y: 3.82, w: 11.5, h: 0.32, fontFace: FONT, margin: 0 });
  s.addText([
    { text: "绿色底座 = 成果一：实时管线", options: { fontSize: 12.5, bold: true, color: PRIMARY_L } },
    { text: "（双模式采集+置顶双语字幕窗，字幕 2–5 秒出，已跑通）　", options: { fontSize: 12.5, color: MUTED } },
    { text: "琥珀 = 成果二：数学纠错与解释层", options: { fontSize: 12.5, bold: true, color: ACCENT_D } },
  ], { x: M, y: 4.14, w: 11.5, h: 0.32, fontFace: FONT, margin: 0 });
  // 底部：解说层旁路
  s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: M, y: 4.58, w: W - 2 * M, h: 1.78, rectRadius: 0.08, fill: { color: "F2F6F4" }, line: { color: "DEE8E2", width: 0.75 } });
  s.addText("解释层（并行旁路，成果二的组成）", { x: M + 0.3, y: 4.76, w: 4.5, h: 0.4, fontFace: FONT, fontSize: 15, bold: true, color: PRIMARY, margin: 0 });
  s.addText([
    { text: "滚动上下文窗口 + 讲座进展摘要，解说能“呼应刚才讲过的内容”", options: { bullet: bu(), breakLine: true } },
    { text: "听者画像四档：同一句原文，按背景生成不同深度的解释", options: { bullet: bu(), breakLine: true } },
    { text: "识别与规则纠错在本地运行；LLM 纠错与翻译调用云端 API（当前用免费档）", options: { bullet: bu() } },
  ], { x: M + 0.3, y: 5.2, w: 11.4, h: 1.05, fontFace: FONT, fontSize: 13.5, color: TEXT, margin: 0, paraSpaceAfter: 5 });
})();

/* ---------- 7 实验·热词证伪 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "06 · 实验 Ⅰ", "25 讲全量：热词提示没有带来改善");
  s.addChart(p.charts.BAR, [
    { name: "裸 ASR", labels: ["turbo 全量 25 讲", "large-v3 抽讲 ×5"], values: [222, 28] },
    { name: "+ 系列热词", labels: ["turbo 全量 25 讲", "large-v3 抽讲 ×5"], values: [227, 32] },
  ], {
    x: M, y: 1.9, w: 6.6, h: 4.3, barDir: "col", barGrouping: "clustered",
    chartColors: [PRIMARY_L, ACCENT], chartArea: { fill: { color: "FFFFFF" } },
    catAxisLabelColor: MUTED, valAxisLabelColor: MUTED, catAxisLabelFontSize: 11, valAxisLabelFontSize: 10,
    valGridLine: { color: "E4EBE7", size: 0.5 }, catGridLine: { style: "none" },
    showValue: true, dataLabelPosition: "outEnd", dataLabelColor: TEXT, dataLabelFontSize: 11,
    showLegend: true, legendPos: "b", legendColor: MUTED, legendFontSize: 11,
    valAxisTitle: "已知误听残留（处）", showValAxisTitle: true, valAxisTitleColor: MUTED, valAxisTitleFontSize: 11,
  });
  s.addText([
    { text: "负结果，双模型验证", options: { fontSize: 19, bold: true, color: TEXT, breakLine: true } },
    { text: "系列定制热词（initial_prompt）没有减少已知误听：turbo 全量 222→227，large-v3 抽 5 讲 28→32。", options: { fontSize: 14.5, color: MUTED, breakLine: true } },
    { text: "", options: { fontSize: 8, breakLine: true } },
    { text: "讲者口音导致的音学混淆（“archihisible”→Atiyah–Hirzebruch）不是解码先验能拉回来的。", options: { fontSize: 14.5, color: MUTED, breakLine: true } },
    { text: "", options: { fontSize: 8, breakLine: true } },
    { text: "常见的热词提示在这批讲座上没有减少已知误听——已知误听是被纠错层修掉的（下页）。", options: { fontSize: 14.5, bold: true, color: PRIMARY } },
  ], { x: 7.6, y: 2.15, w: 5.1, h: 4.0, fontFace: FONT, margin: 0, paraSpaceAfter: 4, valign: "top" });
  s.addText("语料：团队处理过的 IWoAT 2022 全部 25 讲（22.3 小时 / 138,510 词）· 计数口径：106 条已知误听模式的残留数 · 数据见仓库 full_eval_report.md", { x: M, y: 6.55, w: 12.1, h: 0.35, fontFace: FONT, fontSize: 11.5, color: MUTED, margin: 0 });
})();

/* ---------- 8 实验·纠错全清 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "07 · 实验 Ⅱ", "纠错层：同批回放下已知误听清零");
  s.addChart(p.charts.BAR, [{
    name: "已知误听（处）", labels: ["识别原文", "+ 106 条规则", "+ LLM 兜底"], values: [10, 0, 0],
  }], {
    x: M, y: 1.95, w: 5.9, h: 4.2, barDir: "col", varyColors: true,
    chartColors: ["9A3B3B", PRIMARY_L, ACCENT], chartArea: { fill: { color: "FFFFFF" } },
    catAxisLabelColor: MUTED, valAxisLabelColor: MUTED, catAxisLabelFontSize: 12,
    valGridLine: { color: "E4EBE7", size: 0.5 }, catGridLine: { style: "none" },
    showValue: true, dataLabelPosition: "outEnd", dataLabelColor: TEXT, dataLabelFontSize: 13,
    showLegend: false, valAxisMaxVal: 12,
  });
  s.addText("真实修复实例（25 讲抽样）", { x: 7.0, y: 2.0, w: 5.6, h: 0.4, fontFace: FONT, fontSize: 15, bold: true, color: PRIMARY, margin: 0 });
  const fixes = [
    ["“Iowa 2022 summer school”", "IWoAT 2022 暑期学校"],
    ["“neoprotence theorem”", "nilpotence theorem 幂零定理"],
    ["“Bomber spectrum”", "Balmer spectrum"],
  ];
  fixes.forEach((f, i) => {
    const y = 2.55 + i * 1.06;
    s.addText([
      { text: f[0], options: { fontFace: "Cambria", fontSize: 14, color: "9A3B3B", breakLine: true } },
      { text: "→  " + f[1], options: { fontSize: 14.5, bold: true, color: PRIMARY } },
    ], { x: 7.0, y, w: 5.6, h: 0.95, margin: 0, paraSpaceAfter: 2, valign: "top" });
    if (i < 2) s.addShape(p.shapes.LINE, { x: 7.0, y: y + 0.98, w: 5.4, h: 0, line: { color: "E4EBE7", width: 0.75 } });
  });
  s.addText("机制：新的误听变体经人工确认后写入规则库，下次自动修复（确认界面待做，现由人工维护规则文件）。", { x: 7.0, y: 5.75, w: 5.7, h: 0.95, fontFace: FONT, fontSize: 13, color: TEXT, italic: true, margin: 0, lineSpacingMultiple: 1.15 });
  s.addText("抽样：25 讲 × 每讲 2 块（规则提炼自同批校对记录）。留出实验：去掉本讲自有规则后，其余讲次的规则仍修复 28.8% 实例；43.6% 的规则命中发生在来源讲之外", { x: M, y: 6.55, w: 12.1, h: 0.5, fontFace: FONT, fontSize: 11.5, color: MUTED, margin: 0 });
})();

/* ---------- 9 壁垒 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "08 · 壁垒", "LLM 是引擎，我们造的是车");
  s.addText("106", { x: M, y: 2.0, w: 4.6, h: 1.6, fontFace: FONT, fontSize: 84, bold: true, color: ACCENT, margin: 0 });
  s.addText("条误听修正规则，从约 2000 处人工修订中提炼——其中约 100 条来自这 25 讲的校对记录。", { x: M, y: 3.7, w: 4.5, h: 1.1, fontFace: FONT, fontSize: 15, color: TEXT, margin: 0, lineSpacingMultiple: 1.2 });
  s.addText("据公开功能判断，通用转写产品没有为数学场景维护这样一套规则（竞品未实测）。", { x: M, y: 5.0, w: 4.5, h: 0.9, fontFace: FONT, fontSize: 14, color: MUTED, italic: true, margin: 0, lineSpacingMultiple: 1.2 });
  // 右：飞轮（四节点循环）
  const cx = 9.3, cy = 3.9, r = 1.62;
  const wheel = [["每场使用", cx, cy - r], ["新误听变体", cx + r, cy], ["人工确认入库", cx, cy + r], ["规则库 +1", cx - r, cy]];
  wheel.forEach(([t, x, y]) => {
    s.addShape(p.shapes.OVAL, { x: x - 0.78, y: y - 0.36, w: 1.56, h: 0.72, fill: { color: "F2F6F4" }, line: { color: PRIMARY_L, width: 1 }, shadow: shadow() });
    s.addText(t, { x: x - 0.74, y: y - 0.32, w: 1.48, h: 0.64, fontFace: FONT, fontSize: 12, bold: true, color: PRIMARY, align: "center", valign: "middle", margin: 0 });
  });
  const arcs = [
    // clockwise wheel segments, endpoints hugging the node diagonals; arrowhead lands on the target node
    [9.85, 2.73, {}],                                   // 每场使用 -> 新误听变体 (down-right)
    [9.85, 4.35, { flipH: true }],                      // 新误听变体 -> 10秒人工确认 (down-left)
    [8.23, 4.35, { flipH: true, flipV: true }],         // 10秒人工确认 -> 规则库+1 (up-left)
    [8.23, 2.73, { flipV: true }],                      // 规则库+1 -> 每场使用 (up-right)
  ];
  arcs.forEach(([x, y, f]) => s.addShape(p.shapes.LINE, { x, y, w: 0.52, h: 0.72, line: { color: ACCENT, width: 2.2, endArrowType: "triangle" }, ...f }));
  s.addText("术语资产飞轮（示意）", { x: cx - 1.2, y: cy - 0.3, w: 2.4, h: 0.6, fontFace: FONT, fontSize: 13, bold: true, color: ACCENT_D, align: "center", valign: "middle", margin: 0 });
})();

/* ---------- 10 商业模式 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "09 · 商业", "B 端按场次订阅，C 端 freemium");
  const rows = [
    [["", "通用转写", "人工同传", "译席（本产品）"]][0].map(t => ({ text: t, options: { fill: { color: PRIMARY }, color: "FFFFFF", bold: true, fontSize: 13.5 } })),
    ...[
      ["数学术语准确率", "低（无数学纠错层，未实测）", "高", "高：规则 + LLM 纠错（同批回放验证）"],
      ["内容解释", "无", "偶有", "有，按听者水平四档"],
      ["成本 / 场", "低", "数千元（行情估计）", "低（API 按量，待实测）"],
      ["可获得性", "高", "低", "高"],
    ].map(r => r.map((c, j) => ({ text: c, options: { fontSize: 12.5, color: j === 0 ? TEXT : MUTED, bold: j === 0, fill: { color: j === 3 ? "F8F1E2" : "FFFFFF" } } }))),
  ];
  s.addTable(rows, {
    x: M, y: 1.95, w: 12.1, colW: [2.5, 2.9, 2.7, 4.0], rowH: 0.62,
    border: { pt: 0.75, color: "DEE8E2" }, fontFace: FONT, valign: "middle", margin: 0.08,
  });
  s.addText([
    { text: "目标客户：高校国际处、暑期学校、学术会议主办方（决策链短、痛点尖锐、一场次决策）", options: { bullet: bu(), breakLine: true } },
    { text: "定价锚点：人工同传报价（行情估计，待核实）——译席按场次订阅（拟 300–800 元/场，待访谈校准）", options: { bullet: bu(), breakLine: true } },
    { text: "C 端：实时字幕免费获客，解说订阅（拟 15–25 元/月，待问卷验证）", options: { bullet: bu() } },
  ], { x: M, y: 5.35, w: 12.0, h: 1.5, fontFace: FONT, fontSize: 14.5, color: TEXT, margin: 0, paraSpaceAfter: 8 });
})();

/* ---------- 11 进度 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG };
  header(s, "10 · 进度", "技术侧已做完，调研与答辩材料在途");
  const ph = [
    ["阶段一", "实时管线（成果一）", "开源基线上完成双模式采集 + 置顶双语字幕窗，字幕 2–5 秒", "已完成"],
    ["阶段一", "数学层原型（成果二）", "106 规则 + LLM 纠错 + 四档解说；离线流式验证，现场对接待做", "已完成"],
    ["阶段二", "25 讲对照实验", "热词未见改善；纠错层同批回放清零；留出法：迁移 28.8% 实例 / 43.6% 命中", "已完成"],
    ["阶段二", "必要性问卷 + 真人听测", "问卷待发放；听测工具包就绪（6–10 名高年级学生，3×3 拉丁方）", "进行中"],
    ["阶段三", "解说面板原型", "画像切换 / 点句展开 / 提问（缓存回放驱动）", "已完成"],
    ["阶段四", "项目书 + 答辩", "项目书与 PPT 初稿已出；讲稿、预录视频待做", "进行中"],
  ];
  ph.forEach((it, i) => {
    const y = 1.8 + i * 0.8;
    s.addText(it[0], { x: M, y: y + 0.06, w: 1.3, h: 0.5, fontFace: FONT, fontSize: 14, bold: true, color: ACCENT_D, margin: 0 });
    s.addText(it[1], { x: 2.1, y, w: 3.1, h: 0.6, fontFace: FONT, fontSize: 16, bold: true, color: TEXT, margin: 0, valign: "middle" });
    s.addText(it[2], { x: 5.35, y, w: 5.6, h: 0.6, fontFace: FONT, fontSize: 13, color: MUTED, margin: 0, valign: "middle" });
    const done = it[3] === "已完成";
    s.addShape(p.shapes.ROUNDED_RECTANGLE, { x: 11.25, y: y + 0.08, w: 1.45, h: 0.44, rectRadius: 0.22, fill: { color: done ? PRIMARY : "F8F1E2" }, line: { color: done ? PRIMARY : ACCENT, width: 1 } });
    s.addText(it[3], { x: 11.25, y: y + 0.08, w: 1.45, h: 0.44, fontFace: FONT, fontSize: 12, bold: true, color: done ? "FFFFFF" : "B07A1F", align: "center", valign: "middle", margin: 0 });
    if (i < ph.length - 1) s.addShape(p.shapes.LINE, { x: M, y: y + 0.72, w: W - 2 * M, h: 0, line: { color: "E4EBE7", width: 0.75 } });
  });
  s.addText("还需补齐：问卷数据 · 现场拾音 · 讲稿与预录视频 · 队员分工与财务数字 · 竞品实测", { x: M, y: 6.55, w: 12.0, h: 0.45, fontFace: FONT, fontSize: 14, color: TEXT, margin: 0 });
})();

/* ---------- 12 结尾 ---------- */
(() => {
  const s = p.addSlide();
  s.background = { color: BG_DARK };
  s.addText("π_* MU ≅ L    ·    给每一场数学讲座，配一个听得懂的译员席", {
    x: M, y: 5.9, w: W - 2 * M, h: 0.5, fontFace: "Cambria Math", fontSize: 15, color: "3D5F4F", align: "center", margin: 0,
  });
  s.addText("谢谢 · 欢迎提问", { x: 1.5, y: 2.6, w: 10.33, h: 1.1, fontFace: FONT, fontSize: 46, bold: true, color: "FFFFFF", align: "center", margin: 0 });
  s.addText("可现场演示解说面板（回放）· 预录视频待录", { x: 1.5, y: 3.9, w: 10.33, h: 0.5, fontFace: FONT, fontSize: 17, color: "C9D8D0", align: "center", margin: 0 });
  s.addText("译席 · 创新创业导论团队项目 · 2026-11", { x: 1.5, y: 4.6, w: 10.33, h: 0.4, fontFace: FONT, fontSize: 13, color: "7E968B", align: "center", margin: 0 });
})();

const OUT = "C:/Users/25448/.zcode/workspace/default/实时数学讲座解释器/译席答辩PPT_v0.5.pptx";
p.writeFile({ fileName: OUT })
  .then(() => console.log("written " + OUT))
  .catch(() => p.writeFile({ fileName: OUT.replace("v0.5", "v0.6") }).then(f => console.log("original locked, written " + f)));
