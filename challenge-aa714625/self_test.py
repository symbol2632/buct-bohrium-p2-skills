#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自测：模拟隐藏案例变体（含异常输入），验证 export_artwork.py 行为。

运行：python -X utf8 self_test.py
在当前目录生成临时变体与临时输出（相对路径），跑完自动清理。
每个变体打印 PASS/FAIL，退出码 = 失败数。
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = os.path.join(HERE, "_selftest_tmp")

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
    "max_file_size_mb": 5,
}

VARIANTS = [
    # (名称, 要求覆盖字段, 预期行为: "ok"=all_pass / "exit2"=友好报错)
    ("V1 PDF outline 转曲",
     {"file_name": "FigV1.pdf", "format": "PDF", "fonts": "outline",
      "min_line_width_pt": 0.4}, "ok"),
    ("V2 TIFF Grayscale 1200dpi 无压缩",
     {"file_name": "FigV2.tif", "format": "TIFF", "dpi": 1200,
      "color_mode": "Grayscale", "compression": None,
      "max_height_mm": 90, "max_file_size_mb": 20}, "ok"),
    ("V3 EPS 高透明元素 允许透明",
     {"file_name": "FigV3.eps", "format": "EPS", "transparency_allowed": True,
      "fonts": "embed", "min_line_width_pt": 0.3}, "ok"),
    ("V4 异常: 不支持的格式 PNG",
     {"file_name": "FigV4.png", "format": "PNG"}, "exit2"),
    ("V5 异常: 缺少 file_name",
     {"format": "PDF"}, "exit2"),
    ("V6 异常: file_name 与 format 不一致",
     {"file_name": "FigV6.png", "format": "PDF", "fonts": "embed"}, "exit2"),
]


def run_case(name, override, expect):
    req = dict(BASE)
    req.update(override)
    req_path = os.path.join(TMP, "req_%s.json" % name.split()[0])
    out_dir = os.path.join(TMP, "out_%s" % name.split()[0])
    with open(req_path, "w", encoding="utf-8") as f:
        json.dump(req, f, ensure_ascii=False, indent=2)
    os.makedirs(out_dir, exist_ok=True)
    fig_script = "fig_example.py"
    if "缺少" in name:
        fig_script = os.path.join(TMP, "no_make_figure.py")
        with open(fig_script, "w", encoding="utf-8") as f:
            f.write("def other():\n    return None\n")
    if "缺少" not in name and expect == "exit2" and "不支持" not in name:
        pass
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "export_artwork.py",
         req_path, fig_script, out_dir],
        capture_output=True, text=True, timeout=120, cwd=HERE)
    ok = True
    detail = []
    if expect == "exit2":
        if proc.returncode != 2:
            ok = False
            detail.append("期望退出码 2，实际 %d" % proc.returncode)
        if proc.returncode == 2 and "[export_artwork]" not in proc.stderr:
            ok = False
            detail.append("缺少友好中文错误前缀")
    else:
        if proc.returncode != 0:
            ok = False
            detail.append("期望 exit 0，实际 %d；stderr=%s"
                          % (proc.returncode, proc.stderr[-300:]))
        else:
            pf = os.path.join(out_dir, "preflight.json")
            with open(pf, encoding="utf-8") as f:
                rep = json.load(f)
            if not rep.get("all_pass"):
                bad = [k for k, v in rep["checks"].items() if not v["pass"]]
                ok = False
                detail.append("all_pass=False，失败项：%s" % bad)
            # 产物文件必须存在且非空
            target = os.path.join(out_dir, req["file_name"])
            if not (os.path.isfile(target) and os.path.getsize(target) > 0):
                ok = False
                detail.append("导出文件缺失或为空")
    return ok, detail


def main():
    if os.path.isdir(TMP):
        shutil.rmtree(TMP)
    os.makedirs(TMP)
    fails = 0
    for name, override, expect in VARIANTS:
        ok, detail = run_case(name, override, expect)
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                            ("  -> " + "；".join(detail)) if detail else ""))
        if not ok:
            fails += 1
    shutil.rmtree(TMP, ignore_errors=True)
    print("自测完成：%d 失败 / %d 变体" % (fails, len(VARIANTS)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
