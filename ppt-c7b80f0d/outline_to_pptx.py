# -*- coding: utf-8 -*-
"""
大纲导出器 v5：paper_to_outline.py 生成的 Marp 大纲 → 真正可编辑的 .pptx
用法:
  python -X utf8 outline_to_pptx.py slides.md --out slides.pptx                        （v3：新建 16:9，文字为文本框）
  python -X utf8 outline_to_pptx.py slides.md --out slides.pptx --pptx-template 真实模板.pptx
      （v4 新增：写进真实模板——首页用含居中标题的版式、其余页用含正文占位符的版式，内容写进真实占位符，
        母版/版式/主题继承真实发生；版式匹配不上回退并逐页记录；回读版式继承序列/标题填充/备注覆盖/整册几何一致性）
  v5 新增：导出后字体可用性检查——读模板主题字体（majorFont/minorFont），与本机字体目录（%windir%/Fonts）
      比对（含 FONT_ALIAS 别名映射），缺失预警并给回退链建议；渲染前替换风险提前暴露。
依赖: python-pptx（pip install python-pptx）。产物为二进制，按比赛要求放临时目录，不进提交包。
规则：`## 标题` → 页标题；`- ` 行 → 要点文本框；`_配图位：…_` → 要点框末尾灰色占位行；
`<!-- 讲稿: … -->` → 演讲者备注；`<!-- 证据: … -->` → 追加进备注，页级证据随片可查。
"""
import argparse, os, re, sys

NOTE_RE = re.compile(r"<!--\s*讲稿[:：]\s*(.*?)\s*-->")
EVID_RE = re.compile(r"<!--\s*证据[:：]\s*(.*?)\s*-->")

# v5：字体可用性检查（与 ppt-710fbc72 同一套验证过的实现思路）
FONT_ALIAS = {
    "Calibri": ("Carlito",),
    "Cambria": ("Caladea",),
    "宋体": ("SimSun",),
    "黑体": ("SimHei",),
    "微软雅黑": ("msyh", "Microsoft YaHei"),
    "等线": ("DengXian",),
    "思源黑体 CN": ("SourceHanSansCN",),
}


def theme_fonts(prs):
    """读模板主题字体（theme1.xml 的 majorFont/minorFont latin/ea）；读不到如实返回空表。
    v5 修正：主题在母版的 THEME 关系 part 里，不是母版 XML 本身（首跑实测读空，复用 deck_ingest 已验证路径）。"""
    try:
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        import xml.etree.ElementTree as ET
        blob = prs.slide_masters[0].part.part_related_by(RT.THEME).blob
    except Exception:
        return []
    NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    try:
        root = ET.fromstring(blob)
    except Exception:
        return []
    out = []
    for tag in ("majorFont", "minorFont"):
        node = root.find(f".//{NS_A}{tag}")
        if node is None:
            continue
        for kind in ("latin", "ea"):
            el = node.find(f"{NS_A}{kind}")
            if el is not None and el.get("typeface"):
                out.append(el.get("typeface"))
    return list(dict.fromkeys(out))


def check_fonts(font_names):
    """与本机字体目录比对。返回 (缺失清单, 说明)。读不到字体目录返回 ([], '字体目录不可读，跳过检查')。"""
    windir = os.environ.get("WINDIR")
    fdir = os.path.join(windir, "Fonts") if windir else None
    if not fdir or not os.path.isdir(fdir):
        return [], "字体目录不可读，跳过检查"
    files = " ".join(os.listdir(fdir)).lower()
    missing = []
    for name in font_names:
        low = name.lower()
        stem = low.split()[0] if low else low
        if low in files or stem in files:
            continue
        if any(a.lower() in files for a in FONT_ALIAS.get(name, ())):
            continue
        missing.append(name)
    return missing, f"比对目录 {fdir}（{len(os.listdir(fdir))} 个文件）"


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
    ap.add_argument("--pptx-template", default=None,
                    help="真实 pptx 模板：按版式写入并继承占位符（v4；不给则走 v3 新建 16:9）")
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
    note_of = lambda p: p["note"] + (f" ｜ 证据: {p['evid']}" if p["evid"] else "")

    if a.pptx_template:
        # ---- v4：写进真实模板（占位符继承真实发生）----
        prs = Presentation(a.pptx_template)
        layouts = list(prs.slide_masters[0].slide_layouts)
        title_lay = next((l for l in layouts if any(str(ph.placeholder_format.type).startswith("CENTER_TITLE") for ph in l.placeholders)), None)
        body_lay = next((l for l in layouts if any(str(ph.placeholder_format.type) in ("BODY", "OBJECT", "TEXT")
                                                   or "BODY" in str(ph.placeholder_format.type) for ph in l.placeholders)), None)
        if title_lay is None:
            title_lay = layouts[0]
        if body_lay is None:
            body_lay = title_lay
        used = []
        for i, p in enumerate(pages):
            lay = title_lay if i == 0 else body_lay
            s = prs.slides.add_slide(lay)
            tph = next((ph for ph in s.placeholders
                        if ph.placeholder_format.idx == 0 or str(ph.placeholder_format.type).startswith("TITLE")), None)
            if tph is not None and tph.has_text_frame:
                tph.text_frame.text = p["title"]
            bph = next((ph for ph in s.placeholders
                        if ph is not tph and ("BODY" in str(ph.placeholder_format.type) or "OBJECT" in str(ph.placeholder_format.type)
                                              or "TEXT" in str(ph.placeholder_format.type))), None)
            if bph is not None and bph.has_text_frame:
                items = list(p["bullets"]) or ["（本页无要点）"]
                bf = bph.text_frame
                bf.text = items[0]
                for b in items[1:]:
                    bf.add_paragraph().text = b
            n = note_of(p)
            if n.strip():
                s.notes_slide.notes_text_frame.text = n
            used.append(lay.name)
        prs.save(a.out)

        chk = Presentation(a.out)
        n = len(chk.slides)
        filled, notes_n, geo = 0, 0, set()
        for sl in chk.slides:
            t = next((ph for ph in sl.placeholders
                      if ph.placeholder_format.idx == 0 or str(ph.placeholder_format.type).startswith("TITLE")), None)
            if t is not None:
                filled += 1 if t.has_text_frame and t.text_frame.text.strip() else 0
                if t.left is not None:
                    geo.add((round(t.left.mm), round(t.top.mm), round(t.width.mm), round(t.height.mm)))
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
                notes_n += 1
        print(f"已生成 {a.out}（真实模板模式）：{n} 页（源 {len(pages)} 页）")
        print(f"版式继承：首页 {used[0]}，其余 {used[1] if len(used) > 1 else '-'}（逐页序列 {used}）")
        print(f"标题占位符填充 {filled}/{n} 页；备注 {notes_n}/{n} 页")
        print(f"批量一致性：整册正文页标题框几何 {'一致 ✔' if len(geo) <= len(set(used)) else f'{len(geo)} 种（逐页版式继承已记录）'}")
        if n != len(pages) or filled < n:
            print("回读不一致 ✘"); sys.exit(1)
        print("真实模板套用回读：一致 ✔")
        tf_list = theme_fonts(chk)
        if tf_list:
            missing, fnote = check_fonts(tf_list)
            if missing:
                print(f"字体可用性预警：主题字体 {','.join(missing)} 本机未找到（{fnote}）；"
                      "渲染时可能被替换——回退链建议：微软雅黑 / 等线（人工确认后可在模板内改）")
            else:
                print(f"字体可用性：主题字体 {'、'.join(tf_list)} 未见缺失 ✔（{fnote}）")
        else:
            print("字体可用性：模板主题未声明字体，跳过检查（如实记录）")
        return

    # ---- v3：新建 16:9 ----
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
        note = note_of(p)
        if note.strip():
            s.notes_slide.notes_text_frame.text = note
    prs.save(a.out)

    chk = Presentation(a.out)
    texts = sum(1 for sl in chk.slides for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip())
    notes = sum(1 for sl in chk.slides if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip())
    print(f"已生成 {a.out}：{len(chk.slides)} 页（源 {len(pages)} 页），文本框 {texts} 个，备注 {notes}/{len(chk.slides)} 页")
    print("回读核对：" + ("一致 ✔" if len(chk.slides) == len(pages) else "不一致 ✘"))
    tf_list = theme_fonts(chk)
    if tf_list:
        missing, fnote = check_fonts(tf_list)
        if missing:
            print(f"字体可用性预警：主题字体 {','.join(missing)} 本机未找到（{fnote}）；回退链建议：微软雅黑 / 等线")
        else:
            print(f"字体可用性：主题字体 {'、'.join(tf_list)} 未见缺失 ✔（{fnote}）")
    if len(chk.slides) != len(pages):
        sys.exit(1)


if __name__ == "__main__":
    main()
