---
name: pub-grade-chart-kit
description: 科研数据出版级图表工坊：输入 CSV/TSV/SQLite（通用表格）或电池曲线 CSV（循环/CV/充放电，按列名识别），先做列画像（数值/分类/日期/缺失率）与分析目的推断，输出图型推荐（含理由与不推荐原因，饼图默认拒绝）、按期刊风格档（Nature 单栏 / Cell Press 全宽 / 学位论文）的绘图规格 JSON、读源数据的可运行 matplotlib 代码与含统计结论的图注；支持相关热图（色标固定 -1~1+逐格标注）；v5 新增：组间显著性置换检验（单系列条形、组内重复、类别≤6 时自动算两两 p 值，图上括线星号标注，图注写明方法/次数/seed，纯标准库固定种子可复现）与 --colorblind 色盲安全配色（Okabe-Ito，灰度检查照常）、分组散点+最小二乘趋势线、箱线、直方、条形（类别>12 自动转横向+top-N、组内重复自动算均值±标准差误差线）、日期时间轴、中文列名字体回退、宽表/长表、对数轴；--render 实跑出图并自动复制数据，--case-id 写平台契约 result.json，figures.yaml 多图批量+面板编号，--check 校验图注与数据哈希一致性。
---

# SKILL：出版级图表工坊（科研数据可视化 · v4 通用表格 + 电池曲线）

## 触发场景
- 拿到一份表格数据（CSV/TSV/SQLite），不知道该画什么图：分布？比较？相关？趋势？构成？——本 Skill 按列画像与分析目的给推荐、给理由、也给不推荐的图型；
- 组会/投稿要画循环曲线、CV、充放电曲线或通用科研数据图，每次现调 matplotlib 参数，同篇论文各图风格漂移；
- 期刊要求 89/174 mm、300 dpi、Arial 7–8 pt 记不住；灰度打印后相邻系列难分；数据改版后图注忘记同步；多图组合忘记 (a)(b)(c)。

## 输入格式
- **通用表格**：CSV/TSV（分隔符自动识别）或 SQLite 数据库（`.db/.sqlite/.sqlite3`，`--table` 选表，默认第一张用户表）。列名支持中文；字段类型混杂、含缺失值按缺失跳过并计数。
- **电池曲线 CSV**（列名匹配时自动走领域模板）：cycle（`cycle, capacity_mAh_g`）/ cv（`voltage_V, current_mA`）/ gcd（`capacity_mAh_g, voltage_V`），系列列自动识别（cell_id/sample_id/scan_rate/species/group/series/label 等）。
- **多图**：`figures.yaml`（每图 `fig_id`/`data_file` 必填，`data_kind`/`purpose`/`fig_title`/`style` 可选），数据文件与 yaml 同目录。

## 图型选型引擎（brief 方向1）
1. 列画像：每列分类为 numeric / categorical / datetime（日期格式含 `2025-01-08`、`2025/01`、`2025年01月08日` 等），统计缺失数与唯一值数。
2. 分析目的自动推断（`--purpose` 可强制 distribution/comparison/correlation/trend/composition）：
   - 日期列+数值列 → trend（折线）；≥3 数值列 → correlation（相关热图）；
   - 分类列+≥2 数值列 → correlation（按类分组散点）；分类列+1 数值列 → comparison（条形）；
   - 无分类列的宽表多数值列 → correlation（热图）或 distribution（并列箱线）；单数值列 → distribution（直方图）。
3. 输出 `chart_choice`：selected + 推荐理由 + rejected 列表（含不推荐原因）；**pie 一律拒绝**（角度编码夸大差异，构成目的改用 bar+百分比），强制 `--kind pie` 直接报错说明理由。
4. 编码处理（brief 方向2）：类别 >12 自动转横向条形并按数值取前 N；数值跨 ≥3 个数量级提示对数轴（`--log-y` 应用）；相关热图色标固定 -1~1 并逐格标注，不用面积/角度编码。

## 工作流步骤
1. 读数据源（CSV/TSV/SQLite）→ 列画像 → 选型 → 解析 x/y/系列列。
2. 数据质量检查：缺失单元格数（按缺失跳过、不插补）、电池分支的负值/重复点/样本量<5；类别过多、跨数量级提示一并写入 `dq_flags`。
3. 灰度可辨检查：相邻配色 Rec.709 亮度差 <0.10 警告；绘图代码轮换线型 `- / -- / -. / :`，灰度下靠线型可辨。
4. 误差线：bar/box 场景组内有重复值时自动算均值±标准差（`yerr/xerr`），图注写明"误差线=±1 个标准差"；单值类别不硬造误差线。
5. 套风格档生成 `plot_spec.json`：nature（3.5 in，Arial 7 pt）/ joule（6.85 in，Arial 8 pt，默认）/ thesis（5.9 in，宋体 10.5 pt）；来源与"以当期指南为准"声明一并写入。brief 是否指定期刊/尺寸：待确认。
6. 生成可运行 matplotlib 代码：**运行时定位数据**（脚本目录→cwd→文件名，绝不嵌本机绝对路径）；中文列名自动加字体回退链（SimHei/Microsoft YaHei/SimSun）；`Agg` 后端；输出 PNG（按档 dpi）+ PDF（Type 42 字体嵌入）；散点单系列附最小二乘趋势线；日期轴自动格式化；多图自动加 `(a)(b)(c)` 面板编号。
7. 图注：统计结论由数据算出（直方：均值/标准差/中位数/n；箱线：各组 n/中位数/IQR；散点：Pearson r 并声明"只度量线性关系"；条形：前 3 类值与误差线含义；折线：起止与变化；热图：|r| 最大的 3 对）；有 dq_flags 追加"⚠数据质量提示"；末尾带 `[data:SHA256 前 8 位]`。
8. 多图模式逐图执行 1–7，写 `plot_spec.json`/`plot_code_figN_*.py`/`captions.md`。
9. `--check captions.md`：重算数据哈希比对图注，过期图列出，退出码 1。
10. `--render`：实跑每个绘图代码出 PNG/PDF 并回读核对退出码；输出目录与数据不同处时**自动复制数据文件**到输出目录，保证代码自包含运行。
11. `--case-id`（配合 `--out`）：写平台契约 `result.json`。

## 输出格式
- 单图默认：stdout 三段 `plot_spec.json` → 绘图代码 → `caption_draft.md`；加 `--out` 同时落盘。
- 多图：`--out` 下 `plot_spec.json` / `plot_code_figN_<kind>.py` / `captions.md`，stdout 为逐图选型摘要。
- `result.json` 字段：`case_id`、`status`（渲染失败/图缺失等**任务性失败**为 partial；数据注意事项只记入 uncertainty 不降级）、`main_result.figures`（含 chart_selected/chart_reason）、`quality_checks`（chart_choice 的 selected+rejected、dq_flags、gray_check、error_bars）、`render_and_versions.rendered`（退出码与产物名、自动复制的数据文件）、`sources`（含 SQLite 表名与行数）、`uncertainty`（缺口如实列出）、`change_log`。

## 边界与失败处理
- 曲线/系列 >8：只取前 8 并提示；类别 >12：横向条形 + top-N（`--top-n` 调整）并在图注声明；
- 缺失/非数值：该格跳过并计数，不插补、不静默；列全缺失时画像标出；
- 列名不匹配任何已知结构：取前两个数值列作 x/y 兜底出图并声明口径；数值列不足两个报错列出所需列；
- SQLite 无用户表 / `--table` 不存在：报错列出可用表；
- `figures.yaml` 极简解析（`- ` 条目 + `key: value`），`data_file` 为空报行号；某图数据缺失跳过该图、不猜图注；
- 未知风格档：argparse 拒绝并列出可用档名；`--kind pie`：拒绝并说明角度编码问题；
- CV 峰位置取电流极值点，不做平滑与本底扣除；Pearson r 不做显著性检验（无 scipy 依赖），图注如实声明；
- 灰度检查基于配色理论亮度差，实际打印仍建议核灰度稿；`--render` 的 PNG/PDF 为运行时产物（二进制），不进提交包。

## 正式案例强执行流程（Harbor 运行时）
1. 读 `/input/case.json` 与 `task.md`，确认数据文件、任务要求与输出契约字段；实际文件是事实依据，不依据标签补造数据。
2. 数据是 SQLite 时先 `list_tables` 看表结构与行数再分析；CSV 时先看列画像再定图型，不预设图型。
3. 必须 `--render` 实跑出 PNG/PDF 并回读核对退出码（数据文件自动复制到输出目录）。
4. 多图案例先写 `figures.yaml`（fig_id/data_file/purpose），单图直接 `make_plot_spec.py <数据> --out /app/output --render --case-id <case_id>`。
5. dq_flags/gray_check/chart_choice 的 rejected 全部如实进图注与 result.json 的 uncertainty；缺口不粉饰、不编造分数。
6. 交付 `/app/output`：plot_spec.json、plot_code*.py、captions.md、渲染 PNG/PDF、result.json；部分完成也交付并说明缺口。

**异常处置**：数据文件缺失 → 跳过该图并在 uncertainty 说明，不猜图注；matplotlib 缺失 → 交付代码与规格，status 降 partial 并注明未实跑；数值列不足 → 报错列出所需列，交付已完成部分。

## 平台运行时约定（Harbor）
- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。

## v5 增补（2026-12-21，只增不减）

### 新增 1：组间显著性——置换检验（brief 完整性点名"显著性标记"的对症补齐）
v4 图注只有统计描述，无显著性。v5 在 comparison 条形场景（单系列、组内有重复、类别 ≤6）自动做两两均值差双侧置换检验：
- 纯标准库实现（2000 次置换，固定 seed=20260621，同数据同结果，可复跑核验）；
- 图上：p<0.05 的组对画显著性括线 + 星号（* p<0.05，** p<0.01）；
- 图注：写明方法、置换次数、seed、各对 p 值与星号含义；
- plot_spec.json 新增 `significance` 字段（method/n_perm/seed/pairs），未触发时为 null（契约只增不减）；
- 边界：分组条形（有系列列）与类别 >6 不自动做（避免图面拥挤），图注如实说明。
不引入 scipy/t-test 近似——置换检验对任意分布成立且无需查分布表。

### 新增 2：--colorblind 色盲安全配色（brief 可读性点名）
`--colorblind` 把定性色板换成 Okabe-Ito 8 色色板（Okabe & Wong, Nature Methods 2008），style note/source 注明出处；灰度检查照常运行；绘图代码同步换色。默认不改（期刊原色板保留），按需开启。

### 新增 3：self_test.py 自测电池（17 变体）
通用 CSV / 组间显著性（图注 p 值 + spec significance + 绘图代码置换逻辑三处断言）/ --render 实跑断言 PNG/PDF 真实存在 / --colorblind 进绘图代码 / pie 拒绝 / 中文列名 / 类别过多 top-N / 电池 cycle 分支 / figures.yaml 批量 / 空文件 / 数值列不足 / --check 未过期与过期双向。本机实跑 17/17 PASS。

### 调试修复（自引入，如实记录）
- active_style 初版把内部 `S = STYLES[style]` 一并替换成递归调用导致 RecursionError，改回直查修复；
- 自测样例列名 category 恰好命中内置 SERIES_COLS 被当系列列走分组条形（显著性只做单系列），改用普通列名并如实记录该行为。

### 兼容性
v4 全部参数、图型、契约字段不变；significance 为新增可空字段，--colorblind 为显式开关。