# -*- coding: utf-8 -*-
"""
循环数据哨兵（v2.3）：审计式清洗，对齐组织方 revision2 口径
  核心原则：**不插补、不推断缺失/非法源值**；每条动作写审计日志；报告数字与结果表自检一致。
  流程：列名标准化（可外置 --rules）→ 主键去重（近似重复规范化）→ 稳健数值解析（千分位/全角/科学计数）
        → 单位换算 → LOD/ND 语义识别 → MAD 异常标记(只标不删) → 质量报告 + 一致性自检 → 可选 --json
  --trend-aware   连续 ≥K 点同向越界视为疑似真实阶跃，不标异常
  --merge         第二张表跨表主键对齐（冲突只列不改）

用法:
  python clean_loop_data.py <输入.csv> [输出目录] --target-unit <目标单位>
        [--rules rules.json] [--dedup key|adjacent|off] [--trend-aware] [--trend-run 3]
        [--qc-min 下限] [--qc-max 上限] [--passthrough]
        [--merge 第二张表.csv] [--merge-key 列] [--json result.json] [--case-id <id>]
纯标准库实现。示例数据均为模拟数据。
"""
import argparse, csv, hashlib, json, os, re, sys, statistics as st

VERSION = "cycle-data-sentinel/2.3"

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
    if enc_used == "utf-8-sig" and not raw.startswith(b"\xef\xbb\xbf"):
        enc_used = "utf-8"  # 无 BOM 的普通 UTF-8，如实记录
    if enc_used is None:
        sys.exit("错误：无法按 utf-8/gbk 解码输入文件（编码乱码），请确认文件编码")
    if enc_used not in ("utf-8-sig", "utf-8"):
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
    ap = argparse.ArgumentParser(description="循环数据哨兵：审计式清洗（不插补、不推断，逐条审计）")
    ap.add_argument("input")
    ap.add_argument("outdir", help="输出目录（必填；不要指向输入文件所在目录，原文件不得覆盖）")
    ap.add_argument("--target-unit", required=True, help="目标单位（必填，取自数据字典/清洗工单；不设默认值以免套错量纲）")
    ap.add_argument("--rules", default=None, help="外置规则配置 JSON（synonyms/na_tokens/lod_tokens/unit_scale），对应案例数据字典与工单")
    ap.add_argument("--dedup", choices=["key", "adjacent", "off"], default="key",
                    help="重复记录：key=按主键(cycle)识别全部重复保留首条（默认）；adjacent=仅相邻完全重复；off=不去重")
    ap.add_argument("--trend-aware", action="store_true", help="连续≥K点同向越界视为真实阶跃，不标异常")
    ap.add_argument("--trend-run", type=int, default=3, help="趋势感知的最小连续点数 K（默认 3）")
    ap.add_argument("--qc-min", type=float, default=None, help="字典给定的 QC 下限（目标单位口径，含边界；越界标 qc_invalid）")
    ap.add_argument("--qc-max", type=float, default=None, help="字典给定的 QC 上限（目标单位口径，含边界；越界标 qc_invalid）")
    ap.add_argument("--passthrough", action="store_true", help="宽表模式：清洗表保留全部原始列，再追加换算值、flag、source_row")
    ap.add_argument("--json", default=None, help="结构化结果输出路径")
    ap.add_argument("--case-id", default=None, help="案例标识（写入 --json）")
    ap.add_argument("--merge", default=None, help="（可选）第二张表 CSV，按主键跨表对齐/冲突检测；默认关闭")
    ap.add_argument("--merge-key", default=None, help="跨表对齐的主键列名（第二张表中的列；缺省用本表主键同名列 cycle）")
    args = ap.parse_args()
    if args.qc_min is not None and args.qc_max is not None and args.qc_min > args.qc_max:
        ap.error("--qc-min 不能大于 --qc-max")

    src = args.input
    outdir = args.outdir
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

    # 1) 列名标准化（先留原始行副本，供 --passthrough 原样透传宽表全部列）
    original_header = list(rows[0].keys())
    for r in rows:
        r["_original"] = {c: r.get(c, "") for c in original_header}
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

    # 3) 数值解析 + LOD 语义 + 单位换算（换算记录进 unit_map，保证可逆/留映射表）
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
            log(r["_row"], "容量", raw_v, "标记 missing(不插补)",
                "空值或非数值；缺失与非法值不推断，原值保留待人工处理")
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

    # 3.5) QC 物理范围：字典给定的上下限（目标单位口径，含边界），越界保留原值并标 qc_invalid，
    #      不参与 MAD 诊断与下游统计；优先级高于 outlier/trend，低于 duplicate/missing/below_lod/pending。
    if args.qc_min is not None or args.qc_max is not None:
        lo_txt = "-∞" if args.qc_min is None else f"{args.qc_min:g}"
        hi_txt = "+∞" if args.qc_max is None else f"{args.qc_max:g}"
        for r in dedup:
            c = r.get("_cap")
            if c is None or r.get("_flag") in ("duplicate", "missing", "below_lod", "pending"):
                continue
            if (args.qc_min is not None and c < args.qc_min) or (args.qc_max is not None and c > args.qc_max):
                r["_flag"] = "qc_invalid"
                log(r["_row"], "QC范围", f"{c:.4g} {unit_label}", "标记 qc_invalid(保留原值)",
                    f"超出字典 QC 范围 [{lo_txt}, {hi_txt}] {unit_label}，不参与统计")

    # 4) 异常值：MAD 修正 z 分数（默认只标不删）；--trend-aware 连续同向越界视为真实阶跃
    valid = sorted(r["_cap"] for r in dedup if r.get("_cap") is not None and r.get("_flag") in (None, "ok"))  # qc_invalid 已带 flag，自动排除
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
        if c is None or r.get("_flag") in ("pending", "duplicate", "below_lod", "missing", "qc_invalid"):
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

    # 5) 缺失值：不插补（组织方口径：不得插补/推断缺失与非法源值），全部以 missing 标记保留在表中

    # 6) 输出清洗表
    col = out_col_name(unit_label)
    cleaned_path = os.path.join(outdir, "清洗后数据.csv")
    with open(cleaned_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if args.passthrough:
            extra = [c for c in (col, "flag", "source_row") if c not in original_header]
            # 原始列名与追加列冲突时给追加列加 cleaned_ 前缀，避免覆盖原始列
            rename = {c: ("cleaned_" + c if c in original_header else c) for c in (col, "flag", "source_row")}
            w.writerow(original_header + [rename[c] for c in (col, "flag", "source_row")])
            for r in dedup:
                c = r.get("_cap")
                w.writerow([r["_original"].get(h, "") for h in original_header] +
                           ["" if c is None else f"{c:.3f}", r.get("_flag") or "ok", r["_row"]])
        else:
            w.writerow(["cycle", col, "flag", "source_row"])
            for r in dedup:
                c = r.get("_cap")
                w.writerow([r["cycle"].strip(), "" if c is None else f"{c:.3f}", r.get("_flag") or "ok", r["_row"]])
    audit_path = os.path.join(outdir, "audit_log.txt")
    with open(audit_path, "w", encoding="utf-8") as f:
        f.write(f"# {VERSION} | 输入 {os.path.basename(src)} (sha256 {input_sha[:16]}…) | 规则 {rules_src} | 去重 {args.dedup} | 插补 关（不插补、不推断）\n")
        f.write("\n".join(audit) + "\n")

    # 7.5) 可选：跨表主键对齐（--merge 第二张表）——主键归一化后对齐，冲突如实列出，不自动改数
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
    eff = [r for r in dedup if r.get("_cap") is not None and (r.get("_flag") or "ok") in ("ok", "trend")]
    out_rows = list(csv.DictReader(open(cleaned_path, encoding="utf-8")))
    flags_in_file = {}
    flag_col = "cleaned_flag" if (args.passthrough and "flag" in original_header) else "flag"
    for r in out_rows:
        flags_in_file[r[flag_col]] = flags_in_file.get(r[flag_col], 0) + 1
    consistency = (len(out_rows) == len(dedup)) and (flags_in_file == {k: v for k, v in counts.items() if v})
    ratio = (eff[-1]["_cap"] / eff[0]["_cap"] * 100) if eff else None

    report_path = os.path.join(outdir, "quality_report.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"数据质量报告（{VERSION}）\n")
        f.write(f"输入: {os.path.basename(src)} (sha256 {input_sha})\n编码: {enc_used}；规则: {rules_src}\n")
        f.write(f"去重策略: {args.dedup}；插补: 关（不插补、不推断缺失/非法源值）\n")
        if n_bad_rows:
            f.write(f"⚠ 输入疑似损坏: {n_bad_rows} 行列数与表头不符，已截断至表头宽度继续（见审计日志）\n")
        f.write("\n")
        f.write(f"总行数(含重复): {len(rows)}；输出行数: {len(out_rows)}；重复标记/删除: {n_dup}\n\n")
        f.write("flag 分布（与 清洗后数据.csv 逐行一致）:\n")
        for k in ("ok", "outlier", "trend", "qc_invalid", "pending", "missing", "below_lod", "duplicate"):
            if counts.get(k):
                f.write(f"  {k}: {counts[k]}\n")
        f.write(f"\n字段级: 数值列缺失(missing) {counts.get('missing', 0)} 条；"
                f"低于检出限(below_lod) {counts.get('below_lod', 0)} 条；重复(duplicate) {counts.get('duplicate', 0)} 条；"
                f"单位待确认(pending) {counts.get('pending', 0)} 条；QC 越界(qc_invalid) {counts.get('qc_invalid', 0)} 条；MAD 异常(outlier) {counts.get('outlier', 0)} 条\n")
        if med is not None:
            f.write(f"MAD 稳健界: [{lo_b:.2f}, {hi_b:.2f}] {unit_label} (中位数 {med:.2f}，有效值 {n} 个)\n")
        if eff:
            f.write(f"首个有效值: {eff[0]['_cap']:.2f} {unit_label}（原始行 {eff[0]['_row']}）  末个有效值: {eff[-1]['_cap']:.2f} {unit_label}（原始行 {eff[-1]['_row']}）  末/首 = {ratio:.1f}%（仅当主键为时间/循环序号时才可解读为保持率）\n")
        f.write(f"审计动作: {len(audit)} 条（见 audit_log.txt）\n")
        # 单位换算映射表（可逆依据：factor 与 inverse 成对给出）
        if unit_map:
            f.write("\n单位换算映射表（factor/inverse 成对，换算可逆；via_mass=按质量列换算，逆运算需同质量）:\n")
            for (fu, tu), um in unit_map.items():
                if um["via_mass"]:
                    f.write(f"  {fu} → {tu}: 逆运算 = 值 × 质量(mg) / 1000；覆盖 {um['rows']} 行\n")
                else:
                    f.write(f"  {fu} → {tu}: ×{um['factor']:g}（逆 ×{um['inverse']:.6g}）；覆盖 {um['rows']} 行\n")
        # 跨表对齐摘要
        if merge_summary:
            f.write(f"\n跨表对齐: 第二表 {merge_summary['table_b']}（主键 {merge_summary['key_column']}）| 匹配 {merge_summary['matched']} | 仅主表 {merge_summary['only_in_a']} | 仅第二表 {merge_summary['only_in_b']} | 数值冲突 {merge_summary['n_conflicts']} | 单位口径不同跳过比对 {merge_summary.get('value_comparison_skipped_unit_mismatch', 0)}\n")
            for cf in merge_summary["conflicts"]:
                f.write(f"  ⚠ 冲突 主键 {cf['key']}: 主表 {cf['table_a']} vs 第二表 {cf['table_b']}（{cf['b_column']}）——需人工确认以哪张表为准\n")
        # 统计假设与图表选择记录（题集覆盖项；只记录口径与建议，不做统计建模）
        f.write("\n统计假设与图表选择记录（供下游复核，非统计建模）:\n")
        f.write("  统计口径: ①仅 flag 为 ok/trend 的行参与下游统计；②异常只标不删，统计不含 outlier；③缺失/LOD/QC越界/待确认单位行不插补、不推断，不参与统计；④下游统计前须先按 flag 过滤并在报告中写明口径。\n")
        n_eff = len(eff)
        if target_n and n_eff >= 2 and "cycle" in rows[0]:
            f.write("  图表建议: 主键为序号/循环号 → 推荐折线图（x=cycle, y=数值）+ outlier 行以红点叠加标注；若为平行样（主键重复组多）→ 推荐散点/箱线对比，不用折线连点。\n")
        else:
            f.write("  图表建议: 有效点不足或主键非序号型，不建议直接画趋势折线；先核对主键语义。\n")
        f.write(f"一致性自检: {'通过 ✓（报告数字与清洗后表格一致）' if consistency else '失败 ✗（请检查输出）'}\n")
        f.write("口径说明: 缺失/重复/LOD/QC越界/待确认行保留在表中并带 flag，未参与统计；不插补不推断源值。\n")

    print("== 循环数据哨兵 · 清洗汇总 ==")
    print(f"输入行数(含重复): {len(rows)}  去重策略: {args.dedup}（标记/删除重复 {n_dup}）  插补: 关（不插补、不推断）" + (f"  ⚠损坏行截断 {n_bad_rows}" if n_bad_rows else ""))
    if unit_map:
        parts = [f"{k[0]}→{k[1]}" + (f"(×{v['factor']:g})" if v["factor"] is not None else "(按质量)") for k, v in unit_map.items()]
        print(f"单位换算映射: {'；'.join(parts)}（映射表见质量报告，可逆）")
    print(f"flag 分布: {json.dumps(counts, ensure_ascii=False)}")
    if med is not None:
        print(f"MAD 稳健异常界: [{lo_b:.2f}, {hi_b:.2f}] {unit_label} (中位数 {med:.2f})")
    if eff:
        print(f"首个有效值: {eff[0]['_cap']:.2f} {unit_label}   末个有效值: {eff[-1]['_cap']:.2f} {unit_label}")
        print(f"末/首: {ratio:.1f}%  (missing/duplicate/below_lod/qc_invalid/pending 行保留在表中但不参与计算)")
    print(f"一致性自检: {'通过 ✓' if consistency else '失败 ✗'}")
    print(f"输出目录: {os.path.basename(os.path.normpath(outdir))}（相对调用方给定路径；不回显绝对路径）")
    print(f"输出文件: 清洗后数据.csv\n质量报告: quality_report.txt\n审计日志: audit_log.txt  (共 {len(audit)} 条动作记录)")

    # 8) 可选：结构化结果
    if args.json:
        doc = {"schema": VERSION, "case_id": args.case_id, "input": os.path.basename(src), "input_sha256": input_sha,
               "encoding": enc_used, "rules_source": rules_src,
               "environment": {"python": ".".join(map(str, sys.version_info[:3])), "script": VERSION},
               "args_echo": {k: getattr(args, k.replace("-", "_")) for k in ("target_unit", "dedup", "trend_aware", "qc_min", "qc_max", "passthrough", "merge", "merge_key")},
               "cleaning": {"total_rows": len(rows), "output_rows": len(out_rows), "duplicates": n_dup,
                            "flags": counts, "mad_bounds": [lo_b, hi_b], "median": med,
                            "corrupted_rows_truncated": n_bad_rows},
               "unit_map": {f"{k[0]}->{k[1]}": v for k, v in unit_map.items()},
               "merge": merge_summary,
               "result": {"effective_points": len(eff), "first": eff[0]["_cap"] if eff else None,
                          "last": eff[-1]["_cap"] if eff else None, "last_over_first_pct": ratio},
               "outputs": {"cleaned": os.path.basename(cleaned_path), "audit": os.path.basename(audit_path),
                           "quality_report": os.path.basename(report_path)},
               "status": "ok" if consistency else "partial_report_mismatch",
               "uncertainty": ["QC 范围仅在字典给出 --qc-min/--qc-max 时判定，越界保留原值标 qc_invalid",
                               "异常值只标记不删除；真实阶跃与设备漂移的区分需人工确认",
                               "缺失/LOD/QC越界/待确认单位行保留在表中不参与统计；不插补不推断源值",
                               "MAD=0 或全部判异常时阈值失效，已警告并按原样输出"],
               "sources": [os.path.basename(src)] + ([os.path.basename(args.rules)] if args.rules else [])}
        with open(args.json, "w", encoding="utf-8") as fo:
            json.dump(doc, fo, ensure_ascii=False, indent=2)
        print(f"结构化结果已写出 {os.path.basename(args.json)}（status={doc['status']}）")


if __name__ == "__main__":
    main()
