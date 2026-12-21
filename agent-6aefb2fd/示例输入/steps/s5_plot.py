# -*- coding: utf-8 -*-
"""演示步骤5（v2 新增）：CSV 数值列 → SVG 折线图（纯标准库，SVG 为文本产物，幂等不含时间戳）。
用法: python s5_plot.py <table.csv> <out.svg>
约定：取第一个数值列按行序画折线（横轴为行号），首尾点标注数值；有效点 <2 报错。
"""
import csv, sys

def main(src, dst):
    rows = list(csv.DictReader(open(src, encoding="utf-8-sig")))
    if not rows:
        sys.exit("错误：输入 CSV 为空表，无法画图")
    num_col = None
    vals = None
    for c in rows[0].keys():
        try:
            vals = [float(r[c]) for r in rows]
            num_col = c
            break
        except (ValueError, TypeError):
            continue
    if num_col is None or len(vals) < 2:
        sys.exit("错误：找不到含 ≥2 个数值的列，无法画趋势折线")
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    W, H, PAD = 640, 320, 40
    px = lambda i: PAD + i * (W - 2 * PAD) / max(len(vals) - 1, 1)
    py = lambda v: H - PAD - (v - lo) * (H - 2 * PAD) / span
    pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(vals))
    dots = " ".join(f'<circle cx="{px(i):.1f}" cy="{py(v):.1f}" r="3" fill="#26c"/>' for i, v in enumerate(vals))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif">'
           f'<rect width="{W}" height="{H}" fill="#fff"/>'
           f'<text x="{W/2}" y="20" text-anchor="middle" font-size="14">numeric column "{num_col}" (SVG 演示图，幂等生成)</text>'
           f'<line x1="{PAD}" y1="{H-PAD}" x2="{W-PAD}" y2="{H-PAD}" stroke="#333"/>'
           f'<line x1="{PAD}" y1="{PAD}" x2="{PAD}" y2="{H-PAD}" stroke="#333"/>'
           f'<text x="{W-PAD}" y="{H-PAD+14}" text-anchor="end" font-size="11">row index</text>'
           f'<text x="{PAD-6}" y="{PAD+4}" text-anchor="end" font-size="11">{hi:.2f}</text>'
           f'<text x="{PAD-6}" y="{H-PAD+4}" text-anchor="end" font-size="11">{lo:.2f}</text>'
           f'<polyline points="{pts}" fill="none" stroke="#26c" stroke-width="2"/>' + dots + "</svg>")
    with open(dst, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"SVG 折线图 → {dst}（数值列 {num_col}，{len(vals)} 点，范围 {lo:.2f}…{hi:.2f}）")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
