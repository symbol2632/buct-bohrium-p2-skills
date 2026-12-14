# -*- coding: utf-8 -*-
"""演示步骤3：按组汇总统计（幂等）。"""
import csv, math, sys

def main(src, dst):
    groups = {}
    with open(src, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            groups.setdefault(r["group"], []).append(float(r["value"]))
    lines = ["# 分组汇总\n", "| 组 | n | 均值 | 标准差 |", "|---|---|---|---|"]
    for g, xs in groups.items():
        n = len(xs)
        m = sum(xs) / n
        s = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
        lines.append(f"| {g} | {n} | {m:.3f} | {s:.3f} |")
    with open(dst, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"汇总完成 → {dst}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
