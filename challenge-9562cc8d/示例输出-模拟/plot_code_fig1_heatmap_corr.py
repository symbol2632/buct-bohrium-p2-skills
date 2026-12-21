# -*- coding: utf-8 -*-
# 自动生成 by make_plot_spec.py（style=joule, kind=heatmap_corr）。运行前 pip install matplotlib
# 用法：python plot_code_fig1_heatmap_corr.py   → 在同目录输出 PNG 与 PDF
import csv, os, sqlite3, statistics, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

_DATA_REL = '../示例输入/concrete_like.csv'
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

import random
def perm_p(a, b, n_perm=2000, seed=20260621):
    if len(a) < 2 or len(b) < 2:
        return None
    rng = random.Random(seed)
    obs = abs(statistics.mean(a) - statistics.mean(b))
    pool = list(a) + list(b)
    n = len(a)
    cnt = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        if abs(statistics.mean(pool[:n]) - statistics.mean(pool[n:])) >= obs - 1e-12:
            cnt += 1
    return (cnt + 1) / (n_perm + 1)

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

PALETTE = ['#000000', '#E69F00', '#56B4E9', '#009E73', '#F0E442', '#0072B2', '#D55E00', '#CC79A7']
LINE_STYLES = ['-', '--', '-.', ':']
plt.rcParams.update({
    'font.sans-serif': ['Arial', 'SimHei', 'Microsoft YaHei', 'SimSun', 'DejaVu Sans'], 'font.family': 'sans-serif', 'font.size': 8,
    'axes.linewidth': 1.2, 'figure.dpi': 300,
    'axes.unicode_minus': False, 'pdf.fonttype': 42,
})
fig, ax = plt.subplots(figsize=(6.85, 4.3))

NUM_COLS = ['水泥_kg', '矿渣_kg', '水_kg', '减水剂_kg', '龄期_day', '抗压强度_MPa']
import math
def col_vals(c):
    return [v for r in rows if (v := _f(r.get(c))) is not None]
n = len(NUM_COLS)
M = [[0.0] * n for _ in range(n)]
def pearson(a, b):
    ma, mb = statistics.mean(a), statistics.mean(b)
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((y - mb) ** 2 for y in b))
    if sa == 0 or sb == 0:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)
cols_data = {c: col_vals(c) for c in NUM_COLS}
for i, ci in enumerate(NUM_COLS):
    for j, cj in enumerate(NUM_COLS):
        M[i][j] = 1.0 if i == j else pearson(cols_data[ci], cols_data[cj])
im = ax.imshow(M, cmap='RdBu_r', vmin=-1, vmax=1)
ax.set_xticks(range(n)); ax.set_xticklabels(NUM_COLS, rotation=45, ha='right')
ax.set_yticks(range(n)); ax.set_yticklabels(NUM_COLS)
for i in range(n):
    for j in range(n):
        ax.text(j, i, '%.2f' % M[i][j], ha='center', va='center',
                fontsize=6.5, color='white' if abs(M[i][j]) > 0.7 else 'black')
cb = fig.colorbar(im, ax=ax, shrink=0.8)
cb.set_label('Pearson 相关系数 r（色标固定 -1~1）')

ax.tick_params(direction='in', top=True, right=True)
ax.text(0.02, 0.98, '(a)', transform=ax.transAxes, va='top', fontweight='bold')
fig.tight_layout()
fig.savefig('plot_code_fig1_heatmap_corr.png', dpi=300)
fig.savefig('plot_code_fig1_heatmap_corr.pdf')
print('saved:', 'plot_code_fig1_heatmap_corr.png', 'plot_code_fig1_heatmap_corr.pdf')
