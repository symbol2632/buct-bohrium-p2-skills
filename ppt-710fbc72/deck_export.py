# -*- coding: utf-8 -*-
"""
模板导出器 v4：演示稿源 + 模板规范 YAML → 真正可编辑的 .pptx
用法:
  python -X utf8 deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx           （属性级落地，v3 兼容）
  python -X utf8 deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx --pptx-template 真实模板.pptx
      （v4 新增：写进真实模板——按版式名 add_slide、内容写进真实占位符，母版/版式/主题字体色继承真实发生；
        版式名匹配不上时回退 default 并逐页记录；批量一致性回读：整册版式继承/标题占位符几何/备注覆盖逐项核对）
依赖: python-pptx（pip install python-pptx）。产物为二进制，按比赛要求放临时目录，不进提交包。
"""
import argparse, os, sys


def norm(s):
    return str(s or "").strip().lower()


def main():
    ap = argparse.ArgumentParser(description="演示稿源 + 模板规范 → 可编辑 pptx")
    ap.add_argument("deck"); ap.add_argument("template"); ap.add_argument("--out", required=True)
    ap.add_argument("--pptx-template", default=None,
                    help="真实 pptx 模板：按版式写入并继承占位符（v4；不给则走 v3 属性级新建）")
    a = ap.parse_args()
    try:
        from pptx import Presentation
        from pptx.util import Mm, Pt
        from pptx.dml.color import RGBColor
    except ImportError:
        print("需要 python-pptx：pip install python-pptx"); sys.exit(2)
    from deck_source import load_deck
    from deck_relayout import style_of
    from deck_template_adapter import parse_mini_yaml

    try:
        tpl = parse_mini_yaml(open(a.template, encoding="utf-8").read())
        S = style_of(tpl)
        meta, pages = load_deck(a.deck)
    except (OSError, ValueError) as e:
        print(f"错误：{e}"); sys.exit(1)

    def color(hx):
        hx = str(hx).lstrip("#")
        return RGBColor(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))

    if a.pptx_template:
        # ---- v4：写进真实模板（占位符继承真实发生）----
        prs = Presentation(a.pptx_template)
        lay_map = {norm(l.name): l for l in prs.slide_masters[0].slide_layouts}
        rules = tpl.get("rules", {}) if isinstance(tpl, dict) else {}
        default_key = norm(rules.get("default_layout"))
        default_lay = lay_map.get(default_key) or next(
            (l for l in prs.slide_masters[0].slide_layouts if any(
                ph.placeholder_format.idx == 1 for ph in l.placeholders)), None)
        if default_lay is None:
            default_lay = prs.slide_masters[0].slide_layouts[0]
        lay_log, fallback = [], 0
        for p in pages:
            tokens = (p.get("layout") or "").split()
            # class 里除 fsNN 字号标记外的 token 组合即原始版式名（如 "Title Slide"）
            want = norm(" ".join(t for t in tokens if not (t.startswith("fs") and t[2:].isdigit())))
            lay = lay_map.get(want)
            if lay is None:
                lay = default_lay
                fallback += 1
                lay_log.append((p["title"][:12], want or "(空)", f"回退 {default_lay.name}"))
            else:
                lay_log.append((p["title"][:12], want, f"继承 {lay.name}"))
            s = prs.slides.add_slide(lay)
            # 标题占位符（idx 0 或 TITLE/CENTER_TITLE 类型）
            tph = None
            for ph in s.placeholders:
                k = str(ph.placeholder_format.type)
                if ph.placeholder_format.idx == 0 or "TITLE" in k:
                    tph = ph
                    break
            if tph is not None and tph.has_text_frame:
                tph.text_frame.text = p["title"]
            # 正文占位符（第一个 BODY/OBJECT/TEXT 且非标题）
            bph = None
            for ph in s.placeholders:
                k = str(ph.placeholder_format.type)
                if ph is not tph and ("BODY" in k or "OBJECT" in k or "TEXT" in k):
                    bph = ph
                    break
            if bph is not None and bph.has_text_frame and p.get("bullets"):
                bf = bph.text_frame
                bf.text = p["bullets"][0]
                for b in p["bullets"][1:]:
                    bf.add_paragraph().text = b
            if p.get("note"):
                s.notes_slide.notes_text_frame.text = p["note"]
        prs.save(a.out)

        # ---- 回读核对（占位符继承逐页可查 + 批量一致性）----
        chk = Presentation(a.out)
        n = len(chk.slides)
        title_geo = set()
        filled, notes_n = 0, 0
        inherited_lays = []
        for i, sl in enumerate(chk.slides, 1):
            inherited_lays.append(sl.slide_layout.name)
            t = None
            for ph in sl.placeholders:
                k = str(ph.placeholder_format.type)
                if ph.placeholder_format.idx == 0 or "TITLE" in k:
                    t = ph
                    break
            if t is not None:
                filled += 1 if t.has_text_frame and t.text_frame.text.strip() else 0
                if t.left is not None:
                    title_geo.add((round(t.left.mm), round(t.top.mm), round(t.width.mm), round(t.height.mm)))
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
                notes_n += 1
        incons = len(title_geo) > 1
        print(f"已生成 {a.out}（真实模板模式）：{n} 页（源 {len(pages)} 页）")
        for t12, want, act in lay_log:
            print(f"  页[{t12}] 请求版式 {want} → {act}")
        print(f"占位符继承：版式序列 {inherited_lays}")
        print(f"标题占位符填充 {filled}/{n} 页；备注 {notes_n}/{n} 页")
        print(f"批量一致性：整册标题框几何 {'一致 ✔' if not incons else f'{len(title_geo)} 种（各页版式定义不同属正常，逐页版式继承已记录）'}")
        print(f"版式回退 {fallback} 页（请求版式不在模板，按 rules.default_layout 兜底，已逐页记录）")
        if n != len(pages) or filled < n:
            print("回读不一致 ✘"); sys.exit(1)
        print("真实模板套用回读：一致 ✔")
        return

    # ---- v3：属性级新建落地 ----
    W, H = Mm(S["w"]), Mm(S["h"])
    M_TOP, M_SIDE = Mm(S["top"]), Mm(S["left"])
    TITLE_H, GAP = Mm(20), Mm(6)

    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    for p in pages:
        classes = (p.get("layout") or "content").split()
        body_fs = S["body_size"]
        for c in classes:
            if c.startswith("fs") and c[2:].isdigit():
                body_fs = int(c[2:])
        is_title_page = "title" in classes
        s = prs.slides.add_slide(prs.slide_layouts[0] if is_title_page else prs.slide_layouts[1])
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = color(S["bg"])
        tf = s.shapes.title.text_frame
        tf.word_wrap = True
        tf.text = p["title"]
        for para in tf.paragraphs:
            for r in para.runs:
                r.font.name = S["title_font"]; r.font.size = Pt(S["title_size"]); r.font.color.rgb = color(S["c_title"])
        body = s.placeholders[1]
        bf = body.text_frame
        bf.word_wrap = True
        bf.text = p["bullets"][0] if p["bullets"] else ""
        for b in p["bullets"][1:]:
            bf.add_paragraph().text = b
        for para in bf.paragraphs:
            for r in para.runs:
                r.font.name = S["body_font"]; r.font.size = Pt(body_fs); r.font.color.rgb = color(S["c_body"])
        if is_title_page:
            s.shapes.title.left, s.shapes.title.top = M_SIDE, Mm(S["h"] * 0.32)
            s.shapes.title.width, s.shapes.title.height = W - 2 * M_SIDE, Mm(30)
            body.left, body.top = M_SIDE, Mm(S["h"] * 0.55)
            body.width, body.height = W - 2 * M_SIDE, Mm(40)
        else:
            s.shapes.title.left, s.shapes.title.top = M_SIDE, M_TOP
            s.shapes.title.width, s.shapes.title.height = W - 2 * M_SIDE, TITLE_H
            body.left, body.top = M_SIDE, M_TOP + TITLE_H + GAP
            body.width, body.height = W - 2 * M_SIDE, H - M_TOP - TITLE_H - GAP - Mm(S["bottom"])
        if p["note"]:
            s.notes_slide.notes_text_frame.text = p["note"]
    prs.save(a.out)

    chk = Presentation(a.out)
    texts = sum(1 for sl in chk.slides for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
    fonts = sorted({r.font.name for sl in chk.slides for sh in sl.shapes if sh.has_text_frame
                    for para in sh.text_frame.paragraphs for r in para.runs if r.font.name})
    sizes = sorted({int(r.font.size.pt) for sl in chk.slides for sh in sl.shapes if sh.has_text_frame
                    for para in sh.text_frame.paragraphs for r in para.runs if r.font.size})
    notes = sum(1 for sl in chk.slides if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip())
    print(f"已生成 {a.out}：{len(chk.slides)} 页（源 {len(pages)} 页），文本框 {texts} 个，备注 {notes}/{len(chk.slides)} 页")
    print(f"页面 {chk.slide_width.mm:g}×{chk.slide_height.mm:g} mm（模板 {S['w']:g}×{S['h']:g}）；字体 {fonts}；字号 {sizes}pt（标题 {S['title_size']}、正文 {S['body_size']}）")
    ok = (len(chk.slides) == len(pages) and chk.slide_width.mm == S["w"] and chk.slide_height.mm == S["h"]
          and S["title_font"] in fonts and S["body_font"] in fonts and S["title_size"] in sizes)
    print("模板套用回读：" + ("一致 ✔" if ok else "不一致 ✘"))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
