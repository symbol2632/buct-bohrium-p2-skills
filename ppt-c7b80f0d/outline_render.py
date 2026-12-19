# -*- coding: utf-8 -*-
"""
outline_render：导出的 pptx → PDF + PNG 渲染预览（v5 新增，补齐"检查导出渲染"断点）
用法:
  python -X utf8 outline_render.py final.pptx --out-dir 渲染
行为:
  - 通过 PowerShell 子进程调用 PowerPoint COM 导出 PDF（格式 32）与逐页 PNG（格式 18）；
  - 写 渲染记录.txt（时间、页数、产物清单、页数核对结果）；
  - PDF/PNG 为运行时二进制，不进提交包；渲染记录.txt 为文本，可进提交包并回填 result.json
    （paper_to_outline.py --preview-record 渲染/渲染记录.txt）。
  - 无 PowerPoint COM 环境（Linux/未装 Office）→ 退出码 2 并提示改用平台 office-renderer，不伪造渲染记录。
依赖: Windows + PowerPoint（本机验证可用）；不依赖 pywin32（走 PowerShell COM）。
"""
import argparse, glob, os, subprocess, sys

PS_TEMPLATE = (
    "$pp = New-Object -ComObject PowerPoint.Application; "
    "$pres = $pp.Presentations.Open('{src}', $true, $false, $false); "
    "$pres.SaveAs('{pdf}', 32); "
    "$pres.SaveAs('{pngdir}', 18); "
    "$n = $pres.Slides.Count; "
    "$pres.Close(); $pp.Quit(); Write-Output $n"
)


def main():
    ap = argparse.ArgumentParser(description="pptx → PDF/PNG 渲染预览 + 渲染记录")
    ap.add_argument("pptx")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    if not os.path.exists(a.pptx):
        print(f"错误：找不到 {a.pptx}")
        sys.exit(1)
    os.makedirs(a.out_dir, exist_ok=True)
    src = os.path.abspath(a.pptx)
    pdf = os.path.join(os.path.abspath(a.out_dir), "final.pdf")
    pngdir = os.path.join(os.path.abspath(a.out_dir), "png")
    os.makedirs(pngdir, exist_ok=True)
    cmd = PS_TEMPLATE.format(src=src.replace("'", "''"), pdf=pdf.replace("'", "''"),
                             pngdir=pngdir.replace("'", "''"))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                           capture_output=True, text=True, timeout=180)
    except FileNotFoundError:
        print("错误：找不到 powershell（非 Windows 环境？）——改用平台 office-renderer 渲染")
        sys.exit(2)
    if r.returncode != 0 or not r.stdout.strip():
        print(f"错误：PowerPoint COM 渲染失败（exit={r.returncode}）")
        if r.stderr.strip():
            print(r.stderr.strip()[:400])
        print("无 PowerPoint 环境（如 Linux）时请改用平台 office-renderer，不伪造渲染记录")
        sys.exit(2)
    try:
        pages = int(r.stdout.strip().splitlines()[-1])
    except ValueError:
        pages = -1
    pdfs = glob.glob(os.path.join(a.out_dir, "*.pdf"))
    # PNG 页数只按顶层一张/页计（PowerPoint COM 格式 18 每页一图）；不再递归 glob（会把顶层文件重复计数，首跑 8 页算成 16）
    pngs = sorted(glob.glob(os.path.join(pngdir, "*.png")))
    if not pngs:  # 部分版本按子文件夹落盘
        pngs = sorted(glob.glob(os.path.join(pngdir, "*", "*.png")))
    pdf_ok = bool(pdfs) and os.path.getsize(pdfs[0]) > 0
    ok = pages > 0 and pdf_ok and len(pngs) == pages
    import datetime
    rec = [
        "== 渲染记录 ==",
        f"时间: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"源文件: {os.path.basename(src)}",
        f"COM 返回页数: {pages}",
        f"PDF: {'OK ' + str(os.path.getsize(pdfs[0])) + ' bytes' if pdf_ok else '缺失 ✘'}",
        f"PNG: {len(pngs)} 张 → {os.path.relpath(pngdir, os.path.abspath(a.out_dir)).replace(os.sep, '/')}/",
        f"页数核对: {'一致 ✔' if ok else '不一致 ✘'}",
        "",
        "说明：渲染引擎为本机 PowerPoint COM；字体替换需打开 PDF 人工复核（本机渲染与打开方一致则无替换）。",
    ]
    rec_path = os.path.join(a.out_dir, "渲染记录.txt")
    with open(rec_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rec) + "\n")
    print("\n".join(rec))
    print(f"渲染记录 → {rec_path}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
