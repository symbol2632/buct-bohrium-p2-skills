# -*- coding: utf-8 -*-
"""
模板重排器：模板规范 YAML × 文本稿 YAML → 按模板重排的演示稿源（Marp 兼容 Markdown）+ 前后对照 + 自检
用法: python -X utf8 deck_relayout.py 模板规范.yaml 文本稿.yaml --out-dir 输出目录 [--check] [--fix-titles]
输出目录内生成:
  重排前/slides.md      原稿按声明布局直接转成演示稿源（无模板样式，用于对照）
  重排后/slides.md      按模板重排后的演示稿源：每页布局、字号、配色、字体、页边距均来自模板规范
  重排后/文本稿.yaml    重排后的页面内容（deck_template_adapter.py 的输入格式）
  重排对照.md           逐页"前 → 后"对照、页面几何、人工待办
  重排后/校验报告.txt   （--check）调用原校验脚本对重排结果自检
重排规则（只动结构，不代写内容）:
  - 布局不在模板中 → 用 rules.default_layout（默认 content）；首页/末页按 rules 强制
  - 单条要点超 bullet_max → 保留前半句作要点，全文移入讲稿
  - 要点条数超 bullets_max → 拆成续页（标题加"（续n）"）
  - 要求讲稿而原稿没有 → 放占位「（待补讲稿）」并列入人工待办，不编造讲稿
  - 标题超 title_max → 默认只列入待办；--fix-titles 时截断加"…"
纯标准库；产出纯文本。示例数据为模拟数据。
"""
import argparse, json, os, re, subprocess, sys
from deck_source import dump_deck, save_text
from deck_template_adapter import parse_mini_yaml

PLACEHOLDER = "（待补讲稿）"
CONT_NOTE = "（承接上页）"
PUNCT = "，；。、;,.：:"
TITLE_H, GAP = 20, 6


def mm(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return float(v)


def split_long(text, limit):
    """长要点 → (保留的短句, 是否截断)。优先在 limit 附近 40%~100% 处的标点断开。"""
    cuts = [i for i, ch in enumerate(text[:limit]) if ch in PUNCT]
    good = [i for i in cuts if i >= limit * 0.4]
    if good:
        return text[:good[-1] + 1], False
    return text[:limit - 1] + "…", True


# ===== v6 新增：页级主张 / 论文主线（claim + section）。只增不改：缺字段全走兜底 =====
SECTIONS = ("问题", "方法", "结果", "限制")
SECTION_HINTS = (
    ("限制", ("限制", "不足", "局限", "展望", "未来", "后续")),
    ("结果", ("结果", "性能", "表明", "提升", "显示", "数据", "结论", "发现")),
    ("方法", ("方法", "实验", "合成", "制备", "测试", "表征", "流程", "工艺", "方案", "步骤")),
    ("问题", ("背景", "引言", "现状", "问题", "挑战", "意义", "动机")),
)


def guess_section(text):
    """关键词归类论文主线（自动兜底；返回 None 表示归不了类 → 待确认）。"""
    t = str(text)
    for name, keys in SECTION_HINTS:
        if any(k in t for k in keys):
            return name
    return None


def claim_and_section(p, title, bullets):
    """claim：优先作者给的 claim 字段，缺省沿用标题（来源标记 title）；
    section：优先作者给的 section 字段，缺省关键词自动归类（来源 auto），归不了标 None。"""
    claim = str(p.get("claim") or "").strip()
    if claim:
        claim_src = "given"
    else:
        claim, claim_src = str(title).strip(), "title"
    section = str(p.get("section") or "").strip()
    if section:
        sec_src = "given"
    else:
        section = guess_section(title + " " + " ".join(bullets))
        sec_src = "auto" if section else "unresolved"
    return claim, claim_src, section, sec_src


def relayout(tpl, pages_in, fix_titles=False):
    layouts = {l["name"]: l for l in tpl.get("layouts", [])}
    rules = tpl.get("rules", {}) or {}
    default_layout = rules.get("default_layout") or "content"
    if default_layout not in layouts:
        default_layout = next(iter(layouts))
    out, rows, todos = [], [], []
    n = len(pages_in)
    for idx, p in enumerate(pages_in):
        pid = str(p.get("id", f"page{idx + 1}"))
        declared = p.get("layout")
        target = declared if declared in layouts else default_layout
        acts = []
        if declared not in layouts:
            acts.append(f"布局 {declared!r} 不在模板中→改用 {target}")
        if idx == 0 and rules.get("first_layout") and target != rules["first_layout"]:
            target = rules["first_layout"]; acts.append(f"首页规则→{target}")
        if idx == n - 1 and rules.get("last_layout") and idx != 0 and target != rules["last_layout"]:
            target = rules["last_layout"]; acts.append(f"末页规则→{target}")
        lay = layouts.get(target, {})

        title = str(p.get("title", ""))
        tmax = lay.get("title_max")
        if tmax and len(title) > tmax:
            if fix_titles:
                acts.append(f"标题 {len(title)} 字>{tmax}→截断为 {tmax} 字（含省略号）")
                title = title[:tmax - 1] + "…"
            else:
                todos.append(f"{pid}：标题 {len(title)} 字 > 上限 {tmax}，需人工压缩（或加 --fix-titles 自动截断）")

        bullets = [str(b) for b in (p.get("bullets", []) or [])]
        note0 = p.get("note") or ""
        if isinstance(note0, list):
            note0 = ", ".join(str(x) for x in note0)
        note = str(note0).strip()
        # v6：页级主张 + 论文主线（缺字段兜底，见 claim_and_section）
        claim, claim_src, section, sec_src = claim_and_section(p, title, bullets)
        max_before = max((len(b) for b in bullets), default=0)

        blm = lay.get("bullet_max")
        if blm:
            kept = []
            for j, b in enumerate(bullets, 1):
                if len(b) > blm:
                    lead, cut = split_long(b, int(blm))
                    kept.append(lead)
                    note = (note + " " if note else "") + f"要点「{lead.rstrip(PUNCT + '…')}」展开：{b}"
                    acts.append(f"要点{j} {len(b)} 字>{blm}→保留 {len(lead)} 字" + ("（截断）" if cut else "") + "，全文移入讲稿")
                else:
                    kept.append(b)
            bullets = kept
            if any("全文移入讲稿" in a for a in acts) and not note0:
                todos.append(f"{pid}：讲稿仅由移入的长要点生成，建议补一句过渡")

        bmax = lay.get("bullets_max")
        # v5 修复：空要点页（如图片页/章节页）也要保留一页，不能被 range(0,0) 拆页逻辑静默丢弃
        chunks = [bullets[i:i + int(bmax)] for i in range(0, max(len(bullets), 1), int(bmax))] if bmax else [bullets]
        if len(chunks) > 1:
            acts.append(f"要点 {len(bullets)} 条>{bmax}→拆为 {len(chunks)} 页（本页 {len(chunks[0])} 条）")
        for k, chunk in enumerate(chunks, 1):
            cid = pid if k == 1 else f"{pid}-续{k}"
            ctitle = title if k == 1 else f"{title}（续{k - 1}）"
            cnote = note if k == 1 else CONT_NOTE
            cacts = list(acts) if k == 1 else [f"要点 {len(bullets)} 条>{bmax}→拆为续页（本页 {len(chunk)} 条）"]
            if k > 1:
                todos.append(f"{cid}：续页讲稿为占位「{CONT_NOTE}」，需补写")
            if lay.get("note_required") and not cnote:
                cnote = PLACEHOLDER
                cacts.append("缺讲稿→放占位")
                todos.append(f"{cid}：原稿无讲稿，已放占位「{PLACEHOLDER}」，需人工补写")
            fs = None
            out.append({"id": cid, "layout": target, "title": ctitle, "bullets": chunk, "note": cnote, "font_size": fs,
                        "figure": p.get("figure"), "claim": claim, "claim_source": claim_src,
                        "section": section, "section_source": sec_src})
            rows.append({"src": pid, "id": cid, "layout_before": declared, "layout_after": target,
                         "title_before": str(p.get("title", "")), "title_after": ctitle,
                         "n_before": len(p.get("bullets", []) or []), "n_after": len(chunk),
                         "max_before": max_before, "max_after": max((len(b) for b in chunk), default=0),
                         "note_before": len(str(note0).strip()), "note_after": len(cnote),
                         "claim": claim, "claim_source": claim_src, "section": section, "section_source": sec_src,
                         "figure": p.get("figure"),
                         "acts": cacts or ["按模板套用布局"]})
    return out, rows, todos


def style_of(tpl):
    st = tpl.get("style", {}) or {}
    # v5 修复：兼容两种写法——嵌套 {slide:{width}} 与摄取草案的扁平键 {slide.width}
    def pick(d, flat, key, dft):
        if flat is not None:
            return flat
        v = (d or {}).get(key)
        return dft if v is None else v
    sl = st.get("slide", {}) or {}
    mg = st.get("margins", {}) or {}
    ft = st.get("fonts", {}) or {}
    cl = st.get("colors", {}) or {}

    def num(v, dft):
        try:
            return float(v)
        except (TypeError, ValueError):
            return float(dft)
    return {
        "w": num(pick(sl, st.get("slide.width"), "width", None), 338),
        "h": num(pick(sl, st.get("slide.height"), "height", None), 190),
        "top": num(pick(mg, st.get("margins.top"), "top", None), 16),
        "right": num(pick(mg, st.get("margins.right"), "right", None), 20),
        "bottom": num(pick(mg, st.get("margins.bottom"), "bottom", None), 16),
        "left": num(pick(mg, st.get("margins.left"), "left", None), 20),
        "title_font": pick(ft, st.get("fonts.title"), "title", "sans-serif"),
        "body_font": pick(ft, st.get("fonts.body") or st.get("fonts.title"), "body", "sans-serif"),
        "title_size": int(num(pick(ft, st.get("fonts.title_size"), "title_size", None), 32)),
        "body_size": int(num(pick(ft, st.get("fonts.body_size"), "body_size", None), 22)),
        "bg": pick(cl, st.get("colors.background"), "background", "#FFFFFF"),
        "c_title": pick(cl, st.get("colors.title"), "title", "#333333"),
        "c_body": pick(cl, st.get("colors.body"), "body", "#333333"),
        "accent": pick(cl, st.get("colors.accent"), "accent", None),
    }


def apply_font_sizes(pages, base):
    for p in pages:
        fs = base
        if len(p["bullets"]) >= 5:
            fs -= 2
        if any(len(b) >= 20 for b in p["bullets"]):
            fs -= 2
        p["font_size"] = max(fs, 14)
    return pages


def build_css(S, pages):
    def family(f):
        f = str(f)
        if " " in f and '"' not in f and "," not in f:
            f = f'"{f}"'
        return f
    h1 = f"h1 {{ color: {S['c_title']}; font-size: {S['title_size']}pt; font-family: {family(S['title_font'])};"
    css = ["section {",
           f"  font-family: {family(S['body_font'])};",
           f"  background-color: {S['bg']};",
           f"  color: {S['c_body']};",
           f"  font-size: {S['body_size']}pt;",
           f"  padding: {S['top']:g}mm {S['right']:g}mm {S['bottom']:g}mm {S['left']:g}mm;",
           "}",
           h1 + (f" border-color: {S['accent']};" if S["accent"] else "") + " }"]
    if S["accent"]:
        css.append(f"strong, em {{ color: {S['accent']}; }}")
    for fs in sorted({p["font_size"] for p in pages if p["font_size"] != S["body_size"]}):
        css.append(f"section.fs{fs} {{ font-size: {fs}pt; }}")
    return "\n".join(css)


def marp_size(S):
    r = S["w"] / S["h"]
    if abs(r - 16 / 9) < 0.03:
        return "16:9"
    if abs(r - 4 / 3) < 0.03:
        return "4:3"
    return None


def dump_pages_yaml(pages, figures=None):
    out = []
    if figures:
        out.append("figures:")
        for f in figures:
            if isinstance(f, dict):
                out.append(f"  - no: {f.get('no', '')}")
                for k in ("title", "source", "image"):   # v5：image 路径透传，供 deck_export 等比落图
                    if f.get(k):
                        out.append(f"    {k}: {f[k]}")
    out.append("pages:")
    for p in pages:
        out += [f"  - id: {p['id']}", f"    layout: {p['layout']}", f"    title: {p['title']}"]
        # v6：claim/section 透传（存在才写，向后兼容旧文本稿）
        if p.get("claim") and p.get("claim_source") == "given":
            out.append(f"    claim: {p['claim']}")
        if p.get("section") and p.get("section_source") == "given":
            out.append(f"    section: {p['section']}")
        if p.get("figure"):
            out.append(f"    figure: {p['figure']}")
        out.append("    bullets: [" + ", ".join(p["bullets"]) + "]")
        if p["note"]:
            out.append(f"    note: {p['note']}")
    return "\n".join(out) + "\n"


def cell(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def write_report(path, tpl_path, deck_path, S, pages_in, pages_out, rows, todos, size):
    L = [f"# 重排前后对照（模拟数据）", "",
         f"- 模板：`{os.path.basename(tpl_path)}`；原稿：`{os.path.basename(deck_path)}`（{len(pages_in)} 页）→ 重排后 {len(pages_out)} 页",
         f"- 页面：{S['w']:g}×{S['h']:g} mm（Marp size: {size or '需自定义'}）；页边距 上 {S['top']:g} / 右 {S['right']:g} / 下 {S['bottom']:g} / 左 {S['left']:g} mm",
         f"- 字体：标题 {S['title_font']} {S['title_size']}pt，正文 {S['body_font']} {S['body_size']}pt（要点 ≥5 条或含 ≥20 字要点时自动减 2–4pt，最低 14pt）",
         f"- 配色：背景 {S['bg']}，标题 {S['c_title']}，正文 {S['c_body']}" + (f"，强调 {S['accent']}" if S['accent'] else ""),
         "", "## 逐页对照", "",
         "| 原页 | 新页 | 布局 前→后 | 标题 前→后 | 要点数 | 最长要点（字） | 讲稿（字） | 正文字号 | 处理 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        title = cell(r["title_before"]) if r["title_before"] == r["title_after"] else f"{cell(r['title_before'])} → {cell(r['title_after'])}"
        L.append(f"| {r['src']} | {r['id']} | {r['layout_before']} → {r['layout_after']} | {title} | {r['n_before']} → {r['n_after']} | "
                 f"{r['max_before']} → {r['max_after']} | {r['note_before']} → {r['note_after']} | {r['font_size']}pt | {'；'.join(r['acts'])} |")
    L += ["", "## 页面几何（按模板页边距计算，每页相同）", "",
          f"- 标题框：左 {S['left']:g} / 上 {S['top']:g} mm，宽 {S['w'] - S['left'] - S['right']:g} × 高 {TITLE_H} mm",
          f"- 正文框：左 {S['left']:g} / 上 {S['top'] + TITLE_H + GAP:g} mm，宽 {S['w'] - S['left'] - S['right']:g} × 高 {S['h'] - S['top'] - TITLE_H - GAP - S['bottom']:g} mm",
          "", "## 人工待办（重排只动结构，不代写内容）", ""]
    L += [f"- [ ] {t}" for t in todos] if todos else ["（无）"]
    # ===== v6 新增：页级主张与讲解顺序（只增不改） =====
    L += ["", "## 页级主张与讲解顺序（v6 新增）", "",
          "讲解顺序 = 重排后页面顺序（拆页/续页已含）；每页按「主张 → 证据（要点/图表）→ 讲稿」推进。", "",
          "| 页序 | 页 | 页级主张（来源） | 论文主线（来源） | 图表引用 | 讲稿字数 |",
          "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        L.append(f"| {i} | {r['id']} | {cell(r['claim'])}（{r['claim_source']}） | "
                 f"{r['section'] or '待确认'}（{r['section_source']}） | {r['figure'] or '—'} | {r['note_after']} |")
    cov = {s: sum(1 for r in rows if r["section"] == s) for s in SECTIONS}
    L += ["", f"- 论文主线覆盖：问题 {cov['问题']} 页 / 方法 {cov['方法']} 页 / 结果 {cov['结果']} 页 / 限制 {cov['限制']} 页"]
    missing = [s for s in SECTIONS if cov[s] == 0]
    if missing:
        L.append(f"- ⚠ 主线未覆盖：{'、'.join(missing)}（claim_source=title 或 section_source=auto 的页均为兜底推断，待人工确认）")
    save_text(path, "\n".join(L) + "\n")


def rel_out(p):
    """契约里的路径一律相对化，绝不嵌入本机绝对路径。"""
    if not p:
        return p
    try:
        return os.path.relpath(p).replace("\\", "/")
    except ValueError:
        return os.path.basename(p)


def write_result_json(path, case_id, S, pages_in, pages_out, rows, todos, figures, deck_path, tpl_path,                      check_stdout=None, check_exit=None, out_dir="."):
    """汇总一次重排运行 → result.json（平台契约：case_id + 主结果 + 模板套用记录 + 渲染/版本 + 不确定性）。"""
    passed = total = None
    bad_lines = []
    if check_stdout is not None:
        m = re.search(r"(\d+)/(\d+) 页合规", check_stdout)
        if m:
            passed, total = int(m.group(1)), int(m.group(2))
        bad_lines = [l.strip() for l in check_stdout.splitlines() if l.strip().startswith("✘")]

    uncertainty = []
    status = "complete"
    if check_stdout is None:
        uncertainty.append("未运行自检（--check），结构合规未经校验")
        status = "partial"
    if passed is not None and passed < total:
        uncertainty.append(f"自检 {passed}/{total} 页合规，存在未修复违规")
        status = "partial"
    if todos:
        uncertainty.append(f"{len(todos)} 项人工待办未完成（占位讲稿/续页过渡/超长标题）")
        status = "partial"
    fig_bad = [l for l in bad_lines if "figures 登记" in l]
    if fig_bad:
        uncertainty.append(f"{len(fig_bad)} 处图表编号未登记，图号与正文引用一致性待确认")
        status = "partial"
    if not bad_lines and check_stdout is not None:
        pass

    # ===== v6 新增：页级主张 / 论文主线 / 页级证据映射（只增不改） =====
    cov = {s: sum(1 for r in rows if r.get("section") == s) for s in SECTIONS}
    missing = [s for s in SECTIONS if cov[s] == 0]
    if missing:
        uncertainty.append(f"论文主线未覆盖：{'、'.join(missing)}（缺省页为标题兜底/关键词自动归类，待人工确认）")
        status = "partial"
    figures_by_no = {str(f.get("no")): f for f in (figures or []) if isinstance(f, dict)}
    auto_secs = sum(1 for r in rows if r.get("section_source") in ("auto", "unresolved"))
    if auto_secs:
        uncertainty.append(f"{auto_secs} 页论文主线为自动归类/未定，建议人工核对 section 字段")

    result = {
        "case_id": case_id,
        "status": status,
        "main_result": {
            "pages_in": len(pages_in),
            "pages_out": len(pages_out),
            "template_compliance": f"{passed}/{total}" if passed is not None else None,
            "manual_todos": list(todos),
        },
        "template_application": {
            "slide": {"width_mm": S["w"], "height_mm": S["h"]},
            "margins_mm": {"top": S["top"], "right": S["right"], "bottom": S["bottom"], "left": S["left"]},
            "fonts": {"title": S["title_font"], "body": S["body_font"],
                      "title_size_pt": S["title_size"], "body_size_pt": S["body_size"]},
            "colors": {"background": S["bg"], "title": S["c_title"], "body": S["c_body"], "accent": S["accent"]},
            "per_page": [{"id": p["id"], "layout": p["layout"], "font_size_pt": p["font_size"]} for p in pages_out],
        },
        "figure_registry": [dict(f) for f in (figures or []) if isinstance(f, dict)],
        # ===== v6 新增：页级主张/讲解顺序 + 论文主线 + 页级证据映射 =====
        "narrative_plan": [
            {"order": i, "page": r["id"], "claim": r.get("claim"), "claim_source": r.get("claim_source"),
             "section": r.get("section"), "section_source": r.get("section_source"),
             "figure_ref": r.get("figure"), "note_chars": r.get("note_after")}
            for i, r in enumerate(rows, 1)],
        "paper_mainline": {"categories": list(SECTIONS), "coverage": cov, "missing": missing},
        "page_evidence_map": [
            {"page": r["id"], "claim": r.get("claim"), "claim_source": r.get("claim_source"),
             "figure_ref": r.get("figure"),
             "figure_source": (figures_by_no.get(str(r.get("figure"))) or {}).get("source") if r.get("figure") else None,
             "note_chars": r.get("note_after")}
            for r in rows],
        "render_and_versions": {
            "deck_source": rel_out(os.path.join(out_dir, "重排后", "slides.md")),
            "relayout_report": rel_out(os.path.join(out_dir, "重排对照.md")),
            "check_report": rel_out(os.path.join(out_dir, "重排后", "校验报告.txt")) if check_stdout is not None else None,
            "check_exit": check_exit,
            "pptx": None,
            "preview_status": "not-rendered",
        },
        "sources": [rel_out(tpl_path), rel_out(deck_path)],
        "uncertainty": uncertainty or ["无"],
        "change_log": [f"{r['id']}：{'；'.join(r['acts'])}" for r in rows if r["acts"] != ["按模板套用布局"]],
    }
    save_text(path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def main():
    ap = argparse.ArgumentParser(description="按模板规范重排文本稿，产出演示稿源")
    ap.add_argument("template"); ap.add_argument("deck")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--check", action="store_true", help="重排后调用 deck_template_adapter.py 自检")
    ap.add_argument("--fix-titles", action="store_true", help="超长标题自动截断（默认只列待办）")
    ap.add_argument("--case-id", default=None, help="案例 ID；给定则同时写 result.json（平台契约）")
    ap.add_argument("--result", default=None, help="result.json 输出路径（默认 <out-dir>/result.json）")
    a = ap.parse_args()
    try:
        tpl = parse_mini_yaml(open(a.template, encoding="utf-8").read())
        deck = parse_mini_yaml(open(a.deck, encoding="utf-8").read())
    except OSError as e:
        print(f"错误：{e}"); sys.exit(1)
    pages_in = deck.get("pages", [])
    layouts = tpl.get("layouts", [])
    if not isinstance(layouts, list) or not layouts or not isinstance(pages_in, list) or not pages_in:
        print("错误：模板规范缺 layouts 或文本稿缺 pages"); sys.exit(1)

    S = style_of(tpl)
    pages_out, rows, todos = relayout(tpl, pages_in, a.fix_titles)
    apply_font_sizes(pages_out, S["body_size"])
    for r in rows:
        r["font_size"] = next(p["font_size"] for p in pages_out if p["id"] == r["id"])

    before_dir, after_dir = os.path.join(a.out_dir, "重排前"), os.path.join(a.out_dir, "重排后")
    save_text(os.path.join(before_dir, "slides.md"),
              dump_deck({"marp": "true", "theme": "default", "paginate": "true"},
                        [{"layout": p.get("layout", "content"), "title": str(p.get("title", "")),
                          "bullets": [str(b) for b in (p.get("bullets", []) or [])], "note": str(p.get("note", "") or ""),
                          "figure": p.get("figure")} for p in pages_in]))
    meta = {"marp": "true", "theme": "default", "paginate": "true", "style": build_css(S, pages_out)}
    size = marp_size(S)
    if size:
        meta["size"] = size
    for p in pages_out:
        p["class"] = f"{p['layout']}" + (f" fs{p['font_size']}" if p["font_size"] != S["body_size"] else "")
    save_text(os.path.join(after_dir, "slides.md"),
              dump_deck(meta, [{"layout": p["class"], "title": p["title"], "bullets": p["bullets"], "note": p["note"],
                                "figure": p.get("figure")} for p in pages_out]))
    save_text(os.path.join(after_dir, "文本稿.yaml"), dump_pages_yaml(pages_out, deck.get("figures", [])))
    write_report(os.path.join(a.out_dir, "重排对照.md"), a.template, a.deck, S, pages_in, pages_out, rows, todos, size)

    print(f"重排完成：{len(pages_in)} 页 → {len(pages_out)} 页；输出目录 {a.out_dir}")
    for r in rows:
        print(f"  {r['src']:<5}→ {r['id']:<8} [{r['layout_before']} → {r['layout_after']}]  要点 {r['n_before']}→{r['n_after']}  字号 {r['font_size']}pt  {'；'.join(r['acts'])}")
    print(f"人工待办 {len(todos)} 项" + ("：" if todos else ""))
    for t in todos:
        print(f"  - {t}")

    check_stdout, check_exit = None, None
    if a.check:
        here = os.path.dirname(os.path.abspath(__file__))
        res = subprocess.run([sys.executable, "-X", "utf8", os.path.join(here, "deck_template_adapter.py"), a.template,
                              os.path.join(after_dir, "文本稿.yaml")], capture_output=True, text=True, encoding="utf-8")
        check_stdout, check_exit = res.stdout, res.returncode
        save_text(os.path.join(after_dir, "校验报告.txt"), res.stdout)
        tail = [l for l in res.stdout.splitlines() if l.strip()][-1]
        print(f"自检（deck_template_adapter.py）exit={res.returncode}：{tail}")
        bad = [l for l in res.stdout.splitlines() if l.startswith("✘")]
        for l in bad:
            print(f"  {l}")

    if a.case_id:
        rj = write_result_json(a.result or os.path.join(a.out_dir, "result.json"), a.case_id, S, pages_in, pages_out,
                               rows, todos, deck.get("figures", []), a.deck, a.template,
                               check_stdout=check_stdout, check_exit=check_exit, out_dir=a.out_dir)
        print(f"result.json：{a.result or os.path.join(a.out_dir, 'result.json')}  status={rj['status']}"
              f"（{'；'.join(rj['uncertainty']) if rj['uncertainty'] != ['无'] else '无缺口'}）")


if __name__ == "__main__":
    main()
