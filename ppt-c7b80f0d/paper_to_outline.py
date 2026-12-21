# -*- coding: utf-8 -*-
"""
结构抽取师（定稿版）：论文笔记 Markdown → Marp 组会汇报大纲（讲稿引用本页实际要点 + 配图建议 + 讲时估算）
  默认          与毛坯 v1 一致：python paper_to_outline.py <论文笔记.md> [--minutes 10] [--rate 200] [--out slides.md]
  --review      生成后自动做六维自检（并入自毛坯 v2「评审视角自检」），输出体检表、总分与修改清单
  --review-only <大纲.md>   只体检一份已有 Marp 大纲，不生成
  --case-id     同时写 result.json（平台契约：页级证据映射 + 图表登记 + 不确定性）
  降级路径      笔记没有规范 ## 章节 时，按关键词把要点分桶并明确警告，请人工复核
v3 新增：① 页级证据映射——每页 `<!-- 证据: … -->` 注明内容来自笔记哪个章节哪几条原文，result.json 汇总逐页可回溯；
        ② 图表编号登记与对账——笔记「图表登记」章节（图N：标题）登记编号，正文/讲稿中的 图N/表N 引用逐一对账，
          未登记 → 待确认；结果页配图建议优先引用登记编号，不再凭空猜图；
        ③ --case-id 输出 result.json（case_id + 主结果 + evidence_mapping + figure_registry + 渲染状态 + uncertainty）。
v5 新增：① 限制进主线（brief：提取研究问题、方法、结果和限制）——「限制/局限」章节独立成"研究局限与改进方向"页
          （结论后、Q&A 前，删页保护），自检加限制覆盖维度，无局限页 result.json 写入 uncertainty；
        ② 页级主张标题——结果页标题从首条数据要点生成主张句（如"结果 1：循环 500 圈保持率 93.4%"），不再是纯类型标签；
        ③ --preview-record 渲染记录回填——preview_status 如实反映渲染状态，不再硬编码 not-rendered。
纯标准库实现。输出 Marp 文本，不产出 .pptx（可选导出见 outline_to_pptx.py）。示例数据为模拟数据。
"""
import argparse, json, os, re, sys

DATA_RE = re.compile(r"\d+(\.\d+)?\s*(%|mAh/g|mAh|mAh·g⁻¹|mV|mA|°C|min|h|mmol|V\b)")
MEAS_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mAh/g|mV|mA|°C|min|h|V\b)")
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mAh/g|mAh|mV|mA|°C|min|h|wt%|mg|mmol|V\b)")
FIG_REF_RE = re.compile(r"(图|表)\s*([0-9]+)")
FIG_REG_RE = re.compile(r"^(图|表)\s*([0-9]+)\s*[:：]\s*(.+)$")

SECTION_ALIASES = {
    "背景": ("背景", "引言", "研究现状", "动机"),
    "方法": ("方法", "实验", "合成", "制备", "计算"),
    "结果": ("结果", "讨论", "性能", "表征结果"),
    "结论": ("结论", "总结", "展望"),
    "限制": ("限制", "局限", "不足", "缺点"),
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
    "局限": "与局限对应的对照数据图 / 补测方案示意（可选）",
    "封面": "组徽或论文首页缩略图（可选）",
    "Q&A": "备用：方法细节与原始数据备份页",
}


# ---------------- 解析笔记 ----------------
def parse_notes(path):
    """返回 (title, sections, order, prov, figures)。
    prov: 要点原文 → 来源定位（章节+条序）；figures: 「图表登记」章节的编号 → {title, section}。"""
    title, sections, order, cur = "", {}, [], "其他"
    prov, figures = {}, {}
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
                pt = re.sub(r"^\s*[-*] ", "", line).strip()
                sections.setdefault(cur, []).append(pt)
                if cur not in order:
                    order.append(cur)
                if cur == "图表登记":
                    m = FIG_REG_RE.match(pt)
                    if m:
                        figures[f"{m.group(1)}{m.group(2)}"] = {"title": m.group(3).strip(), "section": cur}
                    continue
                prov.setdefault(pt, []).append(f"「{cur}」第{len(sections[cur])}条")
    return title, sections, order, prov, figures


def evidence_of(bullets, prov):
    """一页要点 → 页级证据定位字符串（章节+条序；无对应时如实说明）。"""
    locs = []
    for b in bullets:
        locs.extend(prov.get(b, []))
    if not locs:
        return "备页（无正文对应）"
    secs = {}
    for loc in locs:
        sec = loc.split("」")[0].lstrip("「") + "」"
        secs.setdefault(sec, []).append(loc.split("」", 1)[1])
    return "；".join(f"笔记章节「{s.rstrip('」')}」{','.join(ids)}" for s, ids in
                     ((k, v) for k, v in secs.items())).replace("笔记章节「", "「")


def refs_of(text):
    return [f"{k}{n}" for k, n in FIG_REF_RE.findall(text)]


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


def fig_suggestion(kind, bullets, figures=None):
    figures = figures or {}
    if kind == "结果":
        hits = [name for keys, name in FIG_HINTS if any(k in " ".join(bullets).lower() for k in keys)]
        hint = "、".join(dict.fromkeys(hits)) if hits else "本页数字对应的图（数据表或曲线）"
        reg = [r for r in refs_of(" ".join(bullets)) if r in figures]
        if reg:
            names = "、".join(f"{r}（{figures[r]['title'][:24]}）" for r in reg)
            return f"引用论文{names}；图型建议：{hint}"
        return hint
    return FIG_BY_PAGE.get(kind, "")


def claim_title(kind, idx, bullets):
    """v5：结果页标题从首条数据要点生成页级主张句（brief：设计页级主张），证据仍由映射逐条回溯。
    无数据要点时保持"待补数据"占位。主张截断 20 字，截断与否在讲稿里由完整要点补齐。"""
    if kind != "结果":
        return None
    for b in bullets:
        if DATA_RE.search(b):
            frag = re.sub(r"\s*\(p\d+\)\s*$", "", b).strip()
            frag = re.sub(r"^[-*·•]\s*", "", frag)
            claim = frag[:20] + ("…" if len(frag) > 20 else "")
            return f"结果 {idx}：{claim}"
    return f"结果 {idx}（待补数据）"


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
    if kind == "局限":
        return ("主动交代研究边界，比被评委问出来更从容：先说局限（测试范围/条件外推），"
                "再说对应的补测或改进计划。不放主结果数字，避免削弱结论页。")
    if kind == "Q&A":
        return "留白页；备好方法细节与原始数据的备份页，被问到再翻。"
    return "说明本页要点与前后页的关系。"


# ---------------- 生成 ----------------
def build_slides(title, bg, method, results, concl, limits=None, prov=None, figures=None):
    prov = prov or {}
    figures = figures or {}
    data_pts = [p for p in results if DATA_RE.search(p)]
    other_pts = [p for p in results if not DATA_RE.search(p)]
    pages_res, take = [], data_pts + other_pts
    while take:
        pages_res.append(take[:4])
        take = take[4:]
    slides = []

    def add(kind, title_t, bullets):
        s = make_script(kind, bullets, title, bg)
        refs = refs_of(" ".join(bullets) + " " + s)
        unreg = [r for r in refs if r not in figures]
        slides.append({"kind": kind, "t": title_t, "b": bullets, "s": s,
                       "fig": fig_suggestion(kind, bullets, figures),
                       "evid": evidence_of(bullets, prov), "refs": refs, "unreg": unreg})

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
        # v5：页级主张标题（brief：设计页级主张）；无数据要点保持"待补数据"占位
        t = claim_title("结果", i, pts) if has_data else f"结果 {i}（待补数据）"
        add("结果", t, pts)
    if concl:
        add("结论", "结论与下一步", concl[:4])
    if limits:
        # v5：限制进主线（brief：提取研究问题、方法、结果和限制形成主线）；独立页，删页保护
        add("局限", "研究局限与改进方向", limits[:4])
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
        out.append(f"\n<!-- {note} -->")
        if s.get("evid"):
            out.append(f"<!-- 证据: {s['evid']} -->")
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


# ---------------- 六维自检（五维自毛坯 v2 + v5 限制覆盖） ----------------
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
            elif line.strip().startswith("<!--"):
                continue    # 其他注释（证据: / 配图说明等）不参与体检
            elif line.strip() and not line.startswith(("---", "marp:", "theme:", "paginate:")):
                if line.lstrip().startswith("_配图位"):
                    continue
                cur["lines"].append(line.lstrip("-* ").strip())
    if cur:
        slides.append(cur)
    return slides


def review(slides):
    print("\n== 逐页体检（六维自检）==")
    print("| 页 | 标题 | 要点数 | 最长行 | 含数据 | 有讲稿 |")
    print("|---|---|---|---|---|---|")
    penalties, n_data = [], 0
    parroting = []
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
        # v6 新增：备注独立性——brief 点名失败模式"讲解备注把页面文字重复一遍"；
        # 备注中直接复述页面要点（前 10 字命中讲稿）超半数 → 扣分并给三段式改写建议（不改变讲稿生成，只检测提示）
        script = s.get("script") or ""
        if has_script and bullets:
            parrot = sum(1 for b in bullets if b[:10] and b[:10] in script)
            if parrot / len(bullets) > 0.5:
                penalties.append((2, i, f"备注复述页面要点 {parrot}/{len(bullets)} 条："
                                 "建议改写为「过渡衔接 + 强调点 + 被问时的补充证据」三段式，不复述页面文字（-2 分）"))
            parroting.append(parrot / len(bullets) > 0.5)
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
    # v5：限制覆盖（brief：限制是主线要素）——无"局限"页扣 3 分提示
    has_limit = any("局限" in t for t in titles)
    if not has_limit:
        penalties.append((3, 0, "缺'研究局限'页：主动交代边界（测试范围/外推条件），比被评委问出来好（-3 分）"))
    total = max(100 - sum(p for p, _, _ in penalties), 0)
    print("\n== 六维得分 ==")
    print(f"- 页面密度（要点 ≤5/页）: {'达标' if not any('要点' in a for _, _, a in penalties) else '有超限页'}")
    print(f"- 行长（≤30 字）: {'达标' if not any('行长' in a for _, _, a in penalties) else '有超长行'}")
    print(f"- 数据支撑页占比: {ratio:.0%}（目标 ≥40%）")
    print(f"- 讲稿覆盖: {sum(1 for s in slides if s.get('script'))}/{len(slides)} 页有讲稿")
    # v6 新增：备注独立性汇总
    n_parrot = sum(1 for x in parroting if x)
    print(f"- 备注独立性（v6）: {'全部页面备注不复述页面文字' if n_parrot == 0 else f'{n_parrot} 页备注复述页面要点（建议三段式改写）'}")
    print(f"- 结构完整度: {'齐全' if pen_struct == 0 else '缺项'}")
    print(f"- 限制覆盖: {'有局限页' if has_limit else '缺研究局限页'}")
    print(f"总分: {total}/100")
    print("\n== 优先级修改清单（扣分大者在前）==")
    if penalties:
        for pen, page, advice in sorted(penalties, key=lambda x: (-x[0], x[1])):
            print(f"[{pen:>2} 分] {'第 %d 页' % page if page else '全篇'}: {advice}")
    else:
        print("全部通过，可以上会。")
    return total, n_parrot


# ---------------- 主流程 ----------------
def trim_to_max(slides, mx):
    """硬页数上限（brief：fixed slide count）：超限自动删页，删了什么如实记录。
    删页优先级：合并续页 → 删非数据结果页 → 删背景/方法正文页；封面/结论/Q&A 保留。"""
    cuts = []
    while len(slides) > mx:
        cont = next((i for i, s in enumerate(slides) if "（续" in s["t"]), None)
        if cont:
            prev = slides[cont - 1]
            prev["b"] = (prev["b"] + slides[cont]["b"])[:6]
            prev["s"] += f"｜已并入「{slides[cont]['t']}」要点"
            cuts.append(f"合并「{slides[cont]['t']}」入「{prev['t']}」")
            slides.pop(cont)
            continue
        cand = next((i for i, s in enumerate(slides)
                     if s["kind"] == "结果" and ("待补数据" in s["t"] or not any(DATA_RE.search(b) for b in s["b"]))), None)
        if cand is not None:
            s = slides[cand]
            cuts.append(f"删非数据结果页「{s['t']}」（{len(s['b'])} 条要点摘要移入前一页讲稿）")
            if cand > 0:
                slides[cand - 1]["s"] += f"｜被删页「{s['t']}」要点：{'；'.join(s['b'][:2])}"
            slides.pop(cand)
            continue
        cand = next((i for i, s in enumerate(slides) if s["kind"] in ("背景", "方法") and i > 1), None)
        if cand is not None:
            s = slides[cand]
            cuts.append(f"删页「{s['t']}」（要点摘要保留在前页讲稿）")
            if cand > 0:
                slides[cand - 1]["s"] += f"｜被删页「{s['t']}」要点：{'；'.join(s['b'][:2])}"
            slides.pop(cand)
            continue
        cuts.append("已达页数上限且无可安全删除页，剩余超限页如实标注（人工处理）")
        break
    return cuts


def main():
    ap = argparse.ArgumentParser(description="论文笔记 → Marp 汇报大纲")
    ap.add_argument("notes", nargs="?", help="论文笔记 Markdown（# 标题 + ## 章节 + 要点行）")
    ap.add_argument("--minutes", type=float, default=10, help="目标讲时（分钟）")
    ap.add_argument("--rate", type=float, default=200, help="语速（字/分钟）")
    ap.add_argument("--max-slides", type=int, default=None, help="页数硬上限（brief：fixed slide count）；超限自动删页并记录")
    ap.add_argument("--audience", default=None, help="受众（如：课题组组会/学术会议/开题答辩）；写进封面页并影响删页口径")
    ap.add_argument("--review", action="store_true", help="生成后自动六维自检")
    ap.add_argument("--out", default=None, help="把 Marp 大纲（不带代码围栏）写到文件")
    ap.add_argument("--review-only", metavar="slides.md", help="只体检已有 Marp 大纲")
    ap.add_argument("--case-id", default=None, help="案例 ID；给定则同时写 result.json（平台契约）")
    ap.add_argument("--result", default=None, help="result.json 输出路径（默认 <out 目录>/result.json）")
    ap.add_argument("--pptx", default=None, help="已导出的可编辑 pptx 路径（可选，如实写入契约）")
    ap.add_argument("--preview-record", default=None,
                    help="渲染记录文件路径（outline_render.py 产物）；给定且存在则 preview_status 如实回填，不再写 not-rendered")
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

    title, sections, order, prov, figures = parse_notes(args.notes)
    if not title:
        print("警告：未找到 '# 标题' 行，封面用文件名占位")
        title = "（待补标题）"
    bg, method, results, concl = (pick(sections, *SECTION_ALIASES[k]) for k in ("背景", "方法", "结果", "结论"))
    limits = pick(sections, *SECTION_ALIASES["限制"])
    degraded = False
    if not (bg or method or results or concl):
        print("警告：未识别到规范章节（## 背景/方法/结果/结论），已按关键词降级分桶，请人工复核分页是否合理")
        b = bucketize(sections, order)
        bg, method, results, concl = b["背景"], b["方法"], b["结果"], b["结论"]
        degraded = True
    if not results:
        print("警告：没有'结果'要点，结果页将降级为'待补数据'占位")
    if not concl:
        print("提示：没有'结论'章节，结论页将缺失（自检会扣分）")
    if not limits:
        print("提示：没有'限制/局限'章节（brief 要求限制进主线），自检会提示补充")

    slides = build_slides(title, bg, method, results, concl, limits=limits, prov=prov, figures=figures)
    if args.audience:
        slides[0]["b"].insert(1, f"受众：{args.audience}")
    cuts = []
    if args.max_slides and len(slides) > args.max_slides:
        print(f"页数约束：{len(slides)} 页 > 上限 {args.max_slides}，自动删页（非数据页优先）：")
        cuts = trim_to_max(slides, args.max_slides)
        for c in cuts:
            print(f"  - {c}")
    unreg_used = sorted({r for s in slides for r in s["unreg"]})
    if unreg_used:
        print(f"警告：正文/讲稿引用了未在「图表登记」登记的编号 {','.join(unreg_used)}，图号与正文引用一致性待确认")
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

    review_total = n_parrot = None
    if args.review:
        parsed = [{"title": s["t"], "lines": s["b"], "script": s["s"]} for s in slides]
        review_total, n_parrot = review(parsed)

    if args.case_id:
        def rel(p):
            if not p:
                return p
            try:
                return os.path.relpath(p).replace("\\", "/")
            except ValueError:
                return os.path.basename(p)
        uncertainty = []
        if degraded:
            uncertainty.append("笔记无规范章节，分页来自关键词降级分桶，必须人工复核")
        if not results:
            uncertainty.append("无'结果'要点，结果页为'待补数据'占位")
        if unreg_used:
            uncertainty.append(f"图号 {','.join(unreg_used)} 未登记，图号与正文引用一致性待确认")
        long_pts = sum(1 for s in slides for b in s["b"] if len(b) > 30)
        if long_pts:
            uncertainty.append(f"{long_pts} 条要点超 30 字，上片前需压缩")
        if args.max_slides and len(slides) > args.max_slides:
            uncertainty.append(f"页数 {len(slides)} 仍超上限 {args.max_slides}（无可安全删除页），需人工处理")
        pptx_ok = bool(args.pptx and os.path.exists(args.pptx))
        if not pptx_ok:
            uncertainty.append("可编辑 pptx 未导出（可用 outline_to_pptx.py）")
        # v5：渲染状态如实回填（v4 硬编码 not-rendered，即使渲染过契约也不反映）
        preview_record = args.preview_record if (args.preview_record and os.path.exists(args.preview_record)) else None
        if args.preview_record and not preview_record:
            uncertainty.append(f"渲染记录 {args.preview_record} 不存在，preview 状态保持未渲染")
        preview_status = (f"rendered（记录: {os.path.basename(preview_record)}）" if preview_record
                          else ("未渲染（可用 outline_render.py 或平台 office-renderer）" if pptx_ok else "not-rendered"))
        if "局限" not in " ".join(s["t"] for s in slides):
            uncertainty.append("无'研究局限'页：笔记未提供限制内容或未人工补齐（brief 要求限制进主线）")
        # v6 新增：备注独立性如实进契约（brief：讲解备注不重复页面文字）
        if n_parrot:
            uncertainty.append(f"{n_parrot} 页讲稿备注复述页面要点，建议按「过渡+强调+补充证据」三段式人工改写")
        result = {
            "case_id": args.case_id,
            "status": "complete" if not uncertainty else "partial",
            "main_result": {
                "outline": rel(args.out) if args.out else "(stdout)",
                "pages": len(slides),
                "max_slides": args.max_slides,
                "audience": args.audience,
                "bullets_total": sum(len(s["b"]) for s in slides),
                "pages_with_notes": len(slides),
                "pages_with_evidence": sum(1 for s in slides if s.get("evid") != "备页（无正文对应）"),
                "review_score": review_total,
                "notes_parroting_pages": n_parrot,
            },
            "evidence_mapping": [
                {"page": i, "title": s["t"], "evidence": s["evid"], "figure_refs": s["refs"]}
                for i, s in enumerate(slides, 1)],
            "figure_registry": [{"no": k, **v} for k, v in figures.items()],
            "render_and_versions": {
                "marp_outline": rel(args.out) if args.out else None,
                "pptx": os.path.basename(args.pptx) if pptx_ok else None,
                "preview_status": preview_status,
                "preview_record": rel(preview_record) if preview_record else None,
            },
            "sources": [rel(args.notes)],
            "uncertainty": uncertainty or ["无"],
            "change_log": cuts,
        }
        rpath = args.result or (os.path.join(os.path.dirname(os.path.abspath(args.out)), "result.json")
                                if args.out else "result.json")
        with open(rpath, "w", encoding="utf-8", newline="\n") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\nresult.json：{rpath}  status={result['status']}"
              + (f"（{'；'.join(uncertainty)}）" if uncertainty else "（无缺口）"))


if __name__ == "__main__":
    main()
