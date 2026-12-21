# -*- coding: utf-8 -*-
"""
循环数据哨兵（v2）：审计式清洗，对齐组织方 revision2 口径
  核心原则：**不插补、不推断缺失/非法源值**（默认）；每条动作写审计日志；报告数字与结果表自检一致。
  默认流程：列名标准化（可外置 --rules）→ 主键去重（近似重复规范化）→ 稳健数值解析（千分位/全角/科学计数）
            → 单位换算 → LOD/ND 语义识别 → MAD 异常标记(只标不删) → 质量报告 + 一致性自检 → 可选 --json
  --impute        显式开启线性插补（默认关闭——revision2：不得插补缺失/非法源值）
  --compare       六策略对比表 + 结论稳健性判定
  --trend-aware   连续 ≥K 点同向越界视为疑似真实阶跃，不标异常

用法:
  python clean_loop_data.py <输入.csv> [输出目录]
        [--target-unit mAh/g] [--rules rules.json]
        [--dedup key|adjacent|off] [--impute] [--trend-aware] [--trend-run 3]
        [--compare] [--fade-window 10] [--fade-tol 0.5] [--retention-tol 5]
        [--json result.json] [--case-id <id>]
纯标准库实现。示例数据均为模拟数据。
"""
import argparse, csv, hashlib, json, os, re, sys, statistics as st

VERSION = "cycle-data-sentinel/2.1"

# ---------- 列名同义映射表（可被 --rules 外置配置覆盖/扩充；键统一按 lower+strip 匹配） ----------
SYNONYMS = {
    "cycle": "cycle", "循环": "cycle", "循环号": "cycle", "cycle no.": "cycle", "cycle_no": "cycle",
    "no.": "cycle", "no": "cycle", "序号": "cycle", "编号": "cycle",
    "sample_no": "cycle", "sample": "cycle", "样品号": "cycle", "样品": "cycle", "样品编号": "cycle", "样本编号": "cycle",
    "cap_value": "cap_value", "容量": "cap_value", "capacity": "cap_value", "capacity_mah_g": "cap_value",
    "value": "cap_value", "volume": "cap_value", "体积": "cap_value", "读数": "cap_value", "数值": "cap_value",
    "unit": "unit", "单位": "unit",
    "active_mass_mg": "active_mass_mg", "质量mg": "active_mass_mg", "活性物质质量": "active_mass_mg",
    "mass_mg": "active_mass_mg", "质量": "active_mass_mg",
}
MASS_BASED = {("mah", "mah/g")}
SCALE = {("l", "ml"): 1000.0, ("ml", "l"): 0.001}
NA_TOKENS = {"", "n/a", "na", "-", "--", "nan", "null", "none"}
# 低于检出限/未检测语义：不当缺失、不参与统计、原值保留（区分"未检测"与"录入缺失"）
LOD_TOKENS = {"nd", "n.d.", "n.d", "未检出", "not detected", "below lod", "<lod", "lod"}
LOD_PREFIX = "<"  # 如 "<0.01"、"＜0.01" 视为低于检出限（检出限值记入日志）
FULLWIDTH = str.maketrans("０１２３４５６７８９．，（）％－＋Ｅｅ", "0123456789.,()%+-Ee")


def norm_text(s):
    """键规范化：小写、去空格、全角转半角——用于近似重复与单位写法归一。"""
    return re.sub(r"\s+", "", (s or "").translate(FULLWIDTH).lower())


def norm_unit(u):
    return re.sub(r"\s+", "", (u or "").lower())


def to_float(s):
    """稳健数值解析：NA 词表→None；千分位/全角/百分号/科学计数法可解析；其余 None（按非法记录）。"""
    s = (s or "").strip().translate(FULLWIDTH).replace(",", "")
    if norm_text(s) in NA_TOKENS or s.lower() in NA_TOKENS:
        return None
    s = s.rstrip("%").strip()
    try:
        return float(s)
    except ValueError:
        return None


def is_lod_token(s):
    """低于检出限/未检测识别：词表 + '<数值' 前缀（全角＜也认）。返回 (True, 原值) 或 (False, None)。"""
    t = norm_text(s)
    if not t:
        return False, None
    if t in {norm_text(x) for x in LOD_TOKENS}:
        return True, (s or "").strip()
    m = re.match(r"^[<＜]\s*([\d.]+)\s*(.*)$", (s or "").strip())
    if m:
        return True, (s or "").strip()
    return False, None


def out_col_name(target):
    n = norm_unit(target)
    if n == "mah/g":
        return "capacity_mAh_g"
    return "value_" + re.sub(r"[^A-Za-z0-9]+", "_", target.strip()).strip("_")


# ---------- 六策略对比（--compare） ----------
def fit_slope(pairs):
    n = len(pairs)
    if n < 2:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    return None if sxx == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def mad_flags(vals, k=3.5):
    med = st.median(vals)
    mad = st.median([abs(v - med) for v in vals])
    if mad == 0:
        return set()
    return {i for i, v in enumerate(vals) if abs(0.6745 * (v - med) / mad) > k}


def iqr_flags(vals, k=1.5):
    s = sorted(vals)
    n = len(s)
    q = lambda p: s[min(n - 1, max(0, int(round((n - 1) * p))))]
    q1, q3 = q(0.25), q(0.75)
    iqr = q3 - q1
    lo, hi = q1 - k * iqr, q3 + k * iqr
    return {i for i, v in enumerate(vals) if v < lo or v > hi}


def run_strategy(data, fill, detect, fade_window):
    idx = [i for i, (_, v) in enumerate(data) if v is not None]
    vals = [data[i][1] for i in idx]
    flagged = mad_flags(vals) if detect == "MAD" else iqr_flags(vals)
    outlier_idx = {idx[i] for i in flagged}
    clean = []
    for i, (c, v) in enumerate(data):
        if i in outlier_idx:
            if fill == "delete":
                continue
            v = None
        clean.append((c, v))
    known = [(c, v) for c, v in clean if v is not None]
    if fill == "median":
        med = st.median([v for _, v in known])
        clean = [(c, v if v is not None else med) for c, v in clean]
    elif fill == "interpolate":
        res = []
        for j, (c, v) in enumerate(clean):
            if v is None:
                prev = next((clean[k] for k in range(j - 1, -1, -1) if clean[k][1] is not None), None)
                nxt = next((clean[k] for k in range(j + 1, len(clean)) if clean[k][1] is not None), None)
                v = (prev[1] + nxt[1]) / 2 if prev and nxt else None
            if v is not None:
                res.append((c, v))
        clean = res
    else:  # delete
        clean = known
    if len(clean) < 4:
        return None
    cap_first, cap_last = clean[0][1], clean[-1][1]
    slope = fit_slope(clean)
    fade = None if slope is None else slope * fade_window
    return {"n": len(clean), "retention": cap_last / cap_first * 100, "fade": fade}


def compare_report(data, unit, fw, fade_tol, ret_tol):
    print(f"\n== 策略对比（--compare：基于单位换算后、未插补未标记的 {len(data)} 行序列；对比本身会插补/删除，仅用于稳健性评估，不代表默认输出口径）==")
    print(f"{'缺失处理':<12}{'异常判据':<10}{'有效点':>6}{'保持率%':>10}{f'衰减({unit}/{fw:g}点)':>22}")
    rows = []
    for fill in ("delete", "interpolate", "median"):
        for detect in ("IQR", "MAD"):
            r = run_strategy(data, fill, detect, fw)
            rows.append((fill, detect, r))
            if r is None:
                print(f"{fill:<12}{detect:<10}{'-':>6}{'-':>10}{'样本不足(<4)，跳过':>22}")
            else:
                print(f"{fill:<12}{detect:<10}{r['n']:>6}{r['retention']:>10.1f}{r['fade']:>22.3f}")
    fades = [r["fade"] for _, _, r in rows if r and r["fade"] is not None]
    rets = [r["retention"] for _, _, r in rows if r]
    verdicts = []
    if len(fades) >= 2:
        spread = max(fades) - min(fades)
        if spread < fade_tol:
            verdicts.append(f"衰减速率极差 {spread:.3f} < {fade_tol:g}：结论稳健，清洗方式不改变结论")
        else:
            verdicts.append(f"衰减速率极差 {spread:.3f} ≥ {fade_tol:g}：⚠ 清洗方式影响结论，先人工复查可疑点再清洗")
    if len(rets) >= 2 and (max(rets) - min(rets)) >= ret_tol:
        verdicts.append(f"保持率相差 {max(rets) - min(rets):.1f} 个百分点 ≥ {ret_tol:g}：⚠ 结论对清洗方式敏感")
    print("稳健性判定: " + ("；".join(verdicts) if verdicts else "可比策略不足，无法判定"))
    rec = next((r for f, d, r in rows if r and f == "interpolate" and d == "MAD"), None)
    if rec:
        print(f"对比参考: MAD+线性插补（保持率 {rec['retention']:.1f}%，衰减 {rec['fade']:.3f} {unit}/{fw:g}点）")
    print("提示: 中位数填充不适用于按序变化的序列——填充值不随序号变化，会把趋势拉平；对比表里 median 行若明显偏离其他行，正是这个原因。")


# ---------- 读取（编码回退 + 损坏/权限防护） ----------
def read_rows(path, audit):
    try:
        raw = open(path, "rb").read()
    except PermissionError:
        sys.exit("错误：输入文件无读取权限（权限不足），请检查文件权限后重试")
    except IsADirectoryError:
        sys.exit(f"错误：输入路径是目录不是文件：{path}")
    enc_used = None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = raw.decode(enc)
            enc_used = enc
            break
        except UnicodeDecodeError:
            continue
    if enc_used is None:
        sys.exit("错误：无法按 utf-8/gbk 解码输入文件（编码乱码），请确认文件编码")
    if enc_used != "utf-8-sig":
        audit.append(f"编码 | 全文件 | 原值[{enc_used}解码] | 提示 | 非 UTF-8 编码，已自动回退（输出仍为 UTF-8）")
    lines = text.splitlines()
    if not any(ln.strip() for ln in lines):
        sys.exit("错误：输入 CSV 为空（无表头无数据）")
    reader = csv.reader(lines)
    header = next(reader, None)
    n_cols = len(header or [])
    rows, n_bad = [], 0
    for rec in reader:
        if len(rec) > n_cols:
            n_bad += 1
        rec = (rec + [""] * n_cols)[:n_cols]  # 缺列补空串（按缺失语义处理），多列截断并计数
        rows.append(dict(zip(header, rec)))
    if n_bad:
        audit.append(f"损坏 | 全文件 | 原值[{n_bad} 行列数与表头不符] | 截断至表头宽度并继续 | 文件疑似损坏（分隔符/引号异常），逐行截断保留可解析部分，计数见质量报告")
    return rows, enc_used, hashlib.sha256(raw).hexdigest(), n_bad


# ---------- 主流程 ----------
def main():
    ap = argparse.ArgumentParser(description="循环数据哨兵：审计式清洗（v2）")
    ap.add_argument("input")
    ap.add_argument("outdir", nargs="?", default=None)
    ap.add_argument("--target-unit", default="mAh/g")
    ap.add_argument("--rules", default=None, help="外置规则配置 JSON（synonyms/na_tokens/lod_tokens/unit_scale），对应案例数据字典与工单")
    ap.add_argument("--dedup", choices=["key", "adjacent", "off"], default="key",
                    help="重复记录：key=按主键(cycle)识别全部重复保留首条（默认）；adjacent=仅相邻完全重复；off=不去重")
    ap.add_argument("--impute", action="store_true", help="显式开启线性插补（默认关闭：缺失/非法值标 missing 保留，不插补）")
    ap.add_argument("--trend-aware", action="store_true", help="连续≥K点同向越界视为真实阶跃，不标异常")
    ap.add_argument("--trend-run", type=int, default=3, help="趋势感知的最小连续点数 K（默认 3）")
    ap.add_argument("--compare", action="store_true", help="附六策略对比表与稳健性判定")
    ap.add_argument("--fade-window", type=float, default=10.0)
    ap.add_argument("--fade-tol", type=float, default=0.5)
    ap.add_argument("--retention-tol", type=float, default=5.0)
    ap.add_argument("--json", default=None, help="结构化结果输出路径")
    ap.add_argument("--case-id", default=None, help="案例标识（写入 --json）")
    ap.add_argument("--merge", default=None, help="（v2.1 可选）第二张表 CSV，按主键跨表对齐/冲突检测；默认关闭")
    ap.add_argument("--merge-key", default=None, help="跨表对齐的主键列名（第二张表中的列；缺省用本表主键同名列 cycle）")
    args = ap.parse_args()

    src = args.input
    outdir = args.outdir or os.path.join(os.path.dirname(os.path.abspath(src)), "输出-模拟")
    os.makedirs(outdir, exist_ok=True)
    target_n = norm_unit(args.target_unit)
    unit_label = args.target_unit

    audit = []

    def log(rn, field, raw, action, reason):
        rn_s = f"{rn}" if isinstance(rn, int) else str(rn)
        audit.append(f"行{rn_s} | {field:14s} | 原值[{raw}] | {action} | {reason}")

    # 0) 外置规则
    synonyms, na_tokens, lod_tokens, extra_scale = dict(SYNONYMS), set(NA_TOKENS), set(LOD_TOKENS), {}
    rules_src = "内置默认规则"
    if args.rules:
        try:
            with open(args.rules, encoding="utf-8-sig") as f:
                rcfg = json.load(f)
        except FileNotFoundError:
            sys.exit(f"错误：找不到规则文件 {args.rules}")
        synonyms.update({norm_text(k): v for k, v in (rcfg.get("synonyms") or {}).items()})
        na_tokens |= {norm_text(x) for x in (rcfg.get("na_tokens") or [])}
        lod_tokens |= {norm_text(x) for x in (rcfg.get("lod_tokens") or [])}
        for k, v in (rcfg.get("unit_scale") or {}).items():
            extra_scale[(norm_unit(k), norm_unit(v["to"]))] = float(v["factor"])
        rules_src = f"{os.path.basename(args.rules)}（synonyms {len(rcfg.get('synonyms') or {})} 条 / na {len(rcfg.get('na_tokens') or [])} / lod {len(rcfg.get('lod_tokens') or [])} / unit_scale {len(rcfg.get('unit_scale') or {})}）"
        audit.append(f"规则 | 全局 | 原值[{os.path.basename(args.rules)}] | 加载 | 外置规则配置生效")
    scale = dict(SCALE)
    scale.update(extra_scale)

    try:
        rows, enc_used, input_sha, n_bad_rows = read_rows(src, audit)
    except FileNotFoundError:
        sys.exit(f"错误：找不到输入文件 {src}")
    if not rows:
        sys.exit("错误：输入 CSV 为空")

    def log_lod(rn, field, raw, action, reason):
        log(rn, field, raw, action, reason)

    # 1) 列名标准化
    mapping = {}
    for col in rows[0].keys():
        std = synonyms.get(norm_text(col))
        if std:
            mapping[col] = std
            if col != std:
                log("-", "列名", col, f"映射为标准列 {std}", "同义列名映射表")
        else:
            mapping[col] = col
            log("-", "列名", col, "保留原列名", "不在标准映射表中(允许，作备注列)")
    for r in rows:
        for old, new in list(mapping.items()):
            if old != new:
                r[new] = r.pop(old)
        r["_row"] = None
    for i, r in enumerate(rows):
        r["_row"] = i + 2

    missing_cols = [c for c in ("cycle", "cap_value") if c not in rows[0]]
    if missing_cols:
        sys.exit(f"错误：缺少必需列 {missing_cols}（可用同义列名，见 SKILL.md 映射表或 --rules 配置）")
    has_unit_col = "unit" in rows[0]
    if not has_unit_col:
        log("-", "单位", "(无单位列)", f"全部按 {unit_label} 处理", "输入未提供 unit 列")

    # 2) 重复记录：主键(cycle 规范化)识别全部重复，保留首条；--dedup adjacent 只处理相邻完全重复
    n_dup = 0
    if args.dedup == "key":
        seen_key = {}
        dedup = []
        for r in rows:
            key = norm_text(r["cycle"])
            if key in seen_key:
                n_dup += 1
                first_r = seen_key[key]
                same = all((r.get(c) or "").strip() == (first_r.get(c) or "").strip()
                           for c in ("cap_value", "unit", "active_mass_mg"))
                log(r["_row"], "主键", f"cycle={r['cycle'].strip()}", "标记 duplicate(保留首条)",
                    ("与原始行 " + str(first_r["_row"]) + " 主键相同，内容" + ("完全一致(近似/精确重复)" if same else "不一致(主键冲突，需人工确认以哪条为准)")))
                r["_flag"] = "duplicate"
                r["_dup_of"] = first_r["_row"]
                dedup.append(r)
            else:
                seen_key[key] = r
                dedup.append(r)
    elif args.dedup == "adjacent":
        dedup = []
        for i, r in enumerate(rows):
            key = tuple((r.get(c) or "").strip() for c in ("cycle", "cap_value", "unit", "active_mass_mg"))
            if dedup and key == dedup[-1]["_key"]:
                log(r["_row"], "整行", str(key), "删除", "与上一行完全重复(疑似重复录入)")
                n_dup += 1
            else:
                r["_key"] = key
                dedup.append(r)
    else:
        dedup = rows

    # 3) 数值解析 + LOD 语义 + 单位换算（v2.1：换算记录进 unit_map，保证可逆/留映射表）
    need_mass = False
    unit_map = {}  # (from,to) -> {"factor": f, "inverse": 1/f, "rows": n, "via_mass": bool}
    for k, r in enumerate(dedup):
        if r.get("_flag") == "duplicate":
            r["_cap"] = None
            continue
        u_raw = (r.get("unit") or "").strip()
        u = norm_unit(u_raw) or target_n
        raw_v = r["cap_value"]
        r["_cap"] = None
        r.setdefault("_flag", None)
        lod, lod_raw = is_lod_token(raw_v) if isinstance(raw_v, str) else (False, None)
        lod_tokens_n = {norm_text(x) for x in lod_tokens}
        if not lod and isinstance(raw_v, str):
            t = norm_text(raw_v)
            lod = t in lod_tokens_n
        if lod:
            r["_flag"] = "below_lod"
            log(r["_row"], "容量", lod_raw or raw_v, "标记 below_lod(不参与统计)", "低于检出限/未检测语义，区别于录入缺失，原值保留")
            continue
        v = to_float(raw_v) if not isinstance(raw_v, float) else raw_v
        if v is None:
            r["_flag"] = "missing"
            log(r["_row"], "容量", raw_v, "标记 missing" + ("(稍后尝试插补)" if args.impute else "(不插补)"),
                "空值或非数值；缺失与非法值不推断" + ("，--impute 已开启将按序号线性插值" if args.impute else "，按组织方口径保留待人工处理"))
            continue
        if u == target_n:
            r["_cap"] = v
        elif (u, target_n) in MASS_BASED:
            m = to_float(r.get("active_mass_mg"))
            if m in (None, 0):
                log(r["_row"], "单位换算", f"{v}{u_raw}", "失败", "质量缺失或为0，需补质量列，不猜")
                sys.exit(f"错误：原始第 {r['_row']} 行需要按质量换算，但 active_mass_mg 缺失/为 0")
            r["_cap"] = v / (m / 1000.0)
            key2 = (norm_unit(u_raw), target_n)
            um = unit_map.setdefault(key2, {"factor": None, "inverse": None, "rows": 0, "via_mass": True})
            um["rows"] += 1
            log(r["_row"], "单位换算", f"{v}{u_raw}", f"换算为 {r['_cap']:.2f} {unit_label}", f"÷质量 {m} mg")
        elif (u, target_n) in scale:
            r["_cap"] = v * scale[(u, target_n)]
            f = scale[(u, target_n)]
            key2 = (norm_unit(u_raw), target_n)
            um = unit_map.setdefault(key2, {"factor": f, "inverse": (1.0 / f if f else None), "rows": 0, "via_mass": False})
            um["rows"] += 1
            log(r["_row"], "单位换算", f"{v}{u_raw}", f"换算为 {r['_cap']:.4g} {unit_label}", f"倍率换算 ×{f}")
        else:
            log(r["_row"], "单位", u_raw or "(空)", "待确认", f"未知单位，不换算、不插补（目标 {unit_label}）")
            r["_flag"] = "pending"

    # 4) 异常值：MAD 修正 z 分数（默认只标不删）；--trend-aware 连续同向越界视为真实阶跃
    valid = sorted(r["_cap"] for r in dedup if r.get("_cap") is not None and r.get("_flag") in (None, "ok"))
    n = len(valid)
    med = lo_b = hi_b = None
    mad = None
    if n == 0:
        n_pending = sum(1 for r in dedup if r.get("_flag") == "pending")
        if n_pending:
            print(f"警告：全部 {n_pending} 行单位待确认（pending），无有效数值；按原样输出 pending 表（不猜测单位），请补数据字典或 --rules 后重跑")
        else:
            sys.exit("错误：没有一行可得到有效数值（全部缺失、重复、LOD 或单位待确认）")
    else:
        med = st.median(valid)
        mad = st.median([abs(c - med) for c in valid])
        if mad == 0:
            print(f"警告：MAD=0（有效值全部集中在 {med:g}），异常检测退化为无标记")
            lo_b = hi_b = med
        else:
            lo_b, hi_b = med - 3.5 * mad / 0.6745, med + 3.5 * mad / 0.6745
    for r in dedup:
        c = r.get("_cap")
        if c is None or r.get("_flag") in ("pending", "duplicate", "below_lod", "missing"):
            continue
        if mad and (c < lo_b or c > hi_b):
            r["_flag"] = "outlier"
            r["_dir"] = "above" if c > hi_b else "below"
            log(r["_row"], "容量", f"{c:.2f}", "标记 outlier(保留不删)", f"MAD 稳健界 [{lo_b:.2f}, {hi_b:.2f}]")
    n_out = sum(1 for r in dedup if r.get("_flag") == "outlier")
    if n_out and n_out == n:
        print(f"警告：全部 {n} 个有效点都被判为异常，阈值失效，按原样输出，不据此清洗")

    if args.trend_aware:
        k_run = max(2, args.trend_run)
        i = 0
        while i < len(dedup):
            r = dedup[i]
            if r.get("_flag") == "outlier":
                j = i
                while j < len(dedup) and dedup[j].get("_flag") == "outlier" and dedup[j].get("_dir") == r["_dir"]:
                    j += 1
                if j - i >= k_run:
                    rows_txt = ",".join(str(dedup[t]["_row"]) for t in range(i, j))
                    for t in range(i, j):
                        dedup[t]["_flag"] = "trend"
                    log(r["_row"], "容量", f"行 {rows_txt}", "取消 outlier 标记→trend",
                        f"连续 {j - i} 点同向越界(≥{k_run})，疑似真实阶跃(倍率切换/真实衰减)，保留参与计算，请人工确认")
                i = j
            else:
                i += 1

    # 5) 缺失插补：默认关闭（revision2：不插补）；--impute 显式开启时按 v1 规则线性插值
    if args.impute:
        caps = [r.get("_cap") for r in dedup]

        def usable(k):
            return caps[k] is not None and (dedup[k].get("_flag") or "ok") in ("ok", "trend")

        i = 0
        while i < len(caps):
            if dedup[i].get("_flag") in ("pending", "duplicate", "below_lod"):
                i += 1
            elif caps[i] is None:
                j = i
                while j < len(caps) and caps[j] is None and dedup[j].get("_flag") in (None, "ok", "missing"):
                    j += 1
                run = j - i
                prev_k = next((k for k in range(i - 1, -1, -1) if usable(k)), None)
                next_k = next((k for k in range(j, len(caps)) if usable(k)), None)
                for k in range(i, j):
                    if run >= 3 or prev_k is None or next_k is None:
                        dedup[k]["_flag"] = "gap"
                        log(dedup[k]["_row"], "容量", "", "标记 gap", f"连续缺失 {run} 条或缺少可信参考端，不插补")
                    else:
                        x = float(dedup[k]["cycle"])
                        x0, x1 = float(dedup[prev_k]["cycle"]), float(dedup[next_k]["cycle"])
                        t = (x - x0) / (x1 - x0) if x1 != x0 else (k - prev_k) / (next_k - prev_k)
                        caps[k] = caps[prev_k] + (caps[next_k] - caps[prev_k]) * t
                        dedup[k]["_cap"] = caps[k]
                        dedup[k]["_flag"] = "interpolated"
                        log(dedup[k]["_row"], "容量", "", f"插补为 {caps[k]:.2f}", f"按可信参考点(原始行 {dedup[prev_k]['_row']},{dedup[next_k]['_row']})线性插值")
                i = j
            else:
                i += 1

    # 6) 输出清洗表
    col = out_col_name(unit_label)
    cleaned_path = os.path.join(outdir, "清洗后数据.csv")
    with open(cleaned_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cycle", col, "flag", "source_row"])
        for r in dedup:
            c = r.get("_cap")
            w.writerow([r["cycle"].strip(), "" if c is None else f"{c:.3f}", r.get("_flag") or "ok", r["_row"]])
    audit_path = os.path.join(outdir, "audit_log.txt")
    with open(audit_path, "w", encoding="utf-8") as f:
        f.write(f"# {VERSION} | 输入 {os.path.basename(src)} (sha256 {input_sha[:16]}…) | 规则 {rules_src} | 去重 {args.dedup} | 插补 {'开' if args.impute else '关(默认，不插补)'}\n")
        f.write("\n".join(audit) + "\n")

    # 7.5) v2.1 可选：跨表主键对齐（--merge 第二张表）——主键归一化后对齐，冲突如实列出，不自动改数
    merge_summary = None
    if args.merge:
        try:
            mrows, menc, msha, mbad = read_rows(args.merge, audit)
        except FileNotFoundError:
            sys.exit(f"错误：找不到 --merge 指定的第二张表 {args.merge}")
        mkey = args.merge_key or "cycle"
        mcols = {norm_text(c): c for c in (mrows[0].keys() if mrows else [])}
        mcol = mcols.get(norm_text(mkey))
        if mcol is None:
            sys.exit(f"错误：第二张表中找不到主键列 {mkey}（现有列：{list(mrows[0].keys()) if mrows else '空表'}）")
        a_keys = {}
        for r in dedup:
            a_keys.setdefault(norm_text(r["cycle"]), r)
        b_keys = {}
        for r in mrows:
            k = norm_text(r.get(mcol))
            if k not in b_keys:
                b_keys[k] = r  # 第二表内部重复只记首条并计数
        only_a = [k for k in a_keys if k not in b_keys]
        only_b = [k for k in b_keys if k not in a_keys]
        conflicts, uncomparable = [], 0
        mval_col = next((c for c in mrows[0].keys() if c != mcol and to_float(str(mrows[0][c])) is not None), None)
        munit_col = next((c for c in mrows[0].keys() if norm_text(c) in ("unit", "单位")), None)
        for k in (a_keys.keys() & b_keys.keys()):
            va = a_keys[k].get("_cap")
            vb = to_float(str(b_keys[k].get(mval_col))) if mval_col else None
            # 单位口径：第二表数值列若带 unit 列，仅当单位与目标一致才做数值比对；否则不猜口径、不比对
            bu = norm_unit(str(b_keys[k].get(munit_col) or "")) if (munit_col and mval_col) else target_n
            if va is not None and vb is not None and bu == target_n:
                if abs(va - vb) > max(abs(va), abs(vb)) * 0.01 + 1e-9:
                    conflicts.append({"key": a_keys[k]["cycle"].strip(), "table_a": va, "table_b": vb, "b_column": mval_col})
            elif va is not None and vb is not None:
                uncomparable += 1
        merge_summary = {"table_b": os.path.basename(args.merge), "key_column": mcol, "value_column": mval_col,
                         "matched": len(a_keys.keys() & b_keys.keys()), "only_in_a": len(only_a), "only_in_b": len(only_b),
                         "b_internal_duplicates": len(mrows) - len(b_keys), "conflicts": conflicts[:20], "n_conflicts": len(conflicts),
                         "value_comparison_skipped_unit_mismatch": uncomparable}
        for cf in merge_summary["conflicts"]:
            audit.append(f"跨表冲突 | {cf['key']} | 原值[A={cf['table_a']}, B={cf['table_b']}.{cf['b_column']}] | 提示 | 同主键两表数值差超 ±1%，需人工确认以哪张表为准")
        audit.append(f"跨表 | {os.path.basename(args.merge)} | 原值[主键 {mcol}] | 对齐 | 匹配 {merge_summary['matched']}，仅A {len(only_a)}，仅B {len(only_b)}，数值冲突 {len(conflicts)}（±1% 容差）")
        print(f"\n== 跨表对齐（--merge {os.path.basename(args.merge)}，主键 {mcol}）==")
        print(f"匹配 {merge_summary['matched']} | 仅在主表 {len(only_a)} | 仅在第二表 {len(only_b)} | 第二表内部重复 {merge_summary['b_internal_duplicates']} | 数值冲突 {len(conflicts)} | 单位口径不同跳过比对 {uncomparable}（冲突逐条列于审计日志，不自动取舍）")

    # 7) 字段级质量报告 + 一致性自检（报告数字与结果表逐项对账）
    counts = {}
    for r in dedup:
        counts[r.get("_flag") or "ok"] = counts.get(r.get("_flag") or "ok", 0) + 1
    eff = [r for r in dedup if r.get("_cap") is not None and (r.get("_flag") or "ok") in ("ok", "interpolated", "trend")]
    out_rows = list(csv.DictReader(open(cleaned_path, encoding="utf-8")))
    flags_in_file = {}
    for r in out_rows:
        flags_in_file[r["flag"]] = flags_in_file.get(r["flag"], 0) + 1
    consistency = (len(out_rows) == len(dedup)) and (flags_in_file == {k: v for k, v in counts.items() if v})
    ratio = (eff[-1]["_cap"] / eff[0]["_cap"] * 100) if eff else None

    report_path = os.path.join(outdir, "quality_report.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"数据质量报告（{VERSION}）\n")
        f.write(f"输入: {os.path.basename(src)} (sha256 {input_sha})\n编码: {enc_used}；规则: {rules_src}\n")
        f.write(f"去重策略: {args.dedup}；插补: {'开' if args.impute else '关（默认，不插补）'}\n")
        if n_bad_rows:
            f.write(f"⚠ 输入疑似损坏: {n_bad_rows} 行列数与表头不符，已截断至表头宽度继续（见审计日志）\n")
        f.write("\n")
        f.write(f"总行数(含重复): {len(rows)}；输出行数: {len(out_rows)}；重复标记/删除: {n_dup}\n\n")
        f.write("flag 分布（与 清洗后数据.csv 逐行一致）:\n")
        for k in ("ok", "interpolated", "outlier", "trend", "gap", "pending", "missing", "below_lod", "duplicate"):
            if counts.get(k):
                f.write(f"  {k}: {counts[k]}\n")
        f.write(f"\n字段级: 数值列缺失(含 missing/gap) {counts.get('missing', 0) + counts.get('gap', 0)} 条；"
                f"低于检出限(below_lod) {counts.get('below_lod', 0)} 条；重复(duplicate) {counts.get('duplicate', 0)} 条；"
                f"单位待确认(pending) {counts.get('pending', 0)} 条；MAD 异常(outlier) {counts.get('outlier', 0)} 条\n")
        if med is not None:
            f.write(f"MAD 稳健界: [{lo_b:.2f}, {hi_b:.2f}] {unit_label} (中位数 {med:.2f}，有效值 {n} 个)\n")
        if eff:
            f.write(f"首点: {eff[0]['_cap']:.2f} {unit_label}（原始行 {eff[0]['_row']}）  末点: {eff[-1]['_cap']:.2f} {unit_label}（原始行 {eff[-1]['_row']}）  末/首 = {ratio:.1f}%\n")
        f.write(f"审计动作: {len(audit)} 条（见 audit_log.txt）\n")
        # v2.1：单位换算映射表（可逆依据：factor 与 inverse 成对给出）
        if unit_map:
            f.write("\n单位换算映射表（factor/inverse 成对，换算可逆；via_mass=按质量列换算，逆运算需同质量）:\n")
            for (fu, tu), um in unit_map.items():
                if um["via_mass"]:
                    f.write(f"  {fu} → {tu}: 逆运算 = 值 × 质量(mg) / 1000；覆盖 {um['rows']} 行\n")
                else:
                    f.write(f"  {fu} → {tu}: ×{um['factor']:g}（逆 ×{um['inverse']:.6g}）；覆盖 {um['rows']} 行\n")
        # v2.1：跨表对齐摘要
        if merge_summary:
            f.write(f"\n跨表对齐: 第二表 {merge_summary['table_b']}（主键 {merge_summary['key_column']}）| 匹配 {merge_summary['matched']} | 仅主表 {merge_summary['only_in_a']} | 仅第二表 {merge_summary['only_in_b']} | 数值冲突 {merge_summary['n_conflicts']} | 单位口径不同跳过比对 {merge_summary.get('value_comparison_skipped_unit_mismatch', 0)}\n")
            for cf in merge_summary["conflicts"]:
                f.write(f"  ⚠ 冲突 主键 {cf['key']}: 主表 {cf['table_a']} vs 第二表 {cf['table_b']}（{cf['b_column']}）——需人工确认以哪张表为准\n")
        # v2.1：统计假设与图表选择记录（题集覆盖项；只记录口径与建议，不做统计建模）
        f.write("\n统计假设与图表选择记录（供下游复核，非统计建模）:\n")
        f.write(f"  统计假设: ①首条有效值=初始容量基准（保持率以此为分母）；②仅 flag 为 ok/interpolated/trend 的行参与计算；③异常只标不删，统计不含 outlier；④不插补口径下缺失行不参与统计（--impute 除外）。\n")
        n_eff = len(eff)
        if target_n and n_eff >= 2 and "cycle" in rows[0]:
            f.write("  图表建议: 主键为序号/循环号 → 推荐折线图（x=cycle, y=数值）+ outlier 行以红点叠加标注；若为平行样（主键重复组多）→ 推荐散点/箱线对比，不用折线连点。\n")
        else:
            f.write("  图表建议: 有效点不足或主键非序号型，不建议直接画趋势折线；先核对主键语义。\n")
        f.write(f"一致性自检: {'通过 ✓（报告数字与清洗后表格一致）' if consistency else '失败 ✗（请检查输出）'}\n")
        f.write("口径说明: 缺失/重复/LOD/待确认行保留在表中并带 flag，未参与统计；默认不插补不推断源值。\n")

    print("== 循环数据哨兵 · 清洗汇总 ==")
    print(f"输入行数(含重复): {len(rows)}  去重策略: {args.dedup}（标记/删除重复 {n_dup}）  插补: {'开' if args.impute else '关（默认不插补）'}" + (f"  ⚠损坏行截断 {n_bad_rows}" if n_bad_rows else ""))
    if unit_map:
        parts = [f"{k[0]}→{k[1]}" + (f"(×{v['factor']:g})" if v["factor"] is not None else "(按质量)") for k, v in unit_map.items()]
        print(f"单位换算映射: {'；'.join(parts)}（映射表见质量报告，可逆）")
    print(f"flag 分布: {json.dumps(counts, ensure_ascii=False)}")
    if med is not None:
        print(f"MAD 稳健异常界: [{lo_b:.2f}, {hi_b:.2f}] {unit_label} (中位数 {med:.2f})")
    if eff:
        if target_n == "mah/g":
            print(f"首圈容量: {eff[0]['_cap']:.2f} {unit_label}   末圈容量: {eff[-1]['_cap']:.2f} {unit_label}")
        print(f"末/首: {ratio:.1f}%  (missing/duplicate/below_lod/pending 行保留在表中但不参与计算)")
    print(f"一致性自检: {'通过 ✓' if consistency else '失败 ✗'}")
    print(f"输出文件: {cleaned_path}\n质量报告: {report_path}\n审计日志: {audit_path}  (共 {len(audit)} 条动作记录)")

    # 8) 可选：六策略对比（数据取单位换算后、未插补未标记的序列；待确认单位行按缺失计）
    if args.compare:
        if n == 0:
            print("\n--compare：无有效数值，跳过策略对比")
        else:
            series = [(float(r["cycle"]), r.get("_cap")) for r in dedup if r.get("_flag") != "duplicate"]
        if len(series) < 8:
            print(f"\n--compare：序列仅 {len(series)} 行(<8)，样本太少，不做策略对比")
        else:
            compare_report(series, unit_label, args.fade_window, args.fade_tol, args.retention_tol)

    # 9) 可选：结构化结果
    if args.json:
        doc = {"schema": VERSION, "case_id": args.case_id, "input": os.path.basename(src), "input_sha256": input_sha,
               "encoding": enc_used, "rules_source": rules_src,
               "environment": {"python": ".".join(map(str, sys.version_info[:3])), "script": VERSION},
               "args_echo": {k: getattr(args, k.replace("-", "_")) for k in ("target_unit", "dedup", "impute", "trend_aware", "compare", "merge", "merge_key")},
               "cleaning": {"total_rows": len(rows), "output_rows": len(out_rows), "duplicates": n_dup,
                            "flags": counts, "mad_bounds": [lo_b, hi_b], "median": med,
                            "corrupted_rows_truncated": n_bad_rows},
               "unit_map": {f"{k[0]}->{k[1]}": v for k, v in unit_map.items()},
               "merge": merge_summary,
               "result": {"effective_points": len(eff), "first": eff[0]["_cap"] if eff else None,
                          "last": eff[-1]["_cap"] if eff else None, "retention_pct": ratio},
               "outputs": {"cleaned": os.path.basename(cleaned_path), "audit": os.path.basename(audit_path),
                           "quality_report": os.path.basename(report_path)},
               "status": "ok" if consistency else "partial_report_mismatch",
               "uncertainty": ["异常值只标记不删除；真实阶跃与设备漂移的区分需人工确认",
                               "缺失/LOD/待确认单位行保留在表中不参与统计；默认不插补不推断源值",
                               "MAD=0 或全部判异常时阈值失效，已警告并按原样输出"],
               "sources": [os.path.basename(src)] + ([os.path.basename(args.rules)] if args.rules else [])}
        with open(args.json, "w", encoding="utf-8") as fo:
            json.dump(doc, fo, ensure_ascii=False, indent=2)
        print(f"结构化结果已写出 {args.json}（status={doc['status']}）")


if __name__ == "__main__":
    main()
