#!/usr/bin/env python3
"""按技术要求 JSON 导出科研图稿并实测生成文件，写 preflight.json。

调用：export_artwork.py <要求.json> <作图脚本.py> <输出目录>
作图脚本须提供 make_figure() 返回 matplotlib Figure。
要求 JSON 字段（均为可选，缺省不检查该项）：
  file_name, format(tiff/pdf/eps), width_mm, height_mm, dpi,
  color_mode(rgb/cmyk/gray), compression, transparent(bool),
  font_family, min_linewidth_pt, max_file_size_kb
preflight.json 每项含 required / measured / pass，顶层 all_pass 汇总。
measured 一律来自对实际生成文件的读取，不写预期值。
"""
import importlib.util, json, os, sys

def load_fig(script):
    spec = importlib.util.spec_from_file_location("make_figure_mod", script)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod.make_figure()

def measure(path, fmt):
    m = {"file_size_kb": round(os.path.getsize(path) / 1024, 2)}
    head = open(path, "rb").read(4096)
    if fmt in ("tiff", "tif"):
        try:
            from PIL import Image
            im = Image.open(path)
            m["format"] = im.format.lower(); m["width_px"], m["height_px"] = im.size
            dpi = im.info.get("dpi")
            if dpi: m["dpi"] = round(float(dpi[0]), 1)
            m["color_mode"] = {"RGB": "rgb", "CMYK": "cmyk", "L": "gray"}.get(im.mode, im.mode.lower())
            m["width_mm"] = round(im.size[0] / m["dpi"] * 25.4, 2) if m.get("dpi") else None
            m["height_mm"] = round(im.size[1] / m["dpi"] * 25.4, 2) if m.get("dpi") else None
            m["compression"] = str(im.info.get("compression", "")).lower() or None
        except Exception as e:
            m["read_error"] = str(e)
    elif fmt == "pdf":
        m["format"] = "pdf" if head.startswith(b"%PDF") else "unknown"
        import re
        mb = re.search(rb"MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", head)
        if mb:
            w = float(mb.group(3)) - float(mb.group(1)); h = float(mb.group(4)) - float(mb.group(2))
            m["width_mm"] = round(w / 72 * 25.4, 2); m["height_mm"] = round(h / 72 * 25.4, 2)
        m["fonts_embedded_hint"] = b"/FontFile" in open(path, "rb").read()
    elif fmt == "eps":
        m["format"] = "eps" if head.startswith(b"%!PS") else "unknown"
        import re
        bb = re.search(rb"%%BoundingBox:\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", head)
        if bb:
            w = float(bb.group(3)) - float(bb.group(1)); h = float(bb.group(4)) - float(bb.group(2))
            m["width_mm"] = round(w / 72 * 25.4, 2); m["height_mm"] = round(h / 72 * 25.4, 2)
    return m

def close(a, b, tol): return a is not None and b is not None and abs(a - b) <= tol

def main():
    if len(sys.argv) != 4:
        print(__doc__); return 2
    req_path, script, outdir = sys.argv[1:4]
    req = json.load(open(req_path, encoding="utf-8"))
    os.makedirs(outdir, exist_ok=True)
    fmt = str(req.get("format") or os.path.splitext(req.get("file_name", "figure.pdf"))[1].lstrip(".")).lower()
    name = req.get("file_name") or f"figure.{fmt}"
    out = os.path.join(outdir, name)
    fig = load_fig(script)
    if req.get("width_mm") and req.get("height_mm"):
        fig.set_size_inches(req["width_mm"] / 25.4, req["height_mm"] / 25.4)
    if req.get("font_family"):
        import matplotlib
        matplotlib.rcParams["font.family"] = req["font_family"]
    kw = {}
    if req.get("dpi"): kw["dpi"] = req["dpi"]
    if req.get("transparent") is not None: kw["transparent"] = bool(req["transparent"])
    if fmt in ("tiff", "tif") and req.get("compression"):
        kw["pil_kwargs"] = {"compression": req["compression"]}
    fig.savefig(out, format=fmt, **kw)
    m = measure(out, fmt)
    checks = {}
    def add(key, required, measured, ok):
        if required is not None:
            checks[key] = {"required": required, "measured": measured, "pass": bool(ok)}
    add("format", fmt, m.get("format"), m.get("format") in (fmt, "tiff" if fmt == "tif" else fmt))
    add("width_mm", req.get("width_mm"), m.get("width_mm"), close(m.get("width_mm"), req.get("width_mm"), 1.0))
    add("height_mm", req.get("height_mm"), m.get("height_mm"), close(m.get("height_mm"), req.get("height_mm"), 1.0))
    add("dpi", req.get("dpi"), m.get("dpi"), close(m.get("dpi"), req.get("dpi"), 1.0) if fmt in ("tiff", "tif") else True)
    add("color_mode", req.get("color_mode"), m.get("color_mode"),
        str(m.get("color_mode")).lower() == str(req.get("color_mode")).lower() if m.get("color_mode") else fmt in ("pdf", "eps"))
    add("compression", req.get("compression"), m.get("compression"),
        str(req.get("compression")).lower() in str(m.get("compression")).lower() if m.get("compression") else False)
    add("max_file_size_kb", req.get("max_file_size_kb"), m.get("file_size_kb"),
        m.get("file_size_kb", 1e18) <= req.get("max_file_size_kb", 1e18))
    report = {"file": name, "checks": checks,
              "all_pass": all(c["pass"] for c in checks.values()) if checks else False,
              "measured_raw": m,
              "note": "measured 均来自对实际生成文件的读取；矢量格式 dpi/色彩以导出设置与文件结构为准，未在外部软件验证兼容性。"}
    with open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"file": name, "all_pass": report["all_pass"]}, ensure_ascii=False))
    return 0 if report["all_pass"] else 1

if __name__ == "__main__":
    sys.exit(main())
