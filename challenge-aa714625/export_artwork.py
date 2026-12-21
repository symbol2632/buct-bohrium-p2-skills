#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""规范导出与文件检查（challenge-aa714625）主入口。

调用方式（与平台评测契约一致）：
    python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

功能：按 12 字段技术要求 JSON，调用作图脚本的 make_figure() 导出
TIFF / PDF / EPS 文件，再对真实生成文件逐项实测，写 preflight.json
（每项 required / measured / pass，顶层 all_pass）。

设计要点：
- 全程相对路径 / 运行时定位，不使用任何绝对路径常量；
- 仅依赖预装库 matplotlib / numpy / Pillow / pymupdf(fitz) / pypdf，
  pymupdf 缺失时自动退化到 pypdf 解析（文档结构 + 解压内容流，实测
  页面尺寸/页数/字体嵌入/最小线宽(w 算子)/透明位/可提取文本；
  嵌入位图有效分辨率与越界裁边这两项不量并注明降级），pypdf 也缺失
  才退字节正则（结果会注明降级）；
- 导出前主动达标：最小线宽直接在 Figure 上抬高到要求值；
  不允许透明时把半透明颜色按白底等效拼合（c_out = a*c + (1-a)*1.0）；
- 版面：宽度精确到 width_mm（±0.5mm），高度按原图纵横比、
  超过 max_height_mm 时封顶并重排内容避免裁边（分步重试）；
- 实测优先：所有 measured 来自对落盘文件的读取，不能量到的项
  如实标注，绝不把文件头标签修改或插值放大称为"恢复原生细节"。
"""
import importlib.util
import json
import math
import os
import re
import sys

MM_PER_INCH = 25.4
PT_PER_MM = 72.0 / 25.4

# 预检必查键名（brief 6.4）
CHECKS_ALL = ("format", "width_mm", "height_mm", "file_size_mb")
CHECKS_TIFF = ("dpi", "color_mode")
CHECKS_VEC = ("fonts", "min_line_width_pt")

SUPPORTED_FORMATS = ("TIFF", "PDF", "EPS")


def err_exit(code, msg):
    """友好报错退出（异常处置：输入级问题直接给中文原因，不抛裸栈）。"""
    sys.stderr.write("[export_artwork] 错误：%s\n" % msg)
    sys.exit(code)


def load_req(path):
    if not os.path.isfile(path):
        err_exit(2, "要求文件不存在：%s" % path)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            req = json.load(f)
    except Exception as e:
        err_exit(2, "要求 JSON 解析失败（%s）：%s" % (path, e))
    if not isinstance(req, dict):
        err_exit(2, "要求 JSON 顶层应为对象，收到：%s" % type(req).__name__)
    return req


def load_figure(path):
    if not os.path.isfile(path):
        err_exit(2, "作图脚本不存在：%s" % path)
    os.environ.setdefault("MPLBACKEND", "Agg")
    spec = importlib.util.spec_from_file_location("_user_figmod", path)
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        err_exit(2, "作图脚本加载/执行失败（%s）：%s" % (path, e))
    if not hasattr(mod, "make_figure"):
        err_exit(2, "作图脚本缺少 make_figure() 函数：%s" % path)
    fig = mod.make_figure()
    if fig is None:
        err_exit(2, "make_figure() 返回 None，应为 matplotlib Figure")
    return fig


# ---------------------------------------------------------------- 预达标


def _blend_white(rgba):
    r, g, b, a = rgba
    return (a * r + (1 - a) * 1.0, a * g + (1 - a) * 1.0,
            a * b + (1 - a) * 1.0, 1.0)


def flatten_transparency(fig):
    """不允许透明：所有半透明颜色按白底等效拼合，alpha 统一置 1。"""
    import matplotlib.colors as mcolors
    n_fixed = 0

    def fix_color(getter, setter):
        nonlocal n_fixed
        try:
            c = getter()
        except Exception:
            return
        try:
            rgba = mcolors.to_rgba(c)
        except Exception:
            return
        if rgba[3] < 1.0:
            setter(_blend_white(rgba))
            n_fixed += 1

    for artist in fig.findobj():
        # 统一 alpha 属性
        try:
            if artist.get_alpha() is not None:
                artist.set_alpha(1)
                n_fixed += 1
        except Exception:
            pass
        # Line2D / Text
        if hasattr(artist, "get_color") and hasattr(artist, "set_color"):
            fix_color(artist.get_color, artist.set_color)
        # Patch
        if hasattr(artist, "get_facecolor") and hasattr(artist, "set_facecolor"):
            fix_color(artist.get_facecolor, artist.set_facecolor)
        if hasattr(artist, "get_edgecolor") and hasattr(artist, "set_edgecolor"):
            fix_color(artist.get_edgecolor, artist.set_edgecolor)
        # Collection（颜色是数组）
        if hasattr(artist, "get_facecolors") and hasattr(artist, "set_facecolor"):
            try:
                fc = artist.get_facecolors()
                if fc is not None and len(fc) and fc[0][3] < 1.0:
                    artist.set_facecolor([_blend_white(tuple(c)) for c in fc])
                    n_fixed += 1
            except Exception:
                pass
        if hasattr(artist, "get_edgecolors") and hasattr(artist, "set_edgecolor"):
            try:
                ec = artist.get_edgecolors()
                if ec is not None and len(ec) and ec[0][3] < 1.0:
                    artist.set_edgecolor([_blend_white(tuple(c)) for c in ec])
                    n_fixed += 1
            except Exception:
                pass
        # 位图：RGBA 数组拼到白底
        if hasattr(artist, "get_array") and hasattr(artist, "set_array"):
            try:
                arr = artist.get_array()
                import numpy as np
                if arr is not None and getattr(arr, "ndim", 0) == 3 and arr.shape[-1] == 4:
                    rgb, a = arr[..., :3], arr[..., 3:4]
                    artist.set_array(np.clip(rgb * a + (1 - a) * 1.0, 0, 1))
                    n_fixed += 1
            except Exception:
                pass
    return n_fixed


def _raise_lw(artist, min_pt):
    """把单个 artist 的描边线宽（含 marker 描边）抬高到 min_pt，返回是否修改。"""
    changed = False
    try:
        import numpy as _np

        def _raise(getter, setter):
            nonlocal changed
            v = getter()
            if v is None:
                return
            vals = [float(x) for x in _np.ravel(_np.asarray(v, dtype=float))]
            new = [max(x, min_pt) if x > 0 else x for x in vals]
            if new != vals:
                setter(new if len(new) > 1 else new[0])
                changed = True

        if hasattr(artist, "get_linewidth") and hasattr(artist, "set_linewidth"):
            _raise(artist.get_linewidth, artist.set_linewidth)
        if hasattr(artist, "get_linewidths") and hasattr(artist, "set_linewidths"):
            _raise(artist.get_linewidths, artist.set_linewidths)
        # Line2D 的 marker 描边（如 errorbar 端帽 capthick）另走 markeredgewidth
        if hasattr(artist, "get_markeredgewidth") and hasattr(artist, "set_markeredgewidth"):
            try:
                marker = artist.get_marker()
            except Exception:
                marker = None
            if marker not in (None, "", "None", " "):
                _raise(artist.get_markeredgewidth, artist.set_markeredgewidth)
    except Exception:
        pass
    return changed


def enforce_min_line_width(fig, min_pt):
    """把所有描边（线、轴、刻度、网格、误差棒、图例框、柱边框、等高线）
    线宽抬高到 min_pt，保证导出后实测不细于要求。"""
    n = 0
    fig.canvas.draw()  # 先实例化刻度等延迟创建的 artist
    for artist in fig.findobj():
        if _raise_lw(artist, min_pt):
            n += 1
    # errorbar 等容器内的子 artist 不在 findobj 遍历范围内，单独补扫
    for ax in fig.get_axes():
        for cont in getattr(ax, "containers", []):
            try:
                for child in cont.get_children():
                    if _raise_lw(child, min_pt):
                        n += 1
            except Exception:
                continue
    return n


def fit_content(fig):
    """保证内容不裁边：tightbbox 超出画布时按档位收缩重排（只改子图边距）。"""
    fig.canvas.draw()
    try:
        tb = fig.get_tightbbox(fig.canvas.get_renderer())
    except Exception:
        return "draw-ok"
    fw, fh = fig.get_size_inches()
    tol = 1e-3
    if tb is not None and (tb.x0 < -tol or tb.y0 < -tol
                           or tb.x1 > fw + tol or tb.y1 > fh + tol):
        for m in (0.03, 0.06, 0.10, 0.14):
            try:
                for ax in fig.get_axes():
                    ax.set_position([m, m, 1 - 2 * m, 1 - 2 * m])
                fig.canvas.draw()
                tb2 = fig.get_tightbbox(fig.canvas.get_renderer())
                if tb2 is not None and (tb2.x0 >= -tol and tb2.y0 >= -tol
                                        and tb2.x1 <= fw + tol and tb2.y1 <= fh + tol):
                    return "refit-m%.2f" % m
            except Exception:
                continue
        return "best-effort"
    return "draw-ok"


# ---------------------------------------------------------------- 导出


def do_export(fig, req, out_path, fmt):
    import matplotlib
    dpi = req.get("dpi") or 300
    transparency_ok = bool(req.get("transparency_allowed", False))
    fonts = req.get("fonts")

    if not transparency_ok:
        flatten_transparency(fig)
    if fmt in ("PDF", "EPS") and fonts:
        ft = 42 if fonts == "embed" else 3
        matplotlib.rcParams["pdf.fonttype"] = ft
        matplotlib.rcParams["ps.fonttype"] = ft
    if fmt in ("PDF", "EPS") and req.get("min_line_width_pt"):
        enforce_min_line_width(fig, float(req["min_line_width_pt"]))
    matplotlib.rcParams["savefig.transparent"] = False

    # 版面：宽度精确 = width_mm；高度按原图纵横比（mm），超过 max_height_mm 封顶
    w_req = req.get("width_mm")
    if w_req:
        cur_w, cur_h = fig.get_size_inches()
        target_h_mm = (cur_h / cur_w * w_req) if cur_w > 0 else (cur_h * MM_PER_INCH)
        max_h_mm = req.get("max_height_mm")
        if max_h_mm and target_h_mm > max_h_mm:
            target_h_mm = max_h_mm
        fig.set_size_inches(w_req / MM_PER_INCH, target_h_mm / MM_PER_INCH)

    fit_content(fig)

    if fmt == "TIFF":
        pil_kwargs = {}
        if req.get("compression") == "LZW":
            pil_kwargs["compression"] = "tiff_lzw"
        fig.savefig(out_path, format="tiff", dpi=dpi,
                    facecolor="white", pil_kwargs=pil_kwargs or None)
        _postprocess_tiff(out_path, req)
    elif fmt == "PDF":
        if req.get("fonts") == "outline":
            _save_pdf_via_svg_path(fig, out_path, dpi)
        else:
            fig.savefig(out_path, format="pdf", dpi=dpi, facecolor="white")
    else:
        fig.savefig(out_path, format="eps", dpi=dpi, facecolor="white")
    return dpi


def _save_pdf_via_svg_path(fig, out_path, dpi):
    """fonts=outline：经 SVG（文字真转曲为路径）→ pymupdf 转 PDF。
    pymupdf 缺失时退化 Type3 转曲（matplotlib fonttype=3，字形即矢量
    轮廓过程，无字体程序），再用 pypdf 移除 /ToUnicode 使文字不可提取，
    达到 outline（无字体程序、无可选文本）语义并返回 'type3-fallback'。"""
    import matplotlib
    old = matplotlib.rcParams["svg.fonttype"]
    matplotlib.rcParams["svg.fonttype"] = "path"
    tmp = out_path + ".tmp.svg"
    try:
        fig.savefig(tmp, format="svg", dpi=dpi, facecolor="white")
        fz, _src = _load_fitz()
        if fz is None:
            matplotlib.rcParams["pdf.fonttype"] = 3
            fig.savefig(out_path, format="pdf", dpi=dpi, facecolor="white")
            _strip_tounicode(out_path)
            return "type3-fallback"
        sd = fz.open(tmp)
        data = sd.convert_to_pdf()
        with open(out_path, "wb") as f:
            f.write(data)
        return "svg-path"
    finally:
        matplotlib.rcParams["svg.fonttype"] = old
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass


def _postprocess_tiff(path, req):
    """色彩模式归一（RGBA 拼白底 / CMYK / Grayscale）并写真实 dpi 标签。"""
    from PIL import Image
    im = Image.open(path)
    mode_req = req.get("color_mode")
    dpi = int(req.get("dpi") or 300)
    trans_ok = bool(req.get("transparency_allowed", False))
    if im.mode == "RGBA" and not trans_ok:
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        im = bg
    if mode_req == "CMYK" and im.mode != "CMYK":
        if im.mode in ("RGBA", "LA"):
            im = im.convert("RGB")
        im = im.convert("CMYK")
    elif mode_req == "Grayscale" and im.mode != "L":
        if im.mode in ("RGBA", "LA"):
            im = im.convert("RGB")
        im = im.convert("L")
    elif mode_req == "RGB" and im.mode not in ("RGB",):
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1] if im.mode == "RGBA" else None)
        im = bg
    comp = req.get("compression")
    kw = {"dpi": (dpi, dpi)}
    if comp == "LZW":
        kw["compression"] = "tiff_lzw"
    im.save(path, format="TIFF", **kw)


# ---------------------------------------------------------------- 实测


def _load_fitz():
    try:
        import pymupdf as _fz
        return _fz, "pymupdf"
    except Exception:
        try:
            import fitz as _fz
            return _fz, "fitz"
        except Exception:
            return None, None


def _strip_tounicode(path):
    """pypdf 移除全部字体 /ToUnicode（outline 语义：无可提取文本层）。
    pypdf 缺失或失败时保持原样（后续实测会如实报出可提取文本数）。"""
    try:
        from pypdf import PdfReader, PdfWriter
    except Exception:
        return False
    try:
        reader = PdfReader(path)
        changed = False
        for page in reader.pages:
            res = page.get("/Resources")
            fonts = res.get("/Font") if res else None
            if not fonts:
                continue
            for key in fonts:
                fd = fonts[key].get_object()
                if fd.get("/ToUnicode") is not None:
                    del fd["/ToUnicode"]
                    changed = True
        if changed:
            writer = PdfWriter()
            writer.append(reader)
            tmp = path + ".notu.tmp"
            with open(tmp, "wb") as f:
                writer.write(f)
            os.replace(tmp, path)
        return changed
    except Exception:
        return False


def _measure_pdf_pypdf(path, raw):
    """pymupdf 缺失时的降级量测：pypdf 解析文档结构 + 解压内容流。
    能测：页面尺寸/页数、字体（子类型与嵌入程序）、最小线宽（w 算子）、
    透明位（raw 扫描）、可提取文本（有 /ToUnicode 才计入）。
    测不了：嵌入位图有效分辨率、越界裁边（返回 None，注明降级）。"""
    from pypdf import PdfReader
    from pypdf.generic import ContentStream
    m = {}
    r = PdfReader(path)
    m["n_pages"] = len(r.pages)
    page = r.pages[0]
    box = page.mediabox
    m["page_w_mm"] = (float(box.width) - 0) / PT_PER_MM
    m["page_h_mm"] = float(box.height) / PT_PER_MM

    fonts_info = []
    has_tounicode = False
    res = page.get("/Resources")
    font_map = res.get("/Font") if res else None
    if font_map:
        for _k in font_map:
            fd = font_map[_k].get_object()
            subtype = str(fd.get("/Subtype", "")).lstrip("/")
            basefont = str(fd.get("/BaseFont", "")) or subtype
            ext = ""
            desc = fd.get("/FontDescriptor")
            if fd.get("/ToUnicode") is not None:
                has_tounicode = True
            if subtype == "Type0" and fd.get("/DescendantFonts"):
                dfd = fd["/DescendantFonts"][0].get_object()
                subtype = str(dfd.get("/Subtype", "")).lstrip("/")
                desc = dfd.get("/FontDescriptor")
            if desc is not None:
                d = desc.get_object()
                if "/FontFile2" in d:
                    ext = "ttf"
                elif "/FontFile3" in d:
                    f3sub = str(d["/FontFile3"].get_object()
                                .get("/Subtype", "")).lstrip("/")
                    ext = "otf" if f3sub == "OpenType" else "cff"
                elif "/FontFile" in d:
                    ext = "pfb"
            fonts_info.append({"ext": ext, "type": subtype,
                               "basefont": basefont})

    widths = []
    text_ops = 0
    contents = page.get_contents()
    if contents is not None:
        cs = ContentStream(contents, r)
        for operands, op in cs.operations:
            if op == b"w":
                try:
                    wv = float(operands[0])
                    if wv > 0:
                        widths.append(wv)
                except Exception:
                    pass
            elif op in (b"Tj", b"TJ", b"'", b'"'):
                text_ops += 1
    m["fonts_info"] = fonts_info
    m["min_lw"] = round(min(widths), 4) if widths else None
    # 只有存在 /ToUnicode 才可能真提取出文本；无映射的转曲/Type3 计 0
    m["text_chars"] = text_ops if has_tounicode else 0
    # 透明位 raw 扫描（与 pymupdf 路径同口径）
    bits = []
    if b"/SMask" in raw or b"/Matte" in raw:
        bits.append("SMask")
    for tag in (b"ca", b"CA"):
        for mv in re.finditer(rb"/%s\s+([01]?\.\d+)" % tag, raw):
            if float(mv.group(1)) < 1.0:
                bits.append("ExtGState-%s=%s" % (tag.decode(), mv.group(1).decode()))
    m["trans_bits"] = bits
    return m


def measure_pdf(path, req):
    """对真实 PDF 逐项读取量测。返回 (raw, checks_dict 的 measured/pass)。"""
    m = {}
    fz, src = _load_fitz()
    raw = open(path, "rb").read()
    m["backend"] = src or "raw-bytes"
    is_pdf = raw[:5] == b"%PDF-"
    m["format"] = "PDF" if is_pdf else "unknown"

    page_w_mm = page_h_mm = None
    fonts_info, min_lw, clip, trans_bits, img_dpi_min, n_pages = [], None, None, [], None, 0

    def _degraded_fill():
        """pymupdf 不可用/解析异常时的补测：先 pypdf，再退字节正则。"""
        used_pypdf = False
        try:
            pm = _measure_pdf_pypdf(path, raw)
            nonlocal page_w_mm, page_h_mm, fonts_info, min_lw, trans_bits
            # pymupdf 部分成功时只补缺失字段，不覆盖已有量测
            page_w_mm = page_w_mm if page_w_mm is not None else pm["page_w_mm"]
            page_h_mm = page_h_mm if page_h_mm is not None else pm["page_h_mm"]
            fonts_info = fonts_info or pm["fonts_info"]
            min_lw = min_lw if min_lw is not None else pm["min_lw"]
            trans_bits = trans_bits or pm["trans_bits"]
            if "n_pages" not in m:
                m["n_pages"] = pm["n_pages"]
            if "text_chars" not in m:
                m["text_chars"] = pm["text_chars"]
            m["degraded"] = ("pymupdf 不可用，改用 pypdf 解析（已测：页面尺寸/页数/"
                             "字体嵌入/最小线宽/透明位/可提取文本；未测：嵌入位图"
                             "有效分辨率、越界裁边）")
            if m.get("backend") in (None, "raw-bytes"):
                m["backend"] = "pypdf"
            used_pypdf = True
        except Exception as e:
            m["pypdf_error"] = str(e)
        if not used_pypdf:
            mb = re.search(rb"MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", raw)
            if mb:
                page_w_mm = (float(mb.group(3)) - float(mb.group(1))) / PT_PER_MM
                page_h_mm = (float(mb.group(4)) - float(mb.group(2))) / PT_PER_MM
            if b"/SMask" in raw:
                trans_bits.append("SMask")
            m.setdefault("backend", "raw-bytes")
            m["degraded"] = "pymupdf 与 pypdf 均不可用，采用字节解析（精度有限）"

    if fz and is_pdf:
        try:
            doc = fz.open(path)
            n_pages = doc.page_count
            page = doc[0]
            r = page.rect
            page_w_mm = r.width / PT_PER_MM
            page_h_mm = r.height / PT_PER_MM
            fonts_info = []
            for f in page.get_fonts(full=True):
                # (xref, ext, type, basefont, name, encoding, ...)
                fonts_info.append({"ext": f[1], "type": f[2], "basefont": f[3]})
            widths = []
            for d in page.get_drawings():
                w = d.get("width")
                if w and w > 0:
                    widths.append(float(w))
                for key in ("fill_opacity", "stroke_opacity"):
                    v = d.get(key)
                    if v is not None and v < 1.0:
                        trans_bits.append("drawing-%s=%.2f" % (key, v))
            if widths:
                min_lw = round(min(widths), 4)
            # 内容是否超出页面（裁边）
            out_items = 0
            tol = 1.0
            for d in page.get_drawings():
                rr = d.get("rect")
                if rr and (rr.x0 < -tol or rr.y0 < -tol
                           or rr.x1 > r.width + tol or rr.y1 > r.height + tol):
                    out_items += 1
            for w in page.get_text("words"):
                x0, y0, x1, y1 = w[:4]
                if x0 < -tol or y0 < -tol or x1 > r.width + tol or y1 > r.height + tol:
                    out_items += 1
            clip = out_items
            # 透明对象
            raw_scan = raw
            if b"/SMask" in raw_scan or b"/Matte" in raw_scan:
                trans_bits.append("SMask")
            for tag in (b"ca", b"CA"):
                for mv in re.finditer(rb"/%s\s+([01]?\.\d+)" % tag, raw_scan):
                    if float(mv.group(1)) < 1.0:
                        trans_bits.append("ExtGState-%s=%s" % (tag.decode(), mv.group(1).decode()))
            # 嵌入位图有效分辨率
            dpis = []
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    pix_info = doc.extract_image(xref)
                    pw = pix_info["width"]
                    for rect in page.get_image_rects(xref):
                        if rect.width > 0:
                            dpis.append(pw / (rect.width / 72.0))
                except Exception:
                    continue
            if dpis:
                img_dpi_min = round(min(dpis), 1)
            m["n_pages"] = n_pages
            m["text_chars"] = len(page.get_text().strip())
        except Exception as e:
            m["fitz_error"] = str(e)
            _degraded_fill()
    else:
        # 降级：pymupdf 不可用 → pypdf 解析；pypdf 也缺失 → 字节正则
        _degraded_fill()

    m["width_mm"] = round(page_w_mm, 2) if page_w_mm is not None else None
    m["height_mm"] = round(page_h_mm, 2) if page_h_mm is not None else None
    m["min_line_width_pt"] = min_lw
    m["transparency_bits"] = trans_bits
    m["image_dpi_min"] = img_dpi_min
    m["clip_out_items"] = clip

    # fonts
    fonts_req = req.get("fonts")
    if fonts_req == "embed":
        if fonts_info:
            bad = [f for f in fonts_info if not f["ext"] or f["type"] == "Type3"]
            kinds = {f["ext"].lower() for f in fonts_info if f["ext"]}
            label = ("TrueType" if "ttf" in kinds
                     else "CFF/OTF" if kinds & {"cff", "otf"} else "Embedded")
            m["fonts_measured"] = label if not bad else "not-fully-embedded:%s" % bad[:2]
            m["fonts_pass"] = not bad
        else:
            m["fonts_measured"] = "no-text-no-fonts"
            m["fonts_pass"] = True
    elif fonts_req == "outline":
        # 真字体（可嵌入字体程序）：ext 为 '' / 'n/a' 时无字体程序（Type3 是字形绘制）
        real_fonts = [f for f in fonts_info
                      if (f["ext"] and f["ext"] != "n/a") or f["type"] not in ("Type3", None)]
        text_chars = m.get("text_chars")
        if text_chars is None:
            ok = not real_fonts and b"/FontFile" not in raw
        else:
            ok = not real_fonts and text_chars == 0
        type3_only = fonts_info and all(f["type"] == "Type3" for f in fonts_info)
        m["fonts_measured"] = ("outlines(no-fonts-no-text)" if ok and not fonts_info else
                               ("outlines(type3-vector-glyphs)" if ok and type3_only else
                               ("fonts-present:%s" % [f["basefont"] for f in fonts_info][:2]
                                if fonts_info else "extractable-text:%d" % text_chars)))
        m["fonts_pass"] = ok

    return m


def measure_eps(path, req):
    m = {}
    raw = open(path, "rb").read()
    m["format"] = "EPS" if raw[:5] == b"%!PS-" else "unknown"
    bb = re.search(rb"%%BoundingBox[ \t]*:[ \t]*(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)", raw)
    hb = re.search(rb"%%HiResBoundingBox[ \t]*:[ \t]*(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)", raw)
    w = h = None
    if hb:
        w = (float(hb.group(3)) - float(hb.group(1))) / PT_PER_MM
        h = (float(hb.group(4)) - float(hb.group(2))) / PT_PER_MM
    elif bb:
        w = (float(bb.group(3)) - float(bb.group(1))) / PT_PER_MM
        h = (float(bb.group(4)) - float(bb.group(2))) / PT_PER_MM
    m["width_mm"] = round(w, 2) if w else None
    m["height_mm"] = round(h, 2) if h else None
    lws = [float(x) for x in re.findall(rb"([\d.]+)\s+setlinewidth", raw) if float(x) > 0]
    m["min_line_width_pt"] = round(min(lws), 4) if lws else None
    fonts_req = req.get("fonts")
    if fonts_req == "embed":
        has_ttf = b"TrueType" in raw or b"%%BeginFont" in raw
        m["fonts_measured"] = "TrueType(PS)" if has_ttf else "no-font-found"
        m["fonts_pass"] = has_ttf
    elif fonts_req == "outline":
        has_ttf = b"TrueType" in raw
        m["fonts_measured"] = "Type3-outlines" if not has_ttf else "TrueType-found"
        m["fonts_pass"] = not has_ttf
    trans_bits = []
    for pat in (b"setalpha", b"/SMask"):
        if pat in raw:
            trans_bits.append(pat.decode(errors="replace"))
    m["transparency_bits"] = trans_bits
    m["degraded"] = "EPS 为 PostScript 文本解析（不含外部渲染器，未在外部软件验证）"
    return m


def measure_tiff(path, req):
    m = {}
    from PIL import Image
    im = Image.open(path)
    m["format"] = "TIFF" if im.format == "TIFF" else im.format
    m["width_px"], m["height_px"] = im.size
    dpi_info = im.info.get("dpi")
    if dpi_info:
        m["dpi"] = round(float(dpi_info[0]), 1)
    else:
        m["dpi"] = None
    mode_map = {"RGB": "RGB", "RGBA": "RGBA", "CMYK": "CMYK",
                "L": "Grayscale", "LA": "Grayscale+Alpha", "I;16": "Grayscale"}
    m["color_mode"] = mode_map.get(im.mode, im.mode)
    comp = str(im.info.get("compression", "")).lower()
    m["compression"] = "LZW" if "lzw" in comp else ("None" if comp in ("", "raw", "no") else comp.upper())
    if m.get("dpi"):
        m["width_mm"] = round(m["width_px"] / m["dpi"] * 25.4, 2)
        m["height_mm"] = round(m["height_px"] / m["dpi"] * 25.4, 2)
    else:
        m["width_mm"] = m["height_mm"] = None
    m["has_alpha"] = im.mode in ("RGBA", "LA") or "transparency" in im.info
    return m


# ---------------------------------------------------------------- 检查装配


def build_report(req, path, m, degraded_notes):
    fmt = req.get("format")
    checks = {}
    MB = 1024 * 1024
    size_mb = round(os.path.getsize(path) / MB, 4)
    m["file_size_mb"] = size_mb

    def add(key, required, measured, ok):
        checks[key] = {"required": required, "measured": measured, "pass": bool(ok)}

    add("format", fmt, m.get("format"), m.get("format") == fmt)
    w_req = req.get("width_mm")
    w_meas = m.get("width_mm")
    add("width_mm", w_req, w_meas,
        w_meas is not None and abs(w_meas - w_req) <= 0.5)
    h_req = req.get("max_height_mm")
    h_meas = m.get("height_mm")
    add("height_mm", "<= %s" % h_req, h_meas,
        h_meas is not None and h_meas <= h_req)
    add("file_size_mb", "<= %s" % req.get("max_file_size_mb"), size_mb,
        size_mb <= req.get("max_file_size_mb"))

    if fmt == "TIFF":
        dpi_req = req.get("dpi")
        dpi_meas = m.get("dpi")
        add("dpi", dpi_req, dpi_meas,
            dpi_meas is not None and abs(dpi_meas - dpi_req) <= 1)
        cm_req = req.get("color_mode")
        cm_meas = m.get("color_mode")
        cm_ok = cm_meas == cm_req
        if cm_ok and cm_req in ("RGB", "CMYK", "Grayscale") and m.get("has_alpha") \
                and not req.get("transparency_allowed", False):
            cm_ok = False
            cm_meas = cm_meas + "+Alpha"
        add("color_mode", cm_req, cm_meas, cm_ok)
        if req.get("compression") == "LZW":
            add("compression", "LZW", m.get("compression"),
                m.get("compression") == "LZW")
        if not req.get("transparency_allowed", False):
            t_ok = not m.get("has_alpha", False)
            add("transparency", "none",
                "none" if t_ok else "alpha-channel-present", t_ok)
    else:  # PDF / EPS
        add("fonts", req.get("fonts"), m.get("fonts_measured"),
            m.get("fonts_pass", False))
        lw_req = req.get("min_line_width_pt")
        lw_meas = m.get("min_line_width_pt")
        add("min_line_width_pt", ">= %s" % lw_req, lw_meas,
            lw_meas is not None and lw_meas >= lw_req - 1e-6)
        if not req.get("transparency_allowed", False):
            bits = m.get("transparency_bits") or []
            add("transparency", "none",
                "none" if not bits else ";".join(bits[:3]), not bits)
        # PDF 内含嵌入位图时报告有效分辨率
        if fmt == "PDF" and m.get("image_dpi_min") is not None:
            add("dpi", ">=" + str(req.get("dpi")), m.get("image_dpi_min"),
                m["image_dpi_min"] >= req.get("dpi") - 1)

    return {
        "file": os.path.basename(path),
        "checks": checks,
        "all_pass": all(c["pass"] for c in checks.values()),
        "_measured_raw": m,
        "_notes": degraded_notes,
    }


def strip_private(report):
    """preflight.json 只保留契约字段；原始量测放 _measured_raw 供人核对。"""
    import copy
    r = copy.deepcopy(report)
    r["notes"] = r.pop("_notes")
    r["measured_raw"] = r.pop("_measured_raw")
    return r


# ---------------------------------------------------------------- 主流程


def main():
    if len(sys.argv) != 4:
        sys.stderr.write(__doc__)
        return 2
    req_path, script_path, outdir = sys.argv[1:4]
    req = load_req(req_path)

    # 字段校验（异常处置矩阵：缺字段/错值给中文原因）
    fmt = str(req.get("format", "")).upper()
    if fmt not in SUPPORTED_FORMATS:
        err_exit(2, "不支持的目标格式 %r，仅支持 TIFF/PDF/EPS" % req.get("format"))
    for key in ("file_name", "width_mm", "dpi", "max_file_size_mb"):
        if key not in req:
            err_exit(2, "要求 JSON 缺少必要字段 %r（brief 12 字段契约）" % key)
    name = req["file_name"]
    if os.path.basename(name) != name or name in ("", ".", ".."):
        err_exit(2, "file_name 必须是纯文件名，不能含路径分隔符：%r" % name)
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if not (ext == fmt.lower() or
            (fmt == "TIFF" and ext in ("tif", "tiff"))):
        err_exit(2, "file_name 扩展名（.%s）与 format（%s）不一致" % (ext, fmt))

    fig = load_figure(script_path)
    os.makedirs(outdir, exist_ok=True)
    out_path = os.path.join(outdir, name)

    notes = []
    try:
        do_export(fig, req, out_path, fmt)
    except Exception as e:
        err_exit(3, "导出失败（%s）：%s" % (fmt, e))

    if fmt == "TIFF":
        m = measure_tiff(out_path, req)
    elif fmt == "PDF":
        m = measure_pdf(out_path, req)
    else:
        m = measure_eps(out_path, req)
    if m.get("degraded"):
        notes.append(m["degraded"])
    if m.get("fitz_error"):
        notes.append("pymupdf 解析异常，部分项降级为 pypdf 解析：" + m["fitz_error"])

    report = build_report(req, out_path, m, notes)
    full = strip_private(report)
    preflight_path = os.path.join(outdir, "preflight.json")
    with open(preflight_path, "w", encoding="utf-8") as f:
        json.dump(full, f, ensure_ascii=False, indent=2)

    print(json.dumps({
        "file": full["file"],
        "all_pass": full["all_pass"],
        "failed_checks": [k for k, v in full["checks"].items() if not v["pass"]],
        "preflight": "preflight.json",
    }, ensure_ascii=False))
    return 0 if full["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
