#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""示例作图脚本：提供 make_figure() 返回 matplotlib Figure。

刻意包含导出规范里最容易踩坑的元素：
- 半透明填充（alpha=0.35 的柱子、alpha=0.4 的阴影带）——用于验证
  transparency_allowed=false 时的白底等效拼合；
- 细于常见 min_line_width_pt 的线（0.25pt 的网格、0.3pt 的误差棒帽）；
- 文字（轴标签、标题）——用于验证 fonts=embed/outline 的嵌入与转曲。
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def make_figure():
    rng = np.random.default_rng(42)
    x = np.linspace(0, 10, 60)
    y = 2.0 + 1.4 * np.sin(x / 1.7) + rng.normal(0, 0.22, x.size)

    fig, ax = plt.subplots(figsize=(5.0, 3.1), dpi=100)
    ax.grid(True, linewidth=0.25, linestyle="--")
    ax.errorbar(x[::6], y[::6], yerr=0.25, fmt="o", markersize=3.5,
                capsize=2, elinewidth=0.3, capthick=0.3,
                color="#1f77b4", label="Observed points")
    ax.plot(x, y, linewidth=0.4, color="#1f77b4", alpha=0.9)
    ax.fill_between(x, y - 0.4, y + 0.4, color="#1f77b4", alpha=0.15)
    heights = [0.8, 1.3, 1.05]
    ax.bar([1.5, 4.5, 7.5], heights, width=1.1, color="#d62728",
           alpha=0.35, edgecolor="#d62728",
           linewidth=0.45, label="Group means")
    ax.axhline(2.0, color="#7f7f7f", linewidth=0.35, linestyle=":")
    ax.set_xlabel("Time (min)")
    ax.set_ylabel("Response")
    ax.set_title("Sample figure: semi-transparent fills & thin lines")
    ax.legend(framealpha=0.4, fontsize=8)
    return fig


if __name__ == "__main__":
    make_figure()
    print("fig ok")
