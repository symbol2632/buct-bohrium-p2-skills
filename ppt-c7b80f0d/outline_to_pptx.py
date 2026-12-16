# -*- coding: utf-8 -*-
"""
大纲导出器：paper_to_outline.py 生成的 Marp 大纲 → 真正可编辑的 .pptx（16:9，文字为文本框）
用法: python -X utf8 outline_to_pptx.py slides.md --out slides.pptx
依赖: python-pptx（pip install python-pptx）。产物为二进制，按比赛要求放临时目录，不进提交包。
规则：`## 标题` → 页标题；`- ` 行 → 要点文本框；`_配图位：…_` → 要点框末尾灰色占位行；
`<!-- 讲稿: … -->` → 演讲者备注；`<!-- 证据: … -->` → 追加进备注，页级证据随片可查。
回读核对页数 / 文本框数 / 备注覆盖。
"""
import argparse, os, re, sys

NOTE_RE = re.compile(r"<!--\s*讲稿[:：]\s*(.*?)\s*-->")
EVID_RE = re.compile(r"<!--\s*证据[:：]\s*(.*?)\s*-->")


def parse_outline(text):
    pages, cur, in_fence = [], None, False
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("## ") or (line.startswith("# ") and cur is None and not pages):
            if cur:
                pages.append(cur)
            cur = {"title": line[line.index(" ") + 1:].strip(), "bullets": [], "note": "", "evid": ""}
        elif cur is None:
            continue
        else:
            m = NOTE_RE.match(line.strip())
            if m:
                cur["note"] += m.group(1)
                continue
            m = EVID_RE.match(line.strip())
            if m:
                cur["evid"] += m.group(1)
                continue
            s = line.strip()
            if s.startswith(("---", "marp:", "theme:", "paginate:", "<!--")):
                continue
            if s.startswith("_配图位"):
                cur["bullets"].append(s.strip("_"))
                continue
            if s:
                cur["bullets"].append(s.lstrip("-* ").strip())
    if cur:
        pages.append(cur)
    return pages


def main():
    ap = argparse.ArgumentParser(description="Marp 大纲 → 可编辑 pptx（讲稿/证据入备注）")
    ap.add_argument("outline"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        from pptx import Presentation
        from pptx.util import Mm, Pt
        from pptx.dml.color import RGBColor
    except ImportError:
        print("需要 python-pptx：pip install python-pptx"); sys.exit(2)
    try:
        with open(a.outline, encoding="utf-8") as f:
            pages = parse_outline(f.read())
    except OSError as e:
        print(f"错误：{e}"); sys.exit(1)
    if not pages:
        print("错误：未解析到任何 '## ' 页"); sys.exit(1)

    GRAY = RGBColor(0x88, 0x88, 0x88)
    prs = Presentation()
    W, H = Mm(338.3), Mm(190.5)
    prs.slide_width, prs.slide_height = W, H
    M_TOP, M_SIDE, TITLE_H, GAP = Mm(14), Mm(18), Mm(20), Mm(6)
    for p in pages:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        tf = s.shapes.title.text_frame
        tf.word_wrap = True
        tf.text = p["title"]
        for para in tf.paragraphs:
            for r in para.runs:
                r.font.size = Pt(28)
        body = s.placeholders[1]
        bf = body.text_frame
        bf.word_wrap = True
        items = list(p["bullets"]) or ["（本页无要点）"]
        bf.text = items[0]
        for b in items[1:]:
            bf.add_paragraph().text = b
        for i, para in enumerate(bf.paragraphs):
            for r in para.runs:
                r.font.size = Pt(18)
                if items[i].startswith("配图位："):
                    r.font.color.rgb = GRAY
        s.shapes.title.left, s.shapes.title.top = M_SIDE, M_TOP
        s.shapes.title.width, s.shapes.title.height = W - 2 * M_SIDE, TITLE_H
        body.left, body.top = M_SIDE, M_TOP + TITLE_H + GAP
        body.width, body.height = W - 2 * M_SIDE, H - M_TOP - TITLE_H - GAP - Mm(14)
        note = p["note"] + (f" ｜ 证据: {p['evid']}" if p["evid"] else "")
        if note.strip():
            s.notes_slide.notes_text_frame.text = note
    prs.save(a.out)

    chk = Presentation(a.out)
    texts = sum(1 for sl in chk.slides for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
    notes = sum(1 for sl in chk.slides if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip())
    print(f"已生成 {a.out}：{len(chk.slides)} 页（源 {len(pages)} 页），文本框 {texts} 个，备注 {notes}/{len(chk.slides)} 页")
    print("回读核对：" + ("一致 ✔" if len(chk.slides) == len(pages) else "不一致 ✘"))
    if len(chk.slides) != len(pages):
        sys.exit(1)


if __name__ == "__main__":
    main()
