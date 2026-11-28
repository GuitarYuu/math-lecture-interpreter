# -*- coding: utf-8 -*-
"""preprocess_link.py 特化补丁：系列自动识别 + 本地整场音频快速切割 + 热词回退合成。

运行后 preprocess_link.py 获得：
- detect/resolve：BV 在 iwoat_manifest.json 中 → 精确系列与讲次；新链接 → 标题关键词；
  均未命中 → general（热词从标题由 GLM 现场生成，即冷启动杠杆）。
- 本地整场音频直切：media/full/<BV>.wav 存在时用 ffmpeg 精确切割（绕开 yt-dlp
  --download-sections 对 B 站 DASH 静默失效的坑），不重复下载。
- series_prompt_fallback：无提示词文件的系列（如 equivariant）从术语表 EN 侧合成。
"""
import io
import ast

p = 'preprocess_link.py'
src = io.open(p, encoding='utf-8').read()

# 1) 头部：注入检测/合成函数（放在 download_audio 定义之前）
helper = '''MANIFEST = os.path.join(ROOT, "assets", "iwoat_manifest.json")


def detect_series(url):
    """返回 (series, lect_label)：manifest 精确命中 > 标题关键词 > general。"""
    m = re.search(r"BV[0-9A-Za-z]{8,10}", url or "")
    if m:
        try:
            man = json.load(open(MANIFEST, encoding="utf-8"))
            for item in man["items"]:
                if item["bv"] == m.group(0):
                    return item["series"], item["lect"] + "「" + item["title"] + "」"
        except Exception:
            pass
    return None, None


def title_series(title):
    t = (title or "").lower()
    if "chromatic" in t or "色层" in t:
        return "chromatic"
    if "categor" in t or "范畴" in t or "infinity" in t:
        return "infcat"
    if "equivariant" in t or "等变" in t:
        return "equivariant"
    return None


def get_title(url):
    try:
        r = subprocess.run(["yt-dlp", "--print", "title", "--no-download", url],
                           capture_output=True, text=True, timeout=90)
        return (r.stdout or "").strip().splitlines()[-1] if r.stdout.strip() else ""
    except Exception:
        return ""


def synth_prompt_from_glossary(series, topic):
    """无现成提示词文件的系列：从术语表 EN 侧合成热词提示词（冷启动垫底层）。"""
    path = os.path.join(ROOT, "assets", "glossary", "00_equivariant_homotopy.json") \\
        if series == "equivariant" else None
    terms = []
    if path and os.path.exists(path):
        d = json.load(open(path, encoding="utf-8"))
        terms = [en for en, _cn in d.get("terms", [])][:45]
    head = "A graduate mathematics lecture"
    if topic:
        head += " on " + topic
    return head + ". Technical terms: " + ", ".join(terms) + "." if terms else head + "."


'''
anchor = "def download_audio("
assert anchor in src
src = src.replace(anchor, helper + "\n" + anchor, 1)

# 2) main()：BV 命中本地整场 → 直切；否则按原下载流程
old_dl = "    download_audio(args.url, wav, args.download_sections)"
new_dl = '''    bv_m = re.search(r"BV[0-9A-Za-z]{8,10}", args.url or "")
    local_full = os.path.join(ROOT, "media", "full", bv_m.group(0) + ".wav") if bv_m else None
    need_len = args.blocks * 40.0
    if local_full and os.path.exists(local_full):
        print(f"[local] 整场音频已存在，ffmpeg 精确切割 {args.offset:.0f}s +{need_len:.0f}s", flush=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(args.offset),
                        "-t", str(need_len), "-i", local_full,
                        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav], check=True)
    else:
        download_audio(args.url, wav, args.download_sections)'''
assert old_dl in src
src = src.replace(old_dl, new_dl, 1)

# 3) 转写后时间轴归一化：本地切割模式下 VAD 时间已是相对值；下载模式按需减 offset。
#    统一策略：切割起点记为 cut0，demo 时间轴 = 绝对时间 - cut0。
old_trans = "    segs = transcribe(wav, args.model, prompt)"
new_trans = '''    segs = transcribe(wav, args.model, prompt)
    cut0 = args.offset if (local_full and os.path.exists(local_full)) else 0.0'''
assert old_trans in src
src = src.replace(old_trans, new_trans, 1)

# 4) 组块过滤与展示时间使用 cut0
old_blk = '''    blocks, cur = [], []
    for s in segs:
        if s["end"] <= args.offset or s["start"] < args.offset:
            continue'''
new_blk = '''    blocks, cur = [], []
    for s in segs:
        if s["end"] <= 0 or s["start"] < 0:
            continue'''
assert old_blk in src
src = src.replace(old_blk, new_blk, 1)
src = src.replace('round(s["start"] - args.offset, 2)', 'round(s["start"], 2)')
src = src.replace('round(s["end"] - args.offset, 2)', 'round(s["end"], 2)')
src = src.replace('round(t_start - args.offset, 2)', 'round(t_start, 2)')
src = src.replace('round(t_end - args.offset, 2)', 'round(t_end, 2)')
src = src.replace('round(t_end - args.offset + 1.0, 2)', 'round(t_end + 1.0, 2)')

# 5) meta 增加系列/讲次；解说热词系列跟随检测结果
src = src.replace('prompt = open(prompt_path, encoding="utf-8").read().strip()[:480]',
                  'prompt = open(prompt_path, encoding="utf-8").read().strip()[:480]')

# meta 行
src = src.replace('"meta": {"url": args.url, "series": args.series}',
                  '"meta": {"url": args.url, "series": args.series, "lect": lect_label}')

# 6) main() 里做检测并设置 args.series / lect_label（在 wav 定义前）
old_main = "    cfg = load()\n    glm = GLM(cfg[\"api\"])"
new_main = '''    cfg = load()
    glm = GLM(cfg["api"])
    series_det, lect_label = detect_series(args.url)
    if series_det and series_det != args.series:
        print(f"[detect] manifest 命中：系列 {series_det}（覆盖 CLI --series {args.series}）", flush=True)
        args.series = series_det
    elif not series_det:
        title = get_title(args.url)
        series_det = title_series(title)
        if series_det:
            print(f"[detect] 标题关键词判定系列：{series_det}（{title[:40]}）", flush=True)
            args.series = series_det
        else:
            series_det = "general"
            lect_label = "新主题讲座"
    if not lect_label:
        lect_label = args.series'''
assert old_main in src
src = src.replace(old_main, new_main, 1)

# 7) wav/prompt 定义顺序调整：检测在 prompt 选择前完成
#    prompt 选择当前为固定 chromatic 文件；改为按 args.series，缺失则合成
old_prompt = '''    prompt_path = os.path.join(ROOT, "assets", "prompts", f"{args.series}_asr.txt")
    prompt = open(prompt_path, encoding="utf-8").read().strip()[:480]'''
new_prompt = '''    prompt_path = os.path.join(ROOT, "assets", "prompts", f"{args.series}_asr.txt")
    if os.path.exists(prompt_path):
        prompt = open(prompt_path, encoding="utf-8").read().strip()[:480]
    else:
        prompt = synth_prompt_from_glossary(args.series, lect_label)
        print(f"[detect] 无现成提示词文件，已从术语表合成（{len(prompt)} 字符）", flush=True)'''
assert old_prompt in src
src = src.replace(old_prompt, new_prompt, 1)

ast.parse(src)
io.open(p, 'w', encoding='utf-8').write(src)
print('preprocess_link.py specialization patched + syntax OK')
