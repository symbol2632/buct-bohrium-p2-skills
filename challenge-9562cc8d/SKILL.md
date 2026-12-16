---
name: pub-grade-curve-kit
description: 科研数据出版级绘图规格生成器：输入 CSV（循环容量 / 循环伏安 CV / 充放电曲线，按列名自动识别），按期刊风格档（Nature 单栏 / Cell Press 全宽 / 学位论文）输出绘图规格 JSON、读 CSV 出图的可运行 matplotlib 代码与含统计结论的图注；自动加面板编号与线型轮换，做灰度可辨检查与数据质量检查（负值/重复点/样本量），--render 实跑出图，--case-id 写平台契约 result.json；支持 figures.yaml 多图批量生成，图注绑定数据 SHA-256 短哈希，--check 一键校验图文是否脱节。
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
2. 数据质量检查（dq_check）：负值 / 完全重复点 / 有效点 <5 记入 `dq_flags` 并写进图注提示（CV 的电流负值是正常回扫信号不算；负容量检查只对 gcd 型容量列生效）。
3. 灰度可辨检查（gray_check）：按风格档配色计算相邻曲线的相对亮度差（Rec.709 加权），低于 0.10 给灰度打印警告；同时绘图代码轮换线型 `- / -- / -. / :`，灰度下靠线型也能分辨。
4. 套风格档生成 `plot_spec.json`（尺寸、字号、线宽、dpi、配色、轴标签、风格来源、dq_flags、gray_check、panel、error_bars）。
5. 生成 matplotlib 代码：**读 CSV 相对路径**而不是把数据写死；`Agg` 后端保证无界面环境也能出图；输出 PNG（按风格档 dpi）与 PDF（字体嵌入 Type 42）；多图模式自动加面板编号 `(a)(b)(c)`（左上角加粗，单图不加）。
6. 起草图注，统计结论由数据算出：cycle 型给首末容量与保持率，并声明"保持率按各曲线首末点计算，未加误差线；如需均值±标准差请提供平行样分组数据"；CV 型给各扫描速率的氧化/还原峰位置与 ΔEp；GCD 型按电压升降分段累计充电/放电比容量。有 dq_flags 时追加"⚠数据质量提示"。图注末尾带 `[data:哈希8位]`（数据文件 SHA-256 前 8 位）。
7. 多图模式：按 `figures.yaml` 逐图执行 1–6，写出 `plot_spec.json`、`plot_code_figN_*.py`、`captions.md`。
8. `--check captions.md`：重算数据哈希与图注中记录比对，列出过期的图；退出码 1 表示有图注需更新。
9. `--render`：生成后用子进程实跑每个绘图代码出 PNG/PDF，回读核对产物存在并记录退出码（需 matplotlib）。
10. `--case-id`（配合 `--out`）：写平台契约 `result.json`（见下）。

## 输出格式
- 单图默认：stdout 三段 `plot_spec.json` → `plot_code.py` → `caption_draft.md`；加 `--out 目录` 则同时落盘（`plot_code_fig1_<kind>.py`）。
- 多图：`--out 目录` 下 `plot_spec.json` / `plot_code_figN_<kind>.py` / `captions.md`，stdout 为逐图生成摘要。
- `--render` 出的 PNG/PDF 是二进制运行产物，只落盘到输出目录用于验证，**不进提交包**。
- `--case-id`：`result.json` 含 `case_id`、`status`（数据/出图无缺口为 complete，有缺口为 partial）、`main_result`（figures 摘要、图注与规格文件名）、`quality_checks`（dq_flags / gray_check / error_bars）、`render_and_versions.rendered`（每个脚本的退出码与产物名）、`sources`（数据文件）、`uncertainty`（全部缺口如实列出）；缺口不粉饰、不编造分数。

## 边界与失败处理
- 曲线数 > 8：只取前 8 条并提示，避免配色溢出；
- 数值列缺失/非数值：该行跳过，`skipped_rows` 计数写进规格；
- 列名不符合任一图型：通用兜底——取前两个数值列作 x/y 轴出图并提示（轴标签用原列名），不因列名不匹配停摆；数值列不足两个才报错并列出所需列；
- 未知风格档：argparse 直接拒绝并列出可用档名；
- 多图清单里某图数据文件缺失：跳过该图、提示"不猜图注"，其余图继续；
- `figures.yaml` 用极简解析（`- ` 条目 + `key: value`），不支持嵌套结构；`data_file` 为空报行号；
- CV 峰位置取电流最大/最小点，峰电流相近时取到的是网格点，细分数据应先平滑（未实现）；
- `--render` 时绘图代码按其所在目录的相对路径找 CSV，输出目录与数据不同处时需一并复制数据文件，子进程失败会如实记进 result.json 的 rendered 与 uncertainty；
- 未加 `--render` 时 result.json 的 uncertainty 会注明"未实跑出图"，status 为 partial——这是如实标注，不是错误。

## 正式案例强执行流程（Harbor 运行时）
1. 读 `/input/case.json` 与 `task.md`，确认数据文件、图型要求、输出契约字段；数据在 `/input` 下逐个核对存在。
2. 多图案例先写 `figures.yaml`（每图 fig_id/data_file/data_kind），单图直接跑 `make_plot_spec.py <csv> --out /app/output --render --case-id <case_id>`。
3. 必须 `--render` 实跑出 PNG/PDF 并回读核对退出码；生成代码用相对路径定位数据（脚本目录→cwd→文件名兜底），不嵌入本机绝对路径。
4. 列名不匹配电池图型时走通用兜底（前两个数值列作 x/y），在 result.json uncertainty 注明兜底口径，不停摆、不编造列义。
5. 检查 dq_flags/gray_check：数据质量缺口如实写入图注与 uncertainty；灰度警告时靠线型轮换保可辨，必要时换风格档重跑。
6. 交付 `/app/output`：plot_spec.json、plot_code*.py、captions.md、渲染 PNG/PDF、result.json（case_id/status/main_result/quality_checks/render_and_versions/sources/uncertainty 齐全）；部分完成也交付并说明缺口。

**异常处置**：数据文件缺失 → 跳过该图并在 uncertainty 说明，不猜图注；matplotlib 缺失 → 交付代码与规格，status 降 partial 并注明未实跑；数值列不足 → 报错列出所需列，交付已完成部分。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
