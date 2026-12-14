# -*- coding: utf-8 -*-
"""
双语图文对照器：术语一致性 + 溢出预警 + 缺译检查
用法: python bilingual_layout_guard.py <glossary.csv> <layout.csv>
纯标准库实现；只出报告不改稿。示例数据为模拟数据。
"""
import csv, sys

def read_csv(path, need_cols):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in need_cols if c not in (reader.fieldnames or [])]
        if missing:
            print(f"错误：{path} 缺列 {missing}"); sys.exit(1)
        for r in reader:
            rows.append({k: (v or "").strip() for k, v in r.items() if k})
    return rows

def main():
    if len(sys.argv) < 3:
        print("用法: python bilingual_layout_guard.py <glossary.csv> <layout.csv>"); sys.exit(1)
    gloss_rows = read_csv(sys.argv[1], ["term_zh", "term_en", "forbidden_en"])
    layout = read_csv(sys.argv[2], ["element_id", "zh_text", "en_text", "max_chars"])

    # 术语表一致性自检
    seen = {}
    for g in gloss_rows:
        tz = g["term_zh"]
        if tz in seen and seen[tz] != g["term_en"]:
            print(f"错误：术语表自相矛盾——{tz!r} 同时给出 {seen[tz]!r} 与 {g['term_en']!r}，请先人工统一"); sys.exit(1)
        seen[tz] = g["term_en"]
    gloss = {g["term_zh"]: (g["term_en"], [x.strip() for x in g["forbidden_en"].split("|") if x.strip()]) for g in gloss_rows}

    ids = [r["element_id"] for r in layout]
    if len(ids) != len(set(ids)):
        dup = [i for i in ids if ids.count(i) > 1]
        print(f"错误：element_id 重复: {set(dup)}"); sys.exit(1)

    issues = []
    for r in layout:
        eid, zh, en = r["element_id"], r["zh_text"], r["en_text"]
        mc = r["max_chars"]
        if zh and not en:
            issues.append(("缺译", eid, f"中文'{zh}' 无英文 → 必须补译"))
            continue
        if en and not zh:
            issues.append(("多余译文", eid, f"英文'{en}' 无对应中文（疑似残留旧稿）→ 确认后删除或补中文"))
        if zh and en:
            for tz, (te, forbidden) in gloss.items():
                if tz in zh:
                    if te not in en:
                        issues.append(("术语不一致", eid, f"中文含'{tz}'，英文未用规范译法 '{te}'（现文：'{en}'）"))
                    for bad in forbidden:
                        if bad.lower() in en.lower():
                            issues.append(("术语不一致", eid, f"英文用了禁用变体 '{bad}' → 统一为 '{te}'"))
        if en and mc:
            try:
                limit = int(mc)
            except ValueError:
                print(f"提示：{eid} 的 max_chars={mc!r} 非整数，该条跳过溢出检查")
                continue
            if limit <= 0:
                continue
            if len(en) > limit:
                over = (len(en) - limit) / limit * 100
                sug = "优先用术语表缩写，其次拆成两条"
                for tz, (te, _) in gloss.items():
                    if tz in zh and te in en:
                        sug = f"将 '{te}' 换成更短表达后再看"
                        break
                issues.append(("溢出预警", eid, f"英文 {len(en)} 字符 > 预算 {limit}（超 {over:.0f}%）→ {sug}"))

    print("== 逐条问题明细 ==")
    if not issues:
        print("✔ 全部通过：无溢出、术语一致、无缺译漏译。")
    for kind, eid, msg in issues:
        print(f"[{kind}] {eid}: {msg}")

    print("\n== 汇总 ==")
    kinds = {}
    for k, _, _ in issues:
        kinds[k] = kinds.get(k, 0) + 1
    for k, c in kinds.items():
        print(f"{k}: {c} 条")
    if not kinds:
        print("0 条问题。")
    overs = [(m.split("超 ")[1].split("%")[0], eid) for k, eid, m in issues if k == "溢出预警"]
    if overs:
        top = sorted(overs, reverse=True)[:3]
        print("溢出最严重 TOP3：" + "、".join(f"{eid}（超{p}%）" for p, eid in top))

if __name__ == "__main__":
    main()
