# -*- coding: utf-8 -*-
"""
演示稿源 → 真正可编辑的 .pptx（文字为占位符/文本框，不是图片）
用法:
  python -X utf8 deck_to_pptx.py slides.md --out slides.pptx                    # 独立新建模式（16:9）
  python -X utf8 deck_to_pptx.py slides.md --out slides.pptx --pptx-template 模板.pptx   # 真实模板模式
依赖: python-pptx（pip install python-pptx）。产物 .pptx 为二进制，按比赛要求不放入提交包，只在本地/运行时使用。
独立模式：16:9，标题框/正文框按固定边距摆放，讲稿写备注栏。
模板模式：按占位符类型挑版式，把页面写进真实模板（封面页 layout=title → 首个含标题占位符且无正文占位符的版式；
          其余页 → 首个同时含标题与正文/对象/文本占位符的版式），
          继承模板母版的字体/配色/页脚，不修改任何母版与版式；模板文件里原有的内容页被移除（只保留母版与版式），
          成品页数等于演示稿源页数；讲稿写备注栏；生成后逐页回读核对（页数/版式/标题/要点/备注/标题框几何），
          版式缺标题或正文占位符导致该页未填充时，回读核对不一致并以 exit 1 报告，不静默跳过。
"""
import argparse, sys


def _pick_layouts(prs):
    """挑版式：标题版式（有标题占位符且无正文占位符优先）与正文版式（有正文/对象/文本占位符）。"""
    title_ly, body_ly = None, None
    for ly in prs.slide_layouts:
        has_title = any(ph.placeholder_format.type in (13,) or str(ph.placeholder_format.type).startswith("TITLE")
                        or ph.placeholder_format.idx == 0 for ph in ly.placeholders)
        ph_types = [str(ph.placeholder_format.type) for ph in ly.placeholders]
        has_body = any(("BODY" in t or "OBJECT" in t or "TEXT" in t) for t in ph_types)
        if has_title and has_body and body_ly is None:
            body_ly = ly
        elif has_title and not has_body and title_ly is None:
            title_ly = ly
    if title_ly is None:
        title_ly = body_ly or prs.slide_layouts[0]
    if body_ly is None:
        body_ly = title_ly
    return title_ly, body_ly


def _body_placeholder(slide):
    """正文占位符：BODY/OBJECT/TEXT，封面版式的 SUBTITLE 也算（否则封面页的汇报人等信息会被静默丢掉）。"""
    for ph in slide.placeholders:
        t = str(ph.placeholder_format.type)
        if "BODY" in t or "OBJECT" in t or "TEXT" in t or "SUBTITLE" in t:
            return ph
    return None


def main():
    ap = argparse.ArgumentParser(description="演示稿源 → 可编辑 pptx（可选）")
    ap.add_argument("deck"); ap.add_argument("--out", required=True)
    ap.add_argument("--pptx-template", default=None, help="真实模板 pptx（按版式写入，继承母版样式，不改母版）")
    a = ap.parse_args()
    try:
        from pptx import Presentation
        from pptx.util import Mm, Pt
    except ImportError:
        print("需要 python-pptx：pip install python-pptx"); sys.exit(2)
    from deck_source import load_deck
    meta, pages = load_deck(a.deck)

    if a.pptx_template:
        if not __import__("os").path.exists(a.pptx_template):
            print(f"错误：找不到模板 {a.pptx_template}"); sys.exit(1)
        try:
            prs = Presentation(a.pptx_template)
        except Exception as e:   # 损坏或不是 pptx：给出明确错误，而不是 traceback
            print(f"错误：无法打开模板 {a.pptx_template}（不是有效的 .pptx 或已损坏）：{e}"); sys.exit(1)
        # 模板只提供母版与版式：文件里原有的内容页不带进成品，否则页数会与演示稿源叠加
        existing = len(prs.slides)
        if existing:
            sldIdLst = prs.slides._sldIdLst
            for sldId in list(sldIdLst):
                prs.part.drop_rel(sldId.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
                sldIdLst.remove(sldId)
        title_ly, body_ly = _pick_layouts(prs)
        mode = f"真实模板模式（模板 {__import__('os').path.basename(a.pptx_template)}，标题版式「{title_ly.name}」/正文版式「{body_ly.name}」，母版未改动，已移除模板原有内容页 {existing} 页）"
    else:
        prs = Presentation()
        W, H = Mm(338.3), Mm(190.5)
        prs.slide_width, prs.slide_height = W, H
        M_TOP, M_SIDE, TITLE_H, GAP = Mm(14), Mm(18), Mm(20), Mm(6)
        title_ly, body_ly = None, None
        mode = "独立新建模式（16:9）"

    geom = []
    for p in pages:
        if a.pptx_template:
            s = prs.slides.add_slide(title_ly if p["layout"] == "title" else body_ly)
            if s.shapes.title is not None:
                s.shapes.title.text = p["title"]  # 版式无标题占位符时跳过，不硬造文本框破坏版式
            body = _body_placeholder(s)
            if body is not None and p["bullets"]:
                tf = body.text_frame
                tf.text = p["bullets"][0]
                for b in p["bullets"][1:]:
                    tf.add_paragraph().text = b
        else:
            if p["layout"] == "title":
                s = prs.slides.add_slide(prs.slide_layouts[0])
                s.shapes.title.text = p["title"]
                body = s.placeholders[1]
                body.text = "\n".join(p["bullets"])
                s.shapes.title.left, s.shapes.title.top = M_SIDE, Mm(60)
                s.shapes.title.width, s.shapes.title.height = W - 2 * M_SIDE, Mm(30)
                body.left, body.top, body.width, body.height = M_SIDE, Mm(100), W - 2 * M_SIDE, Mm(40)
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
                s.shapes.title.left, s.shapes.title.top = M_SIDE, M_TOP
                s.shapes.title.width, s.shapes.title.height = W - 2 * M_SIDE, TITLE_H
                body.left = M_SIDE
                body.top = M_TOP + TITLE_H + GAP
                body.width = W - 2 * M_SIDE
                body.height = H - M_TOP - TITLE_H - GAP - Mm(14)
        if p["note"]:
            s.notes_slide.notes_text_frame.text = p["note"]
        if s.shapes.title is not None:
            geom.append((s.shapes.title.left, s.shapes.title.top, s.shapes.title.width, s.shapes.title.height))
    prs.save(a.out)

    # 回读核对：页数、逐页版式/标题/要点/备注、整册标题框几何一致性（模板模式）
    chk = Presentation(a.out)
    texts = sum(1 for sl in chk.slides for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
    pics = sum(1 for sl in chk.slides for sh in sl.shapes if sh.shape_type == 13)
    print(f"已生成 {a.out}（{mode}）：{len(chk.slides)} 页，文本框 {texts} 个，图片 {pics} 个，"
          f"尺寸 {chk.slide_width.mm:.0f}×{chk.slide_height.mm:.0f} mm")
    if a.pptx_template:
        lay_names, notes_n, title_n = [], 0, 0
        for i, sl in enumerate(chk.slides, 1):
            lay_names.append(sl.slide_layout.name)
            if sl.shapes.title is not None and sl.shapes.title.text.strip():
                title_n += 1
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
                notes_n += 1
        consistent = len(set(geom[1:])) <= 1 if len(geom) > 2 else True
        # 有要点的页必须真的写进了正文占位符：版式缺正文占位符时要点会被静默丢掉，这里按回读结果计数
        body_n = sum(1 for sl in chk.slides if (ph := _body_placeholder(sl)) is not None and ph.text_frame.text.strip())
        n_bul = sum(1 for p in pages if p["bullets"])
        print(f"逐页版式继承：{lay_names}")
        print(f"标题填充 {title_n}/{len(chk.slides)} 页；要点写入 {body_n}/{n_bul} 页；备注 {notes_n}/{len(chk.slides)} 页；"
              f"整册正文页标题框几何 {'一致 ✓' if consistent else '不一致 ✘'}")
        ok = (len(chk.slides) == len(pages) and title_n == len(pages) and body_n == n_bul
              and notes_n == sum(1 for p in pages if p["note"]) and consistent)
        print("真实模板回读核对：" + ("一致 ✔" if ok else "不一致 ✘"))
        sys.exit(0 if ok else 1)
    if len(chk.slides) != len(pages) or pics:
        print("回读核对不一致 ✘"); sys.exit(1)
    print("回读核对：一致 ✔")


if __name__ == "__main__":
    main()
