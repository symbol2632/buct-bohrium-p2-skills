# -*- coding: utf-8 -*-
"""
风格令牌卡：设计令牌 JSON → 批量校验图 spec / 生成 rcParams 代码
用法:
  python style_token_guard.py check  <tokens.json> <spec1.json> [spec2.json ...]
  python style_token_guard.py emit   <tokens.json>
纯标准库实现，不产图片（只收文本约束）。示例数据为模拟数据。
"""
import json, sys

KNOWN_COLORS = {"black", "white", "red", "blue", "green", "gray", "grey"}

def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def color_ok(c, palette):
    pal = {p.lower() for p in palette}
    return c.lower() in pal or c.lower() in KNOWN_COLORS

def nearest_font(sz, scale):
    return min(scale, key=lambda x: abs(x - sz))

def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("check", "emit"):
        print("用法: python style_token_guard.py check <tokens.json> <spec.json>...\n"
              "      python style_token_guard.py emit <tokens.json>")
        sys.exit(1)
    mode, tok_path, spec_paths = sys.argv[1], sys.argv[2], sys.argv[3:]
    t = load(tok_path)
    for k in ("palette", "dpi", "line", "fonts", "canvas"):
        if k not in t:
            print(f"错误：令牌文件缺关键字段 {k!r}"); sys.exit(1)

    if mode == "emit":
        print("== 从令牌生成的 rcParams 代码（粘贴到绘图脚本开头）==")
        print("import matplotlib as mpl")
        print("mpl.rcParams.update({")
        print(f"    'axes.prop_cycle': mpl.cycler(color={json.dumps(t['palette'])}),")
        print(f"    'lines.linewidth': {t['line']['width']},")
        print(f"    'figure.dpi': {t['dpi']}, 'savefig.dpi': {t['dpi']},")
        print(f"    'font.size': {t['fonts']['base']},")
        print(f"    'axes.titlesize': {t['fonts']['title']},")
        print(f"    'axes.labelsize': {t['fonts']['label']},")
        print(f"    'xtick.labelsize': {t['fonts']['tick']}, 'ytick.labelsize': {t['fonts']['tick']},")
        print(f"    'legend.fontsize': {t['fonts']['tick']},")
        print(f"    'axes.spines.top': False, 'axes.spines.right': False,")
        print("})")
        return

    # check 模式
    total, passed = len(spec_paths), 0
    for sp in spec_paths:
        s = load(sp)
        name = s.get("figure", sp)
        issues = []
        for i, c in enumerate(s.get("colors", [])):
            if not color_ok(c, t["palette"]):
                issues.append(f"颜色 #{i} {c!r} 不在色板内 → 建议改用 {t['palette'][i % len(t['palette'])]}")
        lw = s.get("linewidth")
        if lw is not None and lw != t["line"]["width"]:
            issues.append(f"线宽 {lw} ≠ 令牌 {t['line']['width']} → 改为 {t['line']['width']}")
        if s.get("dpi") != t["dpi"]:
            issues.append(f"DPI {s.get('dpi')} ≠ 令牌 {t['dpi']} → 重设 savefig.dpi={t['dpi']}")
        for role in ("base", "title", "label", "tick"):
            sz = s.get("fonts", {}).get(role)
            if sz is None:
                continue
            if sz not in t["fonts"].get("scale", [t["fonts"].get(role, sz)]):
                near = nearest_font(sz, t["fonts"].get("scale", [sz]))
                issues.append(f"字号 {role}={sz} 不在令牌阶内 → 最接近的合法值 {near}")
        w, h = s.get("figsize", [None, None])
        cw, ch = t["canvas"]["figsize"]
        if w is not None and (w, h) != (cw, ch):
            issues.append(f"画布 {w}×{h} ≠ 令牌 {cw}×{ch} → 统一为 {cw}×{ch}")
        print(f"\n== 校验 {name} ==")
        if issues:
            for it in issues:
                print(f"✘ {it}")
            print(f"结论：FAIL（{len(issues)} 处违规）")
        else:
            passed += 1
            print("✔ 全部令牌合规。结论：PASS")
    print(f"\n== 汇总 ==\n{passed}/{total} 张图通过。")

if __name__ == "__main__":
    main()
