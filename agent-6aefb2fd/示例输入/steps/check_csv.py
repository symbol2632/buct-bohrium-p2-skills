# -*- coding: utf-8 -*-
"""演示检查点脚本（v2 新增）：断言 CSV 非空且含必需列，非零退出即检查点不通过。
用法: python check_csv.py <file.csv> <必需列1> [必需列2 ...]
"""
import csv, sys

def main(path, cols):
    try:
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    except FileNotFoundError:
        print(f"检查失败：找不到 {path}"); sys.exit(1)
    if not rows:
        print(f"检查失败：{path} 为空表"); sys.exit(1)
    missing = [c for c in cols if c not in rows[0]]
    if missing:
        print(f"检查失败：{path} 缺少必需列 {missing}（实际列：{list(rows[0].keys())}）"); sys.exit(1)
    print(f"检查通过：{path} 共 {len(rows)} 行，必需列 {cols} 齐全")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
