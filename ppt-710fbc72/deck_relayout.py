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
import argparse, os, re, subprocess, sys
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
        note0 = p.get("note", "")
        if isinstance(note0, list):
            note0 = ", ".join(str(x) for x in note0)
        note = str(note0).strip()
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
        chunks = [bullets[i:i + int(bmax)] for i in range(0, len(bullets), int(bmax))] if bmax else [bullets]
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
            out.append({"id": cid, "layout": target, "title": ctitle, "bullets": chunk, "note": cnote, "font_size": fs})
            rows.append({"src": pid, "id": cid, "layout_before": declared, "layout_after": target,
                         "title_before": str(p.get("title", "")), "title_after": ctitle,
                         "n_before": len(p.get("bullets", []) or []), "n_after": len(chunk),
                         "max_before": max_before, "max_after": max((len(b) for b in chunk), default=0),
                         "note_before": len(str(note0).strip()), "note_after": len(cnote),
                         "acts": cacts or ["按模板套用布局"]})
    return out, rows, todos


def style_of(tpl):
    st = tpl.get("style", {}) or {}
    sl, mg, ft, cl = st.get("slide", {}) or {}, st.get("margins", {}) or {}, st.get("fonts", {}) or {}, st.get("colors", {}) or {}
    return {
        "w": mm(sl.get("width", 338)), "h": mm(sl.get("height", 190)),
        "top": mm(mg.get("top", 16)), "right": mm(mg.get("right", 20)), "bottom": mm(mg.get("bottom", 16)), "left": mm(mg.get("left", 20)),
        "title_font": ft.get("title", "sans-serif"), "body_font": ft.get("body", ft.get("title", "sans-serif")),
        "title_size": int(ft.get("title_size", 32)), "body_size": int(ft.get("body_size", 22)),
        "bg": cl.get("background", "#FFFFFF"), "c_title": cl.get("title", "#333333"), "c_body": cl.get("body", "#333333"), "accent": cl.get("accent"),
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


def dump_pages_yaml(pages):
    out = ["pages:"]
    for p in pages:
        out += [f"  - id: {p['id']}", f"    layout: {p['layout']}", f"    title: {p['title']}"]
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
    save_text(path, "\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser(description="按模板规范重排文本稿，产出演示稿源")
    ap.add_argument("template"); ap.add_argument("deck")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--check", action="store_true", help="重排后调用 deck_template_adapter.py 自检")
    ap.add_argument("--fix-titles", action="store_true", help="超长标题自动截断（默认只列待办）")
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
                          "bullets": [str(b) for b in (p.get("bullets", []) or [])], "note": str(p.get("note", "") or "")} for p in pages_in]))
    meta = {"marp": "true", "theme": "default", "paginate": "true", "style": build_css(S, pages_out)}
    size = marp_size(S)
    if size:
        meta["size"] = size
    for p in pages_out:
        p["class"] = f"{p['layout']}" + (f" fs{p['font_size']}" if p["font_size"] != S["body_size"] else "")
    save_text(os.path.join(after_dir, "slides.md"),
              dump_deck(meta, [{"layout": p["class"], "title": p["title"], "bullets": p["bullets"], "note": p["note"]} for p in pages_out]))
    save_text(os.path.join(after_dir, "文本稿.yaml"), dump_pages_yaml(pages_out))
    write_report(os.path.join(a.out_dir, "重排对照.md"), a.template, a.deck, S, pages_in, pages_out, rows, todos, size)

    print(f"重排完成：{len(pages_in)} 页 → {len(pages_out)} 页；输出目录 {a.out_dir}")
    for r in rows:
        print(f"  {r['src']:<5}→ {r['id']:<8} [{r['layout_before']} → {r['layout_after']}]  要点 {r['n_before']}→{r['n_after']}  字号 {r['font_size']}pt  {'；'.join(r['acts'])}")
    print(f"人工待办 {len(todos)} 项" + ("：" if todos else ""))
    for t in todos:
        print(f"  - {t}")

    if a.check:
        here = os.path.dirname(os.path.abspath(__file__))
        res = subprocess.run([sys.executable, "-X", "utf8", os.path.join(here, "deck_template_adapter.py"), a.template,
                              os.path.join(after_dir, "文本稿.yaml")], capture_output=True, text=True, encoding="utf-8")
        save_text(os.path.join(after_dir, "校验报告.txt"), res.stdout)
        tail = [l for l in res.stdout.splitlines() if l.strip()][-1]
        print(f"自检（deck_template_adapter.py）exit={res.returncode}：{tail}")
        bad = [l for l in res.stdout.splitlines() if l.startswith("✘")]
        for l in bad:
            print(f"  {l}")


if __name__ == "__main__":
    main()
