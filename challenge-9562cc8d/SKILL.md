---
name: pub-grade-curve-kit
description: 科研数据出版级绘图规格生成器：输入 CSV（循环容量 / 循环伏安 CV / 充放电曲线，按列名自动识别），按期刊风格档（Nature 单栏 / Cell Press 全宽 / 学位论文）输出绘图规格 JSON、读 CSV 出图的可运行 matplotlib 代码与含统计结论的图注；支持 figures.yaml 多图批量生成，图注绑定数据 SHA-256 短哈希，--check 一键校验图文是否脱节。
---

# SKILL：出版级曲线工坊（科研数据可视化 · 期刊规范版 · 定稿）

## 触发场景
- 组会/投稿要画循环曲线、CV 或充放电曲线，每次都现调 matplotlib 参数，同一篇论文里各图字号比例不一致；
- 期刊要求图宽 89 mm / 174 mm、300 dpi、Arial 7–8 pt，参数记不住也不知道出处；
- 论文改了一版数据，图注重新写了一遍，总有哪张图的图注和图对不上。

## 输入格式
- 单图：UTF-8 CSV，图型按列名自动识别（可用 `--kind` 强制）：

| 图型 | 必需列 | 曲线列（按顺序自动选取） | x / y 轴 |
|---|---|---|---|
| `cycle` 循环容量 | `cycle, capacity_mAh_g` | cell_id / sample_id / scan_rate / series / label / cell | Cycle number / Capacity (mAh g⁻¹) |
| `cv` 循环伏安 | `voltage_V, current_mA` | 同上（通常是 scan_rate） | Voltage (V vs. Li/Li⁺) / Current (mA)，按行序不排序 |
| `gcd` 充放电 | `capacity_mAh_g, voltage_V` | 同上（通常是 sample_id） | Capacity (mAh g⁻¹) / Voltage (V vs. Li/Li⁺) |

- 多图：一个 `figures.yaml`（`figs:` 下每图 `fig_id` / `data_file` 必填，`fig_title` / `data_kind` / `style` 可选），数据文件与 yaml 同目录。
- 风格档 `--style`：`nature`（3.5 in，Arial 7 pt）/ `joule`（6.85 in，Arial 8 pt，默认）/ `thesis`（5.9 in，宋体 10.5 pt）。参数与来源：
  - Nature：单栏 89 mm、双栏 183 mm，字号 5–7 pt（Nature 图件指南，https://www.nature.com/nature/for-authors/final-submission）；
  - Cell Press（含 Joule）：单栏 8.5 cm、1.5 栏 11.4 cm、全宽 17.4 cm，Arial 6–8 pt（https://www.cell.com/information-for-authors/figure-guidelines）；
  - 学位论文：15 cm / 宋体 10.5 pt 为示例值，各校规范不同，使用前按本校要求核对。
  - 以上为 2026-12-14 核对的公开作者指南；期刊可能更新，投稿前以目标期刊当期指南为准。brief 是否指定期刊/尺寸：待确认。

## 工作流步骤
1. 读 CSV → 识别图型与曲线列 → 按曲线分组（cycle 型按 x 排序；CV/GCD 保持行序），缺失或非数值行跳过并计数。
2. 套风格档生成 `plot_spec.json`（尺寸、字号、线宽、dpi、配色、轴标签、风格来源）。
3. 生成 matplotlib 代码：**读 CSV 路径**而不是把数据写死；`Agg` 后端保证无界面环境也能出图；输出 PNG（按风格档 dpi）与 PDF（字体嵌入 Type 42）。
4. 起草图注，统计结论由数据算出：cycle 型给首末容量与保持率；CV 型给各扫描速率的氧化/还原峰位置与 ΔEp；GCD 型按电压升降分段累计充电/放电比容量。图注末尾带 `[data:哈希8位]`（数据文件 SHA-256 前 8 位）。
5. 多图模式：按 `figures.yaml` 逐图执行 1–4，写出 `plot_spec.json`、`plot_code_figN_*.py`、`captions.md`。
6. `--check captions.md`：重算数据哈希与图注中记录比对，列出过期的图；退出码 1 表示有图注需更新。

## 输出格式
- 单图默认：stdout 三段 `plot_spec.json` → `plot_code.py` → `caption_draft.md`（与毛坯 v1 一致）；加 `--out 目录` 则同时落盘。
- 多图：`--out 目录` 下 `plot_spec.json` / `plot_code_figN_<kind>.py` / `captions.md`，stdout 为逐图生成摘要。
- 脚本本身不产出图片（上传渠道只收文本）；绘图代码由用户本地运行出图。

## 边界与失败处理
- 曲线数 > 8：只取前 8 条并提示，避免配色溢出；
- 数值列缺失/非数值：该行跳过，`skipped_rows` 计数写进规格；
- 列名不符合任一图型：报错并列出所需列，不猜；
- 未知风格档：argparse 直接拒绝并列出可用档名；
- 多图清单里某图数据文件缺失：跳过该图、提示"不猜图注"，其余图继续；
- `figures.yaml` 用极简解析（`- ` 条目 + `key: value`），不支持嵌套结构；`data_file` 为空报行号；
- CV 峰位置取电流最大/最小点，峰电流相近时取到的是网格点，细分数据应先平滑（未实现）。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
