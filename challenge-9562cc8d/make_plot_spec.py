# -*- coding: utf-8 -*-
"""
出版级曲线工坊（定稿版）：绘图规格 + 可运行 matplotlib 代码 + 带数据哈希的图注
  单图模式（默认，与毛坯 v1 一致）：python make_plot_spec.py <数据.csv> [--style nature|joule|thesis] [--out 目录]
  多图清单模式（并入自毛坯 v2）：python make_plot_spec.py <目录或 figures.yaml> --out 目录
  图注校验（并入自毛坯 v2）：    python make_plot_spec.py <csv|目录|figures.yaml> --check captions.md
  实跑出图（v3 新增）：          --render  生成后直接运行绘图代码出 PNG/PDF
  契约输出（v3 新增）：          --case-id <ID> 写 result.json（主结果/质量检查/渲染产物/不确定性）
图型自动识别（--kind 可强制）：cycle 循环容量曲线 / cv 循环伏安 / gcd 充放电曲线
v3 新增：数据质量检查（负值/重复点/样本量不足 → dq_flags 进规格与图注）、灰度可读性检查
（相邻曲线亮度差 <0.10 警告，绘图代码自动轮换线型）、多图面板编号 (a)(b)(c)、误差线含义声明。
纯标准库实现；生成的绘图代码需本地 matplotlib。示例数据均为模拟数据。
"""
import argparse, csv, hashlib, json, os, re, subprocess, sys

STYLES = {
    "nature": {"width_in": 3.5, "height_in": 2.6, "dpi": 300, "font": "Arial", "font_size": 7,
               "line_w": 1.0, "palette": ["#000000", "#E64B35", "#4DBBD5", "#00A087", "#3C5488", "#F39B7F", "#8491B4", "#91D1C5"],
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

KINDS = {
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
SERIES_COLS = ["cell_id", "sample_id", "scan_rate", "series", "label", "cell"]
LINE_STYLES = ["-", "--", "-.", ":"]   # 灰度打印时相邻曲线除颜色外再靠线型区分
MIN_LUM_DIFF = 0.10                    # 相邻曲线相对亮度差下限（低于则提示灰度打印难分）


def hex_lum(hx):
    """hex 颜色 → 相对亮度（Rec.709 加权，0–1）。"""
    hx = str(hx).lstrip("#")
    r, g, b = (int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def gray_check(style, n_series):
    """相邻已用颜色的最小亮度差；低于 MIN_LUM_DIFF 给灰度警告。"""
    pal = STYLES[style]["palette"][:n_series]
    lums = [hex_lum(c) for c in pal]
    diffs = [abs(a - b) for a, b in zip(lums, lums[1:])]
    mind = min(diffs) if diffs else 1.0
    return {"min_lum_diff": round(mind, 3),
            "warn": None if mind >= MIN_LUM_DIFF else
            f"相邻曲线亮度差 {mind:.2f} < {MIN_LUM_DIFF}，灰度打印可能难分（绘图代码已轮换线型，仍建议核灰度稿）"}


def dq_check(kind, series):
    """数据质量检查：负值、重复点、样本量不足。"""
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


def short_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()[:8]


def read_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def detect_kind(rows, series_col):
    cols = set(rows[0].keys()) if rows else set()
    for k in ("cv", "gcd", "cycle"):
        if KINDS[k]["x"] in cols and KINDS[k]["y"] in cols:
            return k
    print(f"提示: 列名 {sorted(cols)} 不匹配已知电池图型，走通用兜底（前两个数值列作 x/y）")
    return "cycle"  # 占位图型，load_series 随后按数值列重映射 x/y


def load_series(path, kind, series_col=None):
    rows = read_csv(path)
    if not rows:
        sys.exit(f"错误：{path} 没有数据行")
    if not series_col:
        series_col = next((c for c in SERIES_COLS if c in rows[0]), None)
    k = kind or detect_kind(rows, series_col)
    spec = dict(KINDS[k])
    if spec["x"] not in rows[0] or spec["y"] not in rows[0]:
        # 通用兜底：列名不匹配电池图型时，取前两个数值列作 x/y，不报错停摆
        num_cols = []
        for c in rows[0]:
            if c == series_col:
                continue
            ok = 0
            for r in rows[:20]:
                try:
                    float((r.get(c) or "").strip()); ok += 1
                except ValueError:
                    pass
            if ok >= max(1, len(rows[:20]) // 2):
                num_cols.append(c)
        if len(num_cols) >= 2:
            print(f"提示: 列名不匹配 {k} 图型，通用兜底用 {num_cols[0]} / {num_cols[1]} 作 x/y 轴")
            spec["x"], spec["y"] = num_cols[0], num_cols[1]
            spec["xlabel"], spec["ylabel"] = num_cols[0], num_cols[1]
    series, skipped = {}, 0
    for r in rows:
        try:
            x = float((r.get(spec["x"]) or "").strip())
            y = float((r.get(spec["y"]) or "").strip())
        except ValueError:
            skipped += 1
            continue
        sid = (r.get(series_col) or "series").strip() if series_col else "series"
        series.setdefault(sid, []).append((x, y))
    if spec["sort"]:
        for sid in series:
            series[sid].sort()
    if not series:
        sys.exit("错误：没有一条有效数据点")
    return series, series_col, k, skipped, {"x": spec["x"], "y": spec["y"], "xlabel": spec["xlabel"], "ylabel": spec["ylabel"]}


def caption_stats(kind, series):
    parts = []
    if kind == "cycle":
        for sid, pts in series.items():
            caps = [v for _, v in pts]
            ret = caps[-1] / caps[0] * 100
            parts.append(f"{sid}：{caps[0]:.1f}→{caps[-1]:.1f} mAh/g（保持率 {ret:.1f}%，有效点 {len(caps)}）")
    elif kind == "cv":
        for sid, pts in series.items():
            vmax = max(pts, key=lambda p: p[1])   # 氧化峰：电流最大
            vmin = min(pts, key=lambda p: p[1])   # 还原峰：电流最小
            parts.append(f"{sid}：氧化峰 {vmax[0]:.2f} V、还原峰 {vmin[0]:.2f} V，ΔEp {abs(vmax[0] - vmin[0]):.2f} V（{len(pts)} 点）")
    else:  # gcd：按电压升降分段，分别累计充电/放电比容量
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


def build_code(style, kind, series, series_col, data_rel, out_stem, panel=None, xy=None):
    S, spec = STYLES[style], dict(KINDS[kind])
    if xy:  # 通用兜底的实际 x/y 列与轴标签
        spec.update(xy)
    lines = [
        "# -*- coding: utf-8 -*-",
        f"# 自动生成 by make_plot_spec.py（style={style}, kind={kind}）。运行前 pip install matplotlib",
        "# 用法：python " + out_stem + ".py   → 在同目录输出 PNG 与 PDF",
        "import csv, os, matplotlib",
        "matplotlib.use('Agg')  # 无界面环境也能出图；需要弹窗预览时改为 TkAgg 并取消最后一行注释",
        "import matplotlib.pyplot as plt",
        "",
        f"_DATA_REL = {data_rel!r}",
        "_HERE = os.path.dirname(os.path.abspath(__file__))",
        "DATA_FILE = next((c for c in [os.path.join(_HERE, _DATA_REL),",
        "    os.path.join(os.getcwd(), _DATA_REL),",
        "    os.path.join(_HERE, os.path.basename(_DATA_REL)),",
        "    os.path.join(os.getcwd(), os.path.basename(_DATA_REL))] if os.path.exists(c)),",
        "    os.path.join(_HERE, _DATA_REL))",
        f"SERIES_COL = {series_col!r}",
        f"XCOL, YCOL = {spec['x']!r}, {spec['y']!r}",
        "SORT_BY_X = " + ("True" if spec["sort"] else "False"),
        f"PALETTE = {S['palette']!r}",
        f"LINE_STYLES = {LINE_STYLES!r}",
        "",
        "series = {}",
        "with open(DATA_FILE, encoding='utf-8-sig') as f:",
        "    for r in csv.DictReader(f):",
        "        try:",
        "            x, y = float(r[XCOL]), float(r[YCOL])",
        "        except (TypeError, ValueError):",
        "            continue",
        "        series.setdefault((r.get(SERIES_COL) or 'series').strip(), []).append((x, y))",
        "if SORT_BY_X:",
        "    for sid in series:",
        "        series[sid].sort()",
        "",
        f"plt.rcParams.update({{",
        f"    'font.family': {S['font']!r}, 'font.size': {S['font_size']},",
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
        lines.append(f"ax.text(0.02, 0.98, '({panel})', transform=ax.transAxes, va='top', fontweight='bold')  # 面板编号")
    lines += [
        "fig.tight_layout()",
        f"fig.savefig({(out_stem + '.png')!r}, dpi={S['dpi']})",
        f"fig.savefig({(out_stem + '.pdf')!r})",
        "print('saved:', " + repr(out_stem + ".png") + ", " + repr(out_stem + ".pdf") + ")",
        "# plt.show()",
    ]
    return "\n".join(lines)


def read_figures_yaml(path):
    """极简解析：figs: 下若干 '- fig_id: N' 条目，条目内 'key: value'；不依赖 pyyaml。"""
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


def rel_or_abs(path, base):
    """始终返回相对路径（允许 ../），绝不嵌入本机绝对路径。"""
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:  # 跨盘符等：退回文件名，运行时在脚本目录/cwd 定位
        return os.path.basename(path)


def process_one(csv_path, style, kind, fig_title, fig_id, outdir, series_col=None, panel=None):
    series, series_col, kind, skipped, xy = load_series(csv_path, kind, series_col)
    S = STYLES[style]
    if len(series) > 8:
        keep = sorted(series)[:8]
        print(f"提示: 图 {fig_id} 曲线数 {len(series)} > 8，只取前 8 条: {keep}")
        series = {k: series[k] for k in keep}
    title = fig_title or KINDS[kind]["title_default"]
    stats = caption_stats(kind, series)
    if len(series) == 1:
        stats = stats.split("：", 1)[1] if "：" in stats else stats   # 单曲线时省掉系列名
    h = short_hash(csv_path)
    dq = dq_check(kind, series)
    caption = f"图 {fig_id}. {title}。{stats}"
    if kind == "cycle":
        caption += "（保持率按各曲线首末点计算，未加误差线；如需均值±标准差请提供平行样分组数据）"
    if dq:
        caption += " ⚠数据质量提示：" + "；".join(dq)
    caption += f" [data:{h}]"
    gray = gray_check(style, len(series))
    spec = {"fig_id": fig_id, "data_file": os.path.basename(csv_path), "data_sha256_8": h, "kind": kind,
            "series_col": series_col, "n_series": len(series), "skipped_rows": skipped, "dq_flags": dq,
            "gray_check": gray, "panel": f"({panel})" if panel else None,
            "error_bars": "无（单条曲线，非平行样均值；统计值见图注文字）" if kind == "cycle" else "无（曲线图，不加误差线）",
            "style": style, "style_note": S["note"], "style_source": S["source"],
            "width_in": S["width_in"], "height_in": S["height_in"], "dpi": S["dpi"], "font": S["font"],
            "font_size": S["font_size"], "line_w": S["line_w"], "xlabel": KINDS[kind]["xlabel"], "ylabel": KINDS[kind]["ylabel"]}
    if gray["warn"]:
        print(f"提示: 图 {fig_id} {gray['warn']}")
    code = None
    if outdir:
        stem = f"plot_code_fig{fig_id}_{kind}"
        code = build_code(style, kind, series, series_col, rel_or_abs(csv_path, outdir), stem, panel=panel, xy=xy)
    return spec, caption, code, stem if outdir else None


def render_all(code_paths, outdir):
    """--render：实跑生成的绘图代码出 PNG/PDF，回读核对产物存在。"""
    rendered = []
    for cp in code_paths:
        cp = os.path.abspath(cp)
        stem = os.path.splitext(os.path.basename(cp))[0]
        r = subprocess.run([sys.executable, "-X", "utf8", cp], capture_output=True, text=True,
                           encoding="utf-8", cwd=outdir)
        png, pdf = os.path.join(outdir, stem + ".png"), os.path.join(outdir, stem + ".pdf")
        ok = r.returncode == 0 and os.path.exists(png) and os.path.exists(pdf)
        rendered.append({"code": os.path.basename(cp), "exit": r.returncode,
                         "png": os.path.basename(png) if os.path.exists(png) else None,
                         "pdf": os.path.basename(pdf) if os.path.exists(pdf) else None})
        print(f"出图 {'✔' if ok else '✘ exit=' + str(r.returncode)}: {os.path.basename(png)} / {os.path.basename(pdf)}"
              + ("" if ok else f"\n{r.stderr[-300:]}" if r.stderr else ""))
    return rendered


def write_result_json(path, case_id, specs, captions_path, rendered, outdir):
    """一次生成运行 → result.json（平台契约）。"""
    uncertainty = []
    for sp in specs:
        for f in sp["dq_flags"]:
            uncertainty.append(f"图 {sp['fig_id']}：{f}")
        if sp["gray_check"]["warn"]:
            uncertainty.append(f"图 {sp['fig_id']}：{sp['gray_check']['warn']}")
        if sp["skipped_rows"]:
            uncertainty.append(f"图 {sp['fig_id']}：{sp['skipped_rows']} 行非数值被跳过")
    if rendered is None:
        uncertainty.append("未实跑出图（未加 --render），PNG/PDF 产物不存在")
        status = "partial"
    else:
        bad = [r for r in rendered if r["exit"] != 0]
        if bad:
            uncertainty.append(f"{len(bad)} 张图出图失败")
            status = "partial"
        else:
            status = "partial" if uncertainty else "complete"
    result = {
        "case_id": case_id,
        "status": status,
        "main_result": {
            "figures": [{"fig_id": sp["fig_id"], "kind": sp["kind"], "n_series": sp["n_series"],
                         "data_sha256_8": sp["data_sha256_8"]} for sp in specs],
            "captions_file": captions_path,
            "spec_file": "plot_spec.json",
        },
        "quality_checks": {
            "dq_flags": {str(sp["fig_id"]): sp["dq_flags"] for sp in specs},
            "gray_check": {str(sp["fig_id"]): sp["gray_check"] for sp in specs},
            "error_bars": {str(sp["fig_id"]): sp["error_bars"] for sp in specs},
        },
        "render_and_versions": {
            "rendered": rendered if rendered is not None else None,
            "note": "PNG/PDF 为运行时产物（二进制），不进提交包",
        },
        "sources": [sp["data_file"] for sp in specs],
        "uncertainty": uncertainty or ["无"],
        "change_log": [],
    }
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"result.json：{path}  status={status}" + (f"（{len(uncertainty)} 条缺口如实列出）" if uncertainty else "（无缺口）"))
    return result


def main():
    ap = argparse.ArgumentParser(description="出版级曲线工坊")
    ap.add_argument("input", help="数据 CSV，或含 figures.yaml 的目录 / figures.yaml 路径")
    ap.add_argument("--style", default="joule", choices=list(STYLES))
    ap.add_argument("--kind", default=None, choices=list(KINDS), help="强制图型（默认按列名自动识别）")
    ap.add_argument("--out", default=None, help="输出目录：写 plot_spec.json / plot_code_*.py / captions.md")
    ap.add_argument("--check", default=None, metavar="captions.md", help="校验图注中的数据哈希是否与当前数据一致")
    ap.add_argument("--case-id", default=None, help="案例 ID；给定则写 result.json（平台契约）")
    ap.add_argument("--result", default=None, help="result.json 输出路径（默认 <out>/result.json）")
    ap.add_argument("--render", action="store_true", help="生成后实跑绘图代码出 PNG/PDF（需 matplotlib）")
    args = ap.parse_args()

    # ---- 判断输入形态 ----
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
        # ---- 多图清单模式 ----
        if not args.out:
            sys.exit("错误：多图清单模式需要 --out 输出目录")
        base = os.path.dirname(os.path.abspath(manifest))
        figs = read_figures_yaml(manifest)
        if not figs:
            sys.exit("错误：figures.yaml 未解析到条目（需要 fig_id 与 data_file）")
        os.makedirs(args.out, exist_ok=True)
        specs, captions, code_paths = [], [], []
        print(f"== 多图清单模式：{len(figs)} 张图 → {args.out} ==")
        for i, f in enumerate(figs, 1):
            fid = f.get("fig_id") or i
            p = os.path.join(base, f["data_file"])
            if not os.path.exists(p):
                print(f"图 {fid}: 数据文件缺失（{f['data_file']}），跳过，不猜图注"); continue
            spec, caption, code, stem = process_one(p, f.get("style") or args.style, f.get("data_kind") or args.kind,
                                                    f.get("fig_title"), fid, args.out, panel=chr(96 + i))
            with open(os.path.join(args.out, stem + ".py"), "w", encoding="utf-8") as fh:
                fh.write(code + "\n")
            specs.append(spec); captions.append(caption); code_paths.append(os.path.join(args.out, stem + ".py"))
            print(f"图 {fid}: {spec['kind']:5s} {spec['n_series']} 条曲线  规格+代码+图注已生成 [data:{spec['data_sha256_8']}] → {stem}.py")
        with open(os.path.join(args.out, "plot_spec.json"), "w", encoding="utf-8") as fh:
            json.dump(specs, fh, ensure_ascii=False, indent=2)
        cap_path = os.path.join(args.out, "captions.md")
        with open(cap_path, "w", encoding="utf-8") as fh:
            fh.write("# 图注（自动生成，[data:xxxxxxxx] 为数据文件 SHA-256 前 8 位）\n\n" + "\n\n".join(captions) + "\n")
        print(f"\n图注文件: {cap_path}；改动数据后用 --check 校验。")
        rendered = render_all(code_paths, args.out) if args.render else None
        if args.case_id:
            write_result_json(args.result or os.path.join(args.out, "result.json"), args.case_id,
                              specs, cap_path, rendered, args.out)
        return

    # ---- 单图模式（默认，与 v1 一致：stdout 三段） ----
    if not os.path.exists(args.input):
        sys.exit(f"错误：找不到输入文件 {args.input}")
    outdir = args.out
    if outdir:
        os.makedirs(outdir, exist_ok=True)
    spec, caption, code, stem = process_one(args.input, args.style, args.kind, None, 1, outdir)
    print("== plot_spec.json ==")
    print(json.dumps(spec, ensure_ascii=False, indent=2))
    print("\n== plot_code.py（读 CSV 出图，可直接保存运行）==")
    print(code if code else build_code(args.style, spec["kind"], load_series(args.input, spec["kind"], spec["series_col"])[0],
                                        spec["series_col"], rel_or_abs(args.input, os.getcwd()), "plot_code",
                                        xy=load_series(args.input, spec["kind"], spec["series_col"])[4]))
    print("\n== caption_draft.md ==")
    print(caption)
    if outdir:
        with open(os.path.join(outdir, stem + ".py"), "w", encoding="utf-8") as fh:
            fh.write(code + "\n")
        with open(os.path.join(outdir, "plot_spec.json"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
        cap_path = os.path.join(outdir, "captions.md")
        with open(cap_path, "w", encoding="utf-8") as fh:
            fh.write("# 图注（自动生成）\n\n" + caption + "\n")
        print(f"\n已写入 {outdir}: plot_spec.json / {stem}.py / captions.md")
        rendered = render_all([os.path.join(outdir, stem + ".py")], outdir) if args.render else None
        if args.case_id:
            write_result_json(args.result or os.path.join(outdir, "result.json"), args.case_id,
                              [spec], cap_path, rendered, outdir)


if __name__ == "__main__":
    main()
