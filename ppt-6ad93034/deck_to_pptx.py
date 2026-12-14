# -*- coding: utf-8 -*-
"""
演示稿源 → 真正可编辑的 .pptx（文字为文本框，不是图片）
用法: python -X utf8 deck_to_pptx.py slides.md --out slides.pptx
依赖: python-pptx（pip install python-pptx）。本脚本为可选转换路径，产物 .pptx 为二进制，
按比赛要求不放入提交包，只在本地使用。
版式：16:9；标题框/正文框按固定边距摆放；讲稿写入备注栏。
"""
import argparse, sys

def main():
    ap = argparse.ArgumentParser(description="演示稿源 → 可编辑 pptx（可选）")
    ap.add_argument("deck"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        from pptx import Presentation
        from pptx.util import Mm, Pt
    except ImportError:
        print("需要 python-pptx：pip install python-pptx"); sys.exit(2)
    from deck_source import load_deck
    meta, pages = load_deck(a.deck)

    prs = Presentation()
    W, H = Mm(338.3), Mm(190.5)
    prs.slide_width, prs.slide_height = W, H
    M_TOP, M_SIDE, TITLE_H, GAP = Mm(14), Mm(18), Mm(20), Mm(6)

    def place(shape, left, top, width, height):
        shape.left, shape.top, shape.width, shape.height = left, top, width, height

    for p in pages:
        if p["layout"] == "title":
            s = prs.slides.add_slide(prs.slide_layouts[0])
            s.shapes.title.text = p["title"]
            body = s.placeholders[1]
            body.text = "\n".join(p["bullets"])
            place(s.shapes.title, M_SIDE, Mm(60), W - 2 * M_SIDE, Mm(30))
            place(body, M_SIDE, Mm(100), W - 2 * M_SIDE, Mm(40))
        else:
            s = prs.slides.add_slide(prs.slide_layouts[1])
            s.shapes.title.text = p["title"]
            body = s.placeholders[1]
            tf = body.text_frame
            tf.text = p["bullets"][0] if p["bullets"] else ""
            for b in p["bullets"][1:]:
                tf.add_paragraph().text = b
            for para in tf.paragraphs:
                for r in para.runs:
                    r.font.size = Pt(22)
            place(s.shapes.title, M_SIDE, M_TOP, W - 2 * M_SIDE, TITLE_H)
            place(body, M_SIDE, M_TOP + TITLE_H + GAP, W - 2 * M_SIDE, H - M_TOP - TITLE_H - GAP - Mm(14))
        if p["note"]:
            s.notes_slide.notes_text_frame.text = p["note"]
    prs.save(a.out)

    # 回读核对：确认是文字不是图片
    chk = Presentation(a.out)
    texts = sum(1 for sl in chk.slides for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
    pics = sum(1 for sl in chk.slides for sh in sl.shapes if sh.shape_type == 13)
    print(f"已生成 {a.out}：{len(chk.slides)} 页，文本框 {texts} 个，图片 {pics} 个，尺寸 {chk.slide_width.mm:.0f}×{chk.slide_height.mm:.0f} mm")
    if len(chk.slides) != len(pages) or pics:
        print("回读核对不一致 ✘"); sys.exit(1)


if __name__ == "__main__":
    main()
