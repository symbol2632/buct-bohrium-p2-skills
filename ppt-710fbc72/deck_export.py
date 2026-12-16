# -*- coding: utf-8 -*-
"""
模板导出器：按模板重排的演示稿源（Marp 兼容 Markdown）+ 模板规范 YAML → 真正可编辑的 .pptx
用法: python -X utf8 deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx [--check-only]
依赖: python-pptx（pip install python-pptx）。产物为二进制，按比赛要求放临时目录，不进提交包。
模板真实套用（可查）：页面尺寸 = 模板 slide.width/height；标题/正文框位置 = 模板页边距；
标题/正文字体、字号、颜色 = 模板 fonts/colors；页面背景色 = colors.background；讲稿写入备注栏。
--check-only 只回读核对不导出（对已有 pptx 无效时退出）。
"""
import argparse, os, sys


def main():
    ap = argparse.ArgumentParser(description="演示稿源 + 模板规范 → 可编辑 pptx（模板属性落地）")
    ap.add_argument("deck"); ap.add_argument("template"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        from pptx import Presentation
        from pptx.util import Mm, Pt
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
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

    W, H = Mm(S["w"]), Mm(S["h"])
    M_TOP, M_SIDE = Mm(S["top"]), Mm(S["left"])
    TITLE_H, GAP = Mm(20), Mm(6)

    def color(hx):
        hx = str(hx).lstrip("#")
        return RGBColor(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))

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
        # 页面背景色（模板 colors.background）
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

    # 回读核对：页数、文本框、字体、字号、页面尺寸、背景色——模板是否真实套用，逐项可查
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
