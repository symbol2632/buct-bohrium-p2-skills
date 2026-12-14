---
name: export-checker
description: 面向科研图件投稿前批量质检的 Skill：标准库直读 PNG/JPEG 文件头取像素尺寸、DPI、色彩模式（清单模式作兜底，支持合并），按可编辑规则库检查 DPI、最小宽度、宽高比、格式、色彩、命名，输出带状态的 ASCII 目录树、分组扣分的导出健康分（0–100）和 dry-run 重命名计划（只建议不改文件）。
---

# SKILL：导出质检员（科研图件规范导出 · 定稿）

## 触发场景
- 论文投稿前要把几十张图按期刊要求（300 dpi、最小像素、格式、命名）过一遍，逐张右键看属性必然漏；
- 组内有导出规范但没有可执行工具，师兄师姐的图命名五花八门；
- 想知道"这批图整体有多乱"而不只是哪一张违规。

## 输入
两种模式，规则库通用：

| 模式 | 命令 | 适用 |
|---|---|---|
| 清单模式（与毛坯 v1 一致） | `python export_checker.py 导出清单.csv rules.yaml [--out 报告.md]` | 图件是 tif/pdf/svg 等无法直读的格式，或已有属性表 |
| 直读模式（新增） | `python export_checker.py --dir 图件目录 --rules rules.yaml [--merge 补充清单.csv] [--out 报告.md]` | 图件是 PNG/JPEG，不用手工导属性 |

- 清单 CSV 列：`file_name, format, width_px, height_px, dpi, color_mode`（缺列直接报错，不猜字段）。
- 直读模式只解析 `.png/.jpg/.jpeg`；`tif/tiff/pdf/svg/eps/bmp` 不直读，用 `--merge` 的清单补属性，没有补充的在报告里列为 SKIP。

## 规则库格式（`rules.yaml`）
每条规则：`id / field / op / value / group / fix`。
- `op` 支持 6 种：`>=`、`<=`、`in`（值用 `|` 分隔）、`regex`、`between`（`下限|上限`）、`ratio`（宽高比 `下限|上限`，field 写 `width_px`，自动取 `height_px`）。
- `group` 决定健康分扣分档：`resolution`（−15）/ `format`（−15）/ `color`（−10）/ `naming`（−5）/ `other`（−10）；不写按 `other`。
- 阈值必须标来源。示例库中：300 dpi 与"双栏 183 mm ≈ 2161 px"来自 Nature 投稿图件指南；1000 px 最小宽度与宽高比 0.3–4.0 是组内约定示例值，**不是期刊要求**。

## 工作流步骤
1. 读规则库并校验（缺字段、算子不支持、正则无效 → 直接报错退出）。
2. 取属性：直读模式按文件头解析——PNG 读 IHDR（宽高、色彩类型）与 pHYs（DPI，单位须为米制，否则 DPI 不可得）；JPEG 读 JFIF APP0（DPI）与 SOF 帧（宽高、分量数→Gray/RGB/CMYK）。解析失败的文件标 ERROR 计入违规。
3. 逐条检查。属性缺失（空值或直读拿不到）记 SKIP 不判违规，报告中提示补充属性后重检；属性值非数字记违规（"属性值可疑"）。
4. 输出：
   - ASCII 目录树，每个文件带 `[✓ PASS] / [✗ HOLD] / [! ERROR] / [– SKIP]`；
   - 逐文件违规明细（规则、实际值、期望、修复建议）；
   - 导出健康分 = 100 − Σ(每条违规按分组扣分)，最低 0；≥85 标"良好"，否则"建议整理"；
   - dry-run 重命名计划：仅对命名违规的文件，给出"旧名 → 建议新名"（清理成 ASCII 字符）；清理后没有有效字符的纯中文名标"人工定名"；与现有文件重名标"冲突"。**脚本不会改任何文件**。
5. `--out` 把表格版报告落盘（自动建目录）。

## 输出示例（模拟数据）
```
fig1_cycle_curve   [✓ PASS]
图2 EIS对比.png   [✗ HOLD]
fig3_xrd   [✗ HOLD]
导出健康分: 60/100（建议整理）
**汇总**：文件 5 个，违规 4 条，涉及 4 个文件。
图2 EIS对比.png → 2_EIS.png
```

## 注意
- 直读模式拿到的 DPI 是文件里"记录"的值，不代表真实清晰度；矢量图转位图时的设置错误也会被如实读出。
- 健康分是组内相对指标，用于比较批次之间"有多乱"，不是期刊标准。
- 自动改名只做字符清理（如 `图2 EIS对比.png → 2_EIS.png`），不含语义，采纳前请人工过一遍。

## 文件
- `export_checker.py`：主脚本（纯标准库）
- `make_sample_figs.py`：生成直读模式演示图件（PNG 为真实可打开的渐变图；JPEG 仅为文件头，不可解码）
- `示例输入/`：`导出清单-模拟.csv`、`补充清单-模拟.csv`、`rules.yaml`
- `示例输出-模拟/`：两种模式的报告

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。

## 正式测试入口（brief 指定接口）

平台案例给出技术要求 JSON 与提供 `make_figure()` 的作图脚本时，运行：

```text
python export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

脚本按要求（file_name/格式 TIFF·PDF·EPS/物理尺寸/dpi/压缩/透明/字体/文件大小上限）导出图文件，并实测生成文件写 `preflight.json`（每项 required/measured/pass + all_pass）。measured 必须来自真实文件读取；不得把改 dpi 标签或插值放大说成恢复原生分辨率；未在外部软件实测不得声称兼容。批量投稿前质检仍可用 `export_checker.py`。
