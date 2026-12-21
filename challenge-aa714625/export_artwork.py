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
- 仅依赖预装库 matplotlib / numpy / Pillow / pymupdf(fitz) / pypdf；
- 导出前主动达标（做不到的项仍如实报告）：
  * 不允许透明：artist alpha × 颜色 alpha 合并后按白底等效拼合
    c_out = a*c + (1-a)*1.0；RGBA 位图拼白底；取消 rasterized 栅格化；
    EPS 一律拼合（PostScript 不支持 alpha）；
  * 最小线宽：所有描边（线/轴/刻度/网格/误差棒端帽/图例框/柱边框/等高线/
    标注箭头/文字 bbox 边框/表格单元）实际抬到要求值，0 宽度发丝线也抬；
  * fonts=outline：用 matplotlib TextPath 把每个 Text 按排版基线位置替换为
    路径填充（PDF/EPS 同一实现），输出无字体对象、无文字绘制算子；
    fonts=embed：TrueType（pdf/ps fonttype 42）嵌入，文字可提取；
  * 版面：宽度锁定 width_mm，高度按原图纵横比、超过 max_height_mm 封顶，
    内容越界时按实际越界量迭代收缩子图防裁边；
  * 位图：PDF/EPS 按 dpi（含 2% 余量）栅格化内嵌位图，interpolation='none'
    的图像改为重采样后嵌入，preflight 报实测有效分辨率；
- 实测优先：所有 measured 来自对落盘文件的读取；pymupdf 缺失时降级
  pypdf 解析，再缺失才退字节正则，降级情况在 notes 注明。
"""
import copy
import importlib.util
import json
import math
import os
import re
import sys

MM_PER_INCH = 25.4
PT_PER_MM = 72.0 / 25.4
SUPPORTED_FORMATS = ("TIFF", "PDF", "EPS")
MB = 1024 * 1024


def err_exit(code, msg):
    """友好报错退出（输入级问题直接给中文原因，不抛裸栈）。"""
    sys.stderr.write("[export_artwork] 错误：%s\n" % msg)
    sys.exit(code)


# ---------------------------------------------------------------- 输入


def _to_float(v, default=None):
    try:
        if v is None or v == "":
            return default
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except Exception:
        return default


def normalize_req(req, notes):
    """字段容错：数值字段接受字符串，缺省字段按保守默认值并在 notes 注明。"""
    r = dict(req)
    r["format"] = str(r.get("format") or "").strip().upper()
    r["width_mm"] = _to_float(r.get("width_mm"))
    r["max_height_mm"] = _to_float(r.get("max_height_mm"))
    d = _to_float(r.get("dpi"))
    if d is None:
        d = 300.0
        notes.append("dpi 缺省，按 300 处理")
    r["dpi"] = int(round(min(max(d, 1.0), 10000.0)))
    cm = str(r.get("color_mode") or "").strip().lower()
    if cm in ("", "rgb"):
        r["color_mode"] = "RGB"
    elif cm == "cmyk":
        r["color_mode"] = "CMYK"
    elif cm in ("grayscale", "gray", "grey", "greyscale", "l"):
        r["color_mode"] = "Grayscale"
    else:
        r["color_mode"] = None
    comp = str(r.get("compression") or "").strip().lower()
    r["compression"] = "LZW" if comp == "lzw" else None
    ta = r.get("transparency_allowed", False)
    if isinstance(ta, str):
        ta = ta.strip().lower() in ("true", "1", "yes")
    r["transparency_allowed"] = bool(ta)
    f = str(r.get("fonts") or "").strip().lower()
    if f in ("embed", "outline"):
        r["fonts"] = f
    else:
        r["fonts"] = "embed" if r["format"] in ("PDF", "EPS") else None
        if r["format"] in ("PDF", "EPS") and "fonts" in req:
            notes.append("fonts 取值无法识别（%r），按 embed 处理" % req.get("fonts"))
    lw = _to_float(r.get("min_line_width_pt"))
    r["min_line_width_pt"] = lw if (lw is not None and lw > 0) else None
    r["max_file_size_mb"] = _to_float(r.get("max_file_size_mb"))
    return r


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
    import matplotlib
    try:
        matplotlib.use("Agg", force=True)
    except Exception:
        pass
    spec = importlib.util.spec_from_file_location("_user_figmod", path)
    try:
        mod = importlib.util.module_from_spec(spec)
        sys.modules.setdefault("_user_figmod", mod)
        spec.loader.exec_module(mod)
    except Exception as e:
        err_exit(2, "作图脚本加载/执行失败（%s）：%s" % (path, e))
    if not hasattr(mod, "make_figure"):
        err_exit(2, "作图脚本缺少 make_figure() 函数：%s" % path)
    try:
        fig = mod.make_figure()
    except Exception as e:
        err_exit(2, "make_figure() 执行失败：%s" % e)
    if fig is None:
        err_exit(2, "make_figure() 返回 None，应为 matplotlib Figure")
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        FigureCanvasAgg(fig)
    except Exception:
        pass
    return fig


# ---------------------------------------------------------------- 预达标：透明


def _blend(rgba, k=1.0):
    r, g, b, a = rgba
    a = max(0.0, min(1.0, float(a))) * float(k)
    return (a * r + (1 - a), a * g + (1 - a), a * b + (1 - a), 1.0)


def flatten_transparency(fig):
    """不允许透明：按 artist alpha × 颜色 alpha 合并后白底等效拼合，alpha 置 1。"""
    import numpy as np
    import matplotlib.colors as mcolors
    fig.canvas.draw()  # 先实例化延迟对象、生成 collection 的映射颜色
    n = 0
    from matplotlib.text import Text as _Text
    extras = []  # Text 的 bbox 衬底不在 get_children() 里，findobj 扫不到，单独补扫
    for t in fig.findobj(_Text):
        bp = getattr(t, "_bbox_patch", None)
        if bp is not None:
            extras.append(bp)
    for artist in list(fig.findobj()) + extras:
        if hasattr(artist, "get_rasterized") and hasattr(artist, "set_rasterized"):
            try:
                if artist.get_rasterized():
                    artist.set_rasterized(False)
                    n += 1
            except Exception:
                pass
        k = 1.0
        try:
            a = artist.get_alpha()
        except Exception:
            a = None
        if a is not None and a < 1.0:
            k = float(a)
            try:
                artist.set_alpha(1.0)
                n += 1
            except Exception:
                pass
        for gname, sname in (("get_color", "set_color"),
                             ("get_facecolor", "set_facecolor"),
                             ("get_edgecolor", "set_edgecolor")):
            if not (hasattr(artist, gname) and hasattr(artist, sname)):
                continue
            try:
                c = getattr(artist, gname)()
                if c is None:
                    continue
                rgba = mcolors.to_rgba(c)
                if 0.0 < rgba[3] < 1.0 or k < 1.0:
                    getattr(artist, sname)(_blend(rgba, k))
                    n += 1
            except Exception:
                pass
        for gname, sname in (("get_facecolors", "set_facecolor"),
                            ("get_edgecolors", "set_edgecolor")):
            if not (hasattr(artist, gname) and hasattr(artist, sname)):
                continue
            try:
                arr = getattr(artist, gname)()
                if arr is None or len(arr) == 0:
                    continue
                ma = np.ma.asarray(arr, dtype=float)
                data = np.ma.getdata(ma)
                if data.ndim != 2 or data.shape[1] < 4:
                    continue
                al = np.ma.getdata(ma[:, 3])
                if np.any((al > 0) & (al < 1)) or k < 1.0:
                    new = data.copy()
                    for i in range(new.shape[0]):
                        new[i, :3] = _blend(tuple(new[i]), k)[:3]
                        new[i, 3] = 1.0
                    getattr(artist, sname)(new.tolist())
                    n += 1
            except Exception:
                pass
        if hasattr(artist, "get_array") and hasattr(artist, "set_array"):
            try:
                arr = artist.get_array()
                if arr is not None and getattr(arr, "ndim", 0) == 3 and arr.shape[-1] == 4:
                    a = arr[..., 3:4].astype(float)
                    if float(a.min()) < 1.0:
                        rgb = arr[..., :3].astype(float) * a + (1.0 - a)
                        artist.set_array(np.clip(rgb, 0.0, 1.0))
                        n += 1
            except Exception:
                pass
    return n


# ---------------------------------------------------------------- 预达标：线宽


def _raise_lw(artist, min_pt):
    """把单个 artist 的描边线宽（含 marker 描边）抬到 min_pt，返回是否修改。"""
    import numpy as _np
    changed = [False]

    def _raise(getter, setter):
        try:
            v = getter()
            if v is None:
                return
            vals = [float(x) for x in _np.atleast_1d(_np.asarray(v, dtype=float)).ravel()]
            new = [max(x, min_pt) for x in vals]
            if any(abs(b - a) > 1e-9 for a, b in zip(vals, new)):
                setter(new if len(new) > 1 else new[0])
                changed[0] = True
        except Exception:
            pass

    if hasattr(artist, "get_linewidth") and hasattr(artist, "set_linewidth"):
        _raise(artist.get_linewidth, artist.set_linewidth)
    if hasattr(artist, "get_linewidths") and hasattr(artist, "set_linewidths"):
        _raise(artist.get_linewidths, artist.set_linewidths)
    if hasattr(artist, "get_markeredgewidth") and hasattr(artist, "set_markeredgewidth"):
        try:
            marker = artist.get_marker()
        except Exception:
            marker = None
        if marker not in (None, "", "None", " "):
            _raise(artist.get_markeredgewidth, artist.set_markeredgewidth)
    return changed[0]


def all_axes(fig):
    """递归收集所有 Axes（含 inset 等子坐标轴）。"""
    out = []

    def walk(ax):
        out.append(ax)
        for child in getattr(ax, "child_axes", []) or []:
            walk(child)

    for ax in fig.get_axes():
        walk(ax)
    return out


def enforce_min_line_width(fig, min_pt):
    """把所有描边线宽抬到 min_pt（线、轴、刻度、网格、误差棒端帽、图例框、柱边框、
    等高线、标注箭头、文字 bbox 边框、表格单元）。"""
    from matplotlib.text import Text
    n = 0
    fig.canvas.draw()
    for artist in fig.findobj():
        if _raise_lw(artist, min_pt):
            n += 1
    for ax in all_axes(fig):
        for axis in (ax.xaxis, ax.yaxis):
            for tick in list(axis.majorTicks) + list(axis.minorTicks):
                for line in (tick.tick1line, tick.tick2line, tick.gridline):
                    if _raise_lw(line, min_pt):
                        n += 1
        for cont in getattr(ax, "containers", []):
            try:
                for child in cont.get_children():
                    if _raise_lw(child, min_pt):
                        n += 1
            except Exception:
                continue
        for leg in list(getattr(ax, "legends", [])):
            try:
                if _raise_lw(leg.get_frame(), min_pt):
                    n += 1
            except Exception:
                pass
        for tb in getattr(ax, "tables", []):
            try:
                for cell in tb.get_celld().values():
                    if _raise_lw(cell, min_pt):
                        n += 1
            except Exception:
                pass
    for t in fig.findobj(Text):
        try:
            ap = getattr(t, "arrow_patch", None)
            if ap is not None and _raise_lw(ap, min_pt):
                n += 1
            bp = t.get_bbox_patch()
            if bp is not None and _raise_lw(bp, min_pt):
                n += 1
        except Exception:
            pass
    for leg in fig.legends:
        try:
            if _raise_lw(leg.get_frame(), min_pt):
                n += 1
        except Exception:
            pass
    return n


# ---------------------------------------------------------------- 预达标：文字转曲


def _iter_layout_lines(info):
    """把 Text._get_layout 返回的行信息统一成 (line, (lx, ly))。
    兼容不同 matplotlib 版本的形式：
      3.5+：(line, (w, h), (lx, ly))；3.11：(line, (w, h), (lx, ly), angle)
      旧版：(line, w, h, (lx, ly)) 或 (string, w, h, (lx, ly), angle)
    规则：取行首字符串，偏移量取最后一个二元组；没有二元组时取最后两个数字。"""
    import numbers
    out = []
    for item in info:
        if isinstance(item, (str, bytes)) or not isinstance(item, (tuple, list)):
            out.append((str(item), (0.0, 0.0)))
            continue
        line = item[0]
        off = None
        rest = list(item[1:])
        # 真实形式：3.6 (line,(w,h),lx,ly)；3.5+ (line,(w,h),(lx,ly))；3.11 (line,(w,h,d),(lx,ly),angle)
        # 末尾两个数字即偏移（3.6）；末尾是二元组即偏移；其后跟 angle 时二元组在倒数第二位。
        if len(rest) >= 2 and all(isinstance(v, numbers.Real) for v in rest[-2:]):
            off = (float(rest[-2]), float(rest[-1]))
        else:
            for cand in reversed(rest):
                if isinstance(cand, (tuple, list)) and len(cand) == 2:
                    try:
                        off = (float(cand[0]), float(cand[1]))
                        break
                    except Exception:
                        pass
        if off is None:
            raise ValueError("无法识别的 _get_layout 行格式：%r" % (item,))
        out.append((line, off))
    return out


def outline_text(fig, notes):
    """fonts=outline：每个 Text 按 matplotlib 自身排版（_get_layout）得到的逐行
    基线位置，用 TextPath 生成字形轮廓 PathPatch 替换，原 Text 置空。
    输出不含字体对象与文字绘制算子；usetex 文本无法转曲（如实记入 notes）。"""
    import numpy as np
    import matplotlib.colors as mcolors
    from matplotlib.text import Text
    from matplotlib.textpath import TextToPath
    from matplotlib.path import Path
    from matplotlib.patches import PathPatch
    from matplotlib.transforms import Affine2D, IdentityTransform

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()

    def _parent_of(x):
        return getattr(x, "axes", None) or getattr(x, "parent", None) or fig

    override = {}
    texts = []
    seen = set()
    n_math = [0]

    def _add(t):
        if isinstance(t, Text) and id(t) not in seen:
            seen.add(id(t))
            texts.append(t)

    skip = set()  # 刻度池里当前视图范围外的陈旧 Tick（Axis._update_ticks 不会绘制它们）
    n_stale = [0]
    for ax in all_axes(fig):
        for axis in (ax.xaxis, ax.yaxis):
            # 只转曲 matplotlib 本次真正绘制的刻度（_update_ticks 的返回值）
            try:
                live = set(id(tk) for tk in axis._update_ticks())
            except Exception:
                live = set(id(tk) for tk in list(axis.majorTicks) + list(axis.minorTicks))
            for tick in list(axis.majorTicks) + list(axis.minorTicks):
                for idx, lab in enumerate((tick.label1, tick.label2)):
                    if id(tick) not in live:
                        skip.add(id(lab))
                        n_stale[0] += 1
                        continue
                    # 刻度标签每次 draw 都会被 Axis._update_ticks 重写文本，转曲后要关掉其绘制
                    override[id(lab)] = (ax, axis.get_zorder() + 1e-3, lab, "invisible")
                    _add(lab)
            ot = getattr(axis, "offsetText", None)
            if ot is not None:
                override[id(ot)] = (ax, axis.get_zorder() + 1e-3, ot, "visible")
                _add(ot)
            # 导出 dpi 下自动刻度数可能变化并新建 Tick（未转曲），用 FixedLocator 固定当前位置集；
            # 不能用 axis.set_ticks()——它会把视图范围重置为刻度范围（改变原图 xlim）。
            import matplotlib.ticker as mticker
            try:
                locs = axis.get_majorticklocs()
                if len(locs):
                    axis.set_major_locator(mticker.FixedLocator(list(locs)))
                mlocs = axis.get_minorticklocs()
                if len(mlocs):
                    axis.set_minor_locator(mticker.FixedLocator(list(mlocs)))
            except Exception:
                pass
        for leg in list(getattr(ax, "legends", [])):
            for t in leg.texts:
                override[id(t)] = (ax, leg.get_zorder() + 1e-3)
        for coll in getattr(ax, "collections", []):
            for t in getattr(coll, "labelTexts", None) or []:
                _add(t)
            for grp in (getattr(coll, "_labels", None) or {}).values():
                for t in grp or []:
                    _add(t)
        for tb in getattr(ax, "tables", []):
            for cell in tb.get_celld().values():
                t = getattr(cell, "_text", None)
                if t is not None:
                    _add(t)
    for leg in fig.legends:
        for t in leg.texts:
            override[id(t)] = (fig, leg.get_zorder() + 1e-3)
    for t in fig.findobj(Text):
        _add(t)

    n_done = 0
    for t in texts:
        try:
            if not t.get_visible() or not str(t.get_text()).strip() or id(t) in skip:
                continue
            if t.get_usetex():
                notes.append("usetex 文本无法转曲，保留为文字对象：%r" % str(t.get_text())[:20])
                continue
            _bbox, info, _descent = t._get_layout(renderer)
            trans = t.get_transform()
            px, py = t.get_unitless_position()
            posx, posy = trans.transform((float(px), float(py)))
            if not (np.isfinite(posx) and np.isfinite(posy)):
                continue
            angle = float(t.get_rotation())
            fp = copy.copy(t.get_fontproperties())  # get_text_path 会改传入 prop 的字号，用副本
            fp_size = float(fp.get_size_in_points())
            col = _blend(mcolors.to_rgba(t.get_color()))[:3] + (1.0,)
            parent, z = override.get(id(t), (None, t.get_zorder()))[:2]
            if parent is None:
                parent = _parent_of(t)
            for line, (lx, ly) in _iter_layout_lines(info):
                if not line:
                    continue
                # 与 Text.draw 相同的预处理：去掉 $...$ 标记并交给 mathtext 解析器生成字形
                # （否则 $\mu$ 之类会按字面字符 "$\mu$" 转曲，丢失 mathtext 字形）
                try:
                    clean, ismath = t._preprocess_math(line)
                except Exception:
                    clean, ismath = line, False
                if ismath == "TeX":
                    notes.append("usetex 文本无法转曲，保留为文字对象：%r" % str(line)[:20])
                    continue
                if ismath:
                    n_math[0] += 1
                verts, codes = TextToPath().get_text_path(fp, clean, ismath=bool(ismath))
                # get_text_path 以 FONT_SCALE(100) 字号生成路径，需按实际字号缩放（同 TextPath.__init__）
                tp = Path(verts, codes, closed=False).transformed(Affine2D().scale(fp_size / 100.0))
                patch = PathPatch(tp, facecolor=col, edgecolor="none", linewidth=0,
                                  antialiased=True)
                # 与 dpi 无关：路径 pt → 英寸（1/72），再按 dpi_scale_trans 映射到当前渲染像素
                patch.set_transform(Affine2D().scale(1.0 / 72.0).rotate_deg(angle)
                                   .translate((lx + posx) / fig.dpi, (ly + posy) / fig.dpi)
                                   + fig.dpi_scale_trans)
                patch.set_zorder(z)
                patch.set_gid(t.get_gid())
                parent.add_artist(patch)
                patch.set_clip_on(False)
                n_done += 1
            bp = t.get_bbox_patch()
            if bp is not None:
                # 3.11 的 Text.update_bbox_position_size：bounds=(0,0,w,h) 显示像素，
                # transform=rotate(angle)+translate(pos+box_offset)（显示像素），mutation_scale=字号像素
                t.update_bbox_position_size(renderer)
                D = float(fig.dpi)
                tr = bp.get_transform()
                m = tr.get_matrix()
                tx, ty = float(m[0, 2]), float(m[1, 2])
                bp.set_bounds(0.0, 0.0, bp.get_width() / D, bp.get_height() / D)
                try:  # boxstyle 的 pad 以 mutation_scale 计，单位随 patch 坐标一起换算
                    bp.set_mutation_scale(bp.get_mutation_scale() / D)
                except Exception:
                    pass
                bp.set_transform(Affine2D().rotate_deg(float(t.get_rotation()))
                                 .translate(tx / D, ty / D) + fig.dpi_scale_trans)
                bp.set_zorder(z - 1e-3)
                t.set_bbox(None)  # 脱离 Text（否则 Text.draw 会按空文本重算衬底位置）
                parent.add_artist(bp)
                bp.set_clip_on(False)
            t.set_text("")
            spec = override.get(id(t))
            if spec and len(spec) == 4:
                target, flag = spec[2], spec[3]
                if flag in ("visible", "invisible"):
                    target.set_visible(False)
                else:
                    setattr(target, flag, False)
        except Exception as e:
            notes.append("文字转曲失败（保留原文字对象）：%r %s" % (str(t.get_text())[:20], e))
    notes.append("已转曲文字 %d 段（TextPath 路径填充，无字体对象；其中 mathtext %d 段经 mathtext 解析器生成字形）；跳过视图范围外的陈旧刻度标签 %d 个" % (n_done, n_math[0], n_stale[0]))
    return n_done


# ---------------------------------------------------------------- 预达标：版面


def set_size(fig, req, notes=None):
    """宽度精确 = width_mm；高度按原图纵横比（mm），超过 max_height_mm 封顶。
    封顶导致纵横比明显变化时（如超高图），对无布局引擎的图重排一次子图间距，
    避免标签/标题互相压盖（有布局引擎的交给引擎）。"""
    w_req = req.get("width_mm")
    if not w_req:
        return
    cur_w, cur_h = fig.get_size_inches()
    old_ar = cur_h / cur_w
    target_h_mm = (cur_h / cur_w * w_req) if cur_w > 0 else (cur_h * MM_PER_INCH)
    mh = req.get("max_height_mm")
    if mh and target_h_mm > mh:
        target_h_mm = mh
    fig.set_size_inches(w_req / MM_PER_INCH, target_h_mm / MM_PER_INCH)
    new_ar = (target_h_mm / w_req) if w_req else old_ar
    if old_ar > 0 and abs(new_ar / old_ar - 1.0) > 0.1:
        try:
            if fig.get_layout_engine() is None and fig.get_axes():
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    fig.tight_layout(pad=0.4)
                if notes is not None:
                    notes.append("高度封顶使纵横比由 %.2f 变为 %.2f，已重新排布子图间距（tight_layout）" % (old_ar, new_ar))
        except Exception as e:
            if notes is not None:
                notes.append("纵横比变化后重排子图失败（保留原布局）：%s" % e)


def fit_content(fig):
    """内容不裁边：tightbbox 越出画布时按实际越界量收缩子图（迭代 ≤4 轮）；
    有布局引擎（constrained/tight）时交给引擎处理。"""
    try:
        if fig.get_layout_engine() is not None:
            fig.canvas.draw()
            return "layout-engine"
    except Exception:
        pass
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    pad = 1.5 / 72.0
    status = "ok"
    for it in range(4):
        try:
            tb = fig.get_tightbbox(renderer)
        except Exception:
            return "tightbbox-unavailable"
        if tb is None:
            return status
        fw, fh = fig.get_size_inches()
        need_l = max(0.0, -tb.x0 + pad)
        need_b = max(0.0, -tb.y0 + pad)
        need_r = max(0.0, tb.x1 - fw + pad)
        need_t = max(0.0, tb.y1 - fh + pad)
        if max(need_l, need_b, need_r, need_t) <= 0.0:
            return status
        if not fig.get_axes():
            return "no-axes-best-effort"
        for ax in fig.get_axes():
            if ax.get_axes_locator() is not None:
                continue
            x0, y0, w, h = ax.get_position().bounds
            nw = w - (need_l + need_r) / fw
            nh = h - (need_b + need_t) / fh
            if nw < 0.05 or nh < 0.05:
                return "best-effort"
            ax.set_position([x0 + need_l / fw, y0 + need_b / fh, nw, nh])
        fig.canvas.draw()
        status = "refit-%d" % (it + 1)
    return status


# ---------------------------------------------------------------- 导出


def _resample_images(fig, notes):
    """interpolation='none' 的图像按原生像素嵌入，不随导出 dpi 变化；
    改为重采样后嵌入（插值，不声明恢复原生细节）。"""
    try:
        from matplotlib.image import AxesImage
    except Exception:
        return
    for im in fig.findobj(AxesImage):
        try:
            if im.get_interpolation() == "none":
                im.set_interpolation("antialiased")
                notes.append("imshow(interpolation='none') 已改为按导出 dpi 重采样（插值，不代表原生细节）")
        except Exception:
            pass


def _write_tiff(src_png, out_path, req):
    """按 color_mode 真实转换像素（RGB / CMYK 标准 UCR 公式 / Grayscale），
    写入 dpi 标签与压缩方式；Alpha 通道一律拼白底去除。"""
    import numpy as np
    from PIL import Image
    im = Image.open(src_png)
    if im.mode in ("RGBA", "LA", "PA"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    im = im.convert("RGB")
    mode = req.get("color_mode") or "RGB"
    if mode == "CMYK":
        rgb = np.asarray(im).astype(np.float64) / 255.0
        k = 1.0 - rgb.max(axis=2, keepdims=True)
        denom = np.where(k < 1.0, 1.0 - k, 1.0)
        cmy = np.clip((1.0 - rgb - k) / denom, 0.0, 1.0)
        cmyk = np.concatenate([cmy, k], axis=2)
        arr = np.clip(np.round(cmyk * 255.0), 0, 255).astype(np.uint8)
        im = Image.merge("CMYK", [Image.fromarray(arr[..., i]) for i in range(4)])
    elif mode == "Grayscale":
        im = im.convert("L")
    dpi = int(req.get("dpi") or 300)
    kw = {"dpi": (dpi, dpi)}
    if req.get("compression") == "LZW":
        kw["compression"] = "tiff_lzw"
    im.save(out_path, format="TIFF", **kw)


def do_export(fig, req, out_path, notes):
    import matplotlib
    fmt = req["format"]
    dpi = int(req["dpi"])
    if not req["transparency_allowed"] or fmt == "EPS":
        n = flatten_transparency(fig)
        if fmt == "EPS" and req["transparency_allowed"]:
            notes.append("EPS（PostScript）不支持透明，半透明对象已按白底等效拼合（%d 处）" % n)
    min_pt = req.get("min_line_width_pt")
    if fmt in ("PDF", "EPS") and min_pt:
        enforce_min_line_width(fig, float(min_pt))
    set_size(fig, req, notes)
    fit_content(fig)
    matplotlib.rcParams["savefig.transparent"] = False
    raster_dpi = int(math.ceil(dpi * 1.02))
    if fmt == "TIFF":
        tmp = out_path + ".tmp.png"
        fig.savefig(tmp, format="png", dpi=dpi, transparent=False)
        try:
            _write_tiff(tmp, out_path, req)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass
    elif fmt == "PDF":
        if req.get("fonts") == "outline":
            outline_text(fig, notes)
        else:
            matplotlib.rcParams["pdf.fonttype"] = 42
        _resample_images(fig, notes)
        fig.savefig(out_path, format="pdf", dpi=raster_dpi, transparent=False)
    else:
        if req.get("fonts") == "outline":
            outline_text(fig, notes)
        else:
            matplotlib.rcParams["ps.fonttype"] = 42
        _resample_images(fig, notes)
        fig.savefig(out_path, format="eps", dpi=raster_dpi, transparent=False)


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


def _scan_transparency_raw(raw):
    """字节级透明来源扫描（降级用）。只认"真"的来源，避免假阳性：
    /SMask 的值不是 /None（图像或 ExtGState 字典里）、/S /Transparency 组、/ca /CA 小于 1。"""
    bits = []
    for mv in re.finditer(rb"/SMask(?![A-Za-z0-9])\s*(/[A-Za-z0-9]+|\d+|\[)", raw):
        if mv.group(1) != b"/None":
            bits.append("SMask")
            break
    if re.search(rb"/S\s*/Transparency", raw):
        bits.append("TransparencyGroup")
    for tag in (b"ca", b"CA"):
        for mv in re.finditer(rb"/%s\s+(0?\.\d+)" % tag, raw):
            if float(mv.group(1)) < 1.0:
                bits.append("ExtGState-%s=%s" % (tag.decode(), mv.group(1).decode()))
    return bits


def _measure_pdf_pypdf(path, raw):
    """pymupdf 缺失时的降级量测：pypdf 解析文档结构 + 解压内容流。"""
    from pypdf import PdfReader
    from pypdf.generic import ContentStream
    m = {}
    r = PdfReader(path)
    m["n_pages"] = len(r.pages)
    page = r.pages[0]
    box = page.mediabox
    m["page_w_mm"] = float(box.width) / PT_PER_MM
    m["page_h_mm"] = float(box.height) / PT_PER_MM
    fonts_info, has_tounicode, n_composite = [], False, 0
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
                n_composite += 1
                dfd = fd["/DescendantFonts"][0].get_object()
                subtype = str(dfd.get("/Subtype", "")).lstrip("/")
                desc = dfd.get("/FontDescriptor")
            if desc is not None:
                d = desc.get_object()
                if "/FontFile2" in d:
                    ext = "ttf"
                elif "/FontFile3" in d:
                    f3sub = str(d["/FontFile3"].get_object().get("/Subtype", "")).lstrip("/")
                    ext = "otf" if f3sub == "OpenType" else "cff"
                elif "/FontFile" in d:
                    ext = "pfb"
            fonts_info.append({"ext": ext, "type": subtype, "basefont": basefont})
    widths, text_ops = [], 0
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
    m["text_chars"] = text_ops if has_tounicode else 0
    m["trans_bits"] = _scan_transparency_raw(raw)
    m["has_images"] = b"/Subtype /Image" in raw or b"/Subtype/Image" in raw
    # 页面 /Font 字典之外的字体对象（Form XObject 内的字体等）也算，避免漏判成"无字体"
    m["raw_font_objs"] = len(re.findall(rb"/Type\s*/Font\b", raw))
    # Type0 字体本身 + 其 DescendantFonts 各算一个字体对象
    n_expected = len(fonts_info) + n_composite
    m["unverified_fonts"] = m["raw_font_objs"] > n_expected
    return m


def _fonts_label(fonts_info):
    if not fonts_info:
        return "no-text-no-fonts"
    if any((not f["ext"]) or f["type"] == "Type3" for f in fonts_info):
        return "not-embedded-or-Type3:%s" % [f["basefont"] for f in fonts_info][:2]
    kinds = {str(f["ext"]).lower() for f in fonts_info}
    if "ttf" in kinds:
        return "TrueType"
    if kinds & {"cff", "otf"}:
        return "CFF/OTF"
    if "pfb" in kinds:
        return "Type1"
    return "embedded"


def measure_pdf(path, req, notes):
    """对真实 PDF 逐项读取量测。"""
    m = {"backend": None}
    raw = open(path, "rb").read()
    is_pdf = raw[:5] == b"%PDF-"
    m["format"] = "PDF" if is_pdf else "unknown"
    page_w_mm = page_h_mm = None
    fonts_info, min_lw, clip, trans_bits, img_dpi_min, n_pages = [], None, None, [], None, 0
    has_images = False
    fz, src = _load_fitz()

    def _degraded_fill(reason):
        nonlocal page_w_mm, page_h_mm, fonts_info, min_lw, trans_bits, has_images
        notes.append(reason)
        try:
            pm = _measure_pdf_pypdf(path, raw)
            page_w_mm = page_w_mm if page_w_mm is not None else pm["page_w_mm"]
            page_h_mm = page_h_mm if page_h_mm is not None else pm["page_h_mm"]
            fonts_info = fonts_info or pm["fonts_info"]
            min_lw = min_lw if min_lw is not None else pm["min_lw"]
            trans_bits = trans_bits or pm["trans_bits"]
            has_images = has_images or pm["has_images"]
            if "n_pages" not in m:
                m["n_pages"] = pm["n_pages"]
            if "text_chars" not in m:
                m["text_chars"] = pm["text_chars"]
            m["raw_font_objs"] = pm["raw_font_objs"]
            m["unverified_fonts"] = bool(pm["unverified_fonts"])
            if m["unverified_fonts"]:
                notes.append("文件内字体对象多于第 1 页字体表（%d 个），其余字体可能在 Form XObject 等处，降级模式无法核验其嵌入情况" % pm["raw_font_objs"])
            m["backend"] = m["backend"] or "pypdf"
            notes.append("降级：pypdf 解析（已测页面尺寸/字体/线宽/透明位/可提取文本；未测位图有效分辨率与越界裁边）")
        except Exception as e:
            m["pypdf_error"] = str(e)
            mb = re.search(rb"MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", raw)
            if mb:
                page_w_mm = (float(mb.group(3)) - float(mb.group(1))) / PT_PER_MM
                page_h_mm = (float(mb.group(4)) - float(mb.group(2))) / PT_PER_MM
            trans_bits = _scan_transparency_raw(raw)
            m["backend"] = m["backend"] or "raw-bytes"
            m["raw_font_objs"] = len(re.findall(rb"/Type\s*/Font\b", raw))
            notes.append("降级：pymupdf 与 pypdf 均不可用，字节解析（精度有限；字体嵌入与压缩内容流无法核验，相关项按未核验处理，不判通过）")

    if fz and is_pdf:
        m["backend"] = src
        try:
            doc = fz.open(path)
            n_pages = doc.page_count
            page = doc[0]
            r = page.rect
            page_w_mm = r.width / PT_PER_MM
            page_h_mm = r.height / PT_PER_MM
            fonts_info = []
            for f in page.get_fonts(full=True):
                fonts_info.append({"ext": f[1], "type": f[2], "basefont": f[3]})
            widths = []
            for d in page.get_drawings():
                w = d.get("width")
                if w and w > 0 and d.get("type") in ("s", "fs"):
                    widths.append(float(w))
                for key in ("fill_opacity", "stroke_opacity"):
                    v = d.get(key)
                    if v is not None and v < 1.0:
                        trans_bits.append("drawing-%s=%.2f" % (key, v))
            min_lw = round(min(widths), 4) if widths else None
            out_items, tol = 0, 1.0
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
            trans_bits.extend(_scan_transparency_raw(raw))
            dpis = []
            for img in page.get_images(full=True):
                xref = img[0]
                try:
                    info = doc.extract_image(xref)
                    for rect in page.get_image_rects(xref):
                        if rect.width > 0:
                            dpis.append(info["width"] / (rect.width / 72.0))
                except Exception:
                    continue
            has_images = bool(page.get_images(full=True))
            if dpis:
                img_dpi_min = round(min(dpis), 1)
            elif has_images:
                notes.append("PDF 含嵌入位图但无法量取放置尺寸，位图有效分辨率记为未量到")
            m["n_pages"] = n_pages
            m["text_chars"] = len(page.get_text().strip())
        except Exception as e:
            m["fitz_error"] = str(e)
            _degraded_fill("pymupdf 解析异常：%s" % e)
    else:
        _degraded_fill("pymupdf 不可用")

    m["width_mm"] = round(page_w_mm, 2) if page_w_mm is not None else None
    m["height_mm"] = round(page_h_mm, 2) if page_h_mm is not None else None
    m["min_line_width_pt"] = min_lw
    m["transparency_bits"] = sorted(set(trans_bits))
    m["image_dpi_min"] = img_dpi_min
    m["has_images"] = has_images
    m["clip_out_items"] = clip
    m["fonts_info"] = fonts_info
    unverified = bool(m.get("unverified_fonts"))
    if unverified:
        # 页面字体表之外还有字体对象（如 Form XObject 内），降级路径无法核验 → 不判通过
        m["fonts_measured"] = "unverified(fonts-outside-page-resources:%d-objs)" % m.get("raw_font_objs")
        m["fonts_pass"] = False
    elif m["backend"] == "raw-bytes":
        # 内容流已压缩、字体字典可能在对象流里：字节级无法核验嵌入与有无文字，一律不判通过
        m["fonts_measured"] = "unverified(raw-bytes:font-objs=%d)" % m.get("raw_font_objs", 0)
        m["fonts_pass"] = False
    else:
        m["fonts_measured"] = _fonts_label(fonts_info)
        m["fonts_pass"] = not m["fonts_measured"].startswith("not-embedded")
        if req.get("fonts") == "outline":
            ok = (not fonts_info) and (m.get("text_chars") in (0, None))
            m["fonts_measured"] = ("outlines(no-fonts-no-text)" if ok
                                   else "fonts-present:%s" % [f["basefont"] for f in fonts_info][:2])
            m["fonts_pass"] = ok
    return m


def _eps_image_dpis(raw):
    """解析 matplotlib PS/EPS 的位图放置（实测写法）：
    `X Y translate` `[1 0 0 1 0 0] concat` `Wpt Hpt scale` `/DataString n string def`
    `w h 8 [w 0 0 -h 0 h] ... colorimage|image` → 有效 dpi = w / (Wpt/72)。
    Wpt/Hpt 是位图在页面上的放置尺寸（pt），w/h 是像素数。"""
    dpis = []
    pat = re.compile(
        rb"\]\s*concat\s+([\d.eE+-]+)\s+([\d.eE+-]+)\s+scale\s+(?:/DataString\s+\d+\s+string\s+def\s+)?"
        rb"(\d+)\s+(\d+)\s+8\s+\[", re.S)
    for mt in pat.finditer(raw):
        try:
            w_pt = float(mt.group(1))
            px = int(mt.group(3))
            if w_pt > 0 and px > 0:
                dpis.append(px / (w_pt / 72.0))
        except Exception:
            continue
    return dpis


def _eps_fonts(raw):
    """逐个字体块解析 EPS 内嵌字体：返回 [{type: "Type42"/"Type3", role: ...}]。
    - Type 42：TrueType 包装（/FontType 42，含 /sfnts）；
    - Type 3 且 CharStrings 只是转发到 Type 42 字形（glyphshow / 引用 sfnts 字体）→ "shim-type42"（垫片）；
    - Type 3 且 CharStrings 自带路径绘制（m/l/c + fill/stroke、d0/d1）→ "real-type3"（真 Type 3）。
    另返回 findfont 次数（引用未内嵌字体）。"""
    fonts = []
    for mt in re.finditer(rb"/FontType\s+(\d+)\s+def", raw):
        ftype = mt.group(1).decode()
        start = mt.start()
        heads = [raw.rfind(h, max(0, start - 4000), start) for h in (b"%%BeginFont", b"%%BeginResource: font", b"dict begin")]
        b0 = max(heads)
        if b0 < 0:
            b0 = max(0, start - 4000)
        end = raw.find(b"definefont", mt.end())
        block = raw[b0:(end if end > 0 else mt.end() + 6000)]
        role = ""
        if ftype == "3":
            # Type 3 的字形过程在 /CharProcs（标准写法）或 /CharStrings（matplotlib 写法）里
            body = block
            for key in (b"/CharProcs", b"/CharStrings"):
                i = block.find(key)
                if i >= 0:
                    body = block[i:]
                    break
            delegates = (b"glyphshow" in body) or (b"/sfnts" in block) or (b"TrueDict" in block and b"TrueState" in block)
            paints = re.search(rb"(^|\s)(m|l|c|r|cl|ce|curveto|lineto|fill|stroke|eofill|f|s|S|F)\s*$|clip", body, re.M) is not None
            role = "shim-type42" if (delegates and (not paints or b"TrueDict" in block)) else "real-type3"
        fonts.append({"type": "Type" + ftype, "role": role})
    return fonts, raw.count(b"findfont")


def measure_eps(path, req, notes):
    """EPS：PostScript 文本级解析（无外部渲染器，未在外部软件验证）。"""
    m = {}
    raw = open(path, "rb").read()
    if raw[:5] == b"%!PS-":
        m["format"] = "EPS" if b"EPSF" in raw[:200] else "PS"
    else:
        m["format"] = "unknown"
    hb = re.search(rb"%%HiResBoundingBox[ \t]*:[ \t]*(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)", raw)
    bb = re.search(rb"%%BoundingBox[ \t]*:[ \t]*(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)[ \t]+(-?[\d.]+)", raw)
    src = hb or bb
    w = h = None
    if src:
        w = (float(src.group(3)) - float(src.group(1))) / PT_PER_MM
        h = (float(src.group(4)) - float(src.group(2))) / PT_PER_MM
    m["width_mm"] = round(w, 2) if w else None
    m["height_mm"] = round(h, 2) if h else None
    lws = [float(x) for x in re.findall(rb"([\d.]+)\s+setlinewidth", raw) if float(x) > 0]
    n_stroke = len(re.findall(rb"\bstroke\b", raw))
    if lws:
        m["min_line_width_pt"] = round(min(lws), 4)
    elif n_stroke:
        m["min_line_width_pt"] = 1.0  # PostScript 默认线宽 1 用户单位（pt）
    else:
        m["min_line_width_pt"] = None
    fonts_req = req.get("fonts")
    eps_fonts, n_findfont = _eps_fonts(raw)
    ft_types = sorted(set(f["type"] for f in eps_fonts))
    text_ops = len(re.findall(rb"\b(show|ashow|awidthshow|xshow|xyshow|kshow|cshow|glyphshow)\b", raw))
    n_font = len(eps_fonts) + raw.count(b"%%BeginFont") + n_findfont
    m["fonts_info"] = [{"type": f["type"], "role": f["role"], "ext": ""} for f in eps_fonts]
    n_real3 = sum(1 for f in eps_fonts if f["type"] == "Type3" and f["role"] != "shim-type42")
    n_shim = sum(1 for f in eps_fonts if f["role"] == "shim-type42")
    if fonts_req == "embed":
        ok = ("Type42" in ft_types) and n_real3 == 0
        if ok:
            label = "TrueType(Type42)" + ("+type42-shim:%d" % n_shim if n_shim else "")
        elif n_real3:
            label = "Type3-fonts(real):%d" % n_real3
        else:
            label = "no-type42-font"
        m["fonts_measured"] = label
        m["fonts_pass"] = ok
    elif fonts_req == "outline":
        ok = n_font == 0 and text_ops == 0
        m["fonts_measured"] = ("outlines(no-fonts-no-text)" if ok else
                               ("fonts-present:%s" % [(f["type"], f["role"]) for f in eps_fonts] if n_font
                                else "text-show-ops:%d" % text_ops))
        m["fonts_pass"] = ok
    else:
        m["fonts_measured"] = "not-required"
        m["fonts_pass"] = True
    m["transparency_bits"] = [p.decode() for p in (b"setalpha",) if p in raw] + _scan_transparency_raw(raw)
    dpis = _eps_image_dpis(raw)
    m["has_images"] = bool(dpis) or b"colorimage" in raw
    m["image_dpi_min"] = round(min(dpis), 1) if dpis else None
    if m["has_images"] and not dpis:
        notes.append("EPS 含位图但未能解析其放置尺寸，位图有效分辨率记为未量到")
    m["n_text_ops"] = text_ops
    notes.append("EPS 为 PostScript 文本级解析（无外部渲染器，未在外部软件验证）")
    return m


def measure_tiff(path, req, notes):
    m = {}
    from PIL import Image
    im = Image.open(path)
    m["format"] = "TIFF" if im.format == "TIFF" else (im.format or "unknown")
    m["width_px"], m["height_px"] = im.size
    dpi_info = im.info.get("dpi")
    m["dpi"] = round(float(dpi_info[0]), 1) if dpi_info else None
    mode_map = {"RGB": "RGB", "RGBA": "RGBA", "CMYK": "CMYK",
                "L": "Grayscale", "LA": "Grayscale+Alpha", "I;16": "Grayscale",
                "I;16B": "Grayscale"}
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


def _num(v):
    """required 写法与示例一致：整数值不带 .0（89 / "<= 240" / ">= 0.5"）。"""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    return v


def build_report(req, path, m, notes):
    fmt = req.get("format")
    checks = {}
    size_mb = round(os.path.getsize(path) / MB, 4)
    m["file_size_mb"] = size_mb

    def add(key, required, measured, ok):
        checks[key] = {"required": required, "measured": measured, "pass": bool(ok)}

    add("format", fmt, m.get("format"), m.get("format") == fmt)
    w_req = _num(req.get("width_mm"))
    w_meas = m.get("width_mm")
    add("width_mm", w_req, w_meas,
        w_meas is not None and w_req is not None and abs(w_meas - w_req) <= 0.5)
    h_req = _num(req.get("max_height_mm"))
    h_meas = m.get("height_mm")
    add("height_mm", "<= %s" % h_req if h_req is not None else "未限定", h_meas,
        h_meas is not None and (h_req is None or h_meas <= h_req))
    fs_req = _num(req.get("max_file_size_mb"))
    add("file_size_mb", "<= %s" % fs_req if fs_req is not None else "未限定", size_mb,
        fs_req is None or size_mb <= fs_req)

    if fmt == "TIFF":
        dpi_req = _num(req.get("dpi"))
        dpi_meas = m.get("dpi")
        add("dpi", dpi_req, dpi_meas,
            dpi_meas is not None and abs(dpi_meas - dpi_req) <= 1)
        cm_req = req.get("color_mode") or "RGB"
        cm_meas = m.get("color_mode")
        cm_ok = cm_meas == cm_req
        if cm_ok and m.get("has_alpha") and not req.get("transparency_allowed", False):
            cm_ok = False
            cm_meas = cm_meas + "+Alpha"
        add("color_mode", cm_req, cm_meas, cm_ok)
        if req.get("compression") == "LZW":
            add("compression", "LZW", m.get("compression"), m.get("compression") == "LZW")
        if not req.get("transparency_allowed", False):
            t_ok = not m.get("has_alpha", False)
            add("transparency", "none", "none" if t_ok else "alpha-channel-present", t_ok)
    else:  # PDF / EPS
        fonts_req = req.get("fonts") or "embed"
        add("fonts", fonts_req, m.get("fonts_measured"), bool(m.get("fonts_pass")))
        lw_req = _num(req.get("min_line_width_pt"))
        lw_meas = m.get("min_line_width_pt")
        add("min_line_width_pt", ">= %s" % lw_req if lw_req is not None else "未限定", lw_meas,
            (lw_req is None) or (lw_meas is not None and lw_meas >= lw_req - 1e-6))
        if not req.get("transparency_allowed", False):
            bits = m.get("transparency_bits") or []
            add("transparency", "none", "none" if not bits else ";".join(bits[:3]), not bits)
        if m.get("has_images"):
            dpi_meas = m.get("image_dpi_min")
            dpi_req = _num(req.get("dpi"))
            add("dpi", ">= %s" % dpi_req, dpi_meas,
                dpi_meas is not None and dpi_meas >= dpi_req - 0.5)
    return {
        "file": os.path.basename(path),
        "checks": checks,
        "all_pass": all(c["pass"] for c in checks.values()),
        "notes": notes,
    }


# ---------------------------------------------------------------- 主流程


def main():
    if len(sys.argv) != 4:
        sys.stderr.write(__doc__)
        return 2
    req_path, script_path, outdir = sys.argv[1:4]
    notes = []
    req = normalize_req(load_req(req_path), notes)

    fmt = req["format"]
    if fmt not in SUPPORTED_FORMATS:
        err_exit(2, "不支持的目标格式 %r，仅支持 TIFF/PDF/EPS" % req.get("format"))
    for key in ("file_name", "width_mm"):
        if req.get(key) in (None, ""):
            err_exit(2, "要求 JSON 缺少必要字段 %r（brief 12 字段契约）" % key)
    name = req["file_name"]
    if os.path.basename(name) != name or name in ("", ".", ".."):
        err_exit(2, "file_name 必须是纯文件名，不能含路径分隔符：%r" % name)
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    if not (ext == fmt.lower() or (fmt == "TIFF" and ext in ("tif", "tiff"))):
        err_exit(2, "file_name 扩展名（.%s）与 format（%s）不一致" % (ext, fmt))
    if fmt == "TIFF" and req["color_mode"] is None:
        err_exit(2, "color_mode 仅支持 RGB / CMYK / Grayscale")
    if req["width_mm"] <= 0:
        err_exit(2, "width_mm 必须为正数")

    fig = load_figure(script_path)
    os.makedirs(outdir, exist_ok=True)
    out_path = os.path.join(outdir, name)
    try:
        do_export(fig, req, out_path, notes)
    except Exception as e:
        err_exit(3, "导出失败（%s）：%s" % (fmt, e))

    if fmt == "TIFF":
        m = measure_tiff(out_path, req, notes)
    elif fmt == "PDF":
        m = measure_pdf(out_path, req, notes)
    else:
        m = measure_eps(out_path, req, notes)
    report = build_report(req, out_path, m, notes)
    preflight_path = os.path.join(outdir, "preflight.json")
    with open(preflight_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(json.dumps({
        "file": report["file"],
        "all_pass": report["all_pass"],
        "failed_checks": [k for k, v in report["checks"].items() if not v["pass"]],
        "preflight": "preflight.json",
        "measured_raw": m,
    }, ensure_ascii=False, default=str))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
