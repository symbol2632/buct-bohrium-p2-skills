# README：出版级图表工坊（pub-grade-chart-kit v5）

科研数据可视化 Skill：把表格数据（CSV/TSV/SQLite）或电池曲线数据变成"图型选得对、编码不夸大、标注与图注齐全、灰度能分辨、导出达发表要求"的成图链条，且全过程可复跑、可核对。

## 文件清单
| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 本体：用途、输入输出、选型引擎、工作流、异常处置、强执行流程 |
| `make_plot_spec.py` | 主脚本（纯标准库；生成的绘图代码需 matplotlib） |
| `示例输入/` | 模拟样例：`concrete_like.csv`（中文列名回归数据，含缺失格）、`iris_like.csv`（分类+多数值宽表，含缺失格）、`sales_monthly.csv`（年月+数值趋势）、`salesperson.csv`（20 类别条形）、`fig1_cycle/fig2_cv/fig3_gcd.csv`（电池曲线）、`figures.yaml`（多图清单） |
| `示例输出-模拟/` | 上述模拟样例多图模式的真实运行产物（规格/代码/图注，文本） |
| `SUBMISSION.md` | 提交说明（好任务/好作品/好效果） |
| `GITHUB_URL.txt` | 作品仓库链接 |

## 快速上手
```bash
# 1) 单图（自动选型：混凝土类数据→相关热图）
python -X utf8 make_plot_spec.py 示例输入/concrete_like.csv --out 输出目录 --render

# 2) 分布目的（鸢尾花类数据→分组箱线）
python -X utf8 make_plot_spec.py 示例输入/iris_like.csv --purpose distribution --out 输出目录 --render

# 3) SQLite 数据库
python -X utf8 make_plot_spec.py 实验数据.db --table sample_data --out 输出目录 --render

# 4) 多图批量（面板编号 + 图注汇总）
python -X utf8 make_plot_spec.py 示例输入/figures.yaml --out 输出目录 --render --case-id <案例ID>

# 5) 数据改版后校验图注
python -X utf8 make_plot_spec.py 示例输入/figures.yaml --check 输出目录/captions.md
```

## 常用参数
| 参数 | 说明 |
|---|---|
| `--style nature/joule/thesis` | 期刊风格档（默认 joule 全宽 6.85 in） |
| `--purpose auto/distribution/comparison/correlation/trend/composition` | 分析目的（默认按列画像推断） |
| `--kind auto` | 强制图型（auto=自动；histogram/box/scatter/bar/barh/line/heatmap_corr/grouped_bar；cycle/cv/gcd 电池） |
| `--table` | SQLite 表名 |
| `--top-n` | 类别条形最多显示数（默认 12） |
| `--log-y` | y 轴对数刻度 |
| `--render` | 实跑绘图代码出 PNG/PDF（自动复制数据文件到输出目录） |
| `--case-id` | 写平台契约 result.json |

## 依赖与限制
- 主脚本纯标准库（sqlite3/csv/statistics/hashlib）；生成的绘图代码需 matplotlib ≥3.5；渲染中文需系统有 SimHei/宋体之一，否则字体回退到 DejaVu Sans 并由 matplotlib 警告。
- 风格档参数来源：Nature / Cell Press 公开作者指南（2026-12-14 核对）；学位论文档为示例值，投稿前以目标期刊/学校当期要求为准。
- 不做：统计显著性检验（无 scipy）、CV 平滑与本底扣除、图像后期美化。

## v5 增补（2026-12-21，只加不减）

| brief 维度 | v4 缺口 | v5 对策 |
|---|---|---|
| 完整性：显著性标记 | 图注只有统计描述，无显著性 | 单系列条形自动两两置换检验（2000 次、seed=20260621 可复现），图上括线星号 + 图注写明方法 |
| 可读性：色盲友好配色 | 只有灰度亮度检查 | --colorblind 开关切换 Okabe-Ito 色盲安全色板（灰度检查照常） |
| 可核验性 | 无自测电池 | self_test.py 17 变体（含 --render 产物存在性断言、--check 双向） |

快速验证：`python -X utf8 self_test.py`（含异常输入 6 个）。示例输出-模拟 已用 --colorblind 重新生成。
