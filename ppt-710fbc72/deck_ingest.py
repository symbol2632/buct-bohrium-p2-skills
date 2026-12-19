# -*- coding: utf-8 -*-
"""
deck_ingest：真实 pptx 模板 / 真实起始 deck 摄取器（v4 新增）
用法:
  python -X utf8 deck_ingest.py --template 模板.pptx --out-dir 输出目录
  python -X utf8 deck_ingest.py --deck 起始稿.pptx --out-dir 输出目录
  python -X utf8 deck_ingest.py --template 模板.pptx --deck 起始稿.pptx --out-dir 输出目录
输出（均为文本）:
  模板摄取 → template_spec_draft.yaml（可直接喂给 deck_relayout/deck_template_adapter 的规范草案）
             template_report.txt（母版/版式/占位符清单 + 主题字体/主题色 + 推导假设，逐项可查）
  起始稿摄取 → deck_draft.yaml（逐页 id/layout/title/bullets/note，直接进重排管线）
             deck_report.txt（逐页提取记录：版式名、文本段数、备注、图片计数）
依赖: python-pptx（pip install python-pptx）。示例与自测用模拟 pptx，正式案例以 /input 实际文件为准。
"""
import argparse, os, re, sys
from xml.etree import ElementTree as ET

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def esc(s):
    s = str(s)
    return s.replace(":", "：")


def theme_of(prs):
    """读主题字体与配色（theme1.xml）。返回 (major, minor, colors dict) 或 None。"""
    try:
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT
        masters = prs.slide_masters
        if not masters:
            return None
        blob = masters[0].part.part_related_by(RT.THEME).blob
    except Exception:
        return None
    root = ET.fromstring(blob)

    def font_of(tag):
        el = root.find(f".//{{{NS_A}}}{tag}")
        if el is None:
            return None
        latin = el.find(f"{{{NS_A}}}latin")
        return latin.get("typeface") if latin is not None else None

    colors = {}
    scheme = root.find(f".//{{{NS_A}}}clrScheme")
    if scheme is not None:
        for child in scheme:
            name = child.tag.split("}")[1]
            srgb = child.find(f"{{{NS_A}}}srgbClr")
            sysc = child.find(f"{{{NS_A}}}sysClr")
            colors[name] = (srgb.get("val") if srgb is not None else None) or \
                           (sysc.get("lastClr") if sysc is not None else None)
    return font_of("majorFont"), font_of("minorFont"), colors


def ph_kind(ph):
    try:
        t = ph.placeholder_format.type
        return str(t).split(" ")[0] if t is not None else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def geom_or_inherit(ph, container):
    """占位符几何：layout 里没有时查母版继承。返回 (可解析几何串 'x,y,w×h' 或 None, 来源)。"""
    try:
        if ph.left is not None:
            return f"{ph.left.mm:.0f},{ph.top.mm:.0f},{ph.width.mm:.0f}x{ph.height.mm:.0f}", "自身"
        idx = ph.placeholder_format.idx
        for mph in container.placeholders:
            if mph.placeholder_format.idx == idx and mph.left is not None:
                return f"{mph.left.mm:.0f},{mph.top.mm:.0f},{mph.width.mm:.0f}x{mph.height.mm:.0f}", "继承母版"
    except Exception:
        pass
    return None, ""


def ingest_template(path, outdir):
    from pptx import Presentation
    prs = Presentation(path)
    major, minor, colors = theme_of(prs) or (None, None, {})
    W, H = prs.slide_width.mm, prs.slide_height.mm
    master = prs.slide_masters[0] if prs.slide_masters else None
    lines = ["== 模板摄取报告 ==", f"文件: {os.path.basename(path)}",
             f"页面尺寸: {W:.1f} x {H:.1f} mm",
             f"主题字体: 标题(majorFont)={major or '未声明'}, 正文(minorFont)={minor or '未声明'}",
             f"主题色: {colors if colors else '未读到 clrScheme'}",
             f"母版数: {len(prs.slide_masters)}", ""]
    layouts_meta = []
    for li, lay in enumerate(prs.slide_masters[0].slide_layouts if master else []):
        phs = []
        title_geo = body_geo = None
        for ph in lay.placeholders:
            geo, origin = geom_or_inherit(ph, master)
            kind = ph_kind(ph)
            phs.append((ph.placeholder_format.idx, kind, geo or "几何未定义（运行时继承）"))
            if geo:
                if title_geo is None and "TITLE" in kind:
                    title_geo = geo
                if body_geo is None and kind in ("BODY", "OBJECT", "TEXT", "SUBTITLE"):
                    body_geo = geo
        phs.sort()
        lines.append(f"版式[{li}] 名称: {esc(lay.name)!r}  占位符 {len(phs)} 个")
        for idx, kind, geo in phs:
            lines.append(f"    idx={idx} type={kind} 几何={geo}")
        layouts_meta.append({"name": lay.name, "phs": phs, "title_box": title_geo, "body_box": body_geo})
        lines.append("")

    # 规范草案推导（假设写明，可人工改）
    title_lay = next((m for m in layouts_meta if any("CENTER_TITLE" in k or k == "TITLE" for _, k, _ in m["phs"])), None)
    content_lay = next((m for m in layouts_meta if any(k in ("BODY", "OBJECT", "TEXT") for _, k, _ in m["phs"])), None)
    tsize, bsize = 32, 20   # 主题未给字号时的推导基准（假设值，报告注明）
    lines += ["== 规范草案推导假设 =="
              , f"- 字号基准：主题未声明字号，取标题 {tsize}pt / 正文 {bsize}pt（假设值，按实际模板核对）",
              f"- bullets_max：正文版式占位符高度按行高约 {bsize*1.35/25.4*25.4:.0f}pt 估算（正文 20pt、行距 1.35）；实际可改",
              "- first_layout：取含居中标题占位符的版式；last_layout：未推导（缺省不校验，可手填）", ""]
    draft = ["# 模板规范草案（由 deck_ingest.py 从真实 pptx 自动生成，可人工修订后投给重排器）",
             "layouts:"]
    for m in layouts_meta:
        has_title = any("TITLE" in k for _, k, _ in m["phs"])
        has_body = any(k in ("BODY", "OBJECT", "TEXT") for _, k, _ in m["phs"])
        tmax = ""
        bmax = ""
        if has_body:
            bh = m.get("body_box")
            bh_mm = 0
            if bh and "x" in bh:
                try:
                    bh_mm = float(bh.split(",")[2].split("x")[1])
                except Exception:
                    bh_mm = 0
            if bh_mm > 0:
                n = max(3, int(bh_mm / (bsize * 1.35 / 72 * 25.4)))
                bmax = f"{n}"
        draft.append(f"  - name: {esc(m['name'])}")
        draft.append(f"    title_max: {18 if has_title else 40}")
        if m.get("title_box"):
            draft.append(f"    title_box: {m['title_box']}")
        draft.append(f"    bullets_max: {bmax if bmax else 8}")
        draft.append(f"    bullet_max: {40}")
        if m.get("body_box"):
            draft.append(f"    body_box: {m['body_box']}")
        draft.append(f"    note_required: {'true' if has_body else 'false'}")
    draft += ["rules:",
              f"  default_layout: {esc((content_lay or layouts_meta[0])['name']) if layouts_meta else '空白'}"]
    if title_lay:
        draft.append(f"  first_layout: {esc(title_lay['name'])}")
    draft += ["style:",
              f"  slide.width: {W:.0f}", f"  slide.height: {H:.0f}",
              "  margins.top: 16", "  margins.right: 20", "  margins.bottom: 16", "  margins.left: 20",
              f"  fonts.title: {major or '未声明'}", f"  fonts.body: {minor or '未声明'}",
              f"  fonts.title_size: {tsize}", f"  fonts.body_size: {bsize}",
              f"  colors.background: \"#{colors.get('lt1', 'FFFFFF')}\"",
              f"  colors.title: \"#{colors.get('dk1', '000000')}\"",
              f"  colors.body: \"#{colors.get('dk1', '262626')}\"",
              f"  colors.accent: \"#{colors.get('accent1', '1F3864')}\"",
              "# 注：以上 colors 取自模板 clrScheme；属性级落地用 deck_export.py，占位符级继承用 --pptx-template"]
    spec_path = os.path.join(outdir, "template_spec_draft.yaml")
    open(spec_path, "w", encoding="utf-8").write("\n".join(draft) + "\n")
    rep_path = os.path.join(outdir, "template_report.txt")
    open(rep_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"模板摄取 → {spec_path}\n           {rep_path}\n版式 {len(layouts_meta)} 个；主题字体 {major}/{minor}；主题色 {len(colors)} 项")
    return spec_path


def ingest_deck(path, outdir):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(path)
    lines = ["== 起始稿摄取报告 ==", f"文件: {os.path.basename(path)}", f"页数: {len(prs.slides.__iter__.__self__._sldIdLst)}", ""]
    pages = ["# 文本稿草案（由 deck_ingest.py 从真实 pptx 起始稿自动生成，图表登记表 figures 需人工补编号与来源）",
             "pages:"]
    n_notes, n_pics = 0, 0
    for i, slide in enumerate(prs.slides, 1):
        lay = esc(slide.slide_layout.name)
        title = ""
        try:
            if slide.shapes.title is not None:
                title = slide.shapes.title.text_frame.text.strip().replace("\v", " ").replace("\n", " ")
        except Exception:
            pass
        bullets = []
        for ph in slide.placeholders:
            if slide.shapes.title is not None and ph.shape_id == slide.shapes.title.shape_id:
                continue
            if ph.has_text_frame:
                for para in ph.text_frame.paragraphs:
                    t = "".join(r.text for r in para.runs).strip()
                    if t:
                        bullets.append(t.replace(",", "，").replace("\v", " "))
        note = ""
        if slide.has_notes_slide:
            note = slide.notes_slide.notes_text_frame.text.strip().replace(",", "，").replace("\n", " ")
            if note:
                n_notes += 1
        pics = sum(1 for sh in slide.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE)
        n_pics += pics
        lines.append(f"第 {i} 页: 版式 {lay!r} | 标题 {len(title)} 字 | 正文段 {len(bullets)} | 备注 {len(note)} 字 | 图片 {pics} 张")
        for sh in slide.shapes:          # v5：图片清单（名称/尺寸/位置 mm），为图表适配与等比缩放提供事实依据
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    ext = sh.image.ext
                except Exception:
                    ext = "?"
                lines.append(f"    图片: {sh.name!r} 格式 {ext}，显示 {sh.width.mm:.0f}×{sh.height.mm:.0f}mm，"
                             f"位置 ({sh.left.mm:.0f},{sh.top.mm:.0f})mm —— 搬运/缩放需人工或 deck_export --figure-images 处理")
        pages.append(f"  - id: p{i}")
        pages.append(f"    layout: {lay}")
        pages.append(f"    title: {esc(title)}")
        pages.append("    bullets: [" + ", ".join(f'"{b}"' for b in bullets) + "]")
        pages.append(f"    note: {esc(note)}")
    lines.append(f"\n汇总：备注 {n_notes} 页；图片共 {n_pics} 张（图表适配与编号登记需人工对照源材料补 figures 表）")
    draft_path = os.path.join(outdir, "deck_draft.yaml")
    open(draft_path, "w", encoding="utf-8").write("\n".join(pages) + "\n")
    rep_path = os.path.join(outdir, "deck_report.txt")
    open(rep_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"起始稿摄取 → {draft_path}\n           {rep_path}")
    return draft_path


def main():
    ap = argparse.ArgumentParser(description="真实 pptx 模板/起始稿摄取器")
    ap.add_argument("--template", help="真实 pptx 模板文件")
    ap.add_argument("--deck", help="真实 pptx 起始稿文件")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    if not a.template and not a.deck:
        ap.error("需要 --template 或 --deck 至少一个")
    os.makedirs(a.out_dir, exist_ok=True)
    if a.template:
        ingest_template(a.template, a.out_dir)
    if a.deck:
        ingest_deck(a.deck, a.out_dir)


if __name__ == "__main__":
    main()
