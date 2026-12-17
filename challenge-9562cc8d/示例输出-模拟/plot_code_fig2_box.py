# -*- coding: utf-8 -*-
# 自动生成 by make_plot_spec.py（style=joule, kind=box）。运行前 pip install matplotlib
# 用法：python plot_code_fig2_box.py   → 在同目录输出 PNG 与 PDF
import csv, os, sqlite3, statistics, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

_DATA_REL = 'iris_like.csv'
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

XCOL, YCOL = 'species', 'sepal_length_cm'
groups = {}
for r in rows:
    y = _f(r.get(YCOL))
    if y is None:
        continue
    groups.setdefault(str(r.get(XCOL)).strip(), []).append(y)
labels = list(groups.keys())
data = list(groups.values())
rot = len(labels) > 6 or any(len(str(l)) > 8 for l in labels)
try:
    boxes = ax.boxplot(data, tick_labels=labels, showmeans=True, patch_artist=True)
except TypeError:
    boxes = ax.boxplot(data, labels=labels, showmeans=True, patch_artist=True)
for b, c in zip(boxes['boxes'], [PALETTE[i % len(PALETTE)] for i in range(len(boxes['boxes']))]):
    b.set_facecolor(c); b.set_alpha(0.6)
if rot:
    plt.setp(ax.get_xticklabels(), rotation=30, ha='right')
ax.set_ylabel('sepal_length_cm')

ax.tick_params(direction='in', top=True, right=True)
ax.text(0.02, 0.98, '(b)', transform=ax.transAxes, va='top', fontweight='bold')
fig.tight_layout()
fig.savefig('plot_code_fig2_box.png', dpi=300)
fig.savefig('plot_code_fig2_box.pdf')
print('saved:', 'plot_code_fig2_box.png', 'plot_code_fig2_box.pdf')
