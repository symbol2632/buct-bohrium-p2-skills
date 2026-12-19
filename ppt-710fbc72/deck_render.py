# -*- coding: utf-8 -*-
"""
deck_render：pptx → PDF + PNG 渲染与记录（v5 新增，brief 横切关注点"导出渲染"）
用法:
  python -X utf8 deck_render.py slides.pptx --out-dir 渲染目录
Windows + 已装 PowerPoint：用 PowerPoint COM 导出 PDF（ppSaveAsPDF=32）与 PNG（ppSaveAsPNG=18），
写 渲染记录.txt：页数、PDF/PNG 文件、逐页 PNG 计数核对（brief"导出环节的字体替换、图片丢失、备注错位都应被记录"——
本机渲染时图片丢失/塌版可由 PNG 页数与文件大小异常初步发现；字体替换需打开方核对，如实标注局限）。
非 Windows / 无 PowerPoint：exit=2，提示改用平台 office-renderer，不伪造渲染记录。
"""
import argparse, os, subprocess, sys


def render(path, outdir):
    ap = os.path.abspath(path)
    if not os.path.exists(ap):
        print(f"错误：找不到 {path}")
        sys.exit(1)
    os.makedirs(outdir, exist_ok=True)
    pdf = os.path.join(os.path.abspath(outdir), os.path.splitext(os.path.basename(ap))[0] + ".pdf")
    png_dir = os.path.join(os.path.abspath(outdir), "png")
    ps = f"""
$ErrorActionPreference = 'Stop'
try {{
  $pp = New-Object -ComObject PowerPoint.Application
}} catch {{
  Write-Output 'NO_COM'
  exit 2
}}
try {{
  $pres = $pp.Presentations.Open('{ap}', $true, $false, $false)
  $n = $pres.Slides.Count
  Write-Output ("PAGES=" + $n)
  $pres.SaveAs('{pdf}', 32)
  $pres.SaveAs('{png_dir}', 18)
  $pres.Close()
}} finally {{
  $pp.Quit()
}}
"""
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    out = res.stdout or ""
    if "NO_COM" in out or res.returncode != 0:
        print("本机无可用 PowerPoint COM（或渲染失败）：不伪造渲染记录；请在平台用 office-renderer 渲染 PDF/PNG 并回填渲染记录。")
        print(f"（stderr 摘要：{(res.stderr or '')[:200]}）")
        sys.exit(2)
    pages = next((int(l.split("=")[1]) for l in out.splitlines() if l.startswith("PAGES=")), None)
    pngs = sorted(f for f in os.listdir(png_dir) if f.lower().endswith(".png")) if os.path.isdir(png_dir) else []
    pdf_ok = os.path.exists(pdf)
    lines = ["== 渲染记录（deck_render.py，PowerPoint COM）==",
             f"源 pptx: {os.path.basename(ap)}（{pages} 页）",
             f"PDF: {os.path.basename(pdf)} {'✔ ' + str(round(os.path.getsize(pdf) / 1024)) + ' KB' if pdf_ok else '✘ 未生成'}",
             f"PNG: {len(pngs)} 张（页数核对：{'一致 ✔' if len(pngs) == pages else '✘ 与页数不一致，可能导出异常'}）",
             "局限：字体替换需打开 PDF 逐页核对（渲染引擎本机为 PowerPoint，与打开方一致则无替换）；图片丢失/塌版可通过 PNG 页数与逐页大小异常初查；备注错位需在 PowerPoint 备注视图核对。"]
    rep = os.path.join(outdir, "渲染记录.txt")
    open(rep, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n渲染记录 → {rep}")
    return 0 if (pdf_ok and len(pngs) == pages) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="pptx → PDF+PNG 渲染（PowerPoint COM）")
    ap.add_argument("pptx")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    sys.exit(render(a.pptx, a.out_dir))
