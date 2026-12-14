# 出版级曲线工坊 · 使用说明

## 这是什么
输入数据 CSV，一条命令得到三样东西：期刊风格的绘图规格（JSON）、可直接运行的 matplotlib 绘图代码、带统计结论的图注草稿。支持循环容量、CV、充放电三种图型，支持一篇论文多图批量生成，图注绑定数据哈希可校验。

## 快速开始（在本目录下）
```bash
# 单图（默认 joule 风格；可选 --style nature|joule|thesis）
python -X utf8 make_plot_spec.py 示例输入/fig1_cycle.csv --style joule
python -X utf8 make_plot_spec.py 示例输入/fig2_cv.csv --style nature      # CV 自动识别
python -X utf8 make_plot_spec.py 示例输入/fig3_gcd.csv --style thesis     # 充放电自动识别
# 多图：按 figures.yaml 批量生成规格 / 代码 / 图注到 示例输出-模拟/
python -X utf8 make_plot_spec.py 示例输入 --out 示例输出-模拟
# 数据改动后校验图注是否过期
python -X utf8 make_plot_spec.py 示例输入 --check 示例输出-模拟/captions.md
```
完整实际输出见 `示例输出.md`。

## 参数
| 参数 | 默认 | 说明 |
|---|---|---|
| `输入` | 必填 | 数据 CSV；或含 `figures.yaml` 的目录 / yaml 路径（多图模式） |
| `--style` | joule | nature / joule / thesis |
| `--kind` | 自动 | cycle / cv / gcd，强制指定图型 |
| `--out 目录` | 不写文件 | 写 `plot_spec.json`、`plot_code_*.py`、`captions.md`（多图模式必填） |
| `--check captions.md` | — | 校验图注哈希；全部一致退出码 0，有过期退出码 1 |

## 三种风格档（参数来源见 SKILL.md）
| 档名 | 用途 | 尺寸 | 字体/字号 |
|---|---|---|---|
| nature | Nature 单栏 | 3.5×2.6 in（89 mm） | Arial 7 pt |
| joule | Cell Press 全宽 | 6.85×4.3 in（174 mm） | Arial 8 pt |
| thesis | 中文学位论文（示例值） | 5.9×4.0 in（15 cm） | 宋体 10.5 pt |

## 数据约定
- 循环：`cycle, capacity_mAh_g, cell_id`；CV：`voltage_V, current_mA, scan_rate`；充放电：`capacity_mAh_g, voltage_V, sample_id`。曲线列名也可用 `sample_id / series / label / cell`。
- 缺失或非数值行自动跳过；曲线数上限 8。
- 曲线名会原样进图例：投英文期刊时请用 ASCII 命名样品，否则 Arial 无中文字形。

## 生成的绘图代码怎么用
`plot_code_figN_*.py` 读取同目录相对路径下的 CSV（`DATA_FILE`），运行 `python plot_code_figN_xxx.py` 即在同目录得到 PNG + PDF；需要弹窗预览时把 `Agg` 改成 `TkAgg` 并取消最后一行注释。

## 图注里的 [data:xxxxxxxx]
数据文件 SHA-256 的前 8 位。数据一改哈希就变，`--check` 会指出哪张图的图注过期。

## 已知边界
见 SUBMISSION.md「局限」。示例数据均为模拟数据。
