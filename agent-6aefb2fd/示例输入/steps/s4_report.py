# -*- coding: utf-8 -*-
"""演示步骤4：生成最终报告（幂等，不含时间戳以保持确定性）。"""
import sys

def main(src, dst):
    body = open(src, encoding="utf-8").read()
    with open(dst, "w", encoding="utf-8") as f:
        f.write("# 分析报告\n\n以下汇总基于清洗后数据（版本见流水线哈希链报告）。\n\n" + body)
    print(f"报告生成 → {dst}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
