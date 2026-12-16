# -*- coding: utf-8 -*-
# 自动生成 by make_plot_spec.py（style=joule, kind=gcd）。运行前 pip install matplotlib
# 用法：python plot_code_fig3_gcd.py   → 在同目录输出 PNG 与 PDF
import csv, os, matplotlib
matplotlib.use('Agg')  # 无界面环境也能出图；需要弹窗预览时改为 TkAgg 并取消最后一行注释
import matplotlib.pyplot as plt

_DATA_REL = '../示例输入/fig3_gcd.csv'
_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = next((c for c in [os.path.join(_HERE, _DATA_REL),
    os.path.join(os.getcwd(), _DATA_REL),
    os.path.join(_HERE, os.path.basename(_DATA_REL)),
    os.path.join(os.getcwd(), os.path.basename(_DATA_REL))] if os.path.exists(c)),
    os.path.join(_HERE, _DATA_REL))
SERIES_COL = 'sample_id'
XCOL, YCOL = 'capacity_mAh_g', 'voltage_V'
SORT_BY_X = False
PALETTE = ['#222222', '#C0392B', '#2471A3', '#1E8449', '#B7950B', '#7D3C98', '#E67E22', '#16A085']
LINE_STYLES = ['-', '--', '-.', ':']

series = {}
with open(DATA_FILE, encoding='utf-8-sig') as f:
    for r in csv.DictReader(f):
        try:
            x, y = float(r[XCOL]), float(r[YCOL])
        except (TypeError, ValueError):
            continue
        series.setdefault((r.get(SERIES_COL) or 'series').strip(), []).append((x, y))
if SORT_BY_X:
    for sid in series:
        series[sid].sort()

plt.rcParams.update({
    'font.family': 'Arial', 'font.size': 8,
    'axes.linewidth': 1.2, 'figure.dpi': 300,
    'axes.unicode_minus': False, 'pdf.fonttype': 42,
})
fig, ax = plt.subplots(figsize=(6.85, 4.3))
for i, (sid, pts) in enumerate(series.items()):
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=PALETTE[i % len(PALETTE)],
            linestyle=LINE_STYLES[i % len(LINE_STYLES)],
            linewidth=1.2, label=sid)
ax.set_xlabel('Capacity (mAh g$^{-1}$)')
ax.set_ylabel('Voltage (V vs. Li/Li$^{+}$)')
ax.legend(frameon=False, fontsize=7)
ax.tick_params(direction='in', top=True, right=True)
ax.text(0.02, 0.98, '(c)', transform=ax.transAxes, va='top', fontweight='bold')  # 面板编号
fig.tight_layout()
fig.savefig('plot_code_fig3_gcd.png', dpi=300)
fig.savefig('plot_code_fig3_gcd.pdf')
print('saved:', 'plot_code_fig3_gcd.png', 'plot_code_fig3_gcd.pdf')
# plt.show()
