# -*- coding: utf-8 -*-
"""
模板适配器：模板规范 YAML × PPT 文本稿 YAML → 逐页校验 + 修复建议
用法: python deck_template_adapter.py <模板规范.yaml> <文本稿.yaml>
新增：图表编号校验——文本稿顶层可选 figures 登记表（- no: 图3 / title: 循环曲线 / source: 论文图3），
标题/要点/讲稿中出现的 图N/表N 引用逐一对账：未登记 → ✘（待确认）；已登记未被引用 → 提示。
纯标准库实现；YAML 解析为子集实现（映射+方括号流式列表）。示例数据为模拟数据。
"""
import re
import sys

FIG_RE = re.compile(r"(图|表)\s*([0-9]+)")

def scal(v):
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        return [x.strip().strip("\"'") for x in v[1:-1].split(",") if x.strip()]
    if v in ("true", "false"):
        return v == "true"
    for cast in (int, float):
        try:
            return cast(v)
        except ValueError:
            pass
    return v.strip("\"'")

def parse_mini_yaml(text):
    """YAML 子集解析：顶层映射；'key:' 空值接更深缩进的映射或列表；列表项 '- ' 支持内联首键+后续键。"""
    lines = []
    for raw in text.splitlines():
        s = raw.rstrip()
        if not s.strip() or s.strip().startswith("#"):
            continue
        lines.append((len(s) - len(s.lstrip(" ")), s.strip()))
    pos = 0

    def parse_block(ind):
        nonlocal pos
        if pos < len(lines) and lines[pos][0] == ind and lines[pos][1].startswith("- "):
            lst = []
            while pos < len(lines) and lines[pos][0] == ind and lines[pos][1].startswith("- "):
                s = lines[pos][1][2:].strip()
                pos += 1
                if ":" in s:
                    k, _, v = s.partition(":")
                    item = {}
                    v = v.strip()
                    if v:
                        item[k.strip()] = scal(v)
                    while pos < len(lines) and lines[pos][0] > ind and not lines[pos][1].startswith("- "):
                        k2ind, s2 = lines[pos]
                        pos += 1
                        k2, _, v2 = s2.partition(":")
                        v2 = v2.strip()
                        if v2:
                            item[k2.strip()] = scal(v2)
                        elif k2.strip() == "note" and pos < len(lines) and lines[pos][1].startswith("- ") and lines[pos][1][2:].strip().startswith("id:"):
                            item[k2.strip()] = None   # v5 修复：同主分支，仅 note 键防吞并
                        else:
                            nxt = lines[pos][0] if pos < len(lines) else k2ind + 1
                            item[k2.strip()] = parse_block(nxt)
                    lst.append(item)
                else:
                    lst.append(scal(s))
            return lst
        d = {}
        while pos < len(lines) and lines[pos][0] == ind and not lines[pos][1].startswith("- "):
            s = lines[pos][1]
            pos += 1
            k, _, v = s.partition(":")
            v = v.strip()
            if v:
                d[k.strip()] = scal(v)
            else:
                # v5 修复：空值键仅对 note 生效——note: 空且后面紧跟 "- id:" 兄弟条目时视为同级，
                # 不吞并后续页（pages:/figures:/layouts: 等"集合键"后面的 "- id:" 仍是其值）
                if k.strip() == "note" and pos < len(lines) and lines[pos][1].startswith("- ") and lines[pos][1][2:].strip().startswith("id:"):
                    d[k.strip()] = None
                else:
                    nxt = lines[pos][0] if pos < len(lines) else ind + 1
                    d[k.strip()] = parse_block(nxt)
        return d

    return parse_block(0)

def main():
    if len(sys.argv) < 3:
        print("用法: python deck_template_adapter.py <模板规范.yaml> <文本稿.yaml>"); sys.exit(1)
    tpl = parse_mini_yaml(open(sys.argv[1], encoding="utf-8").read())
    deck = parse_mini_yaml(open(sys.argv[2], encoding="utf-8").read())
    layouts = {l["name"]: l for l in tpl.get("layouts", [])}
    rules = tpl.get("rules", {})
    pages = deck.get("pages", [])
    if not layouts or not pages:
        print("错误：模板规范缺 layouts 或文本稿缺 pages"); sys.exit(1)

    total, passed = len(pages), 0
    for i, p in enumerate(pages):
        pid = p.get("id", f"page{i+1}")
        lay = layouts.get(p.get("layout"))
        print(f"\n== 校验 {pid}（layout={p.get('layout')}）==")
        if lay is None:
            print(f"✘ 布局 {p.get('layout')!r} 不在模板中 → 可用布局: {sorted(layouts)}")
            continue
        issues = []
        title = p.get("title", "")
        bullets = p.get("bullets", []) or []
        note = p.get("note") or ""
        tm = lay.get("title_max")
        if tm and len(title) > tm:
            issues.append(f"标题 {len(title)} 字 > 上限 {tm} → 建议压缩为：{title[:tm]}…")
        bm = lay.get("bullets_max")
        if bm and len(bullets) > bm:
            issues.append(f"要点 {len(bullets)} 条 > 上限 {bm} → 建议拆成 2 页（每页 ≤{bm} 条）或并入讲稿")
        blm = lay.get("bullet_max")
        if blm:
            for j, b in enumerate(bullets, 1):
                if len(b) > blm:
                    issues.append(f"要点{j} {len(b)} 字 > 单条上限 {blm} → 建议删修饰词或移入讲稿")
        if lay.get("note_required") and not note:
            issues.append("该布局要求讲稿备注（note）→ 缺失，请按讲稿模板补写")
        if issues:
            for it in issues:
                print(f"✘ {it}")
            print(f"结论：FAIL（{len(issues)} 处违规）")
        else:
            passed += 1
            print("✔ 符合模板。结论：PASS")

    print("\n== 全局校验 ==")
    gissues = []
    fl = rules.get("first_layout")
    if fl and pages and pages[0].get("layout") != fl:
        gissues.append(f"首页 layout={pages[0].get('layout')}，模板要求 {fl}")
    ll = rules.get("last_layout")
    if ll and pages and pages[-1].get("layout") != ll:
        gissues.append(f"末页 layout={pages[-1].get('layout')}，模板要求 {ll}")
    for g in gissues:
        print(f"✘ {g}")
    if not gissues:
        print("✔ 首末页布局符合模板。")

    print("\n== 图表编号校验 ==")
    reg = {}
    for f in deck.get("figures", []) or []:
        if isinstance(f, dict) and f.get("no"):
            reg[str(f["no"])] = f
    ref_pages = {}
    for i, p in enumerate(pages, 1):
        pid = p.get("id", f"page{i}")
        text = " ".join([str(p.get("title", ""))] + [str(b) for b in (p.get("bullets", []) or [])] + [str(p.get("note", ""))])
        for kind, num in FIG_RE.findall(text):
            ref = f"{kind}{num}"
            ref_pages.setdefault(ref, []).append(pid)
    fig_issues = []
    if not reg and not ref_pages:
        print("（无图表引用，也无登记表，跳过）")
    else:
        for ref in sorted(ref_pages, key=lambda x: (x[0], int(x[1:]))):
            where = ",".join(ref_pages[ref])
            if ref in reg:
                src = reg[ref].get("source", "")
                print(f"✔ {ref} 已登记（来源：{src or '未注明'}），引用页 {where}")
            else:
                fig_issues.append(f"{ref} 在第 {where} 页被引用，但未在 figures 登记 → 无法核对图号与正文引用一致（待确认）")
                print(f"✘ {fig_issues[-1]}")
        for no in sorted(reg, key=lambda x: (x[0], int(x[1:]))):
            if no not in ref_pages:
                print(f"△ {no} 已登记但全稿未引用 → 确认是否漏引")
        if fig_issues:
            gissues.extend(fig_issues)


    print(f"\n== 汇总 ==\n{passed}/{total} 页合规。" + ("建议全部修复后再提交。" if gissues or passed < total else "可提交。"))

if __name__ == "__main__":
    main()
