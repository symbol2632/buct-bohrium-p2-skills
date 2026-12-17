# -*- coding: utf-8 -*-
# 自动生成 by make_plot_spec.py（style=joule, kind=line）。运行前 pip install matplotlib
# 用法：python plot_code_fig3_line.py   → 在同目录输出 PNG 与 PDF
import csv, os, sqlite3, statistics, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

_DATA_REL = 'sales_monthly.csv'
_IS_DB = False
_TABLE = None
_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = next((c for c in [os.path.join(_HERE, _DATA_REL), os.path.join(os.getcwd(), _DATA_REL),
    os.path.join(_HERE, os.path.basename(_DATA_REL)), os.path.join(os.getcwd(), os.path.basename(_DATA_REL))] if os.path.exists(c)),
    os.path.join(_HERE, _DATA_REL))

def _f(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None

rows = []
if _IS_DB:
    con = sqlite3.connect(DATA_FILE)
    cur = con.execute('SELECT * FROM "' + _TABLE + '"')
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    con.close()
else:
    with open(DATA_FILE, encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))

PALETTE = ['#222222', '#C0392B', '#2471A3', '#1E8449', '#B7950B', '#7D3C98', '#E67E22', '#16A085']
LINE_STYLES = ['-', '--', '-.', ':']
plt.rcParams.update({
    'font.sans-serif': ['Arial', 'SimHei', 'Microsoft YaHei', 'SimSun', 'DejaVu Sans'], 'font.family': 'sans-serif', 'font.size': 8,
    'axes.linewidth': 1.2, 'figure.dpi': 300,
    'axes.unicode_minus': False, 'pdf.fonttype': 42,
})
fig, ax = plt.subplots(figsize=(6.85, 4.3))

XCOL, YCOL, SERIES_COL = '月份', '销售额_万元', None
IS_DT = True
from datetime import datetime
FMTS = ['%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d', '%Y/%m/%d', '%Y/%m/%d %H:%M', '%Y-%m', '%Y/%m']
def _dt(v):
    s = str(v).strip()
    for f in FMTS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    return None
pts = {}
for r in rows:
    x = _dt(r.get(XCOL)) if IS_DT else _f(r.get(XCOL))
    y = _f(r.get(YCOL))
    if x is None or y is None:
        continue
    sid = str(r.get(SERIES_COL)).strip() if r.get(SERIES_COL) not in (None, '') else 'series'
    pts.setdefault(sid, []).append((x, y))
for sid in pts:
    pts[sid].sort(key=lambda p: p[0])
for i, (sid, v) in enumerate(pts.items()):
    ax.plot([p[0] for p in v], [p[1] for p in v], color=PALETTE[i % len(PALETTE)],
            linestyle=LINE_STYLES[i % len(LINE_STYLES)], linewidth=1.2,
            label=sid)
if len(pts) > 1:
    ax.legend(frameon=False, fontsize=7)
if IS_DT:
    fig.autofmt_xdate()
ax.set_xlabel('月份')
ax.set_ylabel('销售额_万元')

ax.tick_params(direction='in', top=True, right=True)
ax.text(0.02, 0.98, '(c)', transform=ax.transAxes, va='top', fontweight='bold')
fig.tight_layout()
fig.savefig('plot_code_fig3_line.png', dpi=300)
fig.savefig('plot_code_fig3_line.pdf')
print('saved:', 'plot_code_fig3_line.png', 'plot_code_fig3_line.pdf')
