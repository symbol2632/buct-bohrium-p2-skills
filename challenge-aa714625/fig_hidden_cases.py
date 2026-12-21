#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""隐藏案例风格作图脚本：提供 make_figure() 返回 matplotlib Figure。

比 fig_example.py 更贴近隐藏案例里会出现的变化点（英文图例）：
- imshow(interpolation='none') 的小位图（低原生分辨率，考验内嵌位图 dpi）；
- rasterized=True 的曲线与半透明散点（artist alpha）；
- 颜色自带 alpha 的填充（rgba 颜色，考验颜色 alpha 合并）；
- 0.2pt 的网格 / 0.3pt 的误差棒与端帽 / 0.4pt 柱边框；
- twinx 右轴标签、带 bbox 衬底的注释文字、旋转刻度标签。
环境变量 HIDDEN_CASE=tall 时返回 4 行超高图（考验 max_height_mm 封顶不裁边）。
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def make_figure():
    if os.environ.get("HIDDEN_CASE") == "tall":
        fig, axes = plt.subplots(4, 1, figsize=(3, 11))
        x = np.linspace(0, 10, 50)
        for i, ax in enumerate(np.atleast_1d(axes)):
            ax.plot(x, np.sin(x + i), linewidth=0.5)
            ax.set_xlabel("Time (s)")
            ax.set_ylabel("Signal %d" % i)
            ax.set_title("Panel %d" % i)
        return fig

    rng = np.random.default_rng(7)
    fig, ax = plt.subplots(figsize=(5.4, 3.2), dpi=100)
    x = np.linspace(0, 10, 80)
    y = 2.0 + 1.2 * np.sin(x / 1.6) + rng.normal(0, 0.2, x.size)
    ax.grid(True, linewidth=0.2, linestyle="--")
    ax.plot(x, y, linewidth=0.4, color="#1f77b4", alpha=0.6, rasterized=True, label="Model")
    ax.errorbar(x[::8], y[::8], yerr=0.25, fmt="o", markersize=3.5, capsize=2,
                elinewidth=0.3, capthick=0.3, color="#2ca02c", label="Observed")
    ax.scatter(x[::5], y[::5] - 0.6, s=14, color="#ff7f0e", alpha=0.35, label="Residuals")
    ax.bar([1.5, 4.5, 7.5], [0.6, 0.9, 0.7], width=1.0, color="#d62728",
           edgecolor="#d62728", linewidth=0.4, label="Group means")
    ax.fill_between(x, y - 0.3, y + 0.3, color=(0.2, 0.4, 0.8, 0.2), linewidth=0)
    # 低原生分辨率位图（25x25 像素）铺在右下角
    img = rng.random((25, 25))
    im = ax.imshow(img, extent=[6.5, 9.8, -0.9, 0.3], cmap="viridis",
                   interpolation="none", aspect="auto")
    ax.set_ylim(-1.0, 4.5)
    ax.set_xlabel("Time (min)")
    ax.set_ylabel("Response (arb. units)")
    ax.set_title("Hidden-case style figure", fontsize=10)
    ax.legend(loc="upper left", fontsize=7, framealpha=0.4, ncol=2)
    ax.annotate("peak", xy=(2.5, 3.3), xytext=(3.5, 4.1), fontsize=8,
                bbox=dict(boxstyle="round", fc="lightyellow", ec="gray", lw=0.3),
                arrowprops=dict(arrowstyle="->", lw=0.3))
    ax.tick_params(axis="x", labelrotation=45)
    ax2 = ax.twinx()
    ax2.plot(x, 0.5 * x, linewidth=0.4, color="#9467bd")
    ax2.set_ylabel("Rate (arb. units)")
    ax2.tick_params(labelsize=7)
    return fig


if __name__ == "__main__":
    make_figure()
    print("fig ok")
