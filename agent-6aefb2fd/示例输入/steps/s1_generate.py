# -*- coding: utf-8 -*-
"""演示步骤1：生成模拟原始数据（幂等：固定内容）。"""
import sys

ROWS = [
    ("涂层A", "91.2"), ("涂层A", "92.5"), ("涂层A", ""), ("涂层A", "89.8"),
    ("涂层B", "93.5"), ("涂层B", "93.5"), ("涂层B", "94.8"), ("涂层B", "abc"),
    ("涂层A", "90.6"), ("涂层B", "92.1"), ("涂层A", "93.1"), ("涂层B", "95.2"),
]

def main(out_path):
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("group,value\n")
        for g, v in ROWS:
            f.write(f"{g},{v}\n")
    print(f"生成 {out_path}（{len(ROWS)} 行，含脏数据）")

if __name__ == "__main__":
    main(sys.argv[1])
