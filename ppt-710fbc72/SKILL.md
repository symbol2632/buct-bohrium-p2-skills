---
name: deck-template-adapter
description: 学术 PPT 模板与格式适配工具 v4：既能吃"手写模板规范 YAML"，也能直接摄取真实 pptx 模板（母版/版式/占位符几何/主题字体色 → 规范草案+版式清单报告）与真实 pptx 起始稿（逐页标题/要点/备注/图片计数 → 文本稿草案）；按模板重排（布局对齐、长要点移讲稿、超条数拆页、缺讲稿占位、字号阶梯），图表编号登记表对正文引用逐一对账；导出支持两种模式——属性级落地（尺寸/边距/字体/字号/配色回读核对）与真实模板写入（按版式名 add_slide、内容写进真实占位符，母版/版式/主题继承真实发生，逐页记录+批量一致性回读）；result.json 契约逐页可查。
---

# SKILL：模板适配器（学术 PPT · 摄取真实模板/起始稿 + 重排 + 校验 + 导出落地）

## 触发场景
- 拿到的是**真实 pptx 模板**（带母版/版式）和**真实起始 deck**，要按模板改编而不是从头写；
- 组里统一了汇报模板（每页 ≤6 条要点、必须有讲稿、固定配色字体页边距），手上稿子没按模板写，要一键套模板出稿；
- 交付"可打开、可继续编辑的 pptx"，且母版/版式/占位符继承真实发生、逐页可查；
- 收稿时批量挑出不符合模板的页面并给可执行修复建议。

## 正式入口与流程
```
真实模板.pptx ─┐
              ├─▶ deck_ingest.py --template x.pptx --deck y.pptx --out-dir 目录
真实起始稿.pptx┘        ├─ template_spec_draft.yaml + template_report.txt（版式/占位符/主题字体色清单+推导假设）
                        └─ deck_draft.yaml + deck_report.txt（逐页提取记录）
        │
        ├─▶ deck_relayout.py 模板规范.yaml 文本稿.yaml --out-dir 输出目录 --check [--case-id ID]
        │       ├─ 重排前/slides.md、重排后/slides.md（Marp 兼容）
        │       ├─ 重排后/文本稿.yaml（含 figures 登记表）、重排对照.md、重排后/校验报告.txt
        │       └─ result.json（--case-id：模板套用记录逐页可查 + 不确定性）
        │
        ├─▶ deck_template_adapter.py 模板规范.yaml 文本稿.yaml      （单独校验，含图表编号对账）
        │
        └─▶ deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx
                ├─ [--pptx-template 真实模板.pptx]  v4：写进真实模板（占位符继承真实发生）
                └─ （不给则属性级新建落地，回读核对尺寸/边距/字体/字号/颜色）
```
1. **摄取真实模板**：`python -X utf8 deck_ingest.py --template 模板.pptx --out-dir 目录` → 母版数、每个版式的名称与占位符（idx/type/几何，含继承母版标注）、主题字体（majorFont/minorFont）与主题色（clrScheme 12 项）→ 自动生成规范草案（版式限额按占位符几何推导，假设写进报告，可人工修订）；规范是否指定期刊式字号阶梯：待确认。
2. **摄取真实起始稿**：`--deck 起始稿.pptx` → 逐页版式名/标题/正文段/备注/图片计数 → deck_draft.yaml（直接进重排管线）+ 逐页提取报告。
3. **重排**（与 v3 相同）：布局不在模板 → `default_layout`；首页/末页按 rules 强制；单条要点超长保留前半句、全文移讲稿；条数超限拆续页（标题加"（续n）"）；缺讲稿放占位「（待补讲稿）」并列人工待办，**不编造**；标题超限默认列待办，`--fix-titles` 截断；正文页字号减 2–4pt（最低 14pt）。
4. **图表编号对账**：`figures:` 登记表 × 正文 图N/表N 引用逐一对账；未登记 ✘、已登记未引用 △。
5. **校验**：`deck_template_adapter.py` 逐页 PASS/违规 + 修复建议 + 首末页全局校验。
6. **导出（推荐真实模板模式）**：`deck_export.py 重排后/slides.md 规范.yaml --out final.pptx --pptx-template 真实模板.pptx`——按版式名（class token 重组，剔除 fsNN）匹配真实版式并 add_slide，标题/正文写进**真实占位符**（继承母版与主题，不再手工覆写字体色），讲稿入备注；版式匹配不上回退 `rules.default_layout` 并逐页记录；回读核对页数、版式继承序列、标题占位符填充率、备注覆盖、整册标题框几何一致性。
7. **契约 result.json**：case_id、status（有未修复违规/待办/图号待确认即 partial）、main_result、template_application（逐页布局与字号）、figure_registry、render_and_versions、sources、uncertainty、change_log。

## 输入格式
- 真实 pptx 模板/起始稿（python-pptx 可读即可）；或手写模板规范 YAML（`layouts`+`rules`+`style` 子集，同 v3）；
- 文本稿 YAML：`figures:` 登记表 + `pages:`（id/layout/title/bullets/note）；要点内用中文逗号（英文逗号会被列表解析拆开）。

## 输出格式
- 摄取产物、重排稿、对照/校验报告、result.json 全为文本；pptx/PDF/PNG 为运行时二进制，只放临时目录，不进提交包；
- 演示稿源为 Marp 兼容 Markdown；真实模板模式下最终交付物是写入真实模板的 .pptx（可继续编辑，占位符继承可查）。

## 正式案例强执行流程（Harbor 运行时）
按顺序执行，每一步实际运行、留痕，不许跳步：
1. **读输入**：读 `/input/case.json` 与 `task.md`，确认输入形态——真实 pptx 模板 → 走 deck_ingest；只有规范 YAML → 直接重排。实际文件是事实依据，不依据标签补造数据。
2. **摄取**：模板与起始稿都先摄取留痕（template_report/deck_report 逐项记录）；版式名与占位符类型以实际读取为准。
3. **登记图表**：按源材料补 `figures:`（编号、标题、来源页码），图片页计数在 deck_report 里逐页可查。
4. **重排前校验**：对原稿跑校验器留底（违规清单即"要修什么"的证据）。
5. **重排**：`deck_relayout.py --check --case-id`，得到重排稿、对照、自检与 result.json。
6. **补人工待办**后重跑校验器复核，直到无 ✘。
7. **导出与渲染**：`--pptx-template` 写入真实模板并回读（版式继承逐页记录）；用平台 office-renderer 渲染 PDF/PNG 预览，检查字体替换/图片丢失/备注错位/塌版，导出状态如实记入 result.json。
8. **交付**：最终产物放 `/app/output`；缺口如实写 uncertainty，部分完成也交付，不编造。

**异常处置**：
| 情况 | 处置 |
|---|---|
| 真实模板缺所需版式 / 版式名不匹配 | 导出回退 `rules.default_layout` 并逐页记录；校验器报错列出可用版式 |
| 版式有占位符但类型不是标题/正文 | 跳过该占位符并在回读报告注明；内容缺失页记入 uncertainty |
| 模板主题未声明字体/色 | 摄取报告写"未声明"，规范草案给假设值并注明，可人工修订 |
| 起始稿某页无标题占位符 | 摄取记"标题 0 字"，重排按 default_layout 走，列入人工待办 |
| 字体缺失 | 真实模板模式继承主题字体（不覆写）；属性级模式写入字体名（打开方回退渲染），回读如实列出 |
| 导出失败（缺 python-pptx） | 跳过导出，uncertainty 写明，演示稿源与校验报告照常交付 |
| 图号与正文引用对不上 | 校验器 ✘ 列出未登记图号（待确认），修完再交付 |

## 边界与失败处理
- 摄取只读版式/占位符/主题与文本，**不搬运起始稿里的图片**：图片位置与适配需人工按 deck_report 的图片计数处理，该限制写入 uncertainty；
- 重排只动结构（布局/要点长度/条数/讲稿占位），不代写内容；校验器只查讲稿有无、不查质量；
- 模板规范/文本稿 YAML 为子集实现（标准库无 yaml 模块），复杂嵌套压平；
- 真实模板模式的"继承"指版式与占位符继承（母版背景/主题字体色随版式带出）；母版上的装饰图形与 Logo 随模板文件本身保留，本工具不修改母版；
- 属性级模式（v3）保留可用，适合没有真实模板文件、只有规范要求的场景。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
