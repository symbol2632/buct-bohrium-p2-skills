# -*- coding: utf-8 -*-
"""
deck_verify.py —— 页面数字与图号溯源核对：演示稿源 vs 论文/材料源文本
针对 brief 点名的失败模式："关键数字从正文抄错或按印象取整，图注和图上标注对不上"。
逐页提取数字（含小数/百分号/单位前缀）与 图N/表N/Fig.N 引用，与源文本比对：
  ✔ 源文出现该数字（全半角/千分位归一后匹配）；
  ⚠ 疑似取整：页面数字是源文某数字的截断/取整（源文 15.23，页面写 15 或 15.2）；
  ✘ 源文未找到：页面数字在源文中完全找不到（疑似抄错或编造）；
  ✘ 图号未在源文出现：页面引用 图3/表2/Fig.4，源文中无该编号。
用法:
  python -X utf8 deck_verify.py slides.md 源文本.txt --out 数字核对报告.txt [--json 数字核对.json]
退出码：0 无硬伤；1 存在 ✘（源文未找到/图号缺失）；2 参数错误。
纯标准库。
"""
import argparse, json, os, re, sys
from collections import defaultdict

NUM_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)(?=\s*[%℃]|(?:\s*(?:mAh/g|mA/g|mg/L|μg/mL|mg|kg|mm|cm|nm|°C|min|s|h|V|mV|A|Hz|%|个|次|圈|页))|(?![\w.]))", re.I)
FIG_RE = re.compile(r"(图|表|Fig\.?|Table)\s*([0-9０-９]+)", re.I)


def norm_num(s):
    return s.replace(",", "").translate(str.maketrans("０１２３４５６７８９．", "0123456789."))


def source_numbers(src_text):
    """源文中所有数字（归一为 float 或原字符串），供精确匹配与取整判定。"""
    nums = set()
    raw = norm_num(src_text)
    for m in re.finditer(r"\d+(?:\.\d+)?", raw):
        nums.add(m.group(0))
    return nums


def check_page(page_no, title, bullets, src_nums, src_text_raw):
    issues, warns = [], []
    try:
        src_f = {float(n) for n in src_nums}
    except ValueError:
        src_f = set()
    for b in bullets:
        fig_spans = [m.span() for m in FIG_RE.finditer(b)]
        for m in NUM_RE.finditer(b):
            if any(s <= m.start() < e for s, e in fig_spans):  # 图号编号不按数字核对
                continue
            raw = norm_num(m.group(1))
            if raw in src_nums:
                continue
            # 取整判定一：源文 15.23，页面写 15 或 15.2（截断/去尾）
            if raw.isdigit() and any(n.startswith(raw + ".") for n in src_nums):
                warns.append(f"「{m.group(1)}」疑似取整（源文存在 {raw}.xx 的小数，页面写作整数）")
                continue
            # 取整判定二：四舍五入，源文 182.6，页面写 183
            if any(round(v) == float(raw) and abs(v - float(raw)) < 0.5 for v in src_f):
                cand = min(src_f, key=lambda v: abs(v - float(raw)))
                warns.append(f"「{m.group(1)}」疑似四舍五入（源文为 {cand}）")
                continue
            if "." in raw and any(n == raw + "0" or n.startswith(raw) and set(n[len(raw):]) <= {"0"} for n in src_nums):
                warns.append(f"「{m.group(1)}」疑似截断（源文存在更长小数）")
                continue
            issues.append(f"「{m.group(1)}」源文未找到（页 {page_no} 要点：{b[:40]}…）")
        seen_fig = set()
        for m in FIG_RE.finditer(b):
            num = norm_num(m.group(2))
            if (m.group(1), num) in seen_fig:
                continue
            seen_fig.add((m.group(1), num))
            if not re.search(m.group(1) + r"\s*[0-9０-９]*" + num, norm_num(src_text_raw), re.I):
                issues.append(f"「{m.group(1)}{num}」未在源文出现（页 {page_no}）")
    return issues, warns


def main():
    ap = argparse.ArgumentParser(description="页面数字与图号溯源核对")
    ap.add_argument("deck", help="演示稿源 slides.md")
    ap.add_argument("source", help="论文/材料源文本（提取正文后的 txt/md）")
    ap.add_argument("--out", default="数字核对报告.txt")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    for p in (a.deck, a.source):
        if not os.path.exists(p):
            print(f"错误：找不到文件 {p}"); sys.exit(2)
    from deck_source import load_deck
    meta, pages = load_deck(a.deck)
    with open(a.source, encoding="utf-8-sig") as f:
        src_text = f.read()
    src_nums = source_numbers(src_text)

    lines = [f"# 数字与图号溯源核对：{os.path.basename(a.deck)} vs {os.path.basename(a.source)}", ""]
    n_issue, n_warn = 0, 0
    per_page = []
    for i, p in enumerate(pages, 1):
        issues, warns = check_page(i, p["title"], p["bullets"], src_nums, src_text)
        n_issue += len(issues)
        n_warn += len(warns)
        per_page.append({"page": i, "title": p["title"], "issues": issues, "warnings": warns})
        lines.append(f"## 第 {i} 页 {p['title']}")
        for it in issues:
            lines.append(f"- ✘ {it}")
        for w in warns:
            lines.append(f"- ⚠ {w}")
        if not issues and not warns:
            lines.append("- ✔ 页面数字与图号均可在源文中找到")
        lines.append("")
    lines.append(f"## 汇总")
    lines.append(f"- 源文未找到/图号缺失：{n_issue} 处；疑似取整/截断：{n_warn} 处")
    lines.append(f"- 结论：{'存在硬伤（✘），引用数字需逐条回源核对' if n_issue else ('无硬伤；取整项建议补全小数或注明约数' if n_warn else '全部数字与图号可溯源')}")
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"数字核对完成：✘ {n_issue} 处 / ⚠ {n_warn} 处 → {a.out}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fo:
            json.dump({"schema": "deck-verify/1", "deck": os.path.basename(a.deck), "source": os.path.basename(a.source),
                       "pages": per_page, "issues": n_issue, "warnings": n_warn,
                       "status": "fail" if n_issue else ("warn" if n_warn else "pass")}, fo, ensure_ascii=False, indent=2)
        print(f"结构化核对结果已写出 {a.json}")
    sys.exit(1 if n_issue else 0)


if __name__ == "__main__":
    main()
