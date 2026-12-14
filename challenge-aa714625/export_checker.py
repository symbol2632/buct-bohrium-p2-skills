# -*- coding: utf-8 -*-
"""
导出质检员（定稿版）：图件导出规范批量检查 + 健康分 + 目录树 + dry-run 重命名计划
  清单模式（默认，与毛坯 v1 一致）：python export_checker.py <清单.csv> <rules.yaml> [--out 报告.md]
  直读模式（新增）：              python export_checker.py --dir <图件目录> --rules <rules.yaml> [--merge 清单.csv] [--out 报告.md]
      标准库直接解析 PNG / JPEG 文件头取像素尺寸、DPI、色彩模式；tif/pdf/svg 等不直读，可用 --merge 的清单补属性
并入自毛坯 v2：导出健康分（分组扣分→0–100）、ASCII 目录树、命名违规的"旧名→建议新名"dry-run 计划（只建议不改文件）
纯标准库实现。示例数据为模拟数据。
"""
import argparse, csv, os, re, struct, sys
from collections import defaultdict

GROUP_WEIGHT = {"resolution": 15, "format": 15, "naming": 5, "color": 10, "other": 10}
GROUP_NAME = {"resolution": "分辨率/像素", "format": "文件格式", "naming": "命名规范", "color": "色彩模式", "other": "其他"}
PNG_COLOR_TYPE = {0: "Gray", 2: "RGB", 3: "Palette", 4: "GrayA", 6: "RGBA"}
SOF_MARKERS = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


# ---------------- 规则库 ----------------
def load_rules(path):
    rules, cur = [], None
    try:
        f = open(path, encoding="utf-8")
    except FileNotFoundError:
        sys.exit(f"错误：找不到规则库 {path}")
    with f:
        for ln, raw in enumerate(f, 1):
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("- "):
                s = s[2:].strip()
                cur = {}
                rules.append(cur)
            if ":" in s and cur is not None:
                k, v = s.split(":", 1)
                v = v.strip()
                if v[:1] == '"' == v[-1:]:
                    v = v[1:-1].replace("\\\\", "\\")   # 双引号内 \\ 还原为 \
                else:
                    v = v.strip("'")
                cur[k.strip()] = v
            elif cur is None:
                sys.exit(f"错误：rules.yaml 第 {ln} 行无法解析（应以 '- id:' 开头）: {s}")
    if not rules:
        sys.exit("错误：rules.yaml 未解析到规则")
    for r in rules:
        for k in ("id", "field", "op", "value"):
            if k not in r:
                sys.exit(f"错误：规则 {r.get('id', '?')} 缺少字段 {k}")
        if r["op"] not in (">=", "<=", "in", "regex", "between", "ratio"):
            sys.exit(f"错误：规则 {r['id']} 的算子 {r['op']} 不支持（可用 >= <= in regex between ratio）")
    return rules


def to_num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def check_one(row, rules):
    """返回 [(rule, actual, expected, kind)]，kind ∈ violation / skip"""
    out = []
    for r in rules:
        rid, field, op, val = r["id"], r["field"], r["op"], r["value"]
        actual = str(row.get(field) if row.get(field) is not None else "").strip()
        if actual == "":
            out.append((r, "(缺失)", val, "skip"))   # 直读模式拿不到的属性：跳过不判违规
            continue
        if op in (">=", "<="):
            a, b = to_num(actual), to_num(val)
            if a is None:
                out.append((r, actual, val, "violation"))   # 属性值可疑
            elif (op == ">=" and a < b) or (op == "<=" and a > b):
                out.append((r, actual, val, "violation"))
        elif op == "in":
            allowed = [v.strip() for v in val.split("|")]
            if actual.lower() not in [a.lower() for a in allowed]:
                out.append((r, actual, "/".join(allowed), "violation"))
        elif op == "regex":
            try:
                ok = re.match(val, actual)
            except re.error as e:
                sys.exit(f"错误：规则 {rid} 的正则无效：{e}")
            if not ok:
                out.append((r, actual, val, "violation"))
        elif op == "between":
            lo, hi = [to_num(v) for v in val.split("|")]
            a = to_num(actual)
            if a is None or not (lo <= a <= hi):
                out.append((r, actual, val, "violation"))
        elif op == "ratio":   # 宽高比：field 须为 width_px，自动取 height_px
            lo, hi = [to_num(v) for v in val.split("|")]
            w, h = to_num(actual), to_num(row.get("height_px"))
            if w is None or not h:
                out.append((r, actual, val, "skip"))
            elif not (lo <= w / h <= hi):
                out.append((r, f"{w / h:.2f}", val, "violation"))
    return out


# ---------------- 直读 PNG / JPEG 文件头 ----------------
def read_png(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("不是合法 PNG（签名/IHDR 不符）")
    w, h = struct.unpack(">II", data[16:24])
    color = PNG_COLOR_TYPE.get(data[25], f"type{data[25]}")
    dpi, pos = None, 8
    while pos + 8 <= len(data):
        ln, = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        if typ == b"pHYs":
            x, y, unit = struct.unpack(">IIB", data[pos + 8:pos + 17])
            dpi = round(x * 0.0254) if unit == 1 else None
        if typ == b"IDAT":
            break
        pos += 12 + ln
    return {"width_px": w, "height_px": h, "dpi": dpi if dpi else "", "color_mode": color,
            "_note": "" if dpi else "PNG 无 pHYs 或单位未知，DPI 不可得"}


def read_jpeg(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"\xff\xd8":
        raise ValueError("不是合法 JPEG（缺 SOI）")
    dpi, size, comps, note = None, None, None, ""
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker == 0xD9:
            break
        ln, = struct.unpack(">H", data[pos + 2:pos + 4])
        seg = data[pos + 4:pos + 2 + ln]      # 不含长度字段
        if marker == 0xE0 and seg[:5] == b"JFIF\0":
            units, xd = seg[7], struct.unpack(">H", seg[8:10])[0]
            dpi = xd if units == 1 else (round(xd * 2.54) if units == 2 and xd else None)
        if marker in SOF_MARKERS and len(seg) >= 6:
            h, w = struct.unpack(">HH", seg[1:5])
            size, comps = (w, h), seg[5]
        if marker == 0xDA:
            break
        pos += 2 + ln
    if size is None:
        raise ValueError("JPEG 中未找到 SOF 帧，无法取尺寸")
    if dpi is None:
        note = "JPEG 无 JFIF 密度信息（EXIF 分辨率未解析），DPI 不可得"
    return {"width_px": size[0], "height_px": size[1], "dpi": dpi if dpi else "",
            "color_mode": {1: "Gray", 3: "RGB", 4: "CMYK"}.get(comps, f"comp{comps}"), "_note": note}


def scan_dir(d, merge_csv=None):
    rows, skipped = [], []
    for root, _, files in os.walk(d):
        for fn in sorted(files):
            ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
            if ext not in ("png", "jpg", "jpeg"):
                if ext in ("tif", "tiff", "pdf", "svg", "eps", "bmp"):
                    skipped.append(os.path.relpath(os.path.join(root, fn), d).replace("\\", "/"))
                continue
            rel = os.path.relpath(os.path.join(root, fn), d).replace("\\", "/")
            p = os.path.join(root, fn)
            try:
                info = read_png(p) if ext == "png" else read_jpeg(p)
            except (ValueError, struct.error) as e:
                rows.append({"file_name": rel, "format": ext, "width_px": "", "height_px": "", "dpi": "",
                             "color_mode": "", "_status": "ERROR", "_note": f"解析失败：{e}"})
                continue
            info.update({"file_name": rel, "format": "png" if ext == "png" else "jpeg", "_status": "OK"})
            rows.append(info)
    if merge_csv:
        with open(merge_csv, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if not any(x["file_name"] == r.get("file_name") for x in rows):
                    r = dict(r)
                    r["_status"] = "MERGED"
                    r["_note"] = "属性来自清单（直读模式不支持该格式）"
                    rows.append(r)
                    if r["file_name"] in skipped:
                        skipped.remove(r["file_name"])
    return rows, skipped


# ---------------- 报告 ----------------
def suggest_name(name, fmt):
    stem, ext = (name.rsplit(".", 1) + [""])[:2] if "." in name else (name, "")
    new = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)
    new = re.sub(r"_+", "_", new).strip("_-")
    if not re.search(r"[A-Za-z0-9]", new):
        return None
    return f"{new}.{ext or fmt}"


def render_tree(names, status):
    root = {}
    for n in names:
        parts = n.split("/")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})
        node.setdefault("__files__", []).append((parts[-1], status.get(n, "")))
    lines = []

    def render(node, indent):
        for key in sorted(k for k in node if k != "__files__"):
            lines.append("  " * indent + key)
            render(node[key], indent + 1)
        for fn, st in sorted(node.get("__files__", [])):
            mark = {"PASS": "✓", "HOLD": "✗", "ERROR": "!", "SKIP": "–"}.get(st, "")
            lines.append("  " * indent + fn + (f"   [{mark} {st}]" if st else ""))
    render(root, 0)
    return lines


def main():
    ap = argparse.ArgumentParser(description="导出质检员")
    ap.add_argument("manifest", nargs="?", help="导出属性清单 CSV（清单模式）")
    ap.add_argument("rules_pos", nargs="?", help="规则库 YAML")
    ap.add_argument("--dir", help="直读模式：扫描此目录下的 PNG/JPEG 文件头")
    ap.add_argument("--rules", help="规则库 YAML（直读模式用）")
    ap.add_argument("--merge", help="直读模式补充：不直读格式的属性清单 CSV")
    ap.add_argument("--out", help="报告落盘路径")
    args = ap.parse_args()

    rules_path = args.rules or args.rules_pos
    if not rules_path:
        ap.error("需要提供规则库：清单模式 <清单.csv> <rules.yaml>，直读模式 --dir 目录 --rules rules.yaml")
    rules = load_rules(rules_path)

    if args.dir:
        if not os.path.isdir(args.dir):
            sys.exit(f"错误：目录不存在 {args.dir}")
        rows, skipped = scan_dir(args.dir, args.merge)
        mode = f"直读模式（扫描 {args.dir}）"
    else:
        if not args.manifest:
            ap.error("需要清单 CSV，或用 --dir 指定图件目录")
        try:
            f = open(args.manifest, encoding="utf-8-sig")
        except FileNotFoundError:
            sys.exit(f"错误：找不到清单 {args.manifest}")
        with f:
            rows = [dict(r) for r in csv.DictReader(f)]
        for r in rows:
            r["_status"] = "OK"
        need = {"file_name", "format", "width_px", "height_px", "dpi", "color_mode"}
        miss = [c for c in need if c not in rows[0]] if rows else list(need)
        if miss:
            sys.exit(f"错误：清单缺列 {miss}，请补齐表头（不猜字段）")
        skipped = []
        mode = f"清单模式（{args.manifest}）"

    print(f"# 导出质检报告 · {mode}")
    print(f"规则库 {len(rules)} 条：")
    for r in rules:
        print(f"- {r['id']}: {r['field']} {r['op']} {r['value']}（分组 {r.get('group', 'other')}）→ {r.get('fix', '')}")

    status, violations, skips = {}, [], []
    for row in rows:
        name = row["file_name"]
        if row.get("_status") == "ERROR":
            status[name] = "ERROR"
            violations.append((row, {"id": "UNREADABLE", "group": "other", "fix": "文件无法解析，重新导出"},
                               row.get("_note", ""), ""))
            continue
        res = check_one(row, rules)
        vs = [x for x in res if x[3] == "violation"]
        sk = [x for x in res if x[3] == "skip"]
        if vs:
            status[name] = "HOLD"
        elif sk and len(sk) == len(res):
            status[name] = "SKIP"
        else:
            status[name] = "PASS"
        violations += [(row, r, a, e) for r, a, e, _ in vs]
        skips += [(row, r, a) for r, a, e, _ in sk]

    print("\n## 目录树")
    print("```")
    print("\n".join(render_tree([r["file_name"] for r in rows], status)) or "(无文件)")
    print("```")

    print("\n## 逐文件检查")
    lines = ["| 文件 | 状态 | 违规规则 | 实际值 | 期望 | 修复建议 |", "|---|---|---|---|---|---|"]
    for row in rows:
        name = row["file_name"]
        vs = [v for v in violations if v[0] is row]
        if row.get("_status") == "ERROR":
            print(f"[ERROR] {name}：{row.get('_note')}")
            lines.append(f"| {name} | ERROR | UNREADABLE | - | - | 重新导出 |")
            continue
        print(f"[{status[name]}] {name}" + (f"  （{row['_note']}）" if row.get("_note") else ""))
        if not vs:
            lines.append(f"| {name} | {status[name]} | - | - | - | - |")
        for _, r, a, e in vs:
            print(f"   ✗ {r['id']}: {r['field']}={a}（期望 {r['op']} {e}）→ {r.get('fix', '')}")
            lines.append(f"| {name} | HOLD | {r['id']} | {r['field']}={a} | {r['op']} {e} | {r.get('fix', '')} |")
        for _, r, a in [s for s in skips if s[0] is row]:
            print(f"   – {r['id']}: 属性缺失，跳过")
            lines.append(f"| {name} | SKIP | {r['id']} | {a} | {r['op']} {r['value']} | 补充该属性后重检 |")
    for s in skipped:
        print(f"[SKIP] {s}：直读模式不支持该格式，且清单未补充属性")
        lines.append(f"| {s} | SKIP | - | - | - | 用清单模式或 --merge 补充属性 |")

    # 健康分（分组扣分）
    by_group = defaultdict(int)
    for _, r, _, _ in violations:
        by_group[r.get("group", "other")] += 1
    score = max(0, 100 - sum(GROUP_WEIGHT.get(g, 10) * n for g, n in by_group.items()))
    n_bad = len({v[0]["file_name"] for v in violations})
    print("\n## 健康分")
    if by_group:
        for g, n in sorted(by_group.items()):
            print(f"- {GROUP_NAME.get(g, g)}：{n} 条 × -{GROUP_WEIGHT.get(g, 10)}")
    print(f"导出健康分: {score}/100" + ("（良好）" if score >= 85 else "（建议整理）"))
    print(f"**汇总**：文件 {len(rows)} 个，违规 {len(violations)} 条，涉及 {n_bad} 个文件"
          + (f"；属性缺失跳过 {len(skips)} 条" if skips else "") + (f"；未检查文件 {len(skipped)} 个" if skipped else "") + "。")
    if not rows:
        print("\n⚠️ 目录/清单中没有可检查的图件，请确认路径与格式（直读模式只认 png/jpg/jpeg）。")
    print(f"**结论**：{'PASS 全部放行' if rows and not violations and not skipped else ('HOLD 修复后重检' if rows else '无内容')}")

    # dry-run 重命名计划
    naming_rules = [r for r in rules if r["field"] == "file_name"]
    plan = []
    if naming_rules:
        print("\n## dry-run 重命名计划（仅建议，不改文件）")
        used = {r["file_name"] for r in rows}
        for row in rows:
            name = row["file_name"]
            if not any(r in [v[1] for v in violations if v[0] is row] for r in naming_rules):
                continue
            new = suggest_name(name, row.get("format", ""))
            if not new:
                print(f"⚠️人工定名: {name}（清理后无有效 ASCII 字符，纯中文名不自动转写）")
                plan.append((name, "(人工定名)"))
            elif new.lower() == name.lower():
                print(f"ℹ️ {name}：仅扩展名/格式需核对，建议 {new}")
            elif new in used:
                print(f"⚠️冲突: {name} → {new}（已存在同名，请人工定名）")
                plan.append((name, f"(冲突) {new}"))
            else:
                used.add(new)
                print(f"{name} → {new}")
                plan.append((name, new))
        if not plan:
            print("无命名违规，无需重命名。")

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + f"\n\n**汇总**：违规 {len(violations)} 条，涉及 {n_bad} 个文件；健康分 {score}/100。\n")
            if plan:
                f.write("\n**重命名计划（dry-run）**\n\n" + "\n".join(f"- {a} → {b}" for a, b in plan) + "\n")
        print(f"\n报告已写入 {args.out}")


if __name__ == "__main__":
    main()
