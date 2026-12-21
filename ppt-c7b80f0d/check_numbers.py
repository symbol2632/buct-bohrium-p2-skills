# -*- coding: utf-8 -*-
"""check_numbers.py（v6 新增）：大纲/演示稿中的数字+单位 与 论文笔记原文 的一致性核查。

用法:
    python -X utf8 check_numbers.py slides.md 笔记.md [--out 报告.txt]
背景（brief 点名失败模式）："示意图被当成实验数据展示，数值与单位在搬运中被改写"。
本工具把 slides.md（Marp 大纲，含标题/要点/讲稿注释）中所有"数字+单位"数据点逐一抽出，
核对同一 token（忽略空白差异）是否出现在笔记原文中；找不到 → ✘（疑似改写/编造，待确认）。
只做数据点级核查，不判断语义正确性；bare 数字（如"结果 1"标签）不核查，避免误报。
退出码：0 全部可溯源；1 存在不可溯源数字；2 输入错误。示例报告为模拟数据。
"""
import argparse
import os
import re
import sys

WS = re.compile(r"\s+")

# 数字+单位（覆盖能源材料常用单位；含中文量词 圈/次/圈数）
NUM_TOKEN_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|mAh/g|mAh·g⁻¹|mAh|mV|mA|°C|min|h\b|wt%|mg|mmol|V\b|圈|次|nm|μm|µm|K\b|Hz|GHz|g\b)")


def norm(s):
    return WS.sub("", str(s))


def collect_tokens(text):
    """抽 slides.md 里的数据点 token（含标题/要点/讲稿注释）；去掉配图位说明行。"""
    tokens = []
    for line in text.splitlines():
        st = line.strip()
        if st.startswith("_配图位"):
            continue
        for m in NUM_TOKEN_RE.finditer(line):
            tokens.append(m.group(0))
    # 去重保序
    return list(dict.fromkeys(tokens))


def main():
    ap = argparse.ArgumentParser(description="数字+单位与笔记原文一致性核查")
    ap.add_argument("slides")
    ap.add_argument("notes")
    ap.add_argument("--out", default=None, help="报告输出路径（txt）")
    a = ap.parse_args()

    for p in (a.slides, a.notes):
        if not os.path.isfile(p):
            print("错误：输入文件不存在：%s" % p)
            sys.exit(2)

    slides_text = open(a.slides, encoding="utf-8").read()
    notes_norm = norm(open(a.notes, encoding="utf-8").read())
    tokens = collect_tokens(slides_text)
    if not tokens:
        print("提示：大纲中未发现数字+单位数据点，无可核查项。")
        sys.exit(0)

    lines = ["# 数字一致性核查（大纲 × 论文笔记原文）", "",
             f"- 大纲：{os.path.basename(a.slides)}；笔记：{os.path.basename(a.notes)}；"
             f"数据点 token 共 {len(tokens)} 个（去重后）", ""]
    bad = []
    for t in tokens:
        if norm(t) in notes_norm:
            lines.append(f"✔ {t} 可溯源至笔记原文")
        else:
            bad.append(t)
            lines.append(f"✘ {t} 未在笔记原文找到 → 疑似改写/编造/单位变化，待人工确认")
    lines += ["", "== 汇总 ==", f"可溯源 {len(tokens) - len(bad)}/{len(tokens)}。"]
    if bad:
        lines.append("结论：FAIL（" + "、".join(bad[:6]) + ("…" if len(bad) > 6 else "") + "）")
    else:
        lines.append("结论：PASS（全部数字+单位可溯源至笔记原文）")
    report = "\n".join(lines) + "\n"
    if a.out:
        d = os.path.dirname(os.path.abspath(a.out))
        os.makedirs(d, exist_ok=True)
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(report)
    print(report, end="")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
