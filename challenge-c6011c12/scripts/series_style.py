# -*- coding: utf-8 -*-
"""
series_style.py —— 系列图样式配置：生成 / 套用 / 核对 / 转 PNG
用法:
  python series_style.py init  <case_plan.json> [--out style_config.json]
  python series_style.py apply <style_config.json> <in.svg> <out.svg>
  python series_style.py check <style_config.json> <svg1.svg> [svg2.svg ...] [--out style_check.json] [--md style_check.md]
  python series_style.py png   <in.svg> <out.png>
  python series_style.py reorient <in.svg> <out.svg> [--from top-to-bottom --to left-to-right]

init  ：从案例（参考样式、素材、图稿列表）生成 style_config.json 骨架；能自动填的填上，填不上的写 null 并在终端列出「待确认」；
        同时读取每张原图的文字，写进 figures[i].labels，供 check 核对「原有内容未丢失」；素材清单与目录写进配置。
apply ：把样式配置确定性套用到一张 SVG（按 data-object 上色、统一字体字号线宽画布、圆角），并把配置的素材图标注入对应对象组
        （嵌套 <svg data-asset>，颜色跟随对象色）；其余内容不动 —— 兜底方案 / 新图落地用。
check ：逐图核对画布、颜色是否出自色板、字体族与字号、线宽、圆角、对象数量、布局方向、原有文字是否保留，
        以及素材落实（配置了素材的对象缺图标 / 素材用错对象 / 素材替代节点文字）；不通过 exit 1。
png   ：SVG 转 PNG 预览：依次尝试 cairosvg / resvg_py / svglib / rsvg-convert / inkscape / magick，都不可用 exit 2。
纯标准库（png 子命令依赖可选渲染库或外部工具）。示例数据为模拟数据。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


def clean_path(p):
    """产物 JSON 里的路径一律相对化：Windows 绝对路径只留目录名/文件名，其余原样（含 /input 这类 POSIX 路径）。"""
    if not isinstance(p, str) or not p:
        return p
    if re.match(r"^[A-Za-z]:[\\/]", p):
        base = os.path.basename(p.rstrip("\\/"))
        return base if base else p
    return p


def resolve_dir(p, anchor=None):
    """把配置里的目录解析回可用路径：原值 / 相对 anchor（配置文件所在目录）/ 相对 cwd。"""
    if not isinstance(p, str) or not p:
        return p
    for c in (p, os.path.join(anchor, p) if anchor else None, os.path.join(os.getcwd(), p)):
        if c and os.path.isdir(c):
            return c
    return p
NS = {"s": SVG_NS}
SHAPES = {"rect", "circle", "ellipse", "path", "polygon", "polyline"}
ORIENT_ALIAS = {"horizontal": "left-to-right", "lr": "left-to-right", "横向": "left-to-right",
                "从左到右": "left-to-right", "vertical": "top-to-bottom", "tb": "top-to-bottom",
                "纵向": "top-to-bottom", "竖排": "top-to-bottom", "从上到下": "top-to-bottom"}
ROLE_KEY = {"figure_id": "figure_id", "path": "path", "role": "role", "orientation": "orientation", "object_counts": "object_counts", "keep": "keep"}


def q(tag):
    return tag.split("}")[-1]


def parse_color(c):
    if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c):
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    return None


def dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def nearest(c, palette):
    best, bd = None, 1e9
    for name, hexv in palette.items():
        rgb = parse_color(hexv)
        if rgb:
            d = dist(c, rgb)
            if d < bd:
                best, bd = name, d
    return best, bd


def svg_texts(path):
    try:
        root = ET.parse(path).getroot()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for t in root.iter(f"{{{SVG_NS}}}text"):
        s = "".join(t.itertext()).strip()
        if s:
            out.append(s)
    return out


def cmd_init(a):
    plan = json.load(open(a[0], encoding="utf-8"))
    out = a[a.index("--out") + 1] if "--out" in a else os.path.join(os.path.dirname(os.path.abspath(a[0])), "style_config.json")
    plan_dir = os.path.dirname(os.path.abspath(a[0]))
    input_dir = resolve_dir(plan.get("input_dir", "."), anchor=plan_dir)
    st = plan.get("style_reference") or {}
    rules = st.get("rules", st) if isinstance(st, dict) else {}
    src = plan.get("style_reference_source") or "待确认"
    pal = rules.get("palette") if isinstance(rules.get("palette"), dict) else {}
    font = rules.get("font") if isinstance(rules.get("font"), dict) else {}
    line = rules.get("line") if isinstance(rules.get("line"), dict) else {}
    canvas = rules.get("canvas") if isinstance(rules.get("canvas"), dict) else {}
    layout = rules.get("layout") if isinstance(rules.get("layout"), dict) else {}
    objects = {}
    for name, color in pal.items():
        if name not in ("background", "text", "note", "title"):
            objects[name] = {"color": color, "label_color": "#FFFFFF", "asset": None, "usage": ""}
    for x in plan.get("assets", []):
        if x.get("object"):
            objects.setdefault(x["object"], {"color": None, "label_color": "#FFFFFF", "asset": None, "usage": ""})
            objects[x["object"]]["asset"] = x.get("asset")
            objects[x["object"]]["usage"] = x.get("usage", "")
    figures = []
    for fg in plan.get("figures", []):
        p = fg.get("path")
        labels = svg_texts(os.path.join(input_dir, p)) if p and fg.get("exists") else []
        figures.append({"figure_id": fg["figure_id"], "source_path": p, "role": fg.get("role"), "orientation": fg.get("orientation"),
                        "object_counts": fg.get("object_counts") or {}, "keep": fg.get("keep") or {}, "labels": labels,
                        "output_svg": f"unified_{fg['figure_id']}.svg", "output_png": f"unified_{fg['figure_id']}.png"})
    cfg = {
        "schema": "series-style/1", "case_id": plan.get("case_id"), "source": {"palette": src, "font": src, "line": src, "canvas": src, "layout": src},
        "canvas": {"width": canvas.get("width"), "height": canvas.get("height"), "background": pal.get("background", "#FFFFFF")},
        "palette": pal, "text_color": pal.get("text", "#222222"),
        "font": {"family": font.get("family"), "title_px": font.get("title_px"), "label_px": font.get("label_px"), "note_px": font.get("note_px"), "weight": font.get("weight", "normal")},
        "line": {"stroke_px": line.get("stroke_px"), "color": line.get("color", "#333333"), "arrow": line.get("arrow", True)},
        "layout": {"orientation": layout.get("orientation"), "node_shape": layout.get("node_shape", "rounded-rect"), "rx": layout.get("rx", 10)},
        "objects": objects, "figures": figures,
        "assets": {"dir": clean_path(plan.get("input_dir", ".")), "list": plan.get("assets", []),
                   "embed": True, "size_px": 24, "required": False,
                   "_说明": "embed=apply 是否把素材注入对象组；size_px=图标边长；required=True 时缺图标算 FAIL，False 时只提示（素材可选）"},
    }
    todo = []
    if not cfg["font"]["family"]:
        todo.append("font.family：参考图用的是什么字体族？")
    if cfg["font"]["title_px"] is None:
        todo.append("font.title_px / label_px / note_px：参考图三类文字的字号")
    if cfg["line"]["stroke_px"] is None:
        todo.append("line.stroke_px：参考图线条宽度")
    if cfg["canvas"]["width"] is None:
        todo.append("canvas.width / height：统一画布尺寸")
    if not cfg["layout"]["orientation"]:
        fig_orients = {ORIENT_ALIAS.get(str(f.get("orientation", "")).strip().lower(), f.get("orientation"))
                       for f in cfg["figures"] if f.get("orientation")}
        if len(fig_orients) == 1:
            cfg["layout"]["orientation"] = fig_orients.pop()
        else:
            todo.append("layout.orientation：系列图统一布局方向（left-to-right / top-to-bottom）")
    for n, o in objects.items():
        if not o["color"]:
            todo.append(f"objects.{n}.color：该对象在系列中的颜色")
    for fg in figures:
        if fg["role"] in (None, "待确认"):
            todo.append(f"figures[{fg['figure_id']}].role：keep / unify / add / replace")
        if not fg["object_counts"]:
            todo.append(f"figures[{fg['figure_id']}].object_counts：从原图数出各类对象数量")
        if not fg["labels"]:
            todo.append(f"figures[{fg['figure_id']}].labels：原图文字（未能自动读取，请手工填入需保留的文字）")
    cfg["_todo"] = todo
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    am_path = os.path.join(os.path.dirname(os.path.abspath(out)), "asset_mapping.json")
    with open(am_path, "w", encoding="utf-8") as f:
        json.dump({"schema": "asset-mapping/1", "case_id": plan.get("case_id"), "input_dir": clean_path(plan.get("input_dir")),
                   "objects": objects, "source": "case.assets + style_reference"}, f, ensure_ascii=False, indent=2)
    print(f"素材对应关系已写出 {am_path}")
    print(f"style_config 骨架已写出 {out}：对象 {len(objects)} 类，图稿 {len(figures)} 张，已自动读取原图文字 {sum(len(f['labels']) for f in figures)} 条")
    print(f"待确认 {len(todo)} 项：")
    for t in todo:
        print(f"  ? {t}")
    print("填完后删除 _todo 字段，再执行 apply / check。")
    sys.exit(0)


def embed_assets(root, cfg, assets_dir):
    """把配置的素材图标注入对应对象组（嵌套 <svg data-asset>，currentColor 跟随对象色）。幂等：已有 data-asset 的组跳过。"""
    acfg = cfg.get("assets") or {}
    if not acfg.get("embed", True):
        return {"embedded": [], "skipped": ["素材注入已关闭（assets.embed=false）"]}
    size = float(acfg.get("size_px") or 24)
    rep = {"embedded": [], "skipped": []}
    for g in root.iter(f"{{{SVG_NS}}}g"):
        obj = g.get("data-object")
        if not obj or any(el.get("data-asset") for el in g.iter()):
            continue
        spec = cfg.get("objects", {}).get(obj) or {}
        asset_rel = spec.get("asset")
        if not asset_rel:
            continue
        apath = os.path.join(assets_dir or acfg.get("dir") or ".", asset_rel)
        if not os.path.exists(apath):
            rep["skipped"].append(f"{obj}: 素材不存在 {asset_rel}")
            continue
        if not asset_rel.lower().endswith(".svg"):
            rep["skipped"].append(f"{obj}: 非 SVG 素材，不内嵌（{asset_rel}），请在生成时由执行者放置")
            continue
        try:
            aroot = ET.parse(apath).getroot()
        except Exception as e:  # noqa: BLE001
            rep["skipped"].append(f"{obj}: 素材解析失败 {asset_rel}（{e}）")
            continue
        xs, ys = [], []
        for el in g.iter():
            if q(el.tag) in SHAPES:
                for k in ("x", "cx"):
                    if el.get(k):
                        try:
                            xs.append(float(el.get(k)) + (float(el.get("width") or 0) if k == "x" else 0))
                        except ValueError:
                            pass
                for k in ("y", "cy"):
                    if el.get(k):
                        try:
                            ys.append(float(el.get(k)) + (float(el.get("height") or 0) if k == "y" else 0))
                        except ValueError:
                            pass
        if not (xs and ys):
            rep["skipped"].append(f"{obj}: 无法定位对象组边界，未注入素材")
            continue
        inner = ET.SubElement(g, f"{{{SVG_NS}}}svg")
        inner.set("data-asset", obj)
        inner.set("x", str(min(xs) + 4))
        inner.set("y", str(min(ys) + 4))
        inner.set("width", str(size))
        inner.set("height", str(size))
        inner.set("viewBox", aroot.get("viewBox") or f"0 0 {aroot.get('width') or size} {aroot.get('height') or size}")
        inner.set("color", spec.get("color") or cfg["line"]["color"])
        inner.set("stroke-width", "2")
        for child in list(aroot):
            inner.append(child)
        rep["embedded"].append(f"{obj} ← {asset_rel}")
    return rep


def cmd_apply(a):
    cfg_path, in_svg, out_svg = a[0], a[1], a[2]
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    tree = ET.parse(in_svg)
    root = tree.getroot()
    if not root.tag.startswith("{"):
        root.tag = f"{{{SVG_NS}}}svg"
    parents = {c: p for p in root.iter() for c in p}
    W, H = cfg["canvas"]["width"], cfg["canvas"]["height"]
    vb = root.get("viewBox") or f"0 0 {root.get('width', 0)} {root.get('height', 0)}"
    vb_parts = re.findall(r"[-\d.]+", vb)
    if len(vb_parts) == 4 and (not W or not H):
        W, H = float(vb_parts[2]), float(vb_parts[3])
    root.set("width", str(W))
    root.set("height", str(H))
    root.set("viewBox", vb)
    if len(vb_parts) != 4 or float(vb_parts[2]) != W or float(vb_parts[3]) != H:
        # 画布与内容框不同：用 viewBox 等比缩放，避免内容被裁切
        root.set("preserveAspectRatio", "xMidYMid meet")
    root.set("font-family", cfg["font"]["family"])
    fam = cfg["font"]["family"].split(",")[0].strip()
    sizes = {"title": cfg["font"]["title_px"], "label": cfg["font"]["label_px"], "note": cfg["font"]["note_px"]}
    report = {"unknown_objects": [], "restyled_groups": 0}
    # 背景
    for r in root.iter(f"{{{SVG_NS}}}rect"):
        if parents.get(r) is root and (r.get("width") or "").replace("px", "") in (str(W), vb_parts[2] if len(vb_parts) == 4 else None) and r.get("height"):
            r.set("fill", cfg["canvas"]["background"])
            break
    # 对象组
    for g in root.iter(f"{{{SVG_NS}}}g"):
        obj = g.get("data-object")
        if not obj:
            continue
        spec = cfg["objects"].get(obj)
        if not spec or not spec.get("color"):
            report["unknown_objects"].append(obj)
            continue
        report["restyled_groups"] += 1
        gparents = {c: p for p in g.iter() for c in p}

        def in_asset_subtree(el):
            cur = gparents.get(el)
            while cur is not None:
                if cur.get("data-asset"):
                    return True
                cur = gparents.get(cur)
            return False

        for el in g.iter():
            if in_asset_subtree(el):
                continue  # 素材图标内部不改：图标颜色经 currentColor 跟随对象色
            tag = q(el.tag)
            if tag in SHAPES:
                if tag in ("rect", "circle", "ellipse") or el.get("fill") not in (None, "none"):
                    el.set("fill", spec["color"])
                el.set("stroke", cfg["line"]["color"])
                el.set("stroke-width", str(cfg["line"]["stroke_px"]))
                if tag == "rect" and cfg["layout"]["node_shape"] == "rounded-rect" and g.get("data-keep-shape") is None:
                    el.set("rx", str(cfg["layout"]["rx"]))
            elif tag == "text":
                el.set("fill", spec.get("label_color") or "#FFFFFF")
                role = (el.get("class") or "").strip()
                el.set("font-size", str(sizes[role] if role in sizes and sizes[role] else sizes["label"]))
                el.set("font-family", fam)
    # 箭头 marker 的颜色跟随线条色
    for m in root.iter(f"{{{SVG_NS}}}marker"):
        for el in m.iter():
            if q(el.tag) in SHAPES and el.get("fill") not in (None, "none"):
                el.set("fill", cfg["line"]["color"])
    # 文本（非对象组内）与线条
    for t in root.iter(f"{{{SVG_NS}}}text"):
        par = parents.get(t)
        in_obj = False
        while par is not None:
            if par.get("data-object"):
                in_obj = True
                break
            par = parents.get(par)
        if in_obj:
            continue
        role = (t.get("class") or "").strip()
        if role in sizes and sizes[role]:
            t.set("font-size", str(sizes[role]))
        if role in ("title",) or role == "":
            t.set("fill", cfg["text_color"])
        elif role == "note":
            t.set("fill", "#666666")
        t.set("font-family", fam)
    for ln in root.iter(f"{{{SVG_NS}}}line"):
        if ln.get("stroke") not in (None, "none") and parents.get(ln) is not None and not parents[ln].get("data-object"):
            ln.set("stroke", cfg["line"]["color"])
            ln.set("stroke-width", str(cfg["line"]["stroke_px"]))
    # 素材注入（配置了 asset 的对象组左上角嵌套图标；--assets-dir 覆盖素材目录）
    assets_dir = cfg.get("assets", {}).get("dir") if isinstance(cfg.get("assets"), dict) else None
    if assets_dir:
        assets_dir = resolve_dir(assets_dir, anchor=os.path.dirname(os.path.abspath(cfg_path)))
    if "--assets-dir" in a:
        assets_dir = resolve_dir(a[a.index("--assets-dir") + 1])
    arep = embed_assets(root, cfg, assets_dir)
    os.makedirs(os.path.dirname(os.path.abspath(out_svg)), exist_ok=True)
    tree.write(out_svg, encoding="utf-8", xml_declaration=True)
    msg = f"已套用样式 → {out_svg}：对象组 {report['restyled_groups']} 个"
    if arep["embedded"]:
        msg += f"；注入素材 {len(arep['embedded'])} 处（{'；'.join(arep['embedded'])}）"
    if arep["skipped"]:
        msg += f"；素材未注入 {len(arep['skipped'])} 处（{'；'.join(arep['skipped'])}）"
    if report["unknown_objects"]:
        msg += f"；未配置颜色的对象 {report['unknown_objects']}（未改）"
    print(msg)
    sys.exit(1 if report["unknown_objects"] else 0)


def cmd_check(a):
    cfg_path = a[0]
    svgs, out, md = [], None, None
    i = 1
    while i < len(a):
        if a[i] == "--out":
            out = a[i + 1]; i += 2
        elif a[i] == "--md":
            md = a[i + 1]; i += 2
        else:
            svgs.append(a[i]); i += 1
    out = out or os.path.join(os.path.dirname(os.path.abspath(cfg_path)), "style_check.json")
    md = md or os.path.splitext(out)[0] + ".md"
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    tol = 40.0
    pal_colors = {k: v for k, v in cfg["palette"].items() if k not in ("background",)}
    skip = {parse_color(cfg["canvas"]["background"]), parse_color(cfg["line"]["color"]), parse_color(cfg["text_color"]), parse_color("#666666"), parse_color("#FFFFFF")}
    fam = (cfg["font"]["family"] or "").split(",")[0].strip().lower()
    sizes = {"title": cfg["font"]["title_px"], "label": cfg["font"]["label_px"], "note": cfg["font"]["note_px"]}
    figcfg = {f["figure_id"]: f for f in cfg["figures"]}
    results, n_fail = [], 0
    for p in svgs:
        root = ET.parse(p).getroot()
        parents = {c: par for par in root.iter() for c in par}
        fid = next((k for k in figcfg if k in os.path.basename(p)), os.path.splitext(os.path.basename(p))[0])
        fc = figcfg.get(fid, {})
        issues = []
        # 画布
        cw = re.sub(r"[a-z%]+$", "", root.get("width") or "", flags=re.I)
        ch = re.sub(r"[a-z%]+$", "", root.get("height") or "", flags=re.I)
        vb = [root.get("viewX") or 0, 0, cw, ch] if cw and ch else re.findall(r"[-\d.]+", root.get("viewBox") or "0 0 0 0")
        if len(vb) == 4 and (float(vb[2]) != float(cfg["canvas"]["width"]) or float(vb[3]) != float(cfg["canvas"]["height"])):
            issues.append(f"画布 {vb[2]}×{vb[3]} ≠ 配置 {cfg['canvas']['width']}×{cfg['canvas']['height']}")
        # 对象组：颜色、数量
        counts = {}
        for g in root.iter(f"{{{SVG_NS}}}g"):
            obj = g.get("data-object")
            if not obj:
                continue
            counts[obj] = counts.get(obj, 0) + 1
            spec = cfg["objects"].get(obj)
            want = parse_color(spec["color"]) if spec and spec.get("color") else None
            gparents = {c: p for p in g.iter() for c in p}

            def in_asset_subtree(el):
                cur = gparents.get(el)
                while cur is not None:
                    if cur.get("data-asset"):
                        return True
                    cur = gparents.get(cur)
                return False

            for el in g.iter():
                if in_asset_subtree(el):
                    continue  # 素材图标内部几何/颜色不按节点画法核对
                tag = q(el.tag)
                if tag not in SHAPES:
                    continue
                rgb = parse_color(el.get("fill", ""))
                if rgb and want and dist(rgb, want) > tol:
                    issues.append(f"对象「{obj}」填充 {el.get('fill')} ≠ 配置 {spec['color'] if spec else '未配置'}")
                sw = el.get("stroke-width")
                if sw and abs(float(sw) - float(cfg["line"]["stroke_px"])) > 0.1:
                    issues.append(f"对象「{obj}」线宽 {sw} ≠ 配置 {cfg['line']['stroke_px']}")
                if tag == "rect" and cfg["layout"].get("node_shape") == "rounded-rect" and cfg["layout"].get("rx") is not None:
                    anc, keep = parents.get(el), False
                    while anc is not None:
                        if anc.get("data-keep-shape"):
                            keep = True
                            break
                        anc = parents.get(anc)
                    rx = el.get("rx")
                    if rx is not None and not keep and abs(float(rx) - float(cfg["layout"]["rx"])) > 0.1:
                        issues.append(f"对象「{obj}」圆角 rx {rx} ≠ 配置 {cfg['layout']['rx']}")
        # 素材落实（brief 维度1：指定对象与素材用对）
        acfg = cfg.get("assets") or {}
        asset_required = bool(acfg.get("required"))
        asset_notes = []
        configured_assets = {o: (s or {}).get("asset") for o, s in (cfg.get("objects") or {}).items() if (s or {}).get("asset")}
        for g in root.iter(f"{{{SVG_NS}}}g"):
            obj = g.get("data-object")
            if not obj:
                continue
            has_icon = any(el.get("data-asset") for el in g.iter())
            has_text = any(q(el.tag) == "text" for el in g.iter())
            if obj in configured_assets and not has_icon:
                msg = f"对象「{obj}」缺素材图标（配置 {configured_assets[obj]}）"
                (issues if asset_required else asset_notes).append(msg if asset_required else f"△ {msg}（素材可选）")
            if has_icon and obj not in configured_assets:
                issues.append(f"素材出现在未配置素材的对象「{obj}」上（素材用错对象）")
            if has_icon and not has_text:
                issues.append(f"对象「{obj}」只有图标没有文字（素材不得替代节点文字）")
        want_counts = fc.get("object_counts") or {}
        for k, n in want_counts.items():
            got = sum(counts.values()) if k == "_total" else counts.get(k, 0)
            if got != n:
                issues.append(f"对象「{k}」数量 {got} ≠ 案例 {n}")
        # 布局方向
        centers = []
        for g in root.iter(f"{{{SVG_NS}}}g"):
            if g.get("data-object"):
                xs = [float(v) for el in g.iter() for k in ("x", "cx") for v in [el.get(k)] if v]
                ys = [float(v) for el in g.iter() for k in ("y", "cy") for v in [el.get(k)] if v]
                if xs and ys:
                    centers.append((sum(xs) / len(xs), sum(ys) / len(ys)))
        orient = None
        if len(centers) >= 2:
            dx = max(c[0] for c in centers) - min(c[0] for c in centers)
            dy = max(c[1] for c in centers) - min(c[1] for c in centers)
            orient = "left-to-right" if dx > dy else "top-to-bottom"
            want_o = ORIENT_ALIAS.get(str(fc.get("orientation", "")).strip().lower(), fc.get("orientation"))
            if want_o and orient != want_o:
                issues.append(f"布局方向 {orient} ≠ 案例 {fc['orientation']}")
        # 文字
        texts = []

        def inherited(el, attr):
            cur = el
            while cur is not None:
                if cur.get(attr):
                    return cur.get(attr)
                cur = parents.get(cur)
            return None

        def in_object(el):
            cur = parents.get(el)
            while cur is not None:
                if cur.get("data-object"):
                    return True
                cur = parents.get(cur)
            return False

        for t in root.iter(f"{{{SVG_NS}}}text"):
            s = "".join(t.itertext()).strip()
            if s:
                texts.append(s)
            ff = (inherited(t, "font-family") or "").split(",")[0].strip().lower()
            if fam and ff and fam not in ff.lower():
                issues.append(f"文字「{s[:12]}」字体 {inherited(t, 'font-family')} ≠ 配置 {cfg['font']['family']}")
            role = (t.get("class") or "").strip()
            if role in sizes and sizes[role] and t.get("font-size") and abs(float(t.get("font-size")) - float(sizes[role])) > 0.1:
                issues.append(f"文字「{s[:12]}」字号 {t.get('font-size')} ≠ 配置 {sizes[role]}")
        for lab in fc.get("labels", []):
            if lab not in texts:
                issues.append(f"原图文字丢失：「{lab}」")
        # 其他颜色是否出自色板（对象组已单独核对，这里跳过组内元素与 defs）
        for el in root.iter():
            if q(el.tag) not in SHAPES or in_object(el):
                continue
            if any(q(a.tag) == "defs" for a in [parents.get(el)] if a is not None):
                continue
            rgb = parse_color(el.get("fill", ""))
            if rgb and rgb not in skip and rgb not in [parse_color(v) for v in pal_colors.values()]:
                name, d = nearest(rgb, pal_colors)
                if d > tol:
                    issues.append(f"颜色 {el.get('fill')} 不在色板内（最近 {name} {pal_colors.get(name)}）")
        # 合并重复项
        uniq = {}
        for it in issues:
            uniq[it] = uniq.get(it, 0) + 1
        issues = [f"{k} ×{v}" if v > 1 else k for k, v in uniq.items()]
        ok = not issues
        n_fail += 0 if ok else 1
        results.append({"figure": clean_path(p), "figure_id": fid, "status": "PASS" if ok else "FAIL", "object_counts": counts,
                        "orientation": orient, "texts": texts, "issues": issues,
                        "asset_notes": asset_notes})
        print(f"\n== 校验 {os.path.basename(p)} ==")
        for it in issues:
            print(f"✘ {it}")
        for it in asset_notes:
            print(f"  {it}")
        print("✔ 全部符合样式配置。结论：PASS" if ok else f"结论：FAIL（{len(issues)} 处）")
    doc = {"schema": "series-style-check/1", "case_id": cfg.get("case_id"), "figures": results,
           "summary": {"total": len(results), "pass": len(results) - n_fail, "fail": n_fail}}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    lines = [f"# 系列图一致性核对（{cfg.get('case_id')}）", "", f"通过 {len(results) - n_fail} / {len(results)}", "",
             "| 图稿 | 对象数量 | 方向 | 结果 | 问题 |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {os.path.basename(r['figure'])} | {json.dumps(r['object_counts'], ensure_ascii=False)} | {r['orientation'] or '-'} | {r['status']} | {'；'.join(r['issues'])[:300] or '-'} |")
    with open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\n== 汇总 ==\n{len(results) - n_fail}/{len(results)} 张图通过。已写出 {out} 与 {md}")
    sys.exit(1 if n_fail else 0)


def cmd_reorient(a):
    """确定性布局方向变换（坐标互换，不旋转文字、不增减内容）。
    用法: reorient <in.svg> <out.svg> [--from top-to-bottom --to left-to-right]
    仅支持相互垂直的一对方向（top-to-bottom <-> left-to-right）；实现为全部坐标属性
    x<->y、cx<->cy、x1<->y1、x2<->y2 互换 + 画布宽高与 viewBox 互换 + translate(a,b)→(b,a)。
    适用对象为平铺坐标的简单流程图（节点矩形/圆 + 线 + 文字）；含 rotate/skew 变换的图
    不支持，明确报错不猜。"""
    if len(a) < 2:
        sys.exit("错误：用法 reorient <in.svg> <out.svg> [--from top-to-bottom --to left-to-right]")
    in_svg, out_svg = a[0], a[1]
    frm = to = None
    i = 2
    while i < len(a):
        if a[i] == "--from":
            frm = a[i + 1]; i += 2
        elif a[i] == "--to":
            to = a[i + 1]; i += 2
        else:
            sys.exit(f"错误：未知参数 {a[i]}")
    PERP = {("top-to-bottom", "left-to-right"), ("left-to-right", "top-to-bottom")}
    if (frm, to) not in PERP:
        sys.exit(f"错误：仅支持相互垂直方向对 {sorted(PERP)}，收到 from={frm} to={to}（不猜其他变换）")
    if not os.path.exists(in_svg):
        sys.exit(f"错误：找不到输入文件 {in_svg}")
    tree = ET.parse(in_svg)
    root = tree.getroot()
    if not root.tag.startswith("{"):
        root.tag = f"{{{SVG_NS}}}svg"
    # 变换合法性：出现 rotate/skew 的图不支持（坐标互换会破坏其几何）
    for el in root.iter():
        tr = el.get("transform") or ""
        if re.search(r"rotate|skew", tr, re.I):
            sys.exit("错误：输入图含 rotate/skew 变换，坐标互换不适用；请按模板 B 重新生成该图")
    swap_attrs = {"x": "y", "cx": "cy", "x1": "y1", "x2": "y2"}
    n_swapped = 0

    def swap_num(v):
        return re.sub(r"[a-z%]+$", "", v or "", flags=re.I)

    def walk(el):
        nonlocal n_swapped
        for k1, k2 in swap_attrs.items():
            v1, v2 = el.get(k1), el.get(k2)
            if v1 is not None or v2 is not None:
                if v1 is not None and v2 is not None:
                    el.set(k1, swap_num(v2)); el.set(k2, swap_num(v1))
                elif v1 is not None:  # 只写了 x 没写 y：x 值落到 y 上，x 置 0
                    el.set(k2, swap_num(v1)); el.set(k1, "0")
                else:
                    el.set(k1, swap_num(v2)); el.set(k2, "0")
                n_swapped += 1
        tr = el.get("transform")
        if tr:
            m = re.match(r"^\s*translate\(\s*([-\d.]+)[ ,]+([-\d.]+)\s*\)\s*$", tr)
            if m:
                el.set("transform", f"translate({m.group(2)},{m.group(1)})")
                n_swapped += 1
            elif tr.strip():
                sys.exit(f"错误：不支持的 transform {tr!r}（仅支持纯 translate）；请按模板 B 重新生成该图")
        for c in el:
            walk(c)

    walk(root)
    w, h = root.get("width"), root.get("height")
    if w and h:
        root.set("width", swap_num(h)); root.set("height", swap_num(w))
    W, H = (float(swap_num(h).rstrip("px")) if h else 0), (float(swap_num(w).rstrip("px")) if w else 0)
    vb = root.get("viewBox")
    if vb:
        p = re.findall(r"[-\d.]+", vb)
        if len(p) == 4:
            root.set("viewBox", f"{p[0]} {p[1]} {p[3]} {p[2]}")
    # 根级全幅背景 rect：宽高互换（保持铺满画布）；节点 rect 不动（保持原形状）
    for r in root:
        if r.tag == f"{{{SVG_NS}}}rect" and r.get("width") and r.get("height"):
            rw, rh = float(swap_num(r.get("width"))), float(swap_num(r.get("height")))
            if (w and abs(rw - float(swap_num(w))) < 1e-6) or (h and abs(rh - float(swap_num(h))) < 1e-6):
                old_w, old_h = r.get("width"), r.get("height")  # 先取旧值再写（set 后 get 会拿到新值）
                r.set("width", swap_num(old_h)); r.set("height", swap_num(old_w))
    # 贴右缘的文字（互换后可能溢出画布）：改 end 锚让文字向左延伸，避免被裁切
    n_anch = 0
    for t in root.iter(f"{{{SVG_NS}}}text"):
        x = t.get("x")
        if x is None or W <= 0:
            continue
        fs = float(re.sub(r"[a-z%]+$", "", t.get("font-size") or "12", flags=re.I) or 12)
        est = fs * max(len("".join(t.itertext()).strip()), 1)  # CJK 近似：每字 1em
        if (t.get("text-anchor") or "start") == "start" and float(swap_num(x)) + est > W - 2:
            t.set("text-anchor", "end")
            n_anch += 1
    tree.write(out_svg, encoding="unicode", xml_declaration=False)
    print(f"布局方向变换 {frm} → {to} 完成：坐标互换 {n_swapped} 处，画布 {w}×{h} → {h}×{w}，文字保持水平，右缘文字改 end 锚 {n_anch} 处 → {out_svg}")
    print("提示：reorient 只改几何，不改样式；请再执行 apply 套用系列样式，然后 check 复核。")


def cmd_png(a):
    in_svg, out_png = a[0], a[1]
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(url=in_svg, write_to=out_png, output_width=1200)
        print(f"PNG 预览（cairosvg）→ {out_png}")
        sys.exit(0)
    except Exception:  # noqa: BLE001  ImportError 或缺系统 DLL 都降级
        pass
    try:
        import resvg_py  # type: ignore
        b = resvg_py.svg_to_bytes(svg_path=in_svg, width=1200)
        b = bytes(b) if not isinstance(b, (bytes, bytearray)) else b
        with open(out_png, "wb") as f:
            f.write(b)
        print(f"PNG 预览（resvg_py）→ {out_png}")
        sys.exit(0)
    except Exception:  # noqa: BLE001
        pass
    try:
        from svglib.svglib import svg2rlg  # type: ignore
        from reportlab.graphics import renderPM  # type: ignore
        d = svg2rlg(in_svg)
        k = 1200.0 / d.width if d.width else 1.0
        d.scale(k)
        d.width *= k
        d.height *= k
        renderPM.drawToFile(d, out_png, fmt="PNG")
        print(f"PNG 预览（svglib+reportlab）→ {out_png}")
        sys.exit(0)
    except Exception:  # noqa: BLE001
        pass
    for tool, cmd in (("rsvg-convert", ["rsvg-convert", in_svg, "-o", out_png]), ("inkscape", ["inkscape", in_svg, "--export-type=png", f"--export-filename={out_png}"]),
                     ("magick", ["magick", "-density", "200", in_svg, out_png])):
        if shutil.which(tool):
            subprocess.run(cmd, check=True)
            print(f"PNG 预览（{tool}）→ {out_png}")
            sys.exit(0)
    print("无可用 SVG→PNG 渲染（cairosvg / resvg_py / svglib / rsvg-convert / inkscape / magick）：请用生图模型按 SVG 原样渲染，并在 result.json 说明。")
    sys.exit(2)


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("init", "apply", "check", "png", "reorient"):
        print(__doc__)
        sys.exit(2)
    if sys.argv[1] == "reorient" and len(sys.argv) < 4:
        print("错误：reorient 需要 <in.svg> <out.svg> 参数")
        sys.exit(2)
    {"init": cmd_init, "apply": cmd_apply, "check": cmd_check, "png": cmd_png, "reorient": cmd_reorient}[sys.argv[1]](sys.argv[2:])
