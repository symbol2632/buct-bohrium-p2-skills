# -*- coding: utf-8 -*-
"""演示步骤2：清洗（剔除空值/非数值行，幂等）。"""
import csv, sys

def main(src, dst):
    rows, dropped = [], 0
    with open(src, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                float(r["value"])
            except (ValueError, KeyError):
                dropped += 1
                continue
            rows.append(r)
    with open(dst, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["group", "value"])
        w.writeheader()
        w.writerows(rows)
    print(f"清洗完成：保留 {len(rows)} 行，剔除 {dropped} 行脏数据 → {dst}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
