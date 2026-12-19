# -*- coding: utf-8 -*-
"""
实验组间裁判（v3：统计假设升级 + 自动选检验 + 数据库字段 + 配对/分类/相关全覆盖）：
  清洗前置（缺失/重复/异常 IQR，默认只报告不删）+ 单位口径随行输出
  + 正态性正式检验（D'Agostino–Pearson K²，n≥8）+ 方差齐性（Brown-Forsythe 中位数 Levene）
  + --auto 自动选检验（按正态性/方差齐性/配对结构决策，决策依据打印）
  + 两组：Welch t（中间量全打印、均值差 CI、Cohen's d 含 CI、置换检验交叉核对）
           或 Mann–Whitney U（正态近似+并列校正，rank-biserial 效应量）
  + 配对：--paired（pair,group,value 三列）→ 配对 t / Wilcoxon 符号秩
  + ≥3 组：单因素方差分析（η²/ω² 解释比例 + η² bootstrap CI + Bonferroni 两两 Welch）
           或 Kruskal–Wallis（非参数，η²_H + 两两 MWU Bonferroni）
  + 分类数据（value 非数值自动识别或 --categorical）：卡方独立性检验 + Cramér's V 关联强度
  + 相关分析 --corr：Pearson r（Fisher z 95% CI）+ Spearman ρ + 图表建议
  + 数据源：CSV 或 SQLite（--sqlite + --table/--group-col/--value-col 或 --sql），
    字段口径报告（表/列/类型/NULL 计数）随行输出，连接失败友好报错
  + 功效/样本量附录 + 图表选择建议 + --json 结构化结果（case_id/清洗日志/假设检验/选检验依据/
    统计量/status/uncertainty/sources）
用法:
  python experiment_judge.py 数据.csv                       # 两组裁判 + 假设检验 + 功效附录
  python experiment_judge.py 数据.csv --auto --unit "保持率 %" --case-id demo-01 --json result.json
  python experiment_judge.py 数据.csv --paired              # 配对设计（pair,group,value 三列）
  python experiment_judge.py 数据.csv --categorical         # 分类数据：卡方 + Cramér's V
  python experiment_judge.py 数据.csv --corr                # 相关分析（两列数值 x,y）
  python experiment_judge.py 数据库.db --sqlite --table 实验数据 --group-col 组别 --value-col 保持率
  python experiment_judge.py --plan --delta 2.5 --sd 1.3    # 只做功效规划
纯标准库实现（t/F/卡方分布 p 值自算：不完全 Beta + 不完全 Gamma，不依赖 scipy/numpy）。
示例数据为模拟数据。
"""
import argparse, csv, itertools, json, math, os, platform, random, sqlite3, sys

TINY, EPS, MAXIT = 1e-30, 3e-7, 200
VERSION = "experiment-judge/3"


# ---------------- 分布工具（不完全 Beta：t / F） ----------------
def betainc(a, b, x):
    """正则化不完全 Beta 函数 I_x(a,b)（连分式，Numerical Recipes betacf）。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    front = math.exp(lbeta) / a
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < TINY:
        d = TINY
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < TINY:
            d = TINY
        c = 1.0 + aa / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < TINY:
            d = TINY
        c = 1.0 + aa / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
            break
    return min(1.0, front * h)


def t_two_tail_p(t, df):
    """t 分布双侧尾概率。"""
    return betainc(df / 2.0, 0.5, df / (df + t * t))


def t_two_tail_quantile(q, df, lo=0.0, hi=1000.0):
    """反解：双侧尾概率为 q 的 t 临界值（二分法）。"""
    for _ in range(80):
        mid = (lo + hi) / 2
        if t_two_tail_p(mid, df) > q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def f_upper_p(f, df1, df2):
    """F 分布右尾概率 P(F > f)。"""
    return betainc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))


# ---------------- 分布工具（不完全 Gamma：卡方） ----------------
def _gser(a, x):
    """级数求 P(a,x)（x < a+1）。"""
    ap, s, d = a, 1.0 / a, 1.0 / a
    for _ in range(MAXIT):
        ap += 1.0
        d *= x / ap
        s += d
        if abs(d) < abs(s) * EPS:
            break
    return s * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a, x):
    """连分式求 Q(a,x)（x ≥ a+1）。c 初值取 1/TINY（修改 Lentz 约定）。"""
    b, c, d = x + 1.0 - a, 1.0 / TINY, 1.0 / (x + 1.0 - a)
    h = d
    for i in range(1, MAXIT + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < TINY:
            d = TINY
        c = b + an / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_upper_p(x, k):
    """卡方分布右尾概率 P(χ²_k > x) = Q(k/2, x/2)。"""
    if x <= 0:
        return 1.0
    a = k / 2.0
    if x < a + 1.0:
        return 1.0 - _gser(a, x / 2.0)
    return _gcf(a, x / 2.0)


def t_pdf(t, df):
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    return c * (1 + t * t / df) ** (-(df + 1) / 2)


def p_simpson(t0, df, n=20000):
    """数值积分法双侧 p（Simpson 公式，与连分式互相独立的计算通道）。"""
    hi = 60.0
    h = (hi - t0) / n
    s = t_pdf(t0, df) + t_pdf(hi, df)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * t_pdf(t0 + i * h, df)
    return 2 * s * h / 3


# ---------------- 数据读取（CSV / SQLite） ----------------
def read_rows_csv(path):
    """CSV → 行列表 [(行号, group, value)]。表头须含 group,value（--paired 时建议含 pair）。"""
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        fields = [x.strip().lower() for x in (rd.fieldnames or [])]
        if not any("group" in x for x in fields):
            sys.exit(f"错误：CSV 表头需含 group 列，实际表头 {rd.fieldnames}（数据库导出请先统一列名，或用 --sqlite 直接读库）")
        for i, row in enumerate(rd, start=2):
            g = (row.get("group") or "").strip()
            v = (row.get("value") or "").strip()
            pair = ""
            for k, vv in row.items():
                if k and k.strip().lower() == "pair":
                    pair = (vv or "").strip()
            rows.append((i, g, v, pair))
    return rows


def sqlite_field_report(conn):
    """SQLite 字段口径报告：表、列、声明类型、行数、NULL 计数（brief 七类情形之数据库字段）。"""
    lines = ["== 数据库字段口径报告 =="]
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    lines.append(f"表清单: {tables}")
    for t in tables:
        try:
            n = conn.execute(f"SELECT COUNT(*) FROM \"{t}\"").fetchone()[0]
            cols = conn.execute(f'PRAGMA table_info("{t}")').fetchall()
            coltxt = []
            for c in cols:
                name, ctype = c[1], (c[2] or "未声明")
                nulls = conn.execute(f'SELECT COUNT(*) FROM "{t}" WHERE "{name}" IS NULL').fetchone()[0]
                coltxt.append(f"{name}({ctype}{'' if nulls == 0 else f', NULL {nulls}'} )")
            lines.append(f"表 {t}: {n} 行；列: {'; '.join(coltxt)}")
        except sqlite3.Error as e:
            lines.append(f"表 {t}: 读取失败（{e}）")
    lines.append("注：字段声明类型/单位若不明确（μg 还是 mg、字符串还是数值），请先核对数据字典并在报告注明单位，不要硬算。")
    return lines, tables


def read_rows_sqlite(path, table=None, group_col=None, value_col=None, sql=None):
    """SQLite → 行列表 + 字段口径报告。连接/查询失败友好报错（异常处置维度）。"""
    try:
        conn = sqlite3.connect(path)
    except sqlite3.Error as e:
        sys.exit(f"错误：数据库连接失败（{e}）；请确认文件路径与格式，不重试硬闯")
    try:
        rep_lines, tables = sqlite_field_report(conn)
        print("\n".join(rep_lines))
        if sql:
            cur = conn.execute(sql)
        else:
            if not table:
                sys.exit(f"错误：--sqlite 需要给出 --sql 查询，或 --table（该库有表 {tables}）")
            if not group_col or not value_col:
                cols = [c[1] for c in conn.execute(f'PRAGMA table_info("{table}")')]
                sys.exit(f"错误：--sqlite --table 还需 --group-col 与 --value-col（表 {table} 的列: {cols}）；"
                         f"字段口径不明时请先查数据字典或向使用者确认单位，不要硬算")
            cols = [c[1] for c in conn.execute(f'PRAGMA table_info("{table}")')]
            missing = [c for c in (group_col, value_col) if c not in cols]
            if missing:
                sys.exit(f"错误：列 {missing} 不在表 {table} 中（实际列: {cols}）；"
                         f"注意 SQLite 会把不存在的双引号标识符当字符串字面量，必须先核对列名，不硬算")
            cur = conn.execute(f'SELECT "{group_col}", "{value_col}" FROM "{table}"')
        rows = [(i, ("" if r[0] is None else str(r[0]).strip()),
                 ("" if r[1] is None else str(r[1]).strip()), "") for i, r in enumerate(cur, 1)]
        conn.close()
    except sqlite3.Error as e:
        sys.exit(f"错误：数据库查询失败（{e}）；检查表名/列名（字段口径报告已列出实际表与列），如实报告后停止")
    return rows


def rank_avg(xs):
    """平均秩（并列取平均）。返回与 xs 等长的秩列表。"""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    return ranks


def tie_term(vals):
    """并列校正项 Σ(t³−t)。"""
    counts = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    return sum(t ** 3 - t for t in counts.values() if t > 1)


# ---------------- 清洗与分组 ----------------
def clean_and_group(rows, dedup, outlier):
    """共用清洗：缺失/重复/非数字逐行留痕；返回数值组、分类计数、清洗字典、非数字行数。
    duplicates 对数值数据是待删的重复记录，对分类数据是真实观测（计数），语义在调用处区分。"""
    clean = {"total_rows": len(rows), "missing_rows": [], "nonnumeric_rows": [], "duplicate_rows": [],
             "outliers": {}}
    seen = {}
    numeric = {}
    cat_counts = {}
    n_num = 0
    for i, g, v, _pair in rows:
        if not g or not v:
            clean["missing_rows"].append({"line": i, "group": g or "(空)", "value": v or "(空)"})
            continue
        is_first = (g, v) not in seen
        if is_first:
            seen[(g, v)] = i
        else:
            clean["duplicate_rows"].append({"line": i, "group": g, "value": v, "first_line": seen[(g, v)]})
        cat_counts.setdefault(g, {})
        cat_counts[g][v] = cat_counts[g].get(v, 0) + 1
        try:
            x = float(v)
        except ValueError:
            clean["nonnumeric_rows"].append({"line": i, "group": g, "value": v})
            continue
        numeric.setdefault(g, []).append((x, is_first))
        n_num += 1
    n_parsed = sum(len(v) for v in cat_counts.values())
    clean["numeric_frac"] = n_num / n_parsed if n_parsed else 0.0
    clean["policy"] = {"dedup": dedup, "outlier": outlier}
    groups = {}
    clean["policy"]["dropped_duplicates"] = 0
    clean["policy"]["dropped_outliers"] = {}
    for g, xs in numeric.items():
        vals = [x for x, _f in xs]
        s = sorted(vals)
        q1 = quantile_sorted(s, 0.25)
        q3 = quantile_sorted(s, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        kept_all = [x for x, first in xs if (dedup != "drop" or first)]
        n_dropped_g = len(xs) - len(kept_all)
        clean["policy"]["dropped_duplicates"] += n_dropped_g
        outs = [x for x in kept_all if x < lo or x > hi]
        clean["outliers"][g] = (lo, hi, outs)
        if outlier == "drop" and outs:
            kept_all = [x for x in kept_all if lo <= x <= hi]
            clean["policy"]["dropped_outliers"][g] = outs
        groups[g] = kept_all
    return groups, cat_counts, clean


def quantile_sorted(sorted_xs, q):
    """线性插值分位数（type-7 定义）。"""
    n = len(sorted_xs)
    if n == 1:
        return sorted_xs[0]
    pos = (n - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return sorted_xs[lo] + (pos - lo) * (sorted_xs[hi] - sorted_xs[lo])


def print_clean_report(clean, unit):
    u = f"（单位：{unit}）" if unit else ""
    print(f"\n== 数据清洗报告（共 {clean['total_rows']} 行数据）==")
    mr, nr, dr = clean["missing_rows"], clean["nonnumeric_rows"], clean["duplicate_rows"]
    CAP = 10  # 控制台逐行清单截断上限（完整逐行日志保留在 --json 的 cleaning 字段）
    if mr:
        cap_note = f"（共 {len(mr)} 行，控制台仅列前 {CAP} 行，完整清单见 --json 的 cleaning.missing_rows）" if len(mr) > CAP else ""
        print(f"缺失值：{len(mr)} 行（未参与计算，逐行如下{cap_note}）：")
        for r in mr[:CAP]:
            print(f"  - 第 {r['line']} 行 group={r['group']} value={r['value']}")
    else:
        print("缺失值：0 行")
    if nr:
        cap_note = f"（共 {len(nr)} 行，控制台仅列前 {CAP} 行，完整清单见 --json 的 cleaning.nonnumeric_rows）" if len(nr) > CAP else ""
        print(f"非数字：{len(nr)} 行{cap_note}：")
        for r in nr[:CAP]:
            print(f"  - 第 {r['line']} 行 group={r['group']} value={r['value']}")
    if dr:
        cap_note = f"（共 {len(dr)} 行，控制台仅列前 {CAP} 行，完整清单见 --json 的 cleaning.duplicate_rows）" if len(dr) > CAP else ""
        print(f"完全重复行（group+value 均相同）：{len(dr)} 行（首次出现行已列后）{cap_note}：")
        for r in dr[:CAP]:
            print(f"  - 第 {r['line']} 行 {r['group']},{r['value']}（与第 {r['first_line']} 行重复）")
    else:
        print("重复记录：0 行")
    pol = clean["policy"]
    if pol.get("dedup") == "drop" and pol.get("dropped_duplicates"):
        print(f"→ 重复处理：drop 模式，已删除 {pol['dropped_duplicates']} 行重复（保留首次出现）")
    else:
        print("→ 重复处理：report 模式，未删除任何行（--dedup drop 可删除）")
    any_out = {g: outs for g, (lo, hi, outs) in clean.get("outliers", {}).items() if outs}
    if any_out:
        for g, outs in any_out.items():
            lo, hi = clean["outliers"][g][0], clean["outliers"][g][1]
            print(f"异常值（IQR 法，组 {g}）：{len(outs)} 个 {outs}（正常范围 [{lo:.4f}, {hi:.4f}]{u}）")
    else:
        print("异常值（IQR 1.5×IQR）：0 个")
    if pol.get("outlier") == "drop" and pol.get("dropped_outliers"):
        total = sum(len(v) for v in pol["dropped_outliers"].values())
        print(f"→ 异常值处理：drop 模式，已删除 {total} 个（{pol['dropped_outliers']}）；删除后全部统计量基于保留样本")
    else:
        print("→ 异常值处理：report 模式，异常值保留在数据中（--outlier drop 可删除）")
    print("注：缺失/重复/异常一律先报告再处理，不做静默修改。")


def chart_advice(n_groups, skewed, unit):
    """图表选择建议（七类情形之五）：按组数与分布形态给出图型。"""
    u = f"（数值轴标注单位：{unit}）" if unit else ""
    print("\n== 图表选择建议 ==")
    if n_groups == 2:
        print("首选：带原始散点的箱线图（两组并列），叠加均值 ±95% CI 误差条；差异焦点是均值差与区间，不要只放柱状图。")
    else:
        print(f"首选：{n_groups} 组并列箱线图 + 均值 ±95% CI 误差条；两两比较结果用显著性标记标注在图上（注明校正方法）。")
    if skewed:
        print("分布偏斜（见正态性检验）：箱线图以中位数/四分位为主，避免只用均值柱状图掩盖偏态；可补中位数±IQR。")
    print(f"坐标与口径：y 轴从 0 或注明截断{u}；误差条说明是 95% CI 还是 SD，两者不要混用。")


def stats(xs):
    n = len(xs)
    m = sum(xs) / n
    s = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return n, m, s


def median(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


# ---------------- 统计假设检验（正态性 / 方差齐性） ----------------
def normal_k2(xs):
    """D'Agostino–Pearson K² 正态性检验（偏度与峰度的联合变换，卡方 2 df）。
    返回 (K2, p)；n<8 或方差为 0 返回 None（样本太小，不可靠）。"""
    n = len(xs)
    if n < 8:
        return None
    m = sum(xs) / n
    m2 = sum((x - m) ** 2 for x in xs) / n
    if m2 == 0:
        return None
    m3 = sum((x - m) ** 3 for x in xs) / n
    m4 = sum((x - m) ** 4 for x in xs) / n
    g1 = m3 / m2 ** 1.5
    b2 = m4 / m2 ** 2
    # 偏度变换（D'Agostino 1970）
    beta2 = 3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3) / ((n - 2.0) * (n + 5) * (n + 7) * (n + 9))
    W2 = -1 + math.sqrt(2 * (beta2 - 1))
    delta = 1 / math.sqrt(0.5 * math.log(W2))
    alpha = math.sqrt(2 / (W2 - 1))
    y = g1 * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    z1 = delta * math.log(y / alpha + math.sqrt((y / alpha) ** 2 + 1))
    # 峰度变换（D'Agostino–Pearson）
    E = 3.0 * (n - 1) / (n + 1)
    varb2 = 24.0 * n * (n - 2.0) * (n - 3.0) / ((n + 1) ** 2 * (n + 3.0) * (n + 5.0))
    xk = (b2 - E) / math.sqrt(varb2)
    sb1 = 6.0 * (n * n - 5 * n + 2) / ((n + 7.0) * (n + 9.0)) * math.sqrt((n + 1.0) * (n + 3.0) / (n * (n - 2.0) * (n - 3.0)))
    A = 6.0 + 8.0 / sb1 * (2.0 / sb1 + math.sqrt(1 + 4.0 / (sb1 ** 2)))
    term1 = 1 - 2 / (9.0 * A)
    denom = 1 + xk * math.sqrt(2 / (A - 4.0))
    term2 = math.copysign(((1 - 2.0 / A) / abs(denom)) ** (1 / 3.0), denom) if denom != 0 else float("nan")
    z2 = (term1 - term2) / math.sqrt(0.5 / A)
    k2 = z1 * z1 + z2 * z2
    return k2, chi2_upper_p(k2, 2)


def one_way_F(zz):
    """对一组列表做单因素 F 检验，返回 (F, df1, df2, p)。"""
    k = len(zz)
    N = sum(len(z) for z in zz)
    gm = sum(x for z in zz for x in z) / N
    ssb = sum(len(z) * (sum(z) / len(z) - gm) ** 2 for z in zz)
    ssw = sum((x - sum(z) / len(z)) ** 2 for z in zz for x in z)
    df1, df2 = k - 1, N - k
    if ssw == 0 or df1 < 1 or df2 < 1:
        return None
    F = (ssb / df1) / (ssw / df2)
    return F, df1, df2, f_upper_p(F, df1, df2)


def brown_forsythe(groups, alpha):
    """Brown-Forsythe（中位数 Levene）方差齐性检验：对 |x−组中位数| 做单因素 F。"""
    zz = [[abs(x - median(g)) for x in g] for g in groups]
    res = one_way_F(zz)
    if res is None:
        return None
    F, df1, df2, p = res
    ok = p >= alpha
    print(f"方差齐性（Brown-Forsythe，中位数 Levene）：F({df1:.0f},{df2:.0f})={F:.4f}，p={p:.4f} → "
          + ("未见明显异方差 ✓" if ok else "⚠️方差不齐（p<α）→ 已用不假定等方差的方法（Welch/Kruskal–Wallis）"))
    return {"method": "brown_forsythe", "F": F, "df": [df1, df2], "p": p, "homogeneous": ok}


def assumption_section(groups, alpha):
    """正态性（K²）+ 方差齐性（Brown-Forsythe），打印并返回结构化结果。"""
    print("\n== 统计假设检验 ==")
    norm = {}
    skewed = []
    for name, xs in groups:
        r = normal_k2(xs)
        if r is None:
            print(f"{name}: n={len(xs)}（<8），K² 正态性检验不可靠 → 以置换检验方向为主要参考")
            norm[name] = None
        else:
            k2, p = r
            ok = p > alpha
            if not ok:
                skewed.append(name)
            print(f"{name}: D'Agostino–Pearson K²={k2:.3f}，p={p:.4f} → " + ("未见明显偏离正态 ✓" if ok else "⚠️拒绝正态（p≤α）→ 非参数方法优先"))
            norm[name] = {"K2": k2, "p": p, "normal_assumed": ok}
    bf = brown_forsythe([xs for _, xs in groups], alpha) if len(groups) >= 2 else None
    return {"normality_k2": norm, "variance_homogeneity": bf, "skewed_groups": skewed}


# ---------------- 两组检验 ----------------
def welch(x1, x2):
    n1, m1, s1 = stats(x1)
    n2, m2, s2 = stats(x2)
    v1, v2 = s1 * s1 / n1, s2 * s2 / n2
    se = math.sqrt(v1 + v2)
    diff = m1 - m2
    t = diff / se
    df = (v1 + v2) ** 2 / (v1 * v1 / (n1 - 1) + v2 * v2 / (n2 - 1))
    sp = math.sqrt(((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2))
    return dict(n1=n1, m1=m1, s1=s1, n2=n2, m2=m2, s2=s2, v1=v1, v2=v2, se=se, diff=diff, t=t, df=df,
                p=t_two_tail_p(abs(t), df), sp=sp, d=diff / sp)


def perm_p(xs1, xs2, obs_diff, n_perm=10000, seed=42):
    rnd = random.Random(seed)
    pool = xs1 + xs2
    n1 = len(xs1)
    cnt = 0
    for _ in range(n_perm):
        rnd.shuffle(pool)
        d = sum(pool[:n1]) / n1 - sum(pool[n1:]) / (len(pool) - n1)
        if abs(d) >= abs(obs_diff):
            cnt += 1
    return (cnt + 1) / (n_perm + 1)


def mannwhitney(x1, x2):
    """Mann–Whitney U（正态近似 + 并列校正 + 连续性校正）；效应量 rank-biserial。"""
    allv = x1 + x2
    ranks = rank_avg(allv)
    n1, n2 = len(x1), len(x2)
    r1 = sum(ranks[:n1])
    U1 = r1 - n1 * (n1 + 1) / 2
    U2 = n1 * n2 - U1
    mu = n1 * n2 / 2
    N = n1 + n2
    tie = tie_term(allv)
    sigma2 = n1 * n2 / 12 * ((N + 1) - tie / (N * (N - 1)))
    sigma = math.sqrt(max(sigma2, 1e-12))
    z = (U1 - mu - (0.5 if U1 >= mu else -0.5)) / sigma
    p = math.erfc(abs(z) / math.sqrt(2))
    r_rb = 2 * U1 / (n1 * n2) - 1
    return {"U1": U1, "U2": U2, "mu_U": mu, "sigma_U": sigma, "z": z, "p": p,
            "rank_biserial": r_rb, "median1": median(x1), "median2": median(x2),
            "n1": n1, "n2": n2, "ties_corrected": tie}


def print_mannwhitney(g1, g2, x1, x2, mw, alpha, unit):
    u = f"（单位：{unit}）" if unit else ""
    higher = g1 if mw["median1"] > mw["median2"] else g2
    print(f"\n== Mann–Whitney U 检验（秩和；正态近似，并列已校正，连续性校正 ±0.5）==")
    print(f"中位数 {g1}={mw['median1']:.4f}{u}，{g2}={mw['median2']:.4f}{u}（秩检验描述中位数差异，非均值）")
    print(f"U1={mw['U1']:.1f}，U2={mw['U2']:.1f}；期望 μ_U=n1n2/2={mw['mu_U']:.1f}；并列校正项 Σ(t³−t)={mw['ties_corrected']:.0f}")
    print(f"z = {mw['z']:.4f}，双侧 p = {mw['p']:.5f}（正态近似；n1、n2 各 <8 时近似偏粗，已如实标注）")
    rb = mw["rank_biserial"]
    level = "小" if abs(rb) < 0.3 else ("中" if abs(rb) < 0.5 else "大")
    print(f"效应量 rank-biserial r = {rb:+.3f}（{level}；符号约定：r>0 表示 {g1} 随机占优/取值偏高，r<0 表示 {g2} 占优）")
    if min(mw["n1"], mw["n2"]) < 8:
        print(f"⚠️最小组 n={min(mw['n1'], mw['n2'])}（<8）：正态近似偏粗，结论以置信区间与效应量方向为主，建议补样或用置换检验复核")
    if mw["p"] < alpha:
        print(f"✔ p={mw['p']:.4f} < {alpha}：{higher} 的取值系统性偏高（秩意义下），效应量{level}（r={abs(rb):.2f}）。")
    else:
        print(f"✘ p={mw['p']:.4f} ≥ {alpha}：尚不能认为两组分布位置有差异；不显著≠无差异。")
    return {"significant": mw["p"] < alpha}


def judge_pair(g1, g2, x1, x2, alpha, args, label="", unit=None):
    u = f"（单位：{unit}）" if unit else ""
    w = welch(x1, x2)
    n1, n2, df, se, diff = w["n1"], w["n2"], w["df"], w["se"], w["diff"]
    tcrit = t_two_tail_quantile(alpha, df)
    lo, hi = diff - tcrit * se, diff + tcrit * se
    print(f"\n== 验算区（Welch t，中间量可核对）{label} ==")
    print(f"s1²/n1 = {w['s1']:.4f}²/{n1} = {w['v1']:.6f}")
    print(f"s2²/n2 = {w['s2']:.4f}²/{n2} = {w['v2']:.6f}")
    print(f"SE = sqrt({w['v1']:.6f}+{w['v2']:.6f}) = {se:.6f}")
    print(f"均值差 {g1}−{g2} = ({w['m1']:.4f}−{w['m2']:.4f}) = {diff:+.4f}{u}")
    print(f"t = {diff:+.4f}/{se:.6f} = {w['t']:.4f}")
    print(f"df(Welch–Satterthwaite) = ({w['v1']:.6f}+{w['v2']:.6f})²/({w['v1']:.6f}²/{n1 - 1}+{w['v2']:.6f}²/{n2 - 1}) = {df:.3f}")
    print(f"双侧 p（不完全 Beta 函数自算，未用 scipy）= {w['p']:.5f}（检验水平 α={alpha}）")
    print(f"均值差 {100 * (1 - alpha):.0f}% 置信区间 = {diff:+.4f} ± {tcrit:.4f}×{se:.6f} = [{lo:+.4f}, {hi:+.4f}]{u}")

    p_num = p_simpson(abs(w["t"]), df)
    rel = abs(p_num - w["p"]) / max(w["p"], 1e-12) * 100
    print("\n== 交叉核对 1：数值积分法（Simpson，确定性通道）==")
    print(f"数值积分 p = {p_num:.5f}；与解析 p 相对偏差 = {rel:.2f}%"
          + ("（自洽 ✓）" if rel < 1 else "（⚠️不自洽，勿引用解析 p）"))
    consistent = rel < 1

    perm_p_val = None
    if not args.skip_perm:
        perm_p_val = perm_p(x1, x2, diff, args.nperm, args.seed)
        print(f"\n== 交叉核对 2：置换检验（seed={args.seed}, {args.nperm} 次重排，非参数参考）==")
        print(f"置换 p = {perm_p_val:.5f}。小样本时置换分布与 t 近似本就有差异，且小 p 受蒙特卡洛噪声影响大，仅作参考不做硬判定。")

    d = w["d"]
    level = "小" if abs(d) < 0.5 else ("中" if abs(d) < 0.8 else "大")
    se_d = math.sqrt((n1 + n2) / (n1 * n2) + d * d / (2 * (n1 + n2)))
    dlo, dhi = d - 1.96 * se_d, d + 1.96 * se_d
    print("\n== 效应量 ==")
    print(f"合并标准差 s_p = {w['sp']:.4f}{u}；Cohen's d = (均值差 {g1}−{g2})/s_p = {d:+.3f}（{level}效应；"
          f"符号约定：d>0 表示 {g1} 均值更高，d<0 表示 {g2} 更高）")
    print(f"d 的 95% 置信区间（大样本近似，SE=√((n1+n2)/(n1n2)+d²/(2(n1+n2)))）= [{dlo:+.3f}, {dhi:+.3f}]；"
          f"口径：标准化均值差，无量纲，方向 = 第 1 组 − 第 2 组")

    sig = w["p"] < alpha
    higher, lower = (g1, g2) if diff > 0 else (g2, g1)
    print(f"\n== 人话结论 ==")
    if sig:
        print(f"✔ p={w['p']:.4f} < {alpha}：{higher} 的均值高于 {lower}，差 {abs(diff):.4f}{u}"
              f"（均值差 {g1}−{g2} 的 {100 * (1 - alpha):.0f}% 置信区间 [{lo:+.4f}, {hi:+.4f}]{u}，不含 0），"
              f"效应量{level}（d={abs(d):.2f}）。")
    else:
        print(f"✘ p={w['p']:.4f} ≥ {alpha}：尚不能认为两组有差异；p 不显著不代表“无差异”，"
              f"可能是功效不够（置信区间 [{lo:+.4f}, {hi:+.4f}]{u} 显示差异可能的范围）。")
    if min(n1, n2) < 10:
        print(f"⚠️注意：最小组样本量仅 {min(n1, n2)}（<10），结论稳健性有限，建议参考下方功效附录。")
    if not consistent:
        print("⚠️解析 p 与数值积分不自洽，本页结论暂不可引用。")

    chart_advice(2, False, unit)
    extras = {"ci": [lo, hi], "tcrit": tcrit, "p_numeric": p_num, "p_consistent": consistent,
              "perm_p": perm_p_val, "d_ci": [dlo, dhi],
              "significant": sig, "higher_group": higher if sig else None}
    return w, extras


# ---------------- 配对设计 ----------------
def paired_analysis(rows, alpha, args, unit):
    """--paired：CSV 需 pair,group,value 三列。缺一侧的 pair 剔除并留痕。"""
    u = f"（单位：{unit}）" if unit else ""
    pairs = {}
    for i, g, v, pid in rows:
        if not pid:
            continue
        if not g or not v:
            pairs.setdefault(pid, {})["__missing__"] = (i, v or "(空)")
            continue
        pairs.setdefault(pid, {})[g] = (i, v)
    gs = sorted({g for d in pairs.values() for g in d if g != "__missing__"})
    if len(gs) != 2:
        sys.exit(f"错误：--paired 需要恰好 2 组，实际出现 {len(gs)} 组: {gs}")
    g1, g2 = gs
    x1, x2, used, dropped = [], [], [], []
    for pid in sorted(pairs, key=lambda s: (len(s), s)):
        d = pairs[pid]
        if "__missing__" in d:
            dropped.append((pid, "缺失/空值行"))
            continue
        if len(d) != 2:
            dropped.append((pid, "缺一侧"))
            continue
        try:
            a = float(d[g1][1]); b = float(d[g2][1])
        except ValueError:
            dropped.append((pid, "含非数字"))
            continue
        x1.append(a); x2.append(b); used.append(pid)
    n_pairs = len(x1)
    print(f"\n== 配对结构 ==\n配对 ID {len(pairs)} 个 → 有效配对 {n_pairs} 对；剔除 {len(dropped)} 对（{[f'{p}:{r}' for p, r in dropped] or '无'}）")
    if n_pairs < 6:
        print(f"⚠️有效配对仅 {n_pairs} 对（<6）：配对检验功效有限，结论按参考处理")
    diffs = [a - b for a, b in zip(x1, x2)]
    nd, md, sd_ = stats(diffs)
    if nd < 2 or sd_ == 0:
        sys.exit("错误：有效配对 <2 或差值方差为 0，拒绝给结论")
    se = sd_ / math.sqrt(nd)
    t = md / se
    dfp = nd - 1
    p_t = t_two_tail_p(abs(t), dfp)
    tcrit = t_two_tail_quantile(alpha, dfp)
    lo, hi = md - tcrit * se, md + tcrit * se
    print(f"\n== 验算区（配对 t，差值 d={g1}−{g2}）==")
    print(f"差值均值 = {md:+.4f}{u}，差值样本标准差 = {sd_:.4f}{u}，SE = {sd_:.4f}/√{nd} = {se:.6f}")
    print(f"t = {md:+.4f}/{se:.6f} = {t:.4f}，df={dfp}，双侧 p = {p_t:.5f}")
    print(f"差值均值 {100 * (1 - alpha):.0f}% 置信区间 = [{lo:+.4f}, {hi:+.4f}]{u}")
    dz = md / sd_
    se_dz = math.sqrt(1 / nd + dz * dz / (2 * nd))
    dzlo, dzhi = dz - 1.96 * se_dz, dz + 1.96 * se_dz
    print(f"效应量 Cohen's dz = 差值均值/差值标准差 = {dz:+.3f}（95% CI [{dzlo:+.3f}, {dzhi:+.3f}]；方向 = {g1}−{g2}）")
    # Wilcoxon 符号秩
    nz = [(a - b) for a, b in zip(x1, x2) if a != b]
    n_w = len(nz)
    p_w = wres = None
    if n_w >= 6:
        absd = [abs(d) for d in nz]
        ranks = rank_avg(absd)
        Wp = sum(r for r, d in zip(ranks, nz) if d > 0)
        Wm = sum(r for r, d in zip(ranks, nz) if d < 0)
        mu = n_w * (n_w + 1) / 4
        sigma = math.sqrt(max(n_w * (n_w + 1) * (2 * n_w + 1) / 24 - tie_term([round(d, 12) for d in absd]) / 48, 1e-12))
        z = (Wp - mu - (0.5 if Wp >= mu else -0.5)) / sigma
        p_w = math.erfc(abs(z) / math.sqrt(2))
        r_rb = (Wp - Wm) / (n_w * (n_w + 1) / 2)
        wres = {"W_plus": Wp, "W_minus": Wm, "z": z, "p": p_w, "rank_biserial": r_rb, "n_pairs_nonzero": n_w}
        print(f"\n== Wilcoxon 符号秩（非参数参考；零差 {len(diffs) - n_w} 对不计秩）==")
        print(f"W+ = {Wp:.1f}，W− = {Wm:.1f}，z = {z:.4f}，双侧 p = {p_w:.5f}；配对 rank-biserial r = {r_rb:+.3f}（方向 = {g1}−{g2}）")
    else:
        print("\n== Wilcoxon 符号秩 == 非零差 <6 对，正态近似不可靠，跳过（以配对 t 与置换方向为准）")
    sig = p_t < alpha
    higher, lower = (g1, g2) if md > 0 else (g2, g1)
    if sig:
        print(f"\n== 人话结论 ==\n✔ p={p_t:.4f} < {alpha}：配对差值显著，{higher} 平均高于 {lower}，平均差 {abs(md):.4f}{u}"
              f"（差值均值 {100 * (1 - alpha):.0f}% CI [{lo:+.4f}, {hi:+.4f}] 不含 0），效应量 dz={abs(dz):.2f}。")
    else:
        print(f"\n== 人话结论 ==\n✘ p={p_t:.4f} ≥ {alpha}：尚不能认为配对差值异于 0；不显著≠无差异（CI [{lo:+.4f}, {hi:+.4f}] 给出差值可能范围）。")
    chart_advice(2, False, unit)
    result = {"mode": "paired", "paired_t": {"n_pairs": nd, "mean_diff": md, "sd_diff": sd_, "se": se, "t": t, "df": dfp,
                                             "p": p_t, "ci": [lo, hi], "cohen_dz": dz, "dz_ci": [dzlo, dzhi]},
              "wilcoxon_signed_rank": wres, "pairs_dropped": [{"pair": p, "reason": r} for p, r in dropped],
              "significant": sig, "higher_group": higher if sig else None}
    return result, g1, g2


# ---------------- 多组：方差分析 / Kruskal–Wallis ----------------
def boot_eta2(groups, n_boot, seed):
    """η² 的 bootstrap 置信区间（组内重抽样，percentile 法，seed 固定可复跑）。"""
    rnd = random.Random(seed)
    vals = []
    k = len(groups)
    for _ in range(n_boot):
        samp = [rnd.choices(g, k=len(g)) for g in groups]
        allv = [x for g in samp for x in g]
        N = len(allv)
        gm = sum(allv) / N
        ssb = sum(len(g) * (sum(g) / len(g) - gm) ** 2 for g in samp)
        sst = sum((x - gm) ** 2 for x in allv)
        vals.append(ssb / sst if sst > 0 else 0.0)
    vals.sort()
    return vals[int(0.025 * n_boot)], vals[int(0.975 * n_boot) - 1]


def anova(groups, alpha, unit, args, gstats):
    u = f"（单位：{unit}）" if unit else ""
    print("\n== 单因素方差分析（F 检验）+ 解释比例 ==")
    allv = [x for xs in groups.values() for x in xs]
    k = len(groups)
    N = len(allv)
    gm = sum(allv) / N
    ssb = sum(len(xs) * (sum(xs) / len(xs) - gm) ** 2 for xs in groups.values())
    ssw = sum((x - sum(xs) / len(xs)) ** 2 for xs in groups.values() for x in xs)
    sst = ssb + ssw
    df1, df2 = k - 1, N - k
    F = (ssb / df1) / (ssw / df2)
    p = f_upper_p(F, df1, df2)
    eta2 = ssb / sst if sst > 0 else 0.0
    msw = ssw / df2
    omega2 = (ssb - df1 * msw) / (sst + msw) if (sst + msw) > 0 else 0.0
    print(f"组间平方和 = {ssb:.4f}{u}²，组内平方和 = {ssw:.4f}{u}²；df1={df1}，df2={df2}")
    print(f"F = ({ssb:.4f}/{df1})/({ssw:.4f}/{df2}) = {F:.4f}，右尾 p = {p:.5f}")
    print("✔ 至少有一组均值与其他组不同" if p < alpha else "✘ 未发现组间均值差异（不显著≠相同）")
    print(f"效应量（解释比例）：η² = SS组间/SS总 = {eta2:.4f}（{eta2:.1%} 的总变异由组间差异解释）；"
          f"ω² = {omega2:.4f}（小样本/总体口径的无偏修正）")
    lo_e, hi_e = boot_eta2(list(groups.values()), args.nboot, args.seed)
    print(f"η² 的 95% bootstrap 置信区间（组内重抽样 {args.nboot} 次，seed={args.seed}，percentile 法）= [{lo_e:.4f}, {hi_e:.4f}]")
    print("口径说明：η² 为样本解释比例，ω² 更接近总体口径；两者都描述“组别这个因素解释了多少变异”，不是概率。")
    print("注：两两比较用 Bonferroni 校正后的探索性 Welch 检验，仅供定位差异来源；正式比较应预先指定。")
    m = k * (k - 1) / 2
    a_adj = alpha / m
    print(f"两两比较 {int(m)} 对，Bonferroni 校正后每对 α = {alpha}/{int(m)} = {a_adj:.5f}")
    pairs = []
    for g1, g2 in itertools.combinations(groups, 2):
        w = welch(groups[g1], groups[g2])
        mark = "✔" if w["p"] < a_adj else "✘"
        print(f"  {mark} {g1} vs {g2}: 均值差 {w['diff']:+.4f}{u}，p={w['p']:.5f}，d={w['d']:+.3f}")
        pairs.append({"pair": [g1, g2], "diff": w["diff"], "p": w["p"], "d": w["d"], "sig_bonferroni": w["p"] < a_adj})
    chart_advice(k, False, unit)
    return {"F": F, "df": [df1, df2], "p": p, "significant": p < alpha, "eta2": eta2, "omega2": omega2,
            "eta2_ci": [lo_e, hi_e], "pairs_bonferroni": pairs}


def kruskal(groups, alpha, unit):
    u = f"（单位：{unit}）" if unit else ""
    print("\n== Kruskal–Wallis 检验（非参数；不假定正态，秩意义下的组间差异）==")
    names = list(groups)
    allv = [x for xs in groups.values() for x in xs]
    ranks = rank_avg(allv)
    idx = 0
    R = {}
    for nm in names:
        n_j = len(groups[nm])
        R[nm] = sum(ranks[idx:idx + n_j])
        idx += n_j
    N = len(allv)
    k = len(names)
    H = 12.0 / (N * (N + 1)) * sum(R[nm] ** 2 / len(groups[nm]) for nm in names) - 3 * (N + 1)
    tie = tie_term([round(x, 12) for x in allv])
    if tie:
        H = H / (1 - tie / (N ** 3 - N))
    p = chi2_upper_p(H, k - 1)
    eta2_h = (H - k + 1) / (N - k) if N > k else 0.0
    print(f"各组平均秩: " + "，".join(f"{nm}={R[nm] / len(groups[nm]):.2f}" for nm in names))
    print(f"H = {H:.4f}（并列校正 Σ(t³−t)={tie:.0f}），df={k - 1}，p = {p:.5f}（卡方近似，N 或最小组 n 很小时近似偏粗）")
    print("✔ 至少有一组分布位置不同" if p < alpha else "✘ 未发现组间位置差异（不显著≠相同）")
    print(f"效应量 η²_H = (H−k+1)/(N−k) = {eta2_h:.4f}（秩变异中由组间解释的比例，口径与 ANOVA 的 η² 不同，不直接比大小）")
    m = k * (k - 1) / 2
    a_adj = alpha / m
    print(f"两两 Mann–Whitney U {int(m)} 对，Bonferroni 校正后每对 α = {alpha}/{int(m)} = {a_adj:.5f}（探索性定位差异来源）")
    pairs = []
    for g1, g2 in itertools.combinations(names, 2):
        mw = mannwhitney(groups[g1], groups[g2])
        mark = "✔" if mw["p"] < a_adj else "✘"
        print(f"  {mark} {g1} vs {g2}: 中位数 {median(groups[g1]):.4f} vs {median(groups[g2]):.4f}{u}，p={mw['p']:.5f}，rank-biserial r={mw['rank_biserial']:+.3f}")
        pairs.append({"pair": [g1, g2], "p": mw["p"], "rank_biserial": mw["rank_biserial"], "sig_bonferroni": mw["p"] < a_adj})
    chart_advice(k, True, unit)
    return {"H": H, "df": k - 1, "p": p, "significant": p < alpha, "eta2_H": eta2_h, "pairs_bonferroni": pairs}


# ---------------- 分类数据：卡方独立性 + Cramér's V ----------------
def chisq_analysis(cat_counts, alpha, unit):
    """group × value 列联表卡方独立性检验 + Cramér's V 关联强度。"""
    print("\n== 分类数据：卡方独立性检验（group × value 列联表）==")
    groups = list(cat_counts)
    cats = sorted({c for g in cat_counts for c in cat_counts[g]})
    if len(groups) < 2 or len(cats) < 2:
        sys.exit(f"错误：卡方独立性检验需要 ≥2 组且 ≥2 个类别，实际 {len(groups)} 组 × {len(cats)} 类")
    table = [[cat_counts[g].get(c, 0) for c in cats] for g in groups]
    N = sum(sum(r) for r in table)
    print("观测频数表（行=组，列=类别）：")
    print("| 组 | " + " | ".join(str(c) for c in cats) + " | 合计 |")
    print("|---|" + "---|" * (len(cats) + 1))
    for g, row in zip(groups, table):
        print(f"| {g} | " + " | ".join(str(x) for x in row) + f" | {sum(row)} |")
    rowtot = [sum(r) for r in table]
    coltot = [sum(table[i][j] for i in range(len(groups))) for j in range(len(cats))]
    chi2 = 0.0
    small = []
    for i in range(len(groups)):
        for j in range(len(cats)):
            e = rowtot[i] * coltot[j] / N
            if e > 0:
                chi2 += (table[i][j] - e) ** 2 / e
            if e < 5:
                small.append((groups[i], cats[j], e))
    df = (len(groups) - 1) * (len(cats) - 1)
    if df < 1:
        sys.exit("错误：列联表退化（单行或单列），无法检验独立性")
    p = chi2_upper_p(chi2, df)
    V = math.sqrt(chi2 / (N * min(len(groups) - 1, len(cats) - 1)))
    print(f"χ² = {chi2:.4f}，df = {df}，p = {p:.5f}（卡方近似；期望频数 <5 的单元格 {len(small)} 个"
          + ("，近似偏粗，建议 Fisher 精确检验（本脚本未实现，如实标注待确认）" if small else "）"))
    if p < alpha:
        print(f"✔ p={p:.4f} < {alpha}：组别与类别不独立（不同组的类别构成有差异）。")
    else:
        print(f"✘ p={p:.4f} ≥ {alpha}：未发现组别与类别的关联（不显著≠无关）。")
    v_level = "弱" if V < 0.1 else ("中等" if V < 0.3 else ("较强" if V < 0.5 else "强"))
    print(f"效应量（关联强度）：Cramér's V = √(χ²/(N·min(r−1,c−1))) = {V:.4f}（{v_level}）"
          "；口径：0=无关联，1=完全关联，受表维度影响，跨表比较需谨慎")
    print("图表建议：分类数据用分组/堆积柱状图（频数或百分比），不要用均值±CI 误差条。")
    return {"chi2": chi2, "df": df, "p": p, "cramers_v": V, "n": N,
            "table": {g: dict(zip(cats, row)) for g, row in zip(groups, table)},
            "small_expected_cells": len(small), "significant": p < alpha}


# ---------------- 相关分析 ----------------
def corr_analysis(path, alpha, unit):
    """--corr：CSV 两列数值 x,y → Pearson r（Fisher z CI）+ Spearman ρ。"""
    u = f"（单位：{unit}）" if unit else ""
    xs, ys = [], []
    with open(path, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        fields = [x for x in (rd.fieldnames or [])]
        if len(fields) < 2:
            sys.exit(f"错误：--corr 需要 ≥2 列数值，实际表头 {fields}")
        for row in rd:
            try:
                xs.append(float(row[fields[0]]))
                ys.append(float(row[fields[1]]))
            except (ValueError, TypeError):
                continue
    n = len(xs)
    if n < 4:
        sys.exit(f"错误：有效数值对仅 {n}（<4），相关系数不可估计")
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    if sxx == 0 or syy == 0:
        sys.exit("错误：某列方差为 0，相关系数未定义")
    r = sxy / math.sqrt(sxx * syy)
    t = r * math.sqrt((n - 2) / max(1 - r * r, 1e-24))
    p = t_two_tail_p(abs(t), n - 2)
    zcrit = t_two_tail_quantile(alpha, 1e9)
    z = math.atanh(r)
    se = 1 / math.sqrt(n - 3)
    rlo, rhi = math.tanh(z - zcrit * se), math.tanh(z + zcrit * se)
    print(f"\n== 相关分析（n={n} 对，列 {fields[0]} × {fields[1]}）==")
    print(f"Pearson r = {r:+.4f}；t = {t:.4f}（df={n - 2}），双侧 p = {p:.5f}")
    print(f"r 的 {100 * (1 - alpha):.0f}% 置信区间（Fisher z 变换，SE=1/√(n−3)）= [{rlo:+.4f}, {rhi:+.4f}]")
    lv = "弱" if abs(r) < 0.3 else ("中等" if abs(r) < 0.5 else ("较强" if abs(r) < 0.7 else "强"))
    print(f"解读：线性相关{lv}（|r|={abs(r):.2f}）；相关≠因果，且 r 只量线性关系，曲线关系需看散点图。")
    rx, ry = rank_avg(xs), rank_avg(ys)
    mrx, mry = sum(rx) / n, sum(ry) / n
    sxy2 = sum((a - mrx) * (b - mry) for a, b in zip(rx, ry))
    sxx2 = sum((a - mrx) ** 2 for a in rx)
    syy2 = sum((b - mry) ** 2 for b in ry)
    rho = sxy2 / math.sqrt(sxx2 * syy2) if sxx2 > 0 and syy2 > 0 else float("nan")
    t2 = rho * math.sqrt((n - 2) / max(1 - rho * rho, 1e-24))
    p2 = t_two_tail_p(abs(t2), n - 2)
    print(f"Spearman ρ = {rho:+.4f}（秩相关，对偏态/离群点稳健），双侧 p ≈ {p2:.5f}（t 近似）")
    if abs(rho - r) > 0.1:
        print("⚠️ρ 与 r 差距 >0.1：关系可能非线性或受离群点影响，先画散点图再下结论")
    print("图表建议：先散点图（叠加拟合线）看形状与离群点；n 大时加深色密度热区；不要用双 y 轴伪装因果。")
    return {"n": n, "pearson_r": r, "p": p, "r_ci": [rlo, rhi], "spearman_rho": rho, "spearman_p": p2,
            "significant": p < alpha}


# ---------------- 自动选检验 ----------------
def auto_select_two(groups, alpha, assump, paired):
    """两组 --auto：按配对结构/正态性(K²)/方差齐性(BF) 选检验，决策依据全部打印。"""
    g1, g2 = list(groups)
    x1, x2 = groups[g1], groups[g2]
    norm1 = assump["normality_k2"].get(g1)
    norm2 = assump["normality_k2"].get(g2)
    homo = bool(assump["variance_homogeneity"] and assump["variance_homogeneity"]["homogeneous"])
    print("\n== 自动选检验（决策依据）==")
    if paired:
        ok1 = norm1 and norm1["normal_assumed"]
        reason = f"配对设计；两组各自正态 K² 判定：{g1}={'近似正态' if ok1 else '非正态/不可判定'}"
        print(reason)
        if ok1:
            print(f"→ 选配对 t 检验（差值近似正态）；Wilcoxon 符号秩同页输出作非参数参考")
            return "paired_t"
        print(f"→ 配对 t 仍为主检验（差值正态性未拒绝或样本小不可判定），Wilcoxon 符号秩作交叉参考；两者结论矛盾时以 Wilcoxon 方向为准并如实标注")
        return "paired_t"
    ok_norm = bool(norm1 and norm1["normal_assumed"] and norm2 and norm2["normal_assumed"])
    print(f"正态性：{g1}={('K² p=%.4f → 近似正态' % norm1['p']) if norm1 and norm1['normal_assumed'] else '非正态或不可判定'}；"
          f"{g2}={('K² p=%.4f → 近似正态' % norm2['p']) if norm2 and norm2['normal_assumed'] else '非正态或不可判定'}；"
          f"方差齐性：{'齐' if homo else '不齐或不可判定'}")
    if ok_norm:
        print(f"→ 两组近似正态 → 选 Welch t（无论方差是否齐，Welch 都不假定等方差，是两组的稳健默认）")
        return "welch_t"
    print(f"→ 至少一组非正态/不可判定 → 选 Mann–Whitney U（秩比较，不依赖正态）；Welch t 结果同页作参考")
    return "mannwhitney"


def auto_select_multi(groups, alpha, assump):
    """≥3 组 --auto：正态且齐 → ANOVA；否则 Kruskal–Wallis。"""
    all_normal = all(v and v["normal_assumed"] for v in assump["normality_k2"].values()) and len(assump["normality_k2"]) == len(groups)
    homo = bool(assump["variance_homogeneity"] and assump["variance_homogeneity"]["homogeneous"])
    print("\n== 自动选检验（决策依据）==")
    print(f"全部 {len(groups)} 组 K² 均未拒绝正态：{all_normal}；方差齐性（Brown-Forsythe）：{'齐' if homo else '不齐或不可判定'}")
    if all_normal and homo:
        print("→ 正态且方差齐 → 选单因素方差分析（η²/ω² + bootstrap CI + Bonferroni 两两 Welch）")
        return "anova"
    print("→ 非正态或方差不齐 → 选 Kruskal–Wallis（秩检验，不依赖正态/等方差）+ 两两 MWU Bonferroni")
    return "kruskal"


# ---------------- 功效 / 样本量 ----------------
def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def power_at(n, delta, sd, alpha):
    """每组 n 个样本时双侧 t 检验的功效（非中心 t 的正态近似）。"""
    z_a = t_two_tail_quantile(alpha, df=1e9)
    ncp = abs(delta) / (sd * math.sqrt(2.0 / n))
    return phi(ncp - z_a)


def required_n(delta, sd, alpha, target):
    """正态近似初值 + t 分位数迭代修正；返回 (最小达标 n, 迭代记录)。"""
    z_a = t_two_tail_quantile(alpha, df=1e9)
    z_b = t_two_tail_quantile(1 - target, df=1e9)
    n0 = math.ceil(2 * (z_a + z_b) ** 2 * sd ** 2 / delta ** 2)
    log = [f"初值（正态近似）: n = 2×({z_a:.3f}+{z_b:.3f})²×{sd:.3f}²/{delta:.3f}² = {n0}"]
    n = max(n0, 2)
    for i in range(1, 51):
        p = power_at(n, delta, sd, alpha)
        log.append(f"迭代 {i}: n={n} → 功效={p:.4f}" + ("（达标）" if p >= target else ""))
        if p >= target:
            break
        n += 1
    while n > 2 and power_at(n - 1, delta, sd, alpha) >= target:
        n -= 1
        log.append(f"向下收缩: n={n} → 功效={power_at(n, delta, sd, alpha):.4f}（仍达标）")
    return n, log


def print_plan(delta, sd, alpha, target, nlist, source):
    print(f"\n== 功效/样本量附录（α={alpha}，目标功效={target}；δ 与 σ 来源：{source}）==")
    n, log = required_n(delta, sd, alpha, target)
    for line in log:
        print("  " + line)
    if n > 500:
        print(f"每组需要 {n} 个样本（>500），该效应量在常规实验量级下不现实，建议增大目标差异或降低功效要求后重估。")
        return
    print(f"{'每组n':>6} | {'功效':>8}")
    for nv in nlist:
        p = power_at(nv, delta, sd, alpha)
        print(f"{nv:>6} | {p:>8.4f}" + (" ←达标线" if nv == n else ""))
    print(f"✔ 要以 ≥{target:.0%} 的把握检出 {delta:.3f} 的差异（双侧 α={alpha}），每组至少测 {n} 个样本（共 {2 * n} 个）。")
    print("前提：两组方差相近、数据近似正态、样本独立；功效用非中心 t 的正态近似计算，n 很小时略偏乐观。")
    return f"每组至少 {n} 个样本（α={alpha}，目标功效 {target}，δ={delta:.3f}，σ={sd:.3f}）"


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser(description="实验组间裁判 v3：清洗前置 + 假设检验 + 自动选检验 + 多数据源")
    ap.add_argument("csv", nargs="?", help="数据文件路径：CSV（group,value 两列；--paired 时 pair,group,value；--corr 时 x,y 两列）或 SQLite 数据库（配 --sqlite 开关）")
    ap.add_argument("--sqlite", action="store_true", help="把位置参数当作 SQLite 数据库读取（配 --table/--group-col/--value-col 或 --sql）")
    ap.add_argument("--table", default=None, help="SQLite 表名（配合 --group-col/--value-col）")
    ap.add_argument("--group-col", default=None, help="SQLite 分组列名")
    ap.add_argument("--value-col", default=None, help="SQLite 数值/类别列名")
    ap.add_argument("--sql", default=None, help="SQLite 自定义查询（SELECT 组列, 值列 FROM …）")
    ap.add_argument("--alpha", type=float, default=0.05, help="显著性水平（默认 0.05）")
    ap.add_argument("--auto", action="store_true", help="自动选检验（按正态性/方差齐性/配对结构决策，依据打印）")
    ap.add_argument("--paired", action="store_true", help="配对设计（CSV 需 pair,group,value 三列）")
    ap.add_argument("--categorical", action="store_true", help="强制按分类数据处理（卡方独立性 + Cramér's V）")
    ap.add_argument("--corr", action="store_true", help="相关分析模式（CSV 两列数值 x,y）")
    ap.add_argument("--nboot", type=int, default=2000, help="η² bootstrap 置信区间的重抽样次数（默认 2000）")
    ap.add_argument("--power", type=float, default=0.8, help="功效附录的目标功效（默认 0.8）")
    ap.add_argument("--nlist", default="4,5,6,8,10,12,16,20", help="n–功效对照表的 n 列表")
    ap.add_argument("--nperm", type=int, default=10000, help="置换检验重排次数（默认 10000）")
    ap.add_argument("--seed", type=int, default=42, help="置换检验/bootstrap 随机种子（默认 42，固定可复现）")
    ap.add_argument("--skip-perm", action="store_true", help="跳过置换检验")
    ap.add_argument("--no-plan", action="store_true", help="不输出功效/样本量附录")
    ap.add_argument("--plan", action="store_true", help="只做功效规划（需 --delta 与 --sd）")
    ap.add_argument("--delta", type=float, help="目标检出差异（功效规划用）")
    ap.add_argument("--sd", type=float, help="标准差（功效规划用）")
    ap.add_argument("--unit", default=None, help="value 字段的单位/口径（如“保持率 %”“强度 MPa”），全程随统计量输出")
    ap.add_argument("--case-id", default=None, help="案例标识（写入 --json 的 result）")
    ap.add_argument("--dedup", choices=["report", "drop"], default="report", help="重复记录处理：report 只报告（默认），drop 删除重复行")
    ap.add_argument("--outlier", choices=["report", "drop"], default="report", help="异常值处理：report 只标记（默认），drop 按 IQR 删除")
    ap.add_argument("--json", default=None, help="把结构化结果写入该 JSON 文件")
    args = ap.parse_args()
    if not 0 < args.alpha < 1 or not 0.5 <= args.power < 1:
        sys.exit("错误：--alpha 须在 (0,1)，--power 须在 [0.5,1)")
    try:
        nlist = sorted({int(x) for x in args.nlist.split(",") if x.strip()})
    except ValueError:
        sys.exit("错误：--nlist 应为逗号分隔的整数，如 4,5,6,8")
    if not nlist:
        sys.exit("错误：--nlist 不能为空")

    print(f"== 实验组间裁判 {VERSION} ==")
    print(f"环境：Python {platform.python_version()}（纯标准库，未用 scipy/numpy）；随机过程 seed={args.seed}（固定可复现）")

    if args.plan:
        if args.csv:
            try:
                f = open(args.csv, encoding="utf-8-sig")
            except FileNotFoundError:
                sys.exit(f"错误：找不到数据文件 {args.csv}")
            with f:
                rows = read_rows_csv(args.csv)
            groups, _cat, clean = clean_and_group(rows, args.dedup, args.outlier)
            print_clean_report(clean, args.unit)
            if len(groups) != 2:
                sys.exit(f"错误：--plan 从数据估计时需要恰好 2 组，实际 {len(groups)} 组")
            x1, x2 = list(groups.values())
            if len(x1) < 2 or len(x2) < 2:
                sys.exit("错误：每组至少 2 个样本才能估计标准差")
            w = welch(x1, x2)
            if w["diff"] == 0 or w["sp"] == 0:
                sys.exit("错误：均值差或合并标准差为 0，无法做功效规划")
            delta, sd, source = abs(w["diff"]), w["sp"], f"预实验 {args.csv} 的两组估计"
            g1, g2 = list(groups)
            print("== 预实验估计 ==")
            print(f"{g1}: n={w['n1']} 均值={w['m1']:.3f} 标准差={w['s1']:.3f}")
            print(f"{g2}: n={w['n2']} 均值={w['m2']:.3f} 标准差={w['s2']:.3f}")
            print(f"δ=|均值差|={delta:.3f}；σ=合并标准差={sd:.3f}（预实验估计，正式实验按此设计）")
        else:
            if args.delta is None or args.sd is None:
                ap.error("--plan 需要提供预实验 CSV，或同时提供 --delta 与 --sd")
            delta, sd, source = args.delta, args.sd, "手填参数"
            print("== 手动参数 ==")
            print(f"δ={delta:.3f}，σ={sd:.3f}")
        if delta <= 0:
            sys.exit("错误：δ=0 意味着要检出“零差异”，需求本身有问题")
        if sd <= 0:
            sys.exit("错误：σ 必须 >0")
        print_plan(delta, sd, args.alpha, args.power, nlist, source)
        return

    if args.corr:
        if args.sqlite or not args.csv:
            ap.error("--corr 需要 CSV 输入（两列数值 x,y）")
        if not os.path.exists(args.csv):
            sys.exit(f"错误：找不到数据文件 {args.csv}")
        cres = corr_analysis(args.csv, args.alpha, args.unit)
        if args.json:
            doc = {"schema": VERSION, "case_id": args.case_id, "input": os.path.basename(args.csv), "unit": args.unit,
                   "environment": {"python": platform.python_version(), "script": VERSION, "seed": args.seed, "stdlib_only": True},
                   "mode": "correlation", "result": cres, "status": "ok" if cres["significant"] else "ok_not_significant",
                   "uncertainty": ["相关≠因果；Spearman p 为 t 近似；r 的 CI 为 Fisher z 大样本近似"],
                   "sources": [os.path.basename(args.csv)]}
            with open(args.json, "w", encoding="utf-8") as fo:
                json.dump(doc, fo, ensure_ascii=False, indent=2)
            print(f"\n结构化结果已写出 {args.json}（status={doc['status']}）")
        return

    # ---- 读数据（CSV 或 SQLite）----
    if args.sqlite:
        if not args.csv:
            ap.error("--sqlite 开关需要把数据库文件作为位置参数给出，如：experiment_judge.py 数据.db --sqlite --table 表名 --group-col 列 --value-col 列")
        if not os.path.exists(args.csv):
            sys.exit(f"错误：找不到数据库文件 {args.csv}（不静默跳过，如实报错）")
        rows = read_rows_sqlite(args.csv, args.table, args.group_col, args.value_col, args.sql)
        src_name = os.path.basename(args.csv) + (f"::{args.table}" if args.table else "::自定义查询")
    else:
        if not args.csv:
            ap.error("需要数据 CSV，或 --sqlite 读数据库，或用 --plan / --corr 模式")
        if not os.path.exists(args.csv):
            sys.exit(f"错误：找不到数据文件 {args.csv}")
        rows = read_rows_csv(args.csv)
        src_name = os.path.basename(args.csv)

    groups, cat_counts, clean = clean_and_group(rows, args.dedup, args.outlier)
    print_clean_report(clean, args.unit)
    if args.unit or args.case_id:
        print("\n== 字段口径 ==")
        print(f"value 单位/口径：{args.unit or '（未提供，请在报告中注明单位）'}；case_id：{args.case_id or '(未指定)'}；来源：{src_name}")

    # ---- 分类/数值模式判定 ----
    categorical = args.categorical
    auto_cat = False
    if not categorical and clean["nonnumeric_rows"] and clean["numeric_frac"] < 0.5:
        categorical = True
        auto_cat = True
        print(f"\n⚠️value 列 {len(clean['nonnumeric_rows'])} 行非数字、数值占比仅 {clean['numeric_frac']:.0%} → 判定为分类数据，走卡方独立性检验"
              f"（可加 --categorical 显式声明；数值模式可通过导出前清洗字段恢复）")
    if args.categorical and not auto_cat:
        print("\n（--categorical 显式指定：按分类数据处理，重复观测按真实计数处理，不做去重）")

    uncertainty = []
    if categorical:
        print("注：分类模式下重复行是真实观测计数，不适用去重；缺失行仍剔除并留痕。")
        res = chisq_analysis(cat_counts, args.alpha, args.unit)
        status = "ok" if res["significant"] else "ok_not_significant"
        if res["small_expected_cells"]:
            uncertainty.append(f"{res['small_expected_cells']} 个单元格期望频数 <5，卡方近似偏粗，建议 Fisher 精确检验（未实现，待确认）")
        mode, result = "chisq_independence", {"chisq": res}
    else:
        if clean["nonnumeric_rows"] and not args.paired:
            sys.exit(f"错误：第 {clean['nonnumeric_rows'][0]['line']} 行组 {clean['nonnumeric_rows'][0]['group']} 的数值 "
                     f"{clean['nonnumeric_rows'][0]['value']!r} 无法解析为数字（共 {len(clean['nonnumeric_rows'])} 行；"
                     f"若本列本就是分类字段，请加 --categorical）")
        if not args.paired:
            if len(groups) < 2:
                sys.exit(f"错误：至少需要 2 组，实际 {len(groups)} 组: {list(groups)}")
            for g, xs in groups.items():
                if len(xs) < 2:
                    sys.exit(f"错误：组 {g} 只有 {len(xs)} 个有效数值样本，至少需要 2 个才能估计方差")
                if stats(xs)[2] == 0:
                    sys.exit(f"错误：组 {g} 方差为 0（数据退化），拒绝给结论")

        if args.paired:
            sel = "paired_t"
            result, g1, g2 = paired_analysis(rows, args.alpha, args, args.unit)
            status = "ok" if result["significant"] else "ok_not_significant"
            mode = "paired"
        else:
            u = f"（单位：{args.unit}）" if args.unit else ""
            print("\n== 分组统计 ==")
            gstats = {}
            for g, xs in groups.items():
                n, m, s = stats(xs)
                gstats[g] = {"n": n, "mean": m, "sd": s}
                print(f"{g}: n={n} 均值={m:.4f}{u} 样本标准差={s:.4f}{u}")
            assump = assumption_section(list(groups.items()), args.alpha)
            if len(groups) == 2:
                sel = auto_select_two(groups, args.alpha, assump, False) if args.auto else "welch_t"
                g1, g2 = list(groups)
                if sel == "mannwhitney":
                    mw = mannwhitney(groups[g1], groups[g2])
                    mwres = print_mannwhitney(g1, g2, groups[g1], groups[g2], mw, args.alpha, args.unit)
                    w, extras = welch(groups[g1], groups[g2]), None
                    extras = {"ci": None, "p_consistent": None, "perm_p": None, "d_ci": None,
                              "significant": mwres["significant"],
                              "higher_group": g1 if mw["rank_biserial"] > 0 and mwres["significant"] else (g2 if mwres["significant"] else None)}
                    tcrit = t_two_tail_quantile(args.alpha, w["df"])
                    extras["ci"] = [w["diff"] - tcrit * w["se"], w["diff"] + tcrit * w["se"]]
                    print(f"\n（参考）Welch t：均值差 {w['diff']:+.4f}，t={w['t']:.4f}，df={w['df']:.2f}，p={w['p']:.5f}，"
                          f"Cohen's d={w['d']:+.3f}；主检验为 Mann–Whitney U，两者结论不一致时如实标注")
                    status = "ok" if mwres["significant"] else "ok_not_significant"
                    mode = "mannwhitney"
                    result = {"mannwhitney": mw, "welch_reference": {k: w[k] for k in ("diff", "t", "df", "p", "d")}}
                else:
                    w, extras = judge_pair(g1, g2, groups[g1], groups[g2], args.alpha, args, unit=args.unit)
                    status = "ok" if w["p"] < args.alpha else "ok_not_significant"
                    mode = "welch_t"
                    result = {"mode": "welch_t", "welch": {k: w[k] for k in ("n1", "m1", "s1", "n2", "m2", "s2", "se", "diff", "t", "df", "p", "sp", "d")},
                              "mean_diff_ci": extras["ci"], "cohen_d_ci": extras["d_ci"], "p_numeric": extras["p_numeric"],
                              "p_consistent": extras["p_consistent"], "permutation_p": extras["perm_p"],
                              "significant": extras["significant"], "higher_group": extras["higher_group"]}
                result["assumption_checks"] = assump
                result["test_selection"] = {"auto": args.auto, "chosen": sel}
            else:
                sel = auto_select_multi(groups, args.alpha, assump) if args.auto else "anova"
                if sel == "kruskal":
                    kres = kruskal(groups, args.alpha, args.unit)
                    status = "ok" if kres["significant"] else "ok_not_significant"
                    mode = "kruskal_wallis"
                    result = {"kruskal": kres}
                else:
                    print(f"\n⚠️检测到 {len(groups)} 组：两两 t 检验会抬高二类错误（多重比较），已做 Bonferroni 校正；"
                          f"如需正式比较请预先指定要检验的两组。")
                    ares = anova(groups, args.alpha, args.unit, args, gstats)
                    status = "ok" if ares["p"] < args.alpha else "ok_not_significant"
                    mode = "anova"
                    result = {"anova": ares}
                result["assumption_checks"] = assump
                result["test_selection"] = {"auto": args.auto, "chosen": sel}

            n_dup = len(clean["duplicate_rows"])
            n_out = sum(len(v[2]) for v in clean.get("outliers", {}).values())
            if args.dedup == "drop":
                _dup_txt = f"重复=drop（已删 {n_dup} 行重复记录，保留首次出现）"
            else:
                _dup_txt = f"重复=report（{n_dup} 行重复仅报告未删除，仍参与计算）"
            if args.outlier == "drop":
                _out_txt = f"异常值=drop（IQR 1.5×，已删 {n_out} 个异常点）"
            else:
                _out_txt = f"异常值=report（IQR 1.5×，{n_out} 个异常点仅报告未删除）"
            uncertainty += [f"清洗策略：{_dup_txt}；{_out_txt}"]
            if clean["missing_rows"]:
                uncertainty.append(f"输入含 {len(clean['missing_rows'])} 行缺失值，不插补、未参与计算（逐行见清洗报告）")
            uncertainty.append("正态性 K² 与方差齐性检验为统计判定，n<8 时不可靠（已标注）；置换检验 seed 固定，复跑一致")
            if args.auto:
                uncertainty.append(f"检验为 --auto 自动选择（选中 {mode}），选择依据已打印；人工复核选择依据后再写报告")

        plan_note = None
        if not args.no_plan and not categorical and mode in ("welch_t", "mannwhitney", "paired"):
            if mode == "welch_t" and result.get("welch"):
                plan_note = print_plan(abs(result["welch"]["diff"]), result["welch"]["sp"], args.alpha, args.power, nlist,
                                       f"本次两组观测的均值差 {abs(result['welch']['diff']):.3f} 与合并标准差 {result['welch']['sp']:.3f}（基于已观测效应，偏乐观，仅供补样参考）")
            elif mode == "mannwhitney":
                g1, g2 = list(groups)
                pooled = stats(groups[g1] + groups[g2])[2]
                plan_note = print_plan(abs(median(groups[g1]) - median(groups[g2])), pooled, args.alpha, args.power, nlist,
                                       "中位数差与合并标准差（非参数主检验下的近似规划，偏乐观，仅供补样参考）")
            elif mode == "paired" and result.get("paired_t"):
                pt = result["paired_t"]
                plan_note = print_plan(abs(pt["mean_diff"]), pt["sd_diff"], args.alpha, args.power, nlist,
                                       "配对差值的均值与标准差（配对设计的功效规划，仅供补样参考）")
        result["power_plan_note"] = plan_note if not categorical else None

    if args.json:
        _in_name = src_name
        doc = {"schema": VERSION, "case_id": args.case_id, "input": _in_name, "unit": args.unit,
               "environment": {"python": platform.python_version(), "script": VERSION, "seed": args.seed, "stdlib_only": True},
               "args_echo": {k: getattr(args, k.replace("-", "_")) for k in ("alpha", "power", "dedup", "outlier", "unit", "case_id",
                                                                            "auto", "paired", "categorical", "corr", "nboot")},
               "cleaning": {"total_rows": clean["total_rows"], "missing_rows": clean["missing_rows"],
                            "nonnumeric_rows": clean["nonnumeric_rows"], "duplicate_rows": clean["duplicate_rows"],
                            "outliers_iqr": {g: {"bounds": [lo, hi], "values": outs} for g, (lo, hi, outs) in clean.get("outliers", {}).items()},
                            "policy": clean["policy"]},
               "mode": mode, "result": result, "status": status,
               "uncertainty": uncertainty or ["无"], "sources": [_in_name]}
        with open(args.json, "w", encoding="utf-8") as fo:
            json.dump(doc, fo, ensure_ascii=False, indent=2)
        print(f"\n结构化结果已写出 {args.json}（status={status}）")


if __name__ == "__main__":
    main()
