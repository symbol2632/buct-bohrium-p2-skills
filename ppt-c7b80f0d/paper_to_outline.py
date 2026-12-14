# -*- coding: utf-8 -*-
"""
结构抽取师（定稿版）：论文笔记 Markdown → Marp 组会汇报大纲（讲稿引用本页实际要点 + 配图建议 + 讲时估算）
  默认          与毛坯 v1 一致：python paper_to_outline.py <论文笔记.md> [--minutes 10] [--rate 200] [--out slides.md]
  --review      生成后自动做五维自检（并入自毛坯 v2「评审视角自检」），输出体检表、总分与修改清单
  --review-only <大纲.md>   只体检一份已有 Marp 大纲，不生成
  降级路径      笔记没有规范 ## 章节 时，按关键词把要点分桶并明确警告，请人工复核
纯标准库实现。输出 Marp 文本，不产出 .pptx。示例数据为模拟数据。
"""
import argparse, os, re, sys

DATA_RE = re.compile(r"\d+(\.\d+)?\s*(%|mAh/g|mAh|mAh·g⁻¹|mV|mA|°C|min|h|mmol|V\b)")
MEAS_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mAh/g|mV|mA|°C|min|h|V\b)")
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mAh/g|mAh|mV|mA|°C|min|h|wt%|mg|mmol|V\b)")
SECTION_ALIASES = {
    "背景": ("背景", "引言", "研究现状", "动机"),
    "方法": ("方法", "实验", "合成", "制备", "计算"),
    "结果": ("结果", "讨论", "性能", "表征结果"),
    "结论": ("结论", "总结", "展望"),
}
FIG_HINTS = [
    (("循环", "保持率", "衰减"), "循环容量衰减曲线"),
    (("倍率",), "倍率性能柱状图"),
    (("循环伏安", "cv"), "CV 曲线"),
    (("eis", "阻抗"), "Nyquist 图"),
    (("xrd",), "XRD 谱图"),
    (("sem", "tem", "电镜", "形貌"), "SEM/TEM 照片"),
    (("xps",), "XPS 分峰图"),
]
FIG_BY_PAGE = {
    "背景": "研究现状对比图 / 机理示意图",
    "方法": "合成路线流程图 / 实验装置照片",
    "结论": "与背景呼应的机理总结图（可选）",
    "封面": "组徽或论文首页缩略图（可选）",
    "Q&A": "备用：方法细节与原始数据备份页",
}


# ---------------- 解析笔记 ----------------
def parse_notes(path):
    title, sections, order, cur = "", {}, [], "其他"
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip()
            if line.startswith("# ") and not title:
                title = line[2:].strip()
            elif line.startswith("## "):
                cur = line[3:].strip()
                sections.setdefault(cur, [])
                order.append(cur)
            elif re.match(r"^\s*[-*] ", line) and sections is not None:
                sections.setdefault(cur, []).append(re.sub(r"^\s*[-*] ", "", line).strip())
                if cur not in order:
                    order.append(cur)
    return title, sections, order


def pick(sections, *names):
    for n in names:
        for k in sections:
            if n in k:
                return sections[k]
    return []


def bucketize(sections, order):
    """降级路径：没有规范章节时，按关键词把所有要点分桶。"""
    allpts = [p for k in order for p in sections[k]]
    buckets = {"背景": [], "方法": [], "结果": [], "结论": []}
    seen_method_or_data = False
    for p in allpts:
        if any(w in p for w in ("结论", "总结", "综上", "下一步", "展望", "表明")):
            buckets["结论"].append(p)
        elif any(w in p for w in ("背景", "引言", "为什么", "痛点", "研究现状", "理论容量")):
            buckets["背景"].append(p)
        elif any(w in p for w in ("方法", "采用", "合成", "制备", "热解", "组装", "设置", "条件", "表征")):
            buckets["方法"].append(p); seen_method_or_data = True
        elif DATA_RE.search(p) or seen_method_or_data:
            buckets["结果"].append(p); seen_method_or_data = True
        else:
            buckets["背景"].append(p)   # 出现在方法/数据之前的无标记句，按背景处理
    return buckets


def fig_suggestion(kind, bullets):
    if kind == "结果":
        hits = [name for keys, name in FIG_HINTS if any(k in " ".join(bullets).lower() for k in keys)]
        return "、".join(dict.fromkeys(hits)) if hits else "本页数字对应的图（数据表或曲线）"
    return FIG_BY_PAGE.get(kind, "")


def make_script(kind, bullets, title, bg=None):
    """讲稿引用本页实际要点/数据，而非纯模板句。"""
    nums = MEAS_RE.findall(" ".join(bullets))
    nums = list(dict.fromkeys(n.strip() for n in nums))
    first = bullets[0] if bullets else ""
    last = bullets[-1] if bullets else ""
    if kind == "封面":
        if bg:
            return f"各位老师同学好，今天汇报《{title}》。先用一句话点题：{bg[0][:40]}。"
        return f"各位老师同学好，今天汇报《{title}》。开场先说这项工作解决了什么问题。"
    if kind == "背景":
        return (f"从「{first[:30]}」切入说明为什么要做；本页要回答的问题落在最后一条：{last[:40]}。"
                "不展开文献综述，细节留给提问。")
    if kind == "方法":
        return (f"只讲影响结果可比性的条件：{'、'.join(nums[:4]) if nums else first[:30]}；"
                "合成细节与表征参数不逐条念，留给 Q&A。")
    if kind == "结果":
        if nums:
            return (f"先给结论句：{first[:40]}；再指着数据说差距有多大：{'、'.join(nums[:4])}。"
                    "每条要点对应一张图，讲完一条翻一页。")
        return "本页没有数字支撑，汇报前务必补图或补数据，否则评委第一个问的就是这里。"
    if kind == "结论":
        nxt = next((b for b in bullets if "下一步" in b), last)
        return f"逐条回应背景页提出的问题，先说主要结论：{first[:40]}；最后给下一步：{nxt[:40]}。"
    if kind == "Q&A":
        return "留白页；备好方法细节与原始数据的备份页，被问到再翻。"
    return "说明本页要点与前后页的关系。"


# ---------------- 生成 ----------------
def build_slides(title, bg, method, results, concl, degraded=None):
    data_pts = [p for p in results if DATA_RE.search(p)]
    other_pts = [p for p in results if not DATA_RE.search(p)]
    pages_res, take = [], data_pts + other_pts
    while take:
        pages_res.append(take[:4])
        take = take[4:]
    slides = []

    def add(kind, title_t, bullets):
        s = make_script(kind, bullets, title, bg)
        slides.append({"kind": kind, "t": title_t, "b": bullets, "s": s,
                       "fig": fig_suggestion(kind, bullets)})

    add("封面", title, ["汇报人：____", "日期：____"])
    if bg:
        add("背景", "研究背景与目的", bg[:4])
        if len(bg) > 4:
            add("背景", "背景（续）", bg[4:8])
    if method:
        add("方法", "实验/计算方法", method[:4])
        if len(method) > 4:
            add("方法", "方法（续）：关键条件", method[4:8])
    for i, pts in enumerate(pages_res, 1):
        has_data = any(DATA_RE.search(p) for p in pts)
        add("结果", f"结果 {i}" + ("（数据支撑）" if has_data else "（待补数据）"), pts)
    if concl:
        add("结论", "结论与下一步", concl[:4])
    add("Q&A", "Q&A", ["欢迎提问"])
    return slides


def render_marp(slides):
    out = ["---", "marp: true", "theme: academic", "paginate: true", "---", ""]
    for s in slides:
        out.append(f"## {s['t']}\n")
        for b in s["b"]:
            out.append(f"- {b}")
        if s["fig"] and s["kind"] not in ("封面", "Q&A"):
            out.append(f"\n_配图位：{s['fig']}_")
        note = f"讲稿: {s['s']}"
        if s["fig"] and s["kind"] not in ("封面", "Q&A"):
            note += f" ｜ 配图建议: {s['fig']}"
        out.append(f"\n<!-- {note} -->\n")
        out += ["---", ""]
    return "\n".join(out)


def time_table(slides, rate, target_min):
    rows, total = [], 0.0
    for i, s in enumerate(slides, 1):
        n_chars = len(s["s"]) + sum(len(b) for b in s["b"])
        mins = n_chars / rate
        total += mins
        flags = []
        if "待补数据" in s["t"]:
            flags.append("⚠待补数据")
        long = sum(1 for b in s["b"] if len(b) > 30)
        if long:
            flags.append(f"⚠{long} 条要点超 30 字")
        rows.append(f"| {i} | {s['t']}{' ' + ' '.join(flags) if flags else ''} | {len(s['b'])} | {mins:.1f} 分钟 |")
    return rows, total


# ---------------- 五维自检（并入自毛坯 v2） ----------------
def parse_slides_text(text):
    slides, cur, in_fence = [], None, False
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("## "):
            if cur:
                slides.append(cur)
            cur = {"title": line[3:].strip(), "lines": [], "script": ""}
        elif cur is not None:
            m = re.match(r"<!--\s*讲稿[:：]\s*(.*?)\s*-->", line)
            if m:
                cur["script"] += m.group(1)
            elif line.strip() and not line.startswith(("---", "marp:", "theme:", "paginate:")):
                if line.lstrip().startswith("_配图位"):
                    continue
                cur["lines"].append(line.lstrip("-* ").strip())
    if cur:
        slides.append(cur)
    return slides


def review(slides):
    print("\n== 逐页体检（五维自检）==")
    print("| 页 | 标题 | 要点数 | 最长行 | 含数据 | 有讲稿 |")
    print("|---|---|---|---|---|---|")
    penalties, n_data = [], 0
    for i, s in enumerate(slides, 1):
        bullets = [l for l in s["lines"] if l]
        max_len = max((len(b) for b in bullets), default=0)
        has_data = any(DATA_RE.search(b) for b in bullets)
        n_data += has_data
        has_script = bool(s.get("script"))
        print(f"| {i} | {s['title']} | {len(bullets)} | {max_len} | {'✓' if has_data else '—'} | {'✓' if has_script else '✗'} |")
        if len(bullets) > 5:
            pen = (len(bullets) - 5) * 3
            penalties.append((pen, i, f"要点 {len(bullets)} 条 > 5，拆页或删至 5 条以内（-{pen} 分）"))
        for b in bullets:
            if len(b) > 30:
                penalties.append((2, i, f"行长 {len(b)} 字超 30：『{b[:18]}…』压缩成短句（-2 分）"))
        if not has_script:
            penalties.append((5, i, "缺讲稿备注，写一句'这页要说什么'（-5 分）"))
    ratio = n_data / len(slides)
    pen_data = max(0, round((0.4 - ratio) / 0.10) * 4) if ratio < 0.4 else 0
    if pen_data:
        penalties.append((pen_data, 0, f"数据支撑页占比 {ratio:.0%} < 40%，把定性结论页改成带数字的结论页（-{pen_data} 分）"))
    pen_struct = 0
    titles = [s["title"] for s in slides]
    for name in ("背景", "结果", "结论", "Q&A"):
        if not any(name in t for t in titles):
            pen_struct += 5
            penalties.append((5, 0, f"缺'{name}'页（-5 分）"))
    if not titles:
        penalties.append((5, 0, "缺'封面'页（-5 分）"))
        pen_struct += 5
    total = max(100 - sum(p for p, _, _ in penalties), 0)
    print("\n== 五维得分 ==")
    print(f"- 页面密度（要点 ≤5/页）: {'达标' if not any('要点' in a for _, _, a in penalties) else '有超限页'}")
    print(f"- 行长（≤30 字）: {'达标' if not any('行长' in a for _, _, a in penalties) else '有超长行'}")
    print(f"- 数据支撑页占比: {ratio:.0%}（目标 ≥40%）")
    print(f"- 讲稿覆盖: {sum(1 for s in slides if s.get('script'))}/{len(slides)} 页有讲稿")
    print(f"- 结构完整度: {'齐全' if pen_struct == 0 else '缺项'}")
    print(f"总分: {total}/100")
    print("\n== 优先级修改清单（扣分大者在前）==")
    if penalties:
        for pen, page, advice in sorted(penalties, key=lambda x: (-x[0], x[1])):
            print(f"[{pen:>2} 分] {'第 %d 页' % page if page else '全篇'}: {advice}")
    else:
        print("全部通过，可以上会。")
    return total


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser(description="论文笔记 → Marp 汇报大纲")
    ap.add_argument("notes", nargs="?", help="论文笔记 Markdown（# 标题 + ## 章节 + 要点行）")
    ap.add_argument("--minutes", type=float, default=10, help="目标讲时（分钟）")
    ap.add_argument("--rate", type=float, default=200, help="语速（字/分钟）")
    ap.add_argument("--review", action="store_true", help="生成后自动五维自检")
    ap.add_argument("--out", default=None, help="把 Marp 大纲（不带代码围栏）写到文件")
    ap.add_argument("--review-only", metavar="slides.md", help="只体检已有 Marp 大纲")
    args = ap.parse_args()

    if args.review_only:
        with open(args.review_only, encoding="utf-8") as f:
            slides = parse_slides_text(f.read())
        if not slides:
            sys.exit("错误：未解析到任何 '## ' 页")
        review(slides)
        return
    if not args.notes:
        ap.error("需要提供论文笔记文件，或使用 --review-only <大纲.md>")
    if not os.path.exists(args.notes):
        sys.exit(f"错误：找不到输入文件 {args.notes}")

    title, sections, order = parse_notes(args.notes)
    if not title:
        print("警告：未找到 '# 标题' 行，封面用文件名占位")
        title = "（待补标题）"
    bg, method, results, concl = (pick(sections, *SECTION_ALIASES[k]) for k in ("背景", "方法", "结果", "结论"))
    if not (bg or method or results or concl):
        print("警告：未识别到规范章节（## 背景/方法/结果/结论），已按关键词降级分桶，请人工复核分页是否合理")
        b = bucketize(sections, order)
        bg, method, results, concl = b["背景"], b["方法"], b["结果"], b["结论"]
    if not results:
        print("警告：没有'结果'要点，结果页将降级为'待补数据'占位")
    if not concl:
        print("提示：没有'结论'章节，结论页将缺失（自检会扣分）")

    slides = build_slides(title, bg, method, results, concl)
    marp = render_marp(slides)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(marp)
    print("```markdown")
    print(marp)
    print("```")
    if args.out:
        print(f"Marp 大纲已写入 {args.out}\n")

    rows, total = time_table(slides, args.rate, args.minutes)
    print("| 页 | 标题 | 要点数 | 预计讲时 |")
    print("|---|---|---|---|")
    print("\n".join(rows))
    print(f"\n总讲时约 {total:.1f} 分钟 / 目标 {args.minutes:.0f} 分钟。")
    if total > args.minutes:
        print("超时预警：建议 ①合并'方法（续）'入方法页；②结果页各删 1 条非数据要点；③讲稿去掉过渡句。")
    elif total < args.minutes * 0.5:
        print("时间富余：目标讲时的大半没用上，可在结果页补充原始曲线或补充一页'与前人工作对比'。")

    if args.review:
        parsed = [{"title": s["t"], "lines": s["b"], "script": s["s"]} for s in slides]
        review(parsed)


if __name__ == "__main__":
    main()
