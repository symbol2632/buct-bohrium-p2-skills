# -*- coding: utf-8 -*-
"""
模板导出器 v5：演示稿源 + 模板规范 YAML → 真正可编辑的 .pptx
用法:
  python -X utf8 deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx           （属性级落地，v3 兼容）
  python -X utf8 deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx --pptx-template 真实模板.pptx
      （v4：写进真实模板——按版式名 add_slide、内容写进真实占位符，母版/版式/主题字体色继承真实发生；
        版式名匹配不上时回退 default 并逐页记录；批量一致性回读）
  v5 新增:
  + --figures 重排后/文本稿.yaml   读图表登记表；登记表带 image: 相对路径 且页面带 figure: 图N →
      图片按容器等比缩放居中落图（brief 方向 4：按容器等比缩放，不拉伸变形），逐页记录缩放比例
  + --page-numbers                属性级模式加右下角页码框；真实模板模式优先检测版式页码占位符，无则加手动页码并记录
  + 字体可用性检查                导出后收集用到的字体（主题字体+显式字体），与本机字体目录比对，缺失 → 预警+回退建议
依赖: python-pptx（pip install python-pptx）。产物为二进制，放运行/临时目录，不进提交包。
"""
import argparse, os, sys


def norm(s):
    return str(s or "").strip().lower()


FONT_ALIAS = {  # 常见中文字体名 → 字体文件名关键词（宽松匹配，宁报警告不误报可用）
    "微软雅黑": ["msyh"], "microsoft yahei": ["msyh"],
    "宋体": ["simsun"], "simsun": ["simsun"], "黑体": ["simhei"], "simhei": ["simhei"],
    "等线": ["deng"], "dengxian": ["deng"], "楷体": ["kaiti", "simkai"], "kaiti": ["kaiti", "simkai"],
    "仿宋": ["simfang", "fangsong"], "fangsong": ["simfang"], "隶书": ["simli"], "幼圆": ["simyou"],
    "calibri": ["calibri"], "arial": ["arial"], "times new roman": ["times"], "cambria": ["cambria"],
}


def font_available(name, font_files):
    keys = FONT_ALIAS.get(norm(name), []) + [norm(name).replace(" ", "").replace("-", "")]
    keys = [k for k in keys if k]
    for f in font_files:
        if any(k in f for k in keys):
            return True
    return False


def check_fonts(names):
    """与本机字体目录比对；目录不存在则跳过（如实标注）。返回 (缺失清单, 检查说明)。"""
    fonts_dir = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
    if not os.path.isdir(fonts_dir):
        return [], "字体目录不可用，字体检查跳过（平台环境用 font-discovery 工具补充）"
    files = [f.lower() for f in os.listdir(fonts_dir)]
    missing = [n for n in sorted(set(names)) if n and not font_available(n, files)]
    return missing, f"已与本机字体目录比对（{len(files)} 个文件）"


def main():
    ap = argparse.ArgumentParser(description="演示稿源 + 模板规范 → 可编辑 pptx")
    ap.add_argument("deck"); ap.add_argument("template"); ap.add_argument("--out", required=True)
    ap.add_argument("--pptx-template", default=None,
                    help="真实 pptx 模板：按版式写入并继承占位符（v4；不给则走 v3 属性级新建）")
    ap.add_argument("--figures", default=None, help="文本稿 YAML（含 figures 登记表；登记表带 image: 路径则按容器等比落图，v5）")
    ap.add_argument("--page-numbers", action="store_true", help="加页码（真实模板模式优先用版式页码占位符）")
    a = ap.parse_args()
    try:
        from pptx import Presentation
        from pptx.util import Mm, Pt, Emu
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
        fig_img = {}
        if a.figures:
            for f in (parse_mini_yaml(open(a.figures, encoding="utf-8").read()).get("figures", []) or []):
                if isinstance(f, dict) and f.get("no") and f.get("image"):
                    fig_img[str(f["no"])] = str(f["image"])
    except (OSError, ValueError) as e:
        print(f"错误：{e}"); sys.exit(1)

    def color(hx):
        hx = str(hx).lstrip("#")
        return RGBColor(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))

    def place_figure(slide, box_mm, fig_no, img_path, log):
        """按容器等比缩放居中落图（box_mm=(x,y,w,h) 毫米）；记录缩放比例，不拉伸变形。"""
        if not os.path.exists(img_path):
            log.append((fig_no, f"图片缺失 {img_path}（跳过落图，登记表与文件需人工核对）"))
            return
        try:
            try:
                from pptx.parts.image import Image   # python-pptx 1.0+
            except ImportError:
                from pptx.image import Image         # 旧版本路径
            px_w, px_h = Image.from_file(img_path).size
        except Exception as e:
            log.append((fig_no, f"图片读取失败 {e}（跳过）"))
            return
        bx, by, bw, bh = box_mm
        aspect = px_w / max(px_h, 1)
        native_w = px_w * 25.4 / 96.0          # 按 96dpi 假定的原生显示宽（mm）
        disp_w = min(bw, aspect * bh)
        if disp_w > native_w:                  # v5：位图不放大（放大损画质），保持原生尺寸居中
            disp_w = native_w
        disp_h = disp_w / aspect
        scale = disp_w / native_w if native_w > 0 else 1.0
        slide.shapes.add_picture(img_path, Emu(int((bx + (bw - disp_w) / 2) * 360000)),
                                 Emu(int((by + (bh - disp_h) / 2) * 360000)), width=Emu(int(disp_w * 360000)))
        log.append((fig_no, f"等比落图 {disp_w:.0f}×{disp_h:.0f}mm 于容器 {bw:.0f}×{bh:.0f}mm 内居中"
                            f"（原生 {px_w}×{px_h}px≈{native_w:.0f}mm 宽，显示比例 {scale:.2f}×，未拉伸变形）"))

    if a.pptx_template:
        # ---- v4/v5：写进真实模板（占位符继承真实发生）----
        prs = Presentation(a.pptx_template)
        lay_map = {norm(l.name): l for l in prs.slide_masters[0].slide_layouts}
        rules = tpl.get("rules", {}) if isinstance(tpl, dict) else {}
        default_key = norm(rules.get("default_layout"))
        default_lay = lay_map.get(default_key) or next(
            (l for l in prs.slide_masters[0].slide_layouts if any(
                ph.placeholder_format.idx == 1 for ph in l.placeholders)), None)
        if default_lay is None:
            default_lay = prs.slide_masters[0].slide_layouts[0]
        lay_log, fallback, fig_log = [], 0, []
        for pi, p in enumerate(pages, 1):
            tokens = (p.get("layout") or "").split()
            want = norm(" ".join(t for t in tokens if not (t.startswith("fs") and t[2:].isdigit())))
            lay = lay_map.get(want)
            if lay is None:
                lay = default_lay
                fallback += 1
                lay_log.append((p["title"][:12], want or "(空)", f"回退 {default_lay.name}"))
            else:
                lay_log.append((p["title"][:12], want, f"继承 {lay.name}"))
            s = prs.slides.add_slide(lay)
            tph = bph = num_ph = None
            for ph in s.placeholders:
                k = str(ph.placeholder_format.type)
                if tph is None and (ph.placeholder_format.idx == 0 or "TITLE" in k):
                    tph = ph
                elif num_ph is None and k.startswith("SLIDE_NUMBER"):
                    num_ph = ph
                elif ph is not tph and ("BODY" in k or "OBJECT" in k or "TEXT" in k) and bph is None:
                    bph = ph
            if tph is not None and tph.has_text_frame:
                tph.text_frame.text = p["title"]
            if bph is not None and bph.has_text_frame and p.get("bullets"):
                bf = bph.text_frame
                bf.text = p["bullets"][0]
                for b in p["bullets"][1:]:
                    bf.add_paragraph().text = b
            if p.get("figure") and fig_img.get(p["figure"]):
                if bph is not None:
                    box = (bph.left.mm, bph.top.mm, bph.width.mm, bph.height.mm)
                    if p.get("bullets"):
                        box = (bph.left.mm, bph.top.mm + bph.height.mm * 0.55, bph.width.mm, bph.height.mm * 0.45)
                    place_figure(s, box, p["figure"], fig_img[p["figure"]], fig_log)
                else:
                    # v5：版式无正文占位符（如 Title Only 图片页）→ 用规范版心推导区域落图并逐页记录
                    box = (S["left"], S["top"] + 20 + 6, S["w"] - S["left"] - S["right"],
                           S["h"] - S["top"] - 20 - 6 - S["bottom"])
                    place_figure(s, box, p["figure"], fig_img[p["figure"]], fig_log)
                    fig_log.append((p["figure"], "（该版式无正文占位符，已改用规范版心区域落图）"))
            if p.get("note"):
                s.notes_slide.notes_text_frame.text = p["note"]
            if a.page_numbers and num_ph is None:   # v5：版式无页码占位符 → 手动页码框（右下角），逐页记录
                tb = s.shapes.add_textbox(Emu(int((prs.slide_width.mm - 30) * 360000)),
                                          Emu(int((prs.slide_height.mm - 10) * 360000)), Emu(28 * 360000), Emu(8 * 360000))
                tb.text_frame.text = f"{pi}/{len(pages)}"
                tb.text_frame.paragraphs[0].runs[0].font.size = Pt(10)
        prs.save(a.out)

        # ---- 回读核对（占位符继承逐页可查 + 批量一致性 + 字体可用性）----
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
        for fno, act in fig_log:
            print(f"  图[{fno}] {act}")
        print(f"占位符继承：版式序列 {inherited_lays}")
        print(f"标题占位符填充 {filled}/{n} 页；备注 {notes_n}/{n} 页")
        print(f"批量一致性：整册标题框几何 {'一致 ✔' if not incons else f'{len(title_geo)} 种（各页版式定义不同属正常，逐页版式继承已记录）'}")
        print(f"版式回退 {fallback} 页（请求版式不在模板，按 rules.default_layout 兜底，已逐页记录）")
        from deck_ingest import theme_of
        th = theme_of(chk)
        cand = {x for x in (th[:2] if th else []) if x} | {r.font.name for sl in chk.slides for sh in sl.shapes
                 if sh.has_text_frame for para in sh.text_frame.paragraphs for r in para.runs if r.font.name}
        missing, note = check_fonts(cand)
        print(f"字体可用性检查：{note}；候选 {sorted(x for x in cand if x) or '（全部继承主题，无显式字体）'}"
              + (f"；缺失预警 {missing}（打开方回退渲染，建议回退链：微软雅黑/等线 或随模板主题字体）" if missing else "；未见缺失 ✔"))
        if n != len(pages) or filled < n:
            print("回读不一致 ✘"); sys.exit(1)
        print("真实模板套用回读：一致 ✔")
        return

    # ---- v3/v5：属性级新建落地 ----
    W, H = Mm(S["w"]), Mm(S["h"])
    M_TOP, M_SIDE = Mm(S["top"]), Mm(S["left"])
    TITLE_H, GAP = Mm(20), Mm(6)

    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    for pi, p in enumerate(pages, 1):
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
        if p.get("figure") and fig_img.get(p["figure"]):
            box = (body.left.mm, body.top.mm, body.width.mm, body.height.mm)
            if p.get("bullets"):
                box = (body.left.mm, body.top.mm + body.height.mm * 0.55, body.width.mm, body.height.mm * 0.45)
            place_figure(s, box, p["figure"], fig_img[p["figure"]], [])
        if a.page_numbers:
            tb = s.shapes.add_textbox(Emu(int((S["w"] - 30) * 360000)), Emu(int((S["h"] - 10) * 360000)),
                                      Emu(28 * 360000), Emu(8 * 360000))
            tb.text_frame.text = f"{pi}/{len(pages)}"
            tb.text_frame.paragraphs[0].runs[0].font.size = Pt(10)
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
    missing, note = check_fonts(fonts)
    print(f"字体可用性检查：{note}" + (f"；缺失预警 {missing}（建议回退链：微软雅黑/等线）" if missing else "；未见缺失 ✔"))
    ok = (len(chk.slides) == len(pages) and chk.slide_width.mm == S["w"] and chk.slide_height.mm == S["h"]
          and S["title_font"] in fonts and S["body_font"] in fonts and S["title_size"] in sizes)
    print("模板套用回读：" + ("一致 ✔" if ok else "不一致 ✘"))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
