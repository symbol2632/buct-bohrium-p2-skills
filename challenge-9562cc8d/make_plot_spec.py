# -*- coding: utf-8 -*-
"""
出版级图表工坊 v4（科研数据可视化）：绘图规格 + 可运行 matplotlib 代码 + 带数据哈希的图注
  单图模式：   python make_plot_spec.py <数据.csv|.tsv|.db> [--style ...] [--out 目录]
  多图清单：   python make_plot_spec.py <figures.yaml 或目录> --out 目录
  图注校验：   python make_plot_spec.py <csv|yaml> --check captions.md
  实跑出图：   --render   契约输出：--case-id <ID> 写 result.json
v4 新增（对照 brief 方向1/2/3 与可靠体验维度）：
  - 通用图型选型引擎：按列画像（数值/分类/日期/缺失率）与分析目的自动推荐图型
    （histogram/box/scatter/bar/barh/line/heatmap_corr），给出推荐理由与不推荐原因；
    pie 默认拒绝（角度编码夸大差异）；--purpose 强制指定目的。
  - SQLite 数据库输入（.db/.sqlite）：sqlite3 列表选表，生成代码同用 sqlite3 读取。
  - 宽表/长表处理、含缺失列/字段混杂跳行计数、中文列名与字体回退链、日期时间轴。
  - bar/box 场景组内重复值自动算均值±标准差误差线并在图注写明含义。
  - 类别过多(>12)自动转横向条形+top-N；数量级跨 >3 个数量级提示对数轴（--log-y）。
  - 相关热图色标固定 -1~1 并逐格标注，散点附最小二乘趋势线。
保留 v3 电池分支：cycle 循环容量 / cv 循环伏安 / gcd 充放电（列名匹配时优先）。
纯标准库实现；生成的绘图代码需本地 matplotlib。示例数据均为模拟数据。
"""
import argparse, csv, hashlib, json, math, os, random, re, sqlite3, statistics, subprocess, sys

STYLES = {
    "nature": {"width_in": 3.5, "height_in": 2.6, "dpi": 300, "font": "Arial", "font_size": 7,
               "line_w": 1.0, "palette": ["#000000", "#E64B35", " #4DBBD5".strip(), "#00A087", "#3C5488", "#F39B7F", "#8491B4", "#91D1C5"],
               "note": "Nature 单栏：宽 89 mm",
               "source": "Nature 图件指南（单栏 89 mm / 双栏 183 mm，字号 5–7 pt）：https://www.nature.com/nature/for-authors/final-submission"},
    "joule":  {"width_in": 6.85, "height_in": 4.3, "dpi": 300, "font": "Arial", "font_size": 8,
               "line_w": 1.2, "palette": ["#222222", "#C0392B", "#2471A3", "#1E8449", "#B7950B", "#7D3C98", "#E67E22", "#16A085"],
               "note": "Cell Press 全宽：宽 174 mm",
               "source": "Cell Press 图件指南（单栏 8.5 cm / 1.5 栏 11.4 cm / 全宽 17.4 cm，Arial 6–8 pt）：https://www.cell.com/information-for-authors/figure-guidelines"},
    "thesis": {"width_in": 5.9, "height_in": 4.0, "dpi": 300, "font": "SimSun", "font_size": 10.5,
               "line_w": 1.5, "palette": ["#333333", "#C00000", "#1F4E79", "#548235", "#BF8F00", "#7030A0", "#2E75B6", "#C55A11"],
               "note": "中文学位论文：宋体，单图宽约 15 cm（示例值）",
               "source": "示例值，各校研究生院规范不同，使用前按本校学位论文格式要求核对"},
}
FONT_FALLBACK = ["SimHei", "Microsoft YaHei", "SimSun", "Arial", "DejaVu Sans"]
KINDS_BATTERY = {
    "cycle": {"x": "cycle", "y": "capacity_mAh_g", "xlabel": "Cycle number",
              "ylabel": r"Capacity (mAh g$^{-1}$)", "sort": True, "title_default": "不同电池的循环容量衰减曲线",
              "fig_type": "循环容量曲线"},
    "cv":    {"x": "voltage_V", "y": "current_mA", "xlabel": r"Voltage (V vs. Li/Li$^{+}$)",
              "ylabel": "Current (mA)", "sort": False, "title_default": "不同扫描速率下的循环伏安曲线",
              "fig_type": "循环伏安（CV）曲线"},
    "gcd":   {"x": "capacity_mAh_g", "y": "voltage_V", "xlabel": r"Capacity (mAh g$^{-1}$)",
              "ylabel": r"Voltage (V vs. Li/Li$^{+}$)", "sort": False, "title_default": "首圈充放电曲线",
              "fig_type": "充放电（GCD）曲线"},
}
SERIES_COLS = ["cell_id", "sample_id", "scan_rate", "series", "label", "cell", "group", "species", "category", "class", "type"]
LINE_STYLES = ["-", "--", "-.", ":"]
MIN_LUM_DIFF = 0.10
TOP_N_DEFAULT = 12          # 分类条数上限，超出转横向条形并取前 N
DECADE_WARN = 3             # 数值跨数量级提示阈值
DT_FORMATS = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%Y/%m/%d %H:%M", "%Y年%m月%d日", "%Y-%m", "%Y/%m"]
CHARTS = ["histogram", "box", "scatter", "bar", "barh", "line", "heatmap_corr", "grouped_bar"]
PURPOSES = ["distribution", "comparison", "correlation", "trend", "composition"]
# v5：色盲安全配色（Okabe-Ito），--colorblind 时替换定性色板（灰度检查照常运行）
OKABE_ITO = ["#000000", "#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7"]
SIG_SEED = 20260621         # 置换检验固定种子（可复现）
SIG_N_PERM = 2000           # 置换次数
CB_MODE = False             # 模块级开关，main() 里按 --colorblind 置位

def active_style(style):
    """v5：返回生效风格档；--colorblind 时替换为 Okabe-Ito 色板并在 note 注明。"""
    S = STYLES[style]
    if CB_MODE:
        S = dict(S)
        S["palette"] = OKABE_ITO
        S["note"] = S["note"] + "；色盲安全配色 Okabe-Ito（--colorblind）"
        S["source"] = S["source"] + "；Okabe-Ito: Okabe & Wong, Nature Methods 2008（色觉障碍安全色板）"
    return S

def perm_p(a, b, n_perm=SIG_N_PERM, seed=SIG_SEED):
    """v5：两均值差的双侧置换检验 p 值（纯标准库，固定种子可复现）；任一组 <2 个值返回 None。"""
    a = [x for x in a if x is not None]
    b = [x for x in b if x is not None]
    if len(a) < 2 or len(b) < 2:
        return None
    obs = abs(statistics.mean(a) - statistics.mean(b))
    rng = random.Random(seed)
    pool = list(a) + list(b)
    n = len(a)
    cnt = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        if abs(statistics.mean(pool[:n]) - statistics.mean(pool[n:])) >= obs - 1e-12:
            cnt += 1
    return (cnt + 1) / (n_perm + 1)

# ---------------- 基础工具 ----------------

def hex_lum(hx):
    hx = str(hx).lstrip("#")
    r, g, b = (int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def gray_check(style, n_series, palette=None):
    pal = (palette or active_style(style)["palette"])[:max(1, n_series)]
    lums = [hex_lum(c) for c in pal]
    diffs = [abs(a - b) for a, b in zip(lums, lums[1:])]
    mind = min(diffs) if diffs else 1.0
    return {"min_lum_diff": round(mind, 3),
            "warn": None if mind >= MIN_LUM_DIFF else
            f"相邻系列亮度差 {mind:.2f} < {MIN_LUM_DIFF}，灰度打印可能难分（绘图代码已轮换线型，仍建议核灰度稿）"}


def short_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:8]


def sniff_delim(path):
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        head = f.readline()
    counts = {",": head.count(","), "\t": head.count("\t"), ";": head.count(";")}
    return max(counts, key=counts.get) if max(counts.values()) > 0 else ","


def read_table(path):
    """CSV/TSV → 行字典列表；返回 rows, note。"""
    d = sniff_delim(path)
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        rows = list(csv.DictReader(f, delimiter=d))
    return rows, (f"分隔符 {d!r} 自动识别" if d != "," else "CSV")


def list_tables(db_path):
    con = sqlite3.connect(db_path)
    tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    con.close()
    return tabs


def read_sqlite(db_path, table=None):
    tabs = list_tables(db_path)
    if not tabs:
        sys.exit(f"错误：数据库 {os.path.basename(db_path)} 中没有用户表")
    t = table or tabs[0]
    if t not in tabs:
        sys.exit(f"错误：表 {t} 不存在；可用表：{tabs}")
    con = sqlite3.connect(db_path)
    cur = con.execute(f'SELECT * FROM "{t}"')
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    con.close()
    return rows, t, tabs


def parse_dt(v):
    s = str(v).strip()
    for fmt in DT_FORMATS:
        try:
            from datetime import datetime
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def profile_columns(rows, max_sample=200):
    """列画像：type=numeric/categorical/datetime、缺失数、唯一值、min/max、跨数量级。"""
    prof = {}
    cols = list(rows[0].keys()) if rows else []
    for c in cols:
        vals = [r.get(c) for r in rows[:max_sample]]
        nonempty = [str(v).strip() for v in vals if v is not None and str(v).strip() != ""]
        n_missing = sum(1 for v in vals if v is None or str(v).strip() == "")
        nums, dts, others = [], 0, 0
        for v in nonempty:
            try:
                nums.append(float(v))
            except ValueError:
                if parse_dt(v):
                    dts += 1
                else:
                    others += 1
        n = len(nonempty)
        if n and len(nums) / n >= 0.8:
            typ = "numeric"
        elif n and dts / n >= 0.8:
            typ = "datetime"
        else:
            typ = "categorical"
        p = {"type": typ, "n_missing": n_missing, "n_nonempty": n}
        if typ == "numeric":
            p["min"], p["max"] = min(nums), max(nums)
            span = (math.log10(max(abs(p["max"]), 1e-12)) - math.log10(max(abs(p["min"]), 1e-12))) if min(abs(p["min"]), abs(p["max"])) > 0 else 0
            p["decades"] = round(span, 1)
        elif typ == "categorical":
            p["n_unique"] = len(set(nonempty))
            p["top_values"] = list(dict.fromkeys(nonempty))[:5]
        prof[c] = p
    return prof


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


# ---------------- 图型选型 ----------------

def infer_purpose(prof, purpose_forced):
    if purpose_forced and purpose_forced != "auto":
        return purpose_forced
    num = [c for c, p in prof.items() if p["type"] == "numeric"]
    cat = [c for c, p in prof.items() if p["type"] == "categorical"]
    dt = [c for c, p in prof.items() if p["type"] == "datetime"]
    if dt and num:
        return "trend"
    if len(num) >= 3:
        return "correlation"
    if cat and len(num) >= 2:
        # 分类列 + ≥2 数值列：典型场景是按类分组的两变量关系（如校准曲线分批次、形态学分组散点）
        return "correlation"
    if cat and num:
        return "comparison"
    if len(num) == 2:
        return "correlation"
    return "distribution"


def choose_chart(prof, purpose, kind_forced):
    """返回 dict：selected/reason/rejected/purpose/wide。rejected 含不推荐理由（brief 方向1）。"""
    num = [c for c, p in prof.items() if p["type"] == "numeric"]
    cat = [c for c, p in prof.items() if p["type"] == "categorical"]
    dt = [c for c, p in prof.items() if p["type"] == "datetime"]
    rejected = []
    wide = len(num) >= 2 and not cat and not dt
    max_cat = max((prof[c].get("n_unique", 0) for c in cat), default=0)
    rejected.append({"chart": "pie", "reason": "饼图用角度编码数值，人眼对角度差异不敏感，类别≥3 时夸大或掩盖差异；构成比较改用带百分比标注的条形图"})

    if kind_forced and kind_forced != "auto":
        if kind_forced == "pie":
            sys.exit("错误：pie 不在本 Skill 推荐图型（角度编码夸大差异）；构成目的请用 bar+百分比标注，或改 --purpose composition")
        return {"selected": kind_forced, "reason": "用户/清单强制指定图型", "rejected": rejected,
                "purpose": purpose, "wide": wide}

    if purpose == "trend":
        sel = "line"
        reason = "存在日期/时间列 + 数值列：趋势随时间连续变化，折线沿时间轴连线最直观；散点不体现先后顺序"
        rejected.append({"chart": "bar", "reason": "并列柱把连续时间切成离散块，且点数多时柱体拥挤"})
        rejected.append({"chart": "heatmap_corr", "reason": "热图表达变量间相关，不表达随时间的变化"})
    elif purpose == "correlation":
        if wide and len(num) >= 3:
            sel = "heatmap_corr"
            reason = f"无分类列且有 {len(num)} 个数值列：相关矩阵热图一次呈现两两相关，色标固定 -1~1 并逐格标注，避免逐张散点翻看"
            rejected.append({"chart": "scatter", "reason": f"{len(num)} 个数值列两两组合有 {len(num)*(len(num)-1)//2} 张散点，翻看成本高；已选热图汇总，个别关系可再补散点"})
        else:
            sel = "scatter"
            reason = "两个数值列的相关/关系用散点最直观（位置编码，精度最高）；折线会暗示数据点间有连续顺序"
            rejected.append({"chart": "line", "reason": "两列均为无序观测值，连线暗示不存在的时序/顺序"})
    elif purpose == "comparison":
        if cat and num:
            sel = "bar"
            reason = "分类列 + 数值列：条形用长度编码比较，长度差异最易读取"
            rejected.append({"chart": "pie", "reason": "角度编码不适合类别间精确比较"})
            if max_cat > TOP_N_DEFAULT:
                sel = "barh"
                reason += f"；类别数 {max_cat} > {TOP_N_DEFAULT}，转横向条形（标签不再重叠）并默认取数值前 N"
        else:
            sel = "box"
            reason = "多列数值量纲/分布比较：箱线图同图并列各列中位数、四分位与离群点，优于逐列直方"
    elif purpose == "composition":
        sel = "bar"
        reason = "构成/占比用条形 + 百分比标注：长度可直接比较，饼图角度难判大小"
        rejected.append({"chart": "pie", "reason": "多类别时相邻扇区角度差异肉眼难辨，构成比较不可靠"})
    else:  # distribution
        if cat and num:
            sel = "box"
            reason = "分类组内的数值分布：箱线图给出中位数/四分位距/离群点，比逐组直方图省空间"
            rejected.append({"chart": "histogram", "reason": "每组一张直方图占用面板多，组间对齐困难"})
        elif wide and len(num) >= 2:
            sel = "box"
            reason = f"宽表 {len(num)} 个数值列：各列并列箱线图比较分布与离群点"
        else:
            sel = "histogram"
            reason = "单个数值列的分布形状（偏态/双峰/离群）用直方图最直观"
            rejected.append({"chart": "box", "reason": "单列分布细节（双峰等）箱线图看不出来"})
    return {"selected": sel, "reason": reason, "rejected": rejected, "purpose": purpose, "wide": wide}


# ---------------- 数据装载（主脚本侧） ----------------

def battery_kind(rows, kind_forced):
    cols = set(rows[0].keys()) if rows else set()
    if kind_forced in KINDS_BATTERY:
        return kind_forced
    if kind_forced not in (None, "auto"):
        return None  # 通用图型，走通用引擎
    for k in ("cv", "gcd", "cycle"):
        if KINDS_BATTERY[k]["x"] in cols and KINDS_BATTERY[k]["y"] in cols:
            return k
    return None


def numeric_cols_of(rows, exclude=(), sample=100):
    out = []
    for c in rows[0].keys() if rows else []:
        if c in exclude:
            continue
        ok = 0
        for r in rows[:sample]:
            try:
                float(str(r.get(c)).strip())
                ok += 1
            except (TypeError, ValueError):
                pass
        if ok >= max(1, len(rows[:sample]) // 2):
            out.append(c)
    return out


def pick_xy_series(rows, prof, series_col=None):
    """通用引擎数据列选择：返回 xcol,ycol,series_col,wide_cols,xy_note"""
    num = [c for c, p in prof.items() if p["type"] == "numeric"]
    cat = [c for c, p in prof.items() if p["type"] == "categorical"]
    dt = [c for c, p in prof.items() if p["type"] == "datetime"]
    note = ""
    if series_col is None:
        series_col = next((c for c in SERIES_COLS if c in prof), None)
        if series_col and prof[series_col]["type"] == "numeric" and prof[series_col].get("n_unique", 99) > 20:
            series_col = None  # 高基数数值列不当系列
    wide = not cat and not dt and len(num) >= 2
    if wide:
        note = "宽表（无分类/日期列，多个数值列）：按列并列处理"
        return None, None, None, num, note
    if dt and num:
        return dt[0], num[0], series_col, [], note or "日期时间列作 x 轴"
    if cat and num:
        return cat[0], num[0], series_col, [], note
    if len(num) >= 2:
        return num[0], num[1], series_col, [], note
    return (num[0] if num else None), None, series_col, [], note


def extract_pts(rows, xcol, ycol, series_col, wide_cols, dt_as_obj=False):
    """通用取数：返回 series{sid:[(x,y)]}, skipped, wide_data{col:[vals]}"""
    series, skipped = {}, 0
    wide_data = {}
    if wide_cols:
        for c in wide_cols:
            vals = []
            for r in rows:
                try:
                    vals.append(float(str(r.get(c)).strip()))
                except (TypeError, ValueError):
                    skipped += 1
            wide_data[c] = vals
        return series, skipped, wide_data
    for r in rows:
        xr, yr = r.get(xcol), r.get(ycol)
        try:
            if dt_as_obj:
                x = parse_dt(xr)
                if x is None:
                    skipped += 1
                    continue
            else:
                x = float(str(xr).strip())
            y = float(str(yr).strip())
        except (TypeError, ValueError):
            skipped += 1
            continue
        sid = str(r.get(series_col)).strip() if series_col and r.get(series_col) not in (None, "") else "series"
        series.setdefault(sid, []).append((x, y))
    if not dt_as_obj:
        for sid in series:
            series[sid].sort()
    return series, skipped, wide_data


def bar_stats(rows, xcol, ycol, series_col, top_n):
    """类别聚合：每类 mean/sd/n；含系列列时返回分组结构。"""
    def agg(pairs):
        d = {}
        for x, y in pairs:
            d.setdefault(x, []).append(y)
        out = []
        for x, ys in d.items():
            m = statistics.mean(ys)
            sd = statistics.stdev(ys) if len(ys) >= 2 else 0.0
            out.append({"cat": x, "mean": m, "sd": sd, "n": len(ys)})
        out.sort(key=lambda e: -e["mean"])
        return out[:top_n] if top_n else out
    if series_col:
        groups = {}
        for r in rows:
            try:
                y = float(str(r.get(ycol)).strip())
            except (TypeError, ValueError):
                continue
            x = str(r.get(xcol)).strip()
            s = str(r.get(series_col)).strip() if r.get(series_col) not in (None, "") else "series"
            groups.setdefault(s, []).append((x, y))
        return {s: agg(v) for s, v in groups.items()}
    pairs = []
    for r in rows:
        try:
            pairs.append((str(r.get(xcol)).strip(), float(str(r.get(ycol)).strip())))
        except (TypeError, ValueError):
            continue
    return agg(pairs)


# ---------------- 电池分支（v3 保留） ----------------

def dq_check_battery(kind, series):
    flags = []
    for sid, pts in series.items():
        vals = [v for _, v in pts]
        xs = [x for x, _ in pts]
        if kind in ("cycle", "gcd") and any(v < 0 for v in vals):
            flags.append(f"{sid} 存在负值数据点")
        if kind == "gcd" and any(x < 0 for x in xs):
            flags.append(f"{sid} 存在负容量点")
        if len(set(pts)) < len(pts):
            flags.append(f"{sid} 存在完全重复的数据点")
        if len(pts) < 5:
            flags.append(f"{sid} 有效点仅 {len(pts)} 个（<5，统计结论可信度低）")
    return flags


def caption_stats_battery(kind, series):
    parts = []
    if kind == "cycle":
        for sid, pts in series.items():
            caps = [v for _, v in pts]
            ret = caps[-1] / caps[0] * 100
            parts.append(f"{sid}：{caps[0]:.1f}→{caps[-1]:.1f} mAh/g（保持率 {ret:.1f}%，有效点 {len(caps)}）")
    elif kind == "cv":
        for sid, pts in series.items():
            vmax = max(pts, key=lambda p: p[1])
            vmin = min(pts, key=lambda p: p[1])
            parts.append(f"{sid}：氧化峰 {vmax[0]:.2f} V、还原峰 {vmin[0]:.2f} V，ΔEp {abs(vmax[0] - vmin[0]):.2f} V（{len(pts)} 点）")
    else:
        for sid, pts in series.items():
            segs, start, direction = [], 0, None
            for i in range(1, len(pts)):
                d = pts[i][1] - pts[i - 1][1]
                di = "up" if d > 1e-9 else ("down" if d < -1e-9 else direction)
                if direction and di and di != direction:
                    segs.append((direction, pts[i - 1][0] - pts[start][0]))
                    start = i - 1
                if di:
                    direction = di
            segs.append((direction, pts[-1][0] - pts[start][0]))
            q_ch = sum(c for d, c in segs if d == "up")
            q_dis = sum(c for d, c in segs if d == "down")
            parts.append(f"{sid}：充电比容量 {q_ch:.1f}、放电比容量 {q_dis:.1f} mAh/g，电压窗口 {min(p[1] for p in pts):.2f}–{max(p[1] for p in pts):.2f} V（{len(pts)} 点）")
    return "；".join(parts)


def process_battery(csv_path, style, kind, fig_title, fig_id, outdir, series_col=None, panel=None, rows=None):
    if rows is None:
        rows, _ = read_table(csv_path)
    if not rows:
        sys.exit(f"错误：{csv_path} 没有数据行")
    if not series_col:
        series_col = next((c for c in SERIES_COLS if c in rows[0]), None)
    spec = dict(KINDS_BATTERY[kind])
    if spec["x"] not in rows[0] or spec["y"] not in rows[0]:
        num_cols = numeric_cols_of(rows, exclude=(series_col,))
        if len(num_cols) >= 2:
            print(f"提示: 列名不匹配 {kind} 图型，通用兜底用 {num_cols[0]} / {num_cols[1]} 作 x/y 轴")
            spec["x"], spec["y"] = num_cols[0], num_cols[1]
            spec["xlabel"], spec["ylabel"] = num_cols[0], num_cols[1]
    series, skipped = {}, 0
    for r in rows:
        try:
            x = float(str(r.get(spec["x"])).strip())
            y = float(str(r.get(spec["y"])).strip())
        except (TypeError, ValueError):
            skipped += 1
            continue
        sid = str(r.get(series_col)).strip() if series_col and r.get(series_col) not in (None, "") else "series"
        series.setdefault(sid, []).append((x, y))
    if spec["sort"]:
        for sid in series:
            series[sid].sort()
    if len(series) > 8:
        keep = sorted(series)[:8]
        print(f"提示: 图 {fig_id} 曲线数 {len(series)} > 8，只取前 8 条: {keep}")
        series = {k: series[k] for k in keep}
    title = fig_title or spec["title_default"]
    stats = caption_stats_battery(kind, series)
    if len(series) == 1 and "：" in stats:
        stats = stats.split("：", 1)[1]
    h = short_hash(csv_path)
    dq = dq_check_battery(kind, series)
    caption = f"图 {fig_id}. {title}。{stats}"
    if kind == "cycle":
        caption += "（保持率按各曲线首末点计算，未加误差线；如需均值±标准差请提供平行样分组数据）"
    if dq:
        caption += " ⚠数据质量提示：" + "；".join(dq)
    caption += f" [data:{h}]"
    gray = gray_check(style, len(series))
    S = active_style(style)
    chart_choice = {"selected": kind, "reason": f"列名匹配电池图型 {kind}（{spec['fig_type']}），按领域模板处理",
                    "rejected": [], "purpose": "trend", "wide": False}
    spec_json = {"fig_id": fig_id, "data_file": os.path.basename(csv_path), "data_sha256_8": h, "kind": kind,
                 "chart_choice": chart_choice, "series_col": series_col, "n_series": len(series),
                 "skipped_rows": skipped, "dq_flags": dq, "gray_check": gray,
                 "panel": f"({panel})" if panel else None,
                 "error_bars": "无（单条曲线，非平行样均值；统计值见图注文字）",
                 "style": style, "style_note": S["note"], "style_source": S["source"],
                 "width_in": S["width_in"], "height_in": S["height_in"], "dpi": S["dpi"], "font": S["font"],
                 "font_size": S["font_size"], "line_w": S["line_w"], "xlabel": spec["xlabel"], "ylabel": spec["ylabel"]}
    code = None
    stem = None
    if outdir:
        stem = f"plot_code_fig{fig_id}_{kind}"
        code = gen_battery_code(style, kind, series, series_col, rel_or_abs(csv_path, outdir), stem,
                                spec, panel=panel)
    if gray["warn"]:
        print(f"提示: 图 {fig_id} {gray['warn']}")
    return spec_json, caption, code, stem


def gen_battery_code(style, kind, series, series_col, data_rel, out_stem, spec, panel=None):
    S = active_style(style)
    fonts = ([S["font"]] + FONT_FALLBACK) if S["font"].startswith(("Sim", "MS")) else ([S["font"]] + FONT_FALLBACK)
    x, y, sl, srt = spec["x"], spec["y"], series_col, spec.get("sort", False)
    lines = [
        "# -*- coding: utf-8 -*-",
        f"# 自动生成 by make_plot_spec.py（style={style}, kind={kind}）。运行前 pip install matplotlib",
        "# 用法：python " + out_stem + ".py   → 在同目录输出 PNG 与 PDF",
        "import csv, os, matplotlib",
        "matplotlib.use('Agg')",
        "import matplotlib.pyplot as plt",
        "",
        f"_DATA_REL = {data_rel!r}",
        "_HERE = os.path.dirname(os.path.abspath(__file__))",
        "DATA_FILE = next((c for c in [os.path.join(_HERE, _DATA_REL), os.path.join(os.getcwd(), _DATA_REL),",
        "    os.path.join(_HERE, os.path.basename(_DATA_REL)), os.path.join(os.getcwd(), os.path.basename(_DATA_REL))] if os.path.exists(c)),",
        "    os.path.join(_HERE, _DATA_REL))",
        f"SERIES_COL = {sl!r}",
        f"XCOL, YCOL = {x!r}, {y!r}",
        f"SORT_BY_X = {bool(srt)}",
        f"PALETTE = {S['palette']!r}",
        f"LINE_STYLES = {LINE_STYLES!r}",
        "series = {}",
        "with open(DATA_FILE, encoding='utf-8-sig') as f:",
        "    for r in csv.DictReader(f):",
        "        try:",
        "            x, y = float(str(r[XCOL]).strip()), float(str(r[YCOL]).strip())",
        "        except (TypeError, ValueError):",
        "            continue",
        "        series.setdefault((r.get(SERIES_COL) or 'series').strip() if r.get(SERIES_COL) not in (None,'') else 'series', []).append((x, y))",
        "if SORT_BY_X:",
        "    for sid in series:",
        "        series[sid].sort()",
        "plt.rcParams.update({",
        f"    'font.sans-serif': {fonts!r}, 'font.family': 'sans-serif', 'font.size': {S['font_size']},",
        f"    'axes.linewidth': {S['line_w']}, 'figure.dpi': {S['dpi']},",
        "    'axes.unicode_minus': False, 'pdf.fonttype': 42,",
        "})",
        f"fig, ax = plt.subplots(figsize=({S['width_in']}, {S['height_in']}))",
        "for i, (sid, pts) in enumerate(series.items()):",
        "    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=PALETTE[i % len(PALETTE)],",
        "            linestyle=LINE_STYLES[i % len(LINE_STYLES)],",
        f"            linewidth={S['line_w']}, label=sid)",
        f"ax.set_xlabel({spec['xlabel']!r})",
        f"ax.set_ylabel({spec['ylabel']!r})",
        f"ax.legend(frameon=False, fontsize={S['font_size'] - 1})",
        "ax.tick_params(direction='in', top=True, right=True)",
    ]
    if panel:
        lines.append(f"ax.text(0.02, 0.98, '({panel})', transform=ax.transAxes, va='top', fontweight='bold')")
    lines += [
        "fig.tight_layout()",
        f"fig.savefig({(out_stem + '.png')!r}, dpi={S['dpi']})",
        f"fig.savefig({(out_stem + '.pdf')!r})",
        "print('saved:', " + repr(out_stem + ".png") + ", " + repr(out_stem + ".pdf") + ")",
    ]
    return "\n".join(lines)


# ---------------- 通用图型生成 ----------------

def rel_or_abs(path, base):
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:
        return os.path.basename(path)


def gen_general_code(style, chart, data_rel, data_name, is_db, table, meta, out_stem, panel=None,
                     log_y=False, top_n=TOP_N_DEFAULT):
    """生成可运行 matplotlib 代码（通用图型）。meta 为 load_general 的返回。"""
    S = active_style(style)
    fonts = [S["font"]] + [f for f in FONT_FALLBACK if f != S["font"]]
    num_cols = meta["num_cols"]
    cat_cols = meta["cat_cols"]
    dt_cols = meta["dt_cols"]
    series_col = meta["series_col"]
    xcol, ycol = meta["xcol"], meta["ycol"]
    prof_min = meta.get("decades", 0)

    load = [
        "# -*- coding: utf-8 -*-",
        f"# 自动生成 by make_plot_spec.py（style={style}, kind={chart}）。运行前 pip install matplotlib",
        "# 用法：python " + out_stem + ".py   → 在同目录输出 PNG 与 PDF",
        "import csv, os, sqlite3, statistics, sys",
        "import matplotlib",
        "matplotlib.use('Agg')",
        "import matplotlib.pyplot as plt",
        "",
        f"_DATA_REL = {data_rel!r}",
        "_IS_DB = " + ("True" if is_db else "False"),
        f"_TABLE = {table!r}",
        "_HERE = os.path.dirname(os.path.abspath(__file__))",
        "DATA_FILE = next((c for c in [os.path.join(_HERE, _DATA_REL), os.path.join(os.getcwd(), _DATA_REL),",
        "    os.path.join(_HERE, os.path.basename(_DATA_REL)), os.path.join(os.getcwd(), os.path.basename(_DATA_REL))] if os.path.exists(c)),",
        "    os.path.join(_HERE, _DATA_REL))",
        "",
        "def _f(v):",
        "    try:",
        "        return float(str(v).strip())",
        "    except (TypeError, ValueError):",
        "        return None",
        "",
        "import random",
        "def perm_p(a, b, n_perm=2000, seed=20260621):",
        "    if len(a) < 2 or len(b) < 2:",
        "        return None",
        "    rng = random.Random(seed)",
        "    obs = abs(statistics.mean(a) - statistics.mean(b))",
        "    pool = list(a) + list(b)",
        "    n = len(a)",
        "    cnt = 0",
        "    for _ in range(n_perm):",
        "        rng.shuffle(pool)",
        "        if abs(statistics.mean(pool[:n]) - statistics.mean(pool[n:])) >= obs - 1e-12:",
        "            cnt += 1",
        "    return (cnt + 1) / (n_perm + 1)",
        "",
        "rows = []",
        "if _IS_DB:",
        "    con = sqlite3.connect(DATA_FILE)",
        "    cur = con.execute('SELECT * FROM \"' + _TABLE + '\"')",
        "    cols = [d[0] for d in cur.description]",
        "    rows = [dict(zip(cols, r)) for r in cur.fetchall()]",
        "    con.close()",
        "else:",
        "    with open(DATA_FILE, encoding='utf-8-sig') as f:",
        "        rows = list(csv.DictReader(f))",
    ]

    def fmt(v):
        return repr(v)

    common_cfg = [
        f"PALETTE = {S['palette']!r}",
        f"LINE_STYLES = {LINE_STYLES!r}",
        "plt.rcParams.update({",
        f"    'font.sans-serif': {fonts!r}, 'font.family': 'sans-serif', 'font.size': {S['font_size']},",
        f"    'axes.linewidth': {S['line_w']}, 'figure.dpi': {S['dpi']},",
        "    'axes.unicode_minus': False, 'pdf.fonttype': 42,",
        "})",
        f"fig, ax = plt.subplots(figsize=({S['width_in']}, {S['height_in']}))",
    ]

    if chart == "histogram":
        cols = num_cols[:4] if meta["wide"] else [ycol or num_cols[0]]
        body = [
            f"NUM_COLS = {cols!r}   # 多列时叠加（≤4），透明度区分",
            f"alpha = {repr(0.55 if len(cols) > 1 else 1.0)}",
            "for i, c in enumerate(NUM_COLS):",
            "    vals = [v for r in rows if (v := _f(r.get(c))) is not None]",
            "    ax.hist(vals, bins='auto', color=PALETTE[i % len(PALETTE)], alpha=alpha,",
            "            edgecolor='white', linewidth=0.5, label=c if len(NUM_COLS) > 1 else None)",
            "if len(NUM_COLS) > 1:",
            "    ax.legend(frameon=False, fontsize=%d)" % (S["font_size"] - 1),
            f"ax.set_xlabel('数值')",
            "ax.set_ylabel('频数 Frequency')",
        ]
    elif chart == "box":
        if cat_cols and xcol in cat_cols:
            body = [
                f"XCOL, YCOL = {xcol!r}, {ycol!r}",
                "groups = {}",
                "for r in rows:",
                "    y = _f(r.get(YCOL))",
                "    if y is None:",
                "        continue",
                "    groups.setdefault(str(r.get(XCOL)).strip(), []).append(y)",
                "labels = list(groups.keys())",
                "data = list(groups.values())",
            ]
        else:
            body = [
                f"NUM_COLS = {num_cols!r}",
                "data = [[v for r in rows if (v := _f(r.get(c))) is not None] for c in NUM_COLS]",
                "labels = NUM_COLS",
            ]
        body += [
            "rot = len(labels) > 6 or any(len(str(l)) > 8 for l in labels)",
            "try:",
            "    boxes = ax.boxplot(data, tick_labels=labels, showmeans=True, patch_artist=True)",
            "except TypeError:",
            "    boxes = ax.boxplot(data, labels=labels, showmeans=True, patch_artist=True)",
            "for b, c in zip(boxes['boxes'], [PALETTE[i %% len(PALETTE)] for i in range(len(boxes['boxes']))]):",
            "    b.set_facecolor(c); b.set_alpha(0.6)",
            "if rot:",
            "    plt.setp(ax.get_xticklabels(), rotation=30, ha='right')",
            f"ax.set_ylabel({(ycol or '数值')!r})",
        ]
    elif chart == "scatter":
        body = [
            f"XCOL, YCOL, SERIES_COL = {xcol!r}, {ycol!r}, {series_col!r}",
            "pts = {}",
            "for r in rows:",
            "    x, y = _f(r.get(XCOL)), _f(r.get(YCOL))",
            "    if x is None or y is None:",
            "        continue",
            "    sid = str(r.get(SERIES_COL)).strip() if r.get(SERIES_COL) not in (None, '') else 'series'",
            "    pts.setdefault(sid, []).append((x, y))",
            "all_x = [p[0] for v in pts.values() for p in v]",
            "all_y = [p[1] for v in pts.values() for p in v]",
            "for i, (sid, v) in enumerate(pts.items()):",
            "    ax.scatter([p[0] for p in v], [p[1] for p in v], s=16, alpha=0.75,",
            "               color=PALETTE[i % len(PALETTE)], label=sid, edgecolors='none')",
            "if len(pts) == 1 and len(all_x) >= 3:",
            "    mx, my = statistics.mean(all_x), statistics.mean(all_y)",
            "    sxx = sum((x - mx) ** 2 for x in all_x)",
            "    if sxx > 0:",
            "        slope = sum((x - mx) * (y - my) for x, y in zip(all_x, all_y)) / sxx",
            "        inter = my - slope * mx",
            "        xs = sorted(all_x)",
            "        ax.plot(xs, [slope * x + inter for x in xs], '--', color='#555555', lw=1)",
            "        print('线性拟合: y = %.4g * x + %.4g' % (slope, inter))",
            "if len(pts) > 1:",
            "    ax.legend(frameon=False, fontsize=%d)" % (S["font_size"] - 1),
            f"ax.set_xlabel({xcol!r})",
            f"ax.set_ylabel({ycol!r})",
        ]
    elif chart in ("bar", "barh", "grouped_bar"):
        horizontal = chart == "barh" or (chart == "bar" and meta["n_cats"] > top_n)
        body = [
            f"XCOL, YCOL, SERIES_COL = {xcol!r}, {ycol!r}, {series_col!r}",
            f"TOP_N = {top_n if meta['n_cats'] > top_n else 0}   # >0 表示按均值取前 N",
            "import math",
            "def collect():",
            "    out = {}",
            "    for r in rows:",
            "        y = _f(r.get(YCOL))",
            "        if y is None:",
            "            continue",
            "        x = str(r.get(XCOL)).strip()",
            "        sid = str(r.get(SERIES_COL)).strip() if r.get(SERIES_COL) not in (None, '') else 'series'",
            "        out.setdefault(sid, {}).setdefault(x, []).append(y)",
            "    return out",
            "raw = collect()",
            "if len(raw) == 1 and 'series' in raw and SERIES_COL is None:",
            "    raw = {'': raw['series']}   # 无显式系列列：所有数据聚合为单系列",
            "def agg(d):",
            "    return [(x, statistics.mean(v), statistics.stdev(v) if len(v) > 1 else 0.0, len(v)) for x, v in d.items()]",
            "sers = {s: sorted(agg(d), key=lambda e: -e[1]) for s, d in raw.items()}",
            "if TOP_N:",
            "    allc = sorted({e[0] for d in sers.values() for e in d},",
            "                  key=lambda c: -max(e[1] for d in sers.values() for e in d if e[0] == c))[:TOP_N]",
            "    sers = {s: [e for e in d if e[0] in allc] for s, d in sers.items()}",
            "cats = sorted({e[0] for d in sers.values() for e in d})",
            f"HORIZONTAL = {bool(horizontal)}",
        ]
        if chart == "grouped_bar" and series_col:
            body += [
                "import itertools",
                "ns = len(sers)",
                "w = 0.8 / max(1, ns)",
                "for i, (s, entries) in enumerate(sers.items()):",
                "    d = {e[0]: e for e in entries}",
                "    pos = [j + (i - (ns - 1) / 2) * w for j in range(len(cats))]",
                "    vals = [d.get(c, (None, None, 0, 0))[1] for c in cats]",
                "    errs = [d.get(c, (None, None, 0, 0))[2] for c in cats]",
                "    if HORIZONTAL:",
                "        ax.barh(pos, vals, height=w * 0.9, xerr=errs, capsize=3,",
                "                color=PALETTE[i % len(PALETTE)], label=s)",
                "    else:",
                "        ax.bar(pos, vals, width=w * 0.9, yerr=errs, capsize=3,",
                "               color=PALETTE[i % len(PALETTE)], label=s)",
                "if ns > 1:",
                "    ax.legend(frameon=False, fontsize=%d)" % (S["font_size"] - 1),
            ]
        else:
            body += [
                "entries = next(iter(sers.values())) if len(sers) == 1 else [(c, statistics.mean(",
                "    [e[1] for d in sers.values() for e in d if e[0] == c]), 0, 0) for c in cats]",
                "vals = [e[1] for e in entries]",
                "errs = [e[2] for e in entries]",
                "pos = list(range(len(cats)))",
                "if HORIZONTAL:",
                "    ax.barh(pos, vals, xerr=errs, capsize=3, color=PALETTE[0], height=0.7)",
                "    ax.set_yticks(pos); ax.set_yticklabels(cats)",
                "    ax.invert_yaxis()   # 数值大的排上面",
                "else:",
                "    ax.bar(pos, vals, yerr=errs, capsize=3, color=PALETTE[0], width=0.7)",
                "    ax.set_xticks(pos)",
                "    if any(len(c) > 6 for c in cats) or len(cats) > 6:",
                "        plt.setp(ax.get_xticklabels(), rotation=30, ha='right')",
                "if any(e[2] > 0 for e in entries):",
                "    print('误差线 = ±1 个标准差（组内样本重复）')",
                # v5：组间显著性（置换检验，固定种子可复现；仅单系列、类别≤6、组内有重复时画显著性括线）
                "SIG_SEED = 20260621",
                "sig_pairs = []",
                "ys_by = {}",
                "for r in rows:",
                "    y = _f(r.get(YCOL))",
                "    if y is None:",
                "        continue",
                "    ys_by.setdefault(str(r.get(XCOL)).strip(), []).append(y)",
                "scats = [c for c in cats if len(ys_by.get(c, [])) >= 2]",
                "for i in range(len(scats)):",
                "    for j in range(i + 1, len(scats)):",
                "        p = perm_p(ys_by[scats[i]], ys_by[scats[j]])",
                "        if p is not None and p < 0.05:",
                "            sig_pairs.append((scats[i], scats[j], p))",
                "if sig_pairs and len(cats) <= 6 and not HORIZONTAL:",
                "    pos_map = {c: i for i, c in enumerate(cats)}",
                "    ytop = max((statistics.mean(v) + (statistics.stdev(v) if len(v) > 1 else 0)) for v in ys_by.values() if v)",
                "    span = max(abs(ytop) * 0.12, 1e-9)",
                "    for k, (a, b, p) in enumerate(sig_pairs):",
                "        x1, x2 = pos_map[a], pos_map[b]",
                "        yb = ytop + span * (1.1 + 0.9 * k)",
                "        ax.plot([x1, x1, x2, x2], [yb - span * 0.25, yb, yb, yb - span * 0.25], lw=1, color='#333333')",
                "        ax.text((x1 + x2) / 2, yb, ('**' if p < 0.01 else '*'), ha='center', va='bottom', fontsize=9)",
                "    ax.set_ylim(top=ytop + span * (1.3 + 0.9 * len(sig_pairs)))",
            ]
        xlab = "数值" if horizontal else (xcol or "")
        ylab = (xcol or "类别") if horizontal else (ycol or "数值")
        body += [
            f"ax.set_xlabel({xlab!r})",
            f"ax.set_ylabel({ylab!r})",
        ]
    elif chart == "line":
        is_dt = bool(dt_cols) and xcol in dt_cols
        body = [
            f"XCOL, YCOL, SERIES_COL = {xcol!r}, {ycol!r}, {series_col!r}",
            "IS_DT = " + ("True" if is_dt else "False"),
            "from datetime import datetime",
            "FMTS = ['%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d', '%Y/%m/%d', '%Y/%m/%d %H:%M', '%Y-%m', '%Y/%m']",
            "def _dt(v):",
            "    s = str(v).strip()",
            "    for f in FMTS:",
            "        try:",
            "            return datetime.strptime(s, f)",
            "        except ValueError:",
            "            pass",
            "    return None",
            "pts = {}",
            "for r in rows:",
            "    x = _dt(r.get(XCOL)) if IS_DT else _f(r.get(XCOL))",
            "    y = _f(r.get(YCOL))",
            "    if x is None or y is None:",
            "        continue",
            "    sid = str(r.get(SERIES_COL)).strip() if r.get(SERIES_COL) not in (None, '') else 'series'",
            "    pts.setdefault(sid, []).append((x, y))",
            "for sid in pts:",
            "    pts[sid].sort(key=lambda p: p[0])",
            "for i, (sid, v) in enumerate(pts.items()):",
            "    ax.plot([p[0] for p in v], [p[1] for p in v], color=PALETTE[i %% len(PALETTE)],",
            "            linestyle=LINE_STYLES[i %% len(LINE_STYLES)], linewidth=%s," % S["line_w"],
            "            label=sid)",
            "if len(pts) > 1:",
            "    ax.legend(frameon=False, fontsize=%d)" % (S["font_size"] - 1),
            "if IS_DT:",
            "    fig.autofmt_xdate()",
            f"ax.set_xlabel({xcol!r})",
            f"ax.set_ylabel({ycol!r})",
        ]
    elif chart == "heatmap_corr":
        body = [
            f"NUM_COLS = {num_cols!r}",
            "import math",
            "def col_vals(c):",
            "    return [v for r in rows if (v := _f(r.get(c))) is not None]",
            "n = len(NUM_COLS)",
            "M = [[0.0] * n for _ in range(n)]",
            "def pearson(a, b):",
            "    ma, mb = statistics.mean(a), statistics.mean(b)",
            "    sa = math.sqrt(sum((x - ma) ** 2 for x in a))",
            "    sb = math.sqrt(sum((y - mb) ** 2 for y in b))",
            "    if sa == 0 or sb == 0:",
            "        return 0.0",
            "    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)",
            "cols_data = {c: col_vals(c) for c in NUM_COLS}",
            "for i, ci in enumerate(NUM_COLS):",
            "    for j, cj in enumerate(NUM_COLS):",
            "        M[i][j] = 1.0 if i == j else pearson(cols_data[ci], cols_data[cj])",
            "im = ax.imshow(M, cmap='RdBu_r', vmin=-1, vmax=1)",
            "ax.set_xticks(range(n)); ax.set_xticklabels(NUM_COLS, rotation=45, ha='right')",
            "ax.set_yticks(range(n)); ax.set_yticklabels(NUM_COLS)",
            "for i in range(n):",
            "    for j in range(n):",
            "        ax.text(j, i, '%.2f' % M[i][j], ha='center', va='center',",
            f"                fontsize={S['font_size'] - 1.5}, color='white' if abs(M[i][j]) > 0.7 else 'black')",
            "cb = fig.colorbar(im, ax=ax, shrink=0.8)",
            "cb.set_label('Pearson 相关系数 r（色标固定 -1~1）')",
        ]
    else:
        sys.exit(f"错误：未实现的图型 {chart}")

    tail = [
        "ax.tick_params(direction='in', top=True, right=True)",
    ]
    if log_y and chart in ("scatter", "line", "histogram"):
        tail.append("ax.set_yscale('log')   # 数值跨多个数量级，y 轴取对数")
    if panel:
        tail.append(f"ax.text(0.02, 0.98, '({panel})', transform=ax.transAxes, va='top', fontweight='bold')")
    tail += [
        "fig.tight_layout()",
        f"fig.savefig({(out_stem + '.png')!r}, dpi={S['dpi']})",
        f"fig.savefig({(out_stem + '.pdf')!r})",
        "print('saved:', " + repr(out_stem + ".png") + ", " + repr(out_stem + ".pdf") + ")",
    ]
    code = "\n".join(load + [""] + common_cfg + [""] + body + [""] + tail)
    # box 分支里 % 格式转义处理：生成端避免出现孤立 %（上面已用 %% 的地方在此还原）
    code = code.replace("%%", "%")
    return code


# ---------------- 通用图注统计 ----------------

def caption_stats_general(chart, meta, rows, log_y=False):
    parts = []
    n_rows = len(rows)
    if chart == "histogram":
        cols = meta["num_cols"][:4] if meta["wide"] else [meta["ycol"] or meta["num_cols"][0]]
        for c in cols:
            vals = []
            for r in rows:
                try:
                    vals.append(float(str(r.get(c)).strip()))
                except (TypeError, ValueError):
                    pass
            if not vals:
                continue
            parts.append(f"{c}：均值 {statistics.mean(vals):.3g}，标准差 {statistics.pstdev(vals):.3g}，中位数 {statistics.median(vals):.3g}，n={len(vals)}")
    elif chart == "box":
        if meta["cat_cols"] and meta["xcol"]:
            groups = {}
            for r in rows:
                try:
                    y = float(str(r.get(meta["ycol"])).strip())
                except (TypeError, ValueError):
                    continue
                groups.setdefault(str(r.get(meta["xcol"])).strip(), []).append(y)
            for x, ys in list(groups.items())[:6]:
                q = statistics.quantiles(ys, n=4) if len(ys) >= 4 else None
                iqr = (q[2] - q[0]) if q else None
                parts.append(f"{x}：n={len(ys)}，中位数 {statistics.median(ys):.3g}" + (f"，IQR {iqr:.3g}" if iqr else ""))
            if len(groups) > 6:
                parts.append(f"…共 {len(groups)} 组")
        else:
            for c in meta["num_cols"][:6]:
                vals = []
                for r in rows:
                    try:
                        vals.append(float(str(r.get(c)).strip()))
                    except (TypeError, ValueError):
                        pass
                if vals:
                    parts.append(f"{c}：n={len(vals)}，中位数 {statistics.median(vals):.3g}，IQR {statistics.quantiles(vals, n=4)[2] - statistics.quantiles(vals, n=4)[0]:.3g}" if len(vals) >= 4 else f"{c}：n={len(vals)}")
    elif chart == "scatter":
        xs, ys = [], []
        for r in rows:
            try:
                xs.append(float(str(r.get(meta["xcol"])).strip()))
                ys.append(float(str(r.get(meta["ycol"])).strip()))
            except (TypeError, ValueError):
                continue
        r_ = pearson(xs, ys)
        parts.append(f"{meta['xcol']} 与 {meta['ycol']} 的 Pearson r = {r_:.3f}（n={len(xs)}）" if r_ is not None else f"n={len(xs)}")
        if r_ is not None:
            a = abs(r_)
            strength = "强" if a >= 0.7 else ("中等" if a >= 0.4 else "弱")
            parts.append(f"线性相关{strength}（|r|={a:.2f}）；r 只度量线性关系，非线性关系需另行检验")
    elif chart in ("bar", "barh", "grouped_bar"):
        st = bar_stats(rows, meta["xcol"], meta["ycol"], meta["series_col"], TOP_N_DEFAULT)
        if isinstance(st, dict):
            for s, entries in list(st.items())[:3]:
                top3 = "、".join(f"{e['cat']}={e['mean']:.3g}" for e in entries[:3])
                parts.append(f"{s}：前 3 类 {top3}" + ("，误差线=±1 个标准差" if any(e["sd"] > 0 for e in entries) else ""))
        else:
            top = "、".join(f"{e['cat']}={e['mean']:.3g}" for e in st[:3])
            parts.append(f"前 3 类：{top}" + ("，误差线=±1 个标准差（组内重复）" if any(e["sd"] > 0 for e in st) else "（每类单值，无误差线）"))
        if meta["n_cats"] > TOP_N_DEFAULT:
            parts.append(f"类别 {meta['n_cats']} 个 > {TOP_N_DEFAULT}，仅取数值前 {TOP_N_DEFAULT} 类以保可读，全量见数据表")
        # v5：组间显著性（单系列、组内有重复、类别 ≤6 时做双侧置换检验，固定种子可复现）
        if not isinstance(st, dict) and meta["n_cats"] <= 6:
            ys_by = {}
            for r in rows:
                try:
                    y = float(str(r.get(meta["ycol"])).strip())
                except (TypeError, ValueError):
                    continue
                ys_by.setdefault(str(r.get(meta["xcol"])).strip(), []).append(y)
            sig = []
            sig_cats = [e["cat"] for e in st if len(ys_by.get(e["cat"], [])) >= 2]
            for i in range(len(sig_cats)):
                for j in range(i + 1, len(sig_cats)):
                    p = perm_p(ys_by[sig_cats[i]], ys_by[sig_cats[j]])
                    if p is not None:
                        stars = "**" if p < 0.01 else ("*" if p < 0.05 else "n.s.")
                        sig.append({"a": sig_cats[i], "b": sig_cats[j], "p": p, "mark": stars})
            if sig:
                meta["significance"] = {"method": "permutation test (two-sided, mean difference)",
                                        "n_perm": SIG_N_PERM, "seed": SIG_SEED, "pairs": sig}
                parts.append("组间差异显著性（置换检验，双侧，比较均值差，"
                             f"{SIG_N_PERM} 次置换，seed={SIG_SEED}）：" +
                             "；".join(f"{e['a']} vs {e['b']} p={e['p']:.3f}（{e['mark']}）" for e in sig[:6])
                             + "；*p<0.05，**p<0.01，n.s.=p≥0.05")
    elif chart == "line":
        series, skipped, _ = extract_pts(rows, meta["xcol"], meta["ycol"], meta["series_col"], [], dt_as_obj=True)
        for sid, pts in list(series.items())[:4]:
            if len(pts) >= 2:
                parts.append(f"{sid}：{pts[0][0]}→{pts[-1][0]}，y 由 {pts[0][1]:.3g} 变到 {pts[-1][1]:.3g}（{len(pts)} 点）")
        if len(series) > 4:
            parts.append(f"…共 {len(series)} 条曲线")
    elif chart == "heatmap_corr":
        pairs = []
        cols = meta["num_cols"]
        data = {c: [] for c in cols}
        for r in rows:
            for c in cols:
                try:
                    data[c].append(float(str(r.get(c)).strip()))
                except (TypeError, ValueError):
                    pass
        for i in range(len(cols)):
            for j in range(i + 1, len(cols)):
                r_ = pearson(data[cols[i]], data[cols[j]])
                if r_ is not None:
                    pairs.append((abs(r_), cols[i], cols[j], r_))
        pairs.sort(reverse=True)
        for a, c1, c2, r_ in pairs[:3]:
            parts.append(f"{c1}–{c2}：r={r_:.2f}")
        if len(pairs) > 3:
            parts.append(f"…共 {len(pairs)} 对，色标固定 -1~1")
    if log_y:
        parts.append("y 轴为对数刻度（数据跨多个数量级）")
    return "；".join(parts)


# ---------------- 通用处理主流程 ----------------

def load_general(path, table=None):
    """读 CSV/TSV/SQLite，返回 rows, meta, note, is_db"""
    is_db = str(path).lower().endswith((".db", ".sqlite", ".sqlite3"))
    if is_db:
        rows, t, tabs = read_sqlite(path, table)
        note = f"SQLite 数据库，表 {t}（库内表：{tabs}），{len(rows)} 行"
        src_name = f"{os.path.basename(path)}::{t}"
    else:
        rows, dnote = read_table(path)
        t = None
        note = dnote + f"，{len(rows)} 行"
        src_name = os.path.basename(path)
    if not rows:
        sys.exit(f"错误：{src_name} 没有数据行")
    prof = profile_columns(rows)
    num = [c for c, p in prof.items() if p["type"] == "numeric"]
    cat = [c for c, p in prof.items() if p["type"] == "categorical"]
    dt = [c for c, p in prof.items() if p["type"] == "datetime"]
    series_col = next((c for c in SERIES_COLS if c in prof and prof[c]["type"] != "numeric"), None)
    if series_col is None:
        sc = next((c for c in SERIES_COLS if c in prof), None)
        if sc and prof[sc].get("n_unique", 999) <= 12:
            series_col = sc
    wide = not cat and not dt and len(num) >= 2
    xcol, ycol, s2, wide_cols, note2 = pick_xy_series(rows, prof, series_col)
    n_cats = max((prof[c].get("n_unique", 0) for c in cat), default=0)
    decades = max((prof[c].get("decades", 0) for c in num), default=0)
    meta = {"prof": prof, "num_cols": num, "cat_cols": cat, "dt_cols": dt, "series_col": series_col,
            "xcol": xcol, "ycol": ycol, "wide": wide, "wide_cols": wide_cols, "n_cats": n_cats,
            "decades": decades, "table": t, "src_name": src_name, "n_rows": len(rows)}
    return rows, meta, note + ("；" + note2 if note2 else ""), is_db


def process_general(path, style, kind_forced, purpose_forced, fig_title, fig_id, outdir, panel=None,
                    log_y=False, top_n=TOP_N_DEFAULT, table=None, rows=None, meta=None, note=None, is_db=None):
    if rows is None:
        rows, meta, note, is_db = load_general(path, table)
    purpose = infer_purpose(meta["prof"], purpose_forced)
    choice = choose_chart(meta["prof"], purpose, kind_forced if kind_forced not in KINDS_BATTERY else None)
    chart = choice["selected"]
    # 有系列列且系列数>1 的条形比较 → 分组条形
    if chart == "bar" and meta["series_col"] and meta["prof"].get(meta["series_col"], {}).get("n_unique", 1) > 1:
        chart = "grouped_bar"
        choice["selected"] = chart
        choice["reason"] += "；存在系列列，改用分组条形（每系列一色，图例区分）"
    # 按图型解析实际 x/y 列（选型后再定轴，避免分类列误占 x 轴）
    num = meta["num_cols"]; cat = meta["cat_cols"]; dt = meta["dt_cols"]
    if chart == "scatter" and len(num) >= 2:
        meta["xcol"], meta["ycol"] = num[0], num[1]
    elif chart in ("bar", "barh", "grouped_bar") and cat:
        meta["xcol"], meta["ycol"] = cat[0], num[0]
    elif chart == "box" and not cat:
        meta["xcol"], meta["ycol"] = None, (num[0] if num else None)
    elif chart == "line" and dt:
        meta["xcol"], meta["ycol"] = dt[0], num[0]
    elif chart == "histogram":
        meta["ycol"] = num[0] if num else None
    h = short_hash(path)
    S = active_style(style)
    skipped = sum(p["n_missing"] for p in meta["prof"].values())
    dq = []
    for c, p in meta["prof"].items():
        if p["n_missing"]:
            dq.append(f"列 {c} 缺失 {p['n_missing']} 个值（按缺失跳过，不插补）")
    if meta["decades"] >= DECADE_WARN and chart in ("scatter", "line", "histogram"):
        dq.append(f"数值跨约 {meta['decades']} 个数量级，建议对数轴（--log-y 开启）" + ("（已开启）" if log_y else "（未开启）"))
    stats = caption_stats_general(chart, meta, rows, log_y)
    title = fig_title or f"{meta.get('src_name','数据')} 的 {chart} 图"
    caption = f"图 {fig_id}. {title}。{stats}"
    caption += "；图型选择：" + choice["reason"]
    if choice["rejected"]:
        caption += "；不采用：" + "；".join(f"{e['chart']}（{e['reason'][:60]}…）" if len(e["reason"]) > 60 else f"{e['chart']}（{e['reason']}）" for e in choice["rejected"][:2])
    if dq:
        caption += " ⚠数据质量提示：" + "；".join(dq[:4])
    caption += f" [data:{h}]"
    # 灰度检查：按图型估计实际使用的系列/列数
    if chart in ("histogram",):
        n_vis = min(4, len(meta["num_cols"])) if meta["wide"] else 1
    elif chart in ("bar", "barh"):
        n_vis = min(meta["n_cats"], top_n) or 1
    elif chart == "grouped_bar":
        n_vis = meta["prof"].get(meta["series_col"], {}).get("n_unique", 1) if meta["series_col"] else 1
    else:
        n_vis = max(2, len(meta["num_cols"]))
    gray = gray_check(style, n_vis)
    spec_json = {"fig_id": fig_id, "data_file": meta["src_name"], "data_sha256_8": h, "kind": chart,
                 "chart_choice": choice, "n_rows": meta["n_rows"], "columns_profile":
                     {c: {"type": p["type"], **({"n_unique": p["n_unique"]} if "n_unique" in p else {}),
                          "n_missing": p["n_missing"]} for c, p in meta["prof"].items()},
                 "skipped_or_missing_cells": skipped, "dq_flags": dq, "gray_check": gray,
                 "panel": f"({panel})" if panel else None,
                 "error_bars": ("组内重复值取均值±标准差（bar/box 场景自动计算）" if chart in ("bar", "barh", "grouped_bar", "box") else "无（该图型不涉及组内重复）"),
                 "significance": meta.get("significance"),
                 "style": style, "style_note": S["note"], "style_source": S["source"],
                 "width_in": S["width_in"], "height_in": S["height_in"], "dpi": S["dpi"], "font": S["font"],
                 "font_size": S["font_size"], "line_w": S["line_w"]}
    code = None
    stem = None
    if outdir:
        stem = f"plot_code_fig{fig_id}_{chart}"
        code = gen_general_code(style, chart, rel_or_abs(path, outdir), meta["src_name"], is_db,
                                meta["table"], meta, stem, panel=panel, log_y=log_y, top_n=top_n)
    if gray["warn"]:
        print(f"提示: 图 {fig_id} {gray['warn']}")
    return spec_json, caption, code, stem


# ---------------- figures.yaml / render / result ----------------

def read_figures_yaml(path):
    figs, cur = [], None
    for ln, raw in enumerate(open(path, encoding="utf-8"), 1):
        line = raw.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        s = line.strip()
        if s.startswith("- "):
            s = s[2:].strip()
            cur = {}
            figs.append(cur)
        if ":" in s and cur is not None:
            k, v = s.split(":", 1)
            v = v.strip().strip('"').strip("'")
            if k.strip() == "data_file" and not v:
                raise ValueError(f"第 {ln} 行 data_file 为空")
            cur[k.strip()] = v
    return [f for f in figs if f.get("data_file")]


def render_all(code_paths, outdir, data_srcs=None):
    """--render：实跑生成的绘图代码出 PNG/PDF，回读核对产物存在。
    data_srcs: {代码文件名: 源数据绝对路径}；输出目录与数据不同处时自动复制数据文件，
    使生成的代码在输出目录内即可自包含运行。"""
    rendered = []
    data_srcs = data_srcs or {}
    for cp in code_paths:
        cp = os.path.abspath(cp)
        stem = os.path.splitext(os.path.basename(cp))[0]
        src = data_srcs.get(os.path.basename(cp))
        copied = None
        if src and os.path.exists(src):
            dst = os.path.join(outdir, os.path.basename(src))
            if not os.path.exists(dst):
                import shutil
                shutil.copyfile(src, dst)
                copied = os.path.basename(src)
        r = subprocess.run([sys.executable, "-X", "utf8", cp], capture_output=True, text=True,
                           encoding="utf-8", cwd=outdir)
        png, pdf = os.path.join(outdir, stem + ".png"), os.path.join(outdir, stem + ".pdf")
        ok = r.returncode == 0 and os.path.exists(png) and os.path.exists(pdf)
        rendered.append({"code": os.path.basename(cp), "exit": r.returncode,
                         "png": os.path.basename(png) if os.path.exists(png) else None,
                         "pdf": os.path.basename(pdf) if os.path.exists(pdf) else None,
                         "data_copied": copied})
        print(f"出图 {'✔' if ok else '✘ exit=' + str(r.returncode)}: {os.path.basename(png)} / {os.path.basename(pdf)}"
              + (f"（已复制数据 {copied}）" if copied else "")
              + ("" if ok else f"\n{r.stderr[-400:]}" if r.stderr else ""))
    return rendered


def write_result_json(path, case_id, specs, captions_path, rendered, outdir, source_notes=None):
    failures, notes = [], []
    for sp in specs:
        for f in sp.get("dq_flags", []):
            notes.append(f"图 {sp['fig_id']}：{f}")
        gc = sp.get("gray_check", {})
        if gc.get("warn"):
            notes.append(f"图 {sp['fig_id']}：{gc['warn']}")
        if sp.get("skipped_or_missing_cells"):
            notes.append(f"图 {sp['fig_id']}：{sp['skipped_or_missing_cells']} 个缺失/非数值单元格被跳过")
    if rendered is None:
        failures.append("未实跑出图（未加 --render），PNG/PDF 产物不存在")
    else:
        bad = [r for r in rendered if r["exit"] != 0]
        if bad:
            failures.append(f"{len(bad)} 张图出图失败")
    uncertainty = failures + notes
    status = "partial" if failures else "complete"
    result = {
        "case_id": case_id,
        "status": status,
        "main_result": {
            "figures": [{"fig_id": sp["fig_id"], "kind": sp["kind"], "data_sha256_8": sp["data_sha256_8"],
                         "chart_selected": sp.get("chart_choice", {}).get("selected"),
                         "chart_reason": sp.get("chart_choice", {}).get("reason")} for sp in specs],
            "captions_file": os.path.basename(captions_path.replace("\\", "/")) if captions_path else captions_path,
            "spec_file": "plot_spec.json",
        },
        "quality_checks": {
            "chart_choice": {str(sp["fig_id"]): {"selected": sp["chart_choice"]["selected"],
                                                 "rejected": [e["chart"] for e in sp["chart_choice"]["rejected"]]}
                             for sp in specs},
            "dq_flags": {str(sp["fig_id"]): sp.get("dq_flags", []) for sp in specs},
            "gray_check": {str(sp["fig_id"]): sp.get("gray_check", {}) for sp in specs},
            "error_bars": {str(sp["fig_id"]): sp.get("error_bars", "") for sp in specs},
        },
        "render_and_versions": {
            "rendered": rendered if rendered is not None else None,
            "note": "PNG/PDF 为运行时产物（二进制），不进提交包",
        },
        "sources": source_notes or [sp["data_file"] for sp in specs],
        "uncertainty": uncertainty or ["无"],
        "change_log": [],
    }
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"result.json：{path}  status={status}" + (f"（{len(uncertainty)} 条缺口如实列出）" if uncertainty else "（无缺口）"))
    return result


# ---------------- main ----------------

def main():
    ap = argparse.ArgumentParser(description="出版级图表工坊 v4（通用表格 + 电池曲线）")
    ap.add_argument("input", help="数据 CSV/TSV/SQLite(.db/.sqlite)，或含 figures.yaml 的目录 / yaml 路径")
    ap.add_argument("--style", default="joule", choices=list(STYLES))
    ap.add_argument("--kind", default="auto", help="auto=自动选型；通用图型 %s；电池图型 cycle/cv/gcd" % ",".join(CHARTS))
    ap.add_argument("--purpose", default="auto", choices=["auto"] + PURPOSES, help="分析目的（默认按列画像自动推断）")
    ap.add_argument("--table", default=None, help="SQLite 表名（默认取库内第一张用户表）")
    ap.add_argument("--top-n", type=int, default=TOP_N_DEFAULT, help="类别条形图最多显示的类别数")
    ap.add_argument("--log-y", action="store_true", help="y 轴对数刻度（数值跨数量级时）")
    ap.add_argument("--out", default=None, help="输出目录：写 plot_spec.json / plot_code_*.py / captions.md")
    ap.add_argument("--check", default=None, metavar="captions.md", help="校验图注中的数据哈希是否与当前数据一致")
    ap.add_argument("--case-id", default=None, help="案例 ID；给定则写 result.json（平台契约）")
    ap.add_argument("--result", default=None, help="result.json 输出路径")
    ap.add_argument("--render", action="store_true", help="生成后实跑绘图代码出 PNG/PDF（需 matplotlib）")
    ap.add_argument("--colorblind", action="store_true", help="（v5）使用 Okabe-Ito 色盲安全定性配色（灰度检查照常运行）")
    args = ap.parse_args()
    global CB_MODE
    CB_MODE = bool(args.colorblind)  # v5：色盲安全配色开关（active_style 读取）

    manifest = None
    if os.path.isdir(args.input):
        manifest = os.path.join(args.input, "figures.yaml")
    elif args.input.lower().endswith((".yaml", ".yml")):
        manifest = args.input
    if manifest and not os.path.exists(manifest):
        sys.exit(f"错误：找不到图清单 {manifest}")

    if args.check:
        print("== 图注一致性校验 ==")
        if not os.path.exists(args.check):
            sys.exit(f"错误：找不到图注文件 {args.check}")
        text = open(args.check, encoding="utf-8").read()
        items = ([os.path.join(os.path.dirname(manifest), f["data_file"]) for f in read_figures_yaml(manifest)]
                 if manifest else [args.input])
        stale = 0
        for i, p in enumerate(items, 1):
            if not os.path.exists(p):
                print(f"{i}: 数据文件缺失（{p}）"); stale += 1; continue
            h = short_hash(p)
            old = re.findall(rf"图 {re.escape(str(i))}\..*?\[data:([0-9a-f]{{8}})\]", text)
            if h in old:
                print(f"{i}: 一致 ✓ [data:{h}]")
            else:
                stale += 1
                print(f"{i}: 需更新 ✗ 数据现为 {h}，图注记录 {old[0] if old else '未找到'}（数据文件已改动）")
        print("全部图注与数据一致。" if stale == 0 else f"{stale} 条图注过期，请重新生成后再投稿。")
        sys.exit(0 if stale == 0 else 1)

    if manifest:
        if not args.out:
            sys.exit("错误：多图清单模式需要 --out 输出目录")
        base = os.path.dirname(os.path.abspath(manifest))
        figs = read_figures_yaml(manifest)
        if not figs:
            sys.exit("错误：figures.yaml 未解析到条目（需要 fig_id 与 data_file）")
        os.makedirs(args.out, exist_ok=True)
        specs, captions, code_paths, src_notes, data_srcs = [], [], [], [], {}
        print(f"== 多图清单模式：{len(figs)} 张图 → {args.out} ==")
        for i, f in enumerate(figs, 1):
            fid = f.get("fig_id") or i
            p = os.path.join(base, f["data_file"])
            if not os.path.exists(p):
                print(f"图 {fid}: 数据文件缺失（{f['data_file']}），跳过，不猜图注"); continue
            kforce = f.get("data_kind") or (args.kind if args.kind != "auto" else "auto")
            purpose = f.get("purpose") or args.purpose
            is_db = str(p).lower().endswith((".db", ".sqlite", ".sqlite3"))
            kbat = None
            if not is_db:
                rows0, _ = read_table(p)
                kbat = battery_kind(rows0, None if kforce == "auto" else kforce)
            else:
                rows0 = None
            if kbat:
                spec, caption, code, stem = process_battery(p, f.get("style") or args.style, kbat,
                                                            f.get("fig_title"), fid, args.out,
                                                            panel=chr(96 + i), rows=rows0)
            else:
                spec, caption, code, stem = process_general(p, f.get("style") or args.style,
                                                            None if kforce in ("auto",) or kforce in KINDS_BATTERY else kforce,
                                                            purpose, f.get("fig_title"), fid, args.out,
                                                            panel=chr(96 + i), log_y=args.log_y,
                                                            top_n=args.top_n, table=f.get("table") or args.table)
            with open(os.path.join(args.out, stem + ".py"), "w", encoding="utf-8") as fh:
                fh.write(code + "\n")
            specs.append(spec); captions.append(caption); code_paths.append(os.path.join(args.out, stem + ".py"))
            data_srcs[stem + ".py"] = os.path.abspath(p)
            src_notes.append(f"图 {fid}: {spec['data_file']} [data:{spec['data_sha256_8']}]")
            print(f"图 {fid}: {spec['kind']:12s} 选型理由: {spec['chart_choice']['reason'][:50]}… → {stem}.py")
        with open(os.path.join(args.out, "plot_spec.json"), "w", encoding="utf-8") as fh:
            json.dump(specs, fh, ensure_ascii=False, indent=2)
        cap_path = os.path.join(args.out, "captions.md")
        with open(cap_path, "w", encoding="utf-8") as fh:
            fh.write("# 图注（自动生成，[data:xxxxxxxx] 为数据文件 SHA-256 前 8 位）\n\n" + "\n\n".join(captions) + "\n")
        print(f"\n图注文件: {cap_path}；改动数据后用 --check 校验。")
        rendered = render_all(code_paths, args.out, data_srcs) if args.render else None
        if args.case_id:
            write_result_json(args.result or os.path.join(args.out, "result.json"), args.case_id,
                              specs, cap_path, rendered, args.out, source_notes=src_notes)
        return

    # ---- 单图模式 ----
    if not os.path.exists(args.input):
        sys.exit(f"错误：找不到输入文件 {args.input}")
    outdir = args.out
    if outdir:
        os.makedirs(outdir, exist_ok=True)
    is_db = str(args.input).lower().endswith((".db", ".sqlite", ".sqlite3"))
    kforce = args.kind
    if is_db:
        kbat = None
        rows0 = None
    else:
        rows0, _ = read_table(args.input)
        kbat = battery_kind(rows0, None if kforce == "auto" else kforce)
    if kbat:
        spec, caption, code, stem = process_battery(args.input, args.style, kbat, None, 1, outdir, rows=rows0)
    else:
        spec, caption, code, stem = process_general(args.input, args.style,
                                                    None if kforce in ("auto",) or kforce in KINDS_BATTERY else kforce,
                                                    args.purpose, None, 1, outdir,
                                                    log_y=args.log_y, top_n=args.top_n, table=args.table)
    print("== plot_spec.json ==")
    print(json.dumps(spec, ensure_ascii=False, indent=2))
    print("\n== 绘图代码（读源数据出图，可直接保存运行）==")
    print(code if code else "（未指定 --out，代码未落盘；加 --out 目录后生成）")
    print("\n== caption_draft.md ==")
    print(caption)
    if outdir and code:
        with open(os.path.join(outdir, stem + ".py"), "w", encoding="utf-8") as fh:
            fh.write(code + "\n")
        with open(os.path.join(outdir, "plot_spec.json"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
        cap_path = os.path.join(outdir, "captions.md")
        with open(cap_path, "w", encoding="utf-8") as fh:
            fh.write("# 图注（自动生成）\n\n" + caption + "\n")
        print(f"\n已写入 {outdir}: plot_spec.json / {stem}.py / captions.md")
        rendered = render_all([os.path.join(outdir, stem + ".py")], outdir,
                              {stem + ".py": os.path.abspath(args.input)}) if args.render else None
        if args.case_id:
            write_result_json(args.result or os.path.join(outdir, "result.json"), args.case_id,
                              [spec], cap_path, rendered, outdir)


if __name__ == "__main__":
    main()
