# -*- coding: utf-8 -*-
"""
循环数据哨兵（定稿版）：审计式清洗 + 可选模式
  默认        与毛坯 v1 行为一致：列名标准化 → 单位换算 → 去重 → MAD 异常标记(只标不删) → 缺失插补 → 审计日志
  --compare   清洗完成后附「六策略对比表 + 结论稳健性判定」（并入自毛坯 v2「清洗策略对赌」）
  --trend-aware  趋势感知异常判定：连续 ≥K 点同向越界视为疑似真实阶跃(倍率切换/真实衰减)，不标异常；默认关闭
  --target-unit  目标单位，默认 mAh/g；非电化学数据可设为 mL 等（配合列名同义映射）

用法:
  python clean_loop_data.py <输入.csv> [输出目录]
        [--target-unit mAh/g] [--trend-aware] [--trend-run 3]
        [--compare] [--fade-window 10] [--fade-tol 0.5] [--retention-tol 5]
纯标准库实现。示例数据均为模拟数据。
"""
import argparse, csv, os, re, sys, statistics as st

# ---------- 列名同义映射表（文档中列全；键统一按 lower+strip 匹配） ----------
SYNONYMS = {
    # 序号列 → cycle
    "cycle": "cycle", "循环": "cycle", "循环号": "cycle", "cycle no.": "cycle", "cycle_no": "cycle",
    "no.": "cycle", "no": "cycle", "序号": "cycle", "编号": "cycle",
    "sample_no": "cycle", "sample": "cycle", "样品号": "cycle", "样品": "cycle",
    # 数值列 → cap_value
    "cap_value": "cap_value", "容量": "cap_value", "capacity": "cap_value", "capacity_mah_g": "cap_value",
    "value": "cap_value", "volume": "cap_value", "体积": "cap_value", "读数": "cap_value", "数值": "cap_value",
    # 单位列 → unit（整列缺失时视为全部等于目标单位）
    "unit": "unit", "单位": "unit",
    # 质量列 → active_mass_mg（存在需按质量换算的行时必需）
    "active_mass_mg": "active_mass_mg", "质量mg": "active_mass_mg", "活性物质质量": "active_mass_mg",
    "mass_mg": "active_mass_mg", "质量": "active_mass_mg",
}
# 需要按质量换算的 (源单位, 目标单位)
MASS_BASED = {("mah", "mah/g")}
# 纯倍率换算
SCALE = {("l", "ml"): 1000.0, ("ml", "l"): 0.001}
NA_TOKENS = {"", "n/a", "na", "-", "--", "nan", "null", "none"}


def norm_unit(u):
    return re.sub(r"\s+", "", (u or "").lower())


def to_float(s):
    s = (s or "").strip()
    if s.lower() in NA_TOKENS:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def out_col_name(target):
    n = norm_unit(target)
    if n == "mah/g":
        return "capacity_mAh_g"
    return "value_" + re.sub(r"[^A-Za-z0-9]+", "_", target.strip()).strip("_")


# ---------- 并入自 v2：六策略对比 ----------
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
    print(f"\n== 策略对比（--compare：基于单位换算后、未插补未标记的 {len(data)} 行序列）==")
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
        print(f"默认推荐: MAD+线性插补（保持率 {rec['retention']:.1f}%，衰减 {rec['fade']:.3f} {unit}/{fw:g}点）")
    print("提示: 中位数填充不适用于按序变化的序列——填充值不随序号变化，会把趋势拉平；对比表里 median 行若明显偏离其他行，正是这个原因。")


# ---------- 主流程 ----------
def main():
    ap = argparse.ArgumentParser(description="循环数据哨兵：审计式清洗")
    ap.add_argument("input")
    ap.add_argument("outdir", nargs="?", default=None)
    ap.add_argument("--target-unit", default="mAh/g")
    ap.add_argument("--trend-aware", action="store_true", help="连续≥K点同向越界视为真实阶跃，不标异常")
    ap.add_argument("--trend-run", type=int, default=3, help="趋势感知的最小连续点数 K（默认 3）")
    ap.add_argument("--compare", action="store_true", help="附六策略对比表与稳健性判定")
    ap.add_argument("--fade-window", type=float, default=10.0)
    ap.add_argument("--fade-tol", type=float, default=0.5, help="衰减速率极差报警阈值（默认 0.5，单位同目标单位）")
    ap.add_argument("--retention-tol", type=float, default=5.0, help="保持率差报警阈值（百分点）")
    args = ap.parse_args()

    src = args.input
    outdir = args.outdir or os.path.join(os.path.dirname(os.path.abspath(src)), "输出-模拟")
    os.makedirs(outdir, exist_ok=True)
    target_n = norm_unit(args.target_unit)
    unit_label = args.target_unit

    try:
        with open(src, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        sys.exit(f"错误：找不到输入文件 {src}")
    if not rows:
        sys.exit("错误：输入 CSV 为空")

    audit = []

    def log(rn, field, raw, action, reason):
        rn_s = f"{rn:3d}" if isinstance(rn, int) else str(rn)
        audit.append(f"行{rn_s} | {field:14s} | 原值[{raw}] | {action} | {reason}")

    # 1) 列名标准化
    mapping = {}
    for col in rows[0].keys():
        std = SYNONYMS.get(col.strip().lower())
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
        r["_row"] = None  # 占位，稍后写入原始行号
    for i, r in enumerate(rows):
        r["_row"] = i + 2

    missing_cols = [c for c in ("cycle", "cap_value") if c not in rows[0]]
    if missing_cols:
        sys.exit(f"错误：缺少必需列 {missing_cols}（可用同义列名，见 SKILL.md 映射表）")
    has_unit_col = "unit" in rows[0]
    if not has_unit_col:
        log("-", "单位", "(无单位列)", f"全部按 {unit_label} 处理", "输入未提供 unit 列")

    # 2) 相邻完全重复行剔除
    dedup = []
    for i, r in enumerate(rows):
        key = (r["cycle"].strip(), r["cap_value"].strip(), r.get("unit", "").strip(), r.get("active_mass_mg", "").strip())
        if dedup and key == dedup[-1]["_key"]:
            log(r["_row"], "整行", str(key), "删除", "与上一行完全重复(疑似重复录入)")
        else:
            r["_key"] = key
            dedup.append(r)

    # 3) 单位换算到目标单位
    need_mass = False
    for k, r in enumerate(dedup):
        u_raw = (r.get("unit") or "").strip()
        u = norm_unit(u_raw) or target_n
        v = to_float(r["cap_value"])
        r["_cap"] = None
        if v is None:
            log(r["_row"], "容量", r["cap_value"], "按缺失处理", "空值或非数值")
            continue
        if u == target_n:
            r["_cap"] = v
        elif (u, target_n) in MASS_BASED:
            m = to_float(r.get("active_mass_mg"))
            if m in (None, 0):
                log(r["_row"], "单位换算", f"{v}{u_raw}", "失败", "质量缺失或为0，需补质量列，不猜")
                sys.exit(f"错误：原始第 {r['_row']} 行需要按质量换算，但 active_mass_mg 缺失/为 0")
            r["_cap"] = v / (m / 1000.0)
            log(r["_row"], "单位换算", f"{v}{u_raw}", f"换算为 {r['_cap']:.2f} {unit_label}", f"÷质量 {m} mg")
        elif (u, target_n) in SCALE:
            r["_cap"] = v * SCALE[(u, target_n)]
            log(r["_row"], "单位换算", f"{v}{u_raw}", f"换算为 {r['_cap']:.4g} {unit_label}", "倍率换算")
        else:
            log(r["_row"], "单位", u_raw or "(空)", "待确认", f"未知单位，不换算、不插补（目标 {unit_label}）")
            r["_flag"] = "pending"

    # 4) 异常值：MAD 修正 z 分数（默认）；--trend-aware 时连续同向越界视为真实阶跃
    valid = sorted(r["_cap"] for r in dedup if r.get("_cap") is not None)
    n = len(valid)
    if n == 0:
        sys.exit("错误：没有一行可得到有效数值（全部缺失或单位待确认）")
    med = st.median(valid)
    mad = st.median([abs(c - med) for c in valid])
    if mad == 0:
        print(f"警告：MAD=0（有效值全部集中在 {med:g}），异常检测退化为无标记")
        lo_b = hi_b = med
    else:
        lo_b, hi_b = med - 3.5 * mad / 0.6745, med + 3.5 * mad / 0.6745
    for r in dedup:
        c = r.get("_cap")
        if c is None or r.get("_flag") == "pending":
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
                    log(r["_row"], "容量", f"行 {rows_txt}", f"取消 outlier 标记→trend",
                        f"连续 {j - i} 点同向越界(≥{k_run})，疑似真实阶跃(倍率切换/真实衰减)，保留参与计算，请人工确认")
                i = j
            else:
                i += 1

    # 5) 缺失插补：只用 ok/interpolated/trend 点作参考；连续缺失 ≥3 或缺参考端 → gap
    caps = [r.get("_cap") for r in dedup]

    def usable(k):
        return caps[k] is not None and dedup[k].get("_flag", "ok") in ("ok", "trend")

    i = 0
    while i < len(caps):
        if dedup[i].get("_flag") == "pending":
            i += 1
        elif caps[i] is None:
            j = i
            while j < len(caps) and caps[j] is None and dedup[j].get("_flag") != "pending":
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

    # 6) 输出
    col = out_col_name(unit_label)
    cleaned_path = os.path.join(outdir, "清洗后数据.csv")
    with open(cleaned_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["cycle", col, "flag", "source_row"])
        for r in dedup:
            c = r.get("_cap")
            w.writerow([r["cycle"].strip(), "" if c is None else f"{c:.3f}", r.get("_flag", "ok"), r["_row"]])
    audit_path = os.path.join(outdir, "audit_log.txt")
    with open(audit_path, "w", encoding="utf-8") as f:
        f.write("\n".join(audit) + "\n")

    eff = [r for r in dedup if r.get("_cap") is not None and r.get("_flag", "ok") in ("ok", "interpolated", "trend")]
    counts = {k: sum(1 for r in dedup if r.get("_flag", "ok") == k) for k in ("ok", "interpolated", "outlier", "trend", "gap", "pending")}
    first, last = eff[0]["_cap"], eff[-1]["_cap"]
    ratio = last / first * 100
    print("== 循环数据哨兵 · 清洗汇总 ==")
    print(f"输入行数(含重复): {len(rows)}  去重后: {len(dedup)}")
    print(f"有效清洗点: {len(eff)}  插补点: {counts['interpolated']}  异常标记: {counts['outlier']}"
          + (f"  趋势点(取消异常): {counts['trend']}" if args.trend_aware else "")
          + f"  gap: {counts['gap']}  待确认单位: {counts['pending']}")
    print(f"MAD 稳健异常界: [{lo_b:.2f}, {hi_b:.2f}] {unit_label} (中位数 {med:.2f})")
    if target_n == "mah/g":
        print(f"首圈容量: {first:.2f} {unit_label}   末圈容量: {last:.2f} {unit_label}")
        print(f"容量保持率: {ratio:.1f}%  (异常/待确认行已从计算中排除)")
    else:
        print(f"首点: {first:.2f} {unit_label}   末点: {last:.2f} {unit_label}   末/首 = {ratio:.1f}%")
    print(f"输出文件: {cleaned_path}")
    print(f"审计日志: {audit_path}  (共 {len(audit)} 条动作记录)")

    # 7) 可选：六策略对比（数据取单位换算后、未插补未标记的序列；待确认单位行按缺失计）
    if args.compare:
        series = [(float(r["cycle"]), r.get("_cap")) for r in dedup]
        if len(series) < 8:
            print(f"\n--compare：序列仅 {len(series)} 行(<8)，样本太少，不做策略对比")
        else:
            compare_report(series, unit_label, args.fade_window, args.fade_tol, args.retention_tol)


if __name__ == "__main__":
    main()
