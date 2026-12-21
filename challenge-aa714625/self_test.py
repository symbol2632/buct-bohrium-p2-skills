#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自测：模拟隐藏案例变体（含异常输入），验证 export_artwork.py 行为，并独立复核 preflight 数值。

运行：python -X utf8 self_test.py
在当前目录生成临时变体与临时输出（相对路径），跑完自动清理。
- "ok" 变体：期望 exit 0、all_pass=true，且 preflight 的 measured 与本文件独立读取
  （PIL 读 TIFF 标签、pymupdf 读 PDF 结构、字节解析 EPS）的结果一致；
- "exit2" 变体：期望友好中文报错并以退出码 2 退出，且不产图文件。
每个变体打印 PASS/FAIL，退出码 = 失败数。
"""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(HERE, "_selftest_tmp")
PT_PER_MM = 72 / 25.4

BASE = {
    "journal": "SelfTest Journal",
    "width_mm": 89,
    "max_height_mm": 240,
    "dpi": 300,
    "color_mode": None,
    "compression": None,
    "transparency_allowed": False,
    "fonts": None,
    "min_line_width_pt": None,
    "max_file_size_mb": 20,
}

# (名称, 覆盖字段, 预期行为, 作图脚本, 环境变量)
VARIANTS = [
    ("V1 PDF outline 转曲",
     {"file_name": "FigV1.pdf", "format": "PDF", "fonts": "outline", "min_line_width_pt": 0.4},
     "ok", "fig_example.py", {}),
    ("V2 TIFF Grayscale 1200dpi 无压缩",
     {"file_name": "FigV2.tif", "format": "TIFF", "dpi": 1200, "color_mode": "Grayscale",
      "compression": None, "max_height_mm": 90, "max_file_size_mb": 20},
     "ok", "fig_example.py", {}),
    ("V3 EPS 半透明元素 允许透明",
     {"file_name": "FigV3.eps", "format": "EPS", "transparency_allowed": True,
      "fonts": "embed", "min_line_width_pt": 0.3},
     "ok", "fig_example.py", {}),
    ("H1 TIFF RGB LZW 半透明禁",
     {"file_name": "FigH1.tif", "format": "TIFF", "color_mode": "RGB", "compression": "LZW"},
     "ok", "fig_hidden_cases.py", {}),
    ("H2 TIFF CMYK LZW",
     {"file_name": "FigH2.tif", "format": "TIFF", "color_mode": "CMYK", "compression": "LZW"},
     "ok", "fig_hidden_cases.py", {}),
    ("H3 TIFF Grayscale 无压缩",
     {"file_name": "FigH3.tif", "format": "TIFF", "color_mode": "Gray", "compression": None},
     "ok", "fig_hidden_cases.py", {}),
    ("H4 PDF embed 透明禁 位图 600dpi",
     {"file_name": "FigH4.pdf", "format": "PDF", "fonts": "embed", "dpi": 600,
      "min_line_width_pt": 0.5},
     "ok", "fig_hidden_cases.py", {}),
    ("H5 PDF outline 透明禁",
     {"file_name": "FigH5.pdf", "format": "PDF", "fonts": "outline", "dpi": 300,
      "min_line_width_pt": 1.0},
     "ok", "fig_hidden_cases.py", {}),
    ("H6 PDF embed 允许透明",
     {"file_name": "FigH6.pdf", "format": "PDF", "fonts": "embed", "transparency_allowed": True},
     "ok", "fig_hidden_cases.py", {}),
    ("H7 EPS outline",
     {"file_name": "FigH7.eps", "format": "EPS", "fonts": "outline", "min_line_width_pt": 0.5},
     "ok", "fig_hidden_cases.py", {}),
    ("H8 EPS embed 位图 400dpi",
     {"file_name": "FigH8.eps", "format": "EPS", "fonts": "embed", "dpi": 400,
      "min_line_width_pt": 0.5},
     "ok", "fig_hidden_cases.py", {}),
    ("H9 超高图 PDF 高度封顶",
     {"file_name": "FigH9.pdf", "format": "PDF", "fonts": "embed", "width_mm": 60,
      "max_height_mm": 90, "min_line_width_pt": 0.5},
     "ok", "fig_hidden_cases.py", {"HIDDEN_CASE": "tall"}),
    ("V4 异常: 不支持的格式 PNG",
     {"file_name": "FigV4.png", "format": "PNG"}, "exit2", "fig_example.py", {}),
    ("V5 异常: 缺少 file_name",
     {"format": "PDF"}, "exit2", "fig_example.py", {}),
    ("V6 异常: file_name 与 format 不一致",
     {"file_name": "FigV6.png", "format": "PDF", "fonts": "embed"}, "exit2", "fig_example.py", {}),
    ("V7 异常: 作图脚本没有 make_figure",
     {"file_name": "FigV7.pdf", "format": "PDF"}, "exit2", "_no_make_figure.py", {}),
]


def _close(a, b, tol):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def verify_independent(fmt, path, req, rep):
    """独立读取输出文件，与 preflight 的 measured 逐项对照；返回不一致说明列表。"""
    bad = []
    ck = rep["checks"]
    if fmt == "TIFF":
        from PIL import Image
        im = Image.open(path)
        want_mode = {"RGB": ("RGB",), "CMYK": ("CMYK",), "Gray": ("L", "LA"),
                     "Grayscale": ("L", "LA")}.get(req.get("color_mode") or "RGB")
        if im.mode not in want_mode:
            bad.append("TIFF mode=%s，期望 %s" % (im.mode, want_mode))
        if not _close(im.info.get("dpi", (None,))[0], req["dpi"], 1):
            bad.append("TIFF dpi 标签 %s ≠ %s" % (im.info.get("dpi"), req["dpi"]))
        w_mm = im.size[0] / float(im.info["dpi"][0]) * 25.4
        if not _close(w_mm, ck["width_mm"]["measured"], 0.3):
            bad.append("TIFF 宽度 %.2fmm ≠ preflight %s" % (w_mm, ck["width_mm"]["measured"]))
        if req.get("compression") == "LZW" and im.tag_v2.get(259) != 5:
            bad.append("TIFF 压缩标签 %s，期望 5(LZW)" % im.tag_v2.get(259))
        if not req.get("transparency_allowed", False) and im.mode in ("RGBA", "LA", "PA"):
            bad.append("TIFF 仍带 Alpha 通道：%s" % im.mode)
    elif fmt == "PDF":
        import pymupdf
        doc = pymupdf.open(path)
        page = doc[0]
        w_mm = page.rect.width / PT_PER_MM
        if not _close(w_mm, ck["width_mm"]["measured"], 0.3):
            bad.append("PDF 页宽 %.2fmm ≠ preflight %s" % (w_mm, ck["width_mm"]["measured"]))
        fonts = page.get_fonts()
        text = page.get_text()
        if req.get("fonts") == "outline":
            if fonts or text.strip():
                bad.append("outline 仍有字体 %s / 可提取文字 %d 字" % (fonts, len(text)))
        elif req.get("fonts") == "embed":
            if any(f[2] == "Type3" for f in fonts):
                bad.append("embed 仍含 Type3 字体")
            if not text.strip():
                bad.append("embed 无可提取文字")
        raw = open(path, "rb").read()
        if not req.get("transparency_allowed", False):
            if b"/SMask" in raw or re.search(rb"/ca (0\.\d+)", raw) or re.search(rb"/CA (0\.\d+)", raw):
                bad.append("透明禁仍含 SMask/ca/CA")
        if ck.get("dpi"):
            infos = page.get_image_info(xrefs=False)
            dpis = []
            for i in infos:
                bb = i["bbox"]
                w_pt = max(1e-6, bb[2] - bb[0])
                dpis.append(i["width"] / (w_pt / 72.0))
            if dpis and min(dpis) < req["dpi"] - 0.5:
                bad.append("PDF 内嵌位图最低 dpi %.1f < %s" % (min(dpis), req["dpi"]))
            if dpis and not _close(min(dpis), ck["dpi"]["measured"], 1.0):
                bad.append("PDF 位图 dpi 实测 %.1f ≠ preflight %s" % (min(dpis), ck["dpi"]["measured"]))
    else:
        raw = open(path, "rb").read()
        hb = re.search(rb"%%HiResBoundingBox:[ \t]*([\d.]+)[ \t]+([\d.]+)[ \t]+([\d.]+)[ \t]+([\d.]+)", raw)
        w_mm = (float(hb.group(3)) - float(hb.group(1))) / PT_PER_MM
        if not _close(w_mm, ck["width_mm"]["measured"], 0.3):
            bad.append("EPS 宽度 %.2fmm ≠ preflight %s" % (w_mm, ck["width_mm"]["measured"]))
        lws = [float(x) for x in re.findall(rb"([\d.]+)\s+setlinewidth", raw) if float(x) > 0]
        if lws and not _close(min(lws), ck["min_line_width_pt"]["measured"], 1e-3):
            bad.append("EPS 最小线宽 %.3f ≠ preflight %s" % (min(lws), ck["min_line_width_pt"]["measured"]))
        ft = set(re.findall(rb"/FontType\s+(\d+)", raw))
        show = len(re.findall(rb"\b(show|ashow|awidthshow|xshow|xyshow|kshow|cshow|glyphshow)\b", raw))
        if req.get("fonts") == "outline":
            if raw.count(b"findfont") or raw.count(b"%%BeginFont") or show:
                bad.append("outline 仍有字体/文字算子 findfont=%d show=%d" % (raw.count(b"findfont"), show))
        elif req.get("fonts") == "embed":
            if (b"3" in ft and b"TrueDict" not in raw) or b"42" not in ft:  # Type3 垫片（TrueDict 转发 Type42）不算真 Type3
                bad.append("embed 字体类型 %s，期望 Type42 且无 Type3" % ft)
    return bad


def run_case(name, override, expect, script, env):
    req = dict(BASE)
    req.update(override)
    tag = name.split()[0]
    req_path = os.path.join(TMP, "req_%s.json" % tag)
    out_dir = os.path.join(TMP, "out_%s" % tag)
    with open(req_path, "w", encoding="utf-8") as f:
        json.dump(req, f, ensure_ascii=False, indent=2)
    os.makedirs(out_dir, exist_ok=True)
    if script == "_no_make_figure.py":
        script = os.path.join(TMP, script)
        with open(script, "w", encoding="utf-8") as f:
            f.write("def other():\n    return None\n")
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "export_artwork.py", req_path, script, out_dir],
        capture_output=True, text=True, timeout=120, cwd=HERE,
        env=dict(os.environ, **env))
    ok = True
    detail = []
    if expect == "exit2":
        if proc.returncode != 2:
            ok = False
            detail.append("期望退出码 2，实际 %d" % proc.returncode)
        if proc.returncode == 2 and "[export_artwork]" not in proc.stderr:
            ok = False
            detail.append("缺少友好中文错误前缀")
        produced = [f for f in os.listdir(out_dir) if f != "preflight.json"]
        if produced:
            ok = False
            detail.append("异常输入仍产出了文件：%s" % produced)
    else:
        if proc.returncode != 0:
            ok = False
            detail.append("期望 exit 0，实际 %d；stderr=%s" % (proc.returncode, proc.stderr[-300:]))
        else:
            with open(os.path.join(out_dir, "preflight.json"), encoding="utf-8") as f:
                rep = json.load(f)
            if not rep.get("all_pass"):
                detail.append("all_pass=False，失败项：%s" % [k for k, v in rep["checks"].items() if not v["pass"]])
                ok = False
            target = os.path.join(out_dir, req["file_name"])
            if not (os.path.isfile(target) and os.path.getsize(target) > 0):
                ok = False
                detail.append("导出文件缺失或为空")
            else:
                try:
                    bad = verify_independent(req["format"], target, req, rep)
                    if bad:
                        ok = False
                        detail.append("独立复核不一致：" + "；".join(bad))
                except Exception as e:  # 复核本身出错也算失败
                    ok = False
                    detail.append("独立复核异常：%r" % e)
    return ok, detail


def main():
    if os.path.isdir(TMP):
        shutil.rmtree(TMP)
    os.makedirs(TMP)
    fails = 0
    for name, override, expect, script, env in VARIANTS:
        ok, detail = run_case(name, override, expect, script, env)
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                            ("  -> " + "；".join(detail)) if detail else ""))
        if not ok:
            fails += 1
    shutil.rmtree(TMP, ignore_errors=True)
    print("自测完成：%d 失败 / %d 变体" % (fails, len(VARIANTS)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
