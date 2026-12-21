---
name: deck-template-adapter
description: 学术 PPT 模板与格式适配工具 v6：摄取真实 pptx 模板（母版/版式/占位符几何含继承标注/主题字体色 → 规范草案+版式清单报告，几何直接可解析）与真实起始稿（逐页标题/要点/备注/图片清单 → 文本稿草案）；按模板重排（布局对齐、长要点移讲稿、超条数拆页、缺讲稿占位、字号阶梯、图片页保留）；溢出预检与可解释字号/间距阶梯（按版式几何估算文本量，阶梯自动写 fsNN）；v6 页级主张（claim）+ 论文主线归类（问题/方法/结果/限制，缺省关键词自动归类并标注待确认）+ 讲解顺序与页级证据映射进 result.json；图表编号登记表对正文引用逐一对账，登记表带 image 路径则导出时按容器等比落图（不放大不变形）；导出支持真实模板写入（按版式名 add_slide、内容写进真实占位符，母版/版式/主题继承真实发生，逐页记录+批量一致性回读+页码占位符检测）与属性级落地（尺寸/边距/字体/字号/配色回读核对）；导出后字体可用性检查+回退链建议；deck_render 用 PowerPoint COM 渲染 PDF/PNG 并写渲染记录（无环境则提示平台 office-renderer，不伪造）；v6 deck_render_check 逐页核对 pptx 标题与渲染 PDF 文本一致性（页数+标题，pymupdf 不可用降级 pypdf 只核页数）；result.json 契约逐页可查。
---

# SKILL：模板适配器（学术 PPT · 摄取真实模板/起始稿 + 重排 + 溢出预检 + 校验 + 导出落地 + 渲染）

## 触发场景
- 拿到的是**真实 pptx 模板**（带母版/版式）和**真实起始 deck**，要按模板改编而不是从头写；
- 组里统一了汇报模板（每页 ≤N 条要点、必须有讲稿、固定配色字体页边距），手上稿子没按模板写，要一键套模板出稿；
- 担心内容挤出文本框、靠压字号硬塞——要先做**溢出预检**并给出可解释的字号/间距阶梯；
- 图表图片要按容器等比缩放落进页面，编号与正文引用要对账；
- 交付"可打开、可继续编辑的 pptx"且母版/版式/占位符继承真实发生、逐页可查，还要渲染 PDF/PNG 复核；
- 收稿时批量挑出不符合模板的页面并给可执行修复建议。

## 正式入口与流程
```
真实模板.pptx ─┐
              ├─▶ deck_ingest.py --template x.pptx --deck y.pptx --out-dir 目录
真实起始稿.pptx┘        ├─ template_spec_draft.yaml + template_report.txt（版式/占位符/几何/主题字体色清单+推导假设）
                        └─ deck_draft.yaml + deck_report.txt（逐页提取记录 + 图片清单）
        │
        ├─▶ deck_relayout.py 模板规范.yaml 文本稿.yaml --out-dir 输出目录 --check [--case-id ID]
        │       ├─ 重排前/slides.md、重排后/slides.md（Marp 兼容）
        │       ├─ 重排后/文本稿.yaml（含 figures 登记表，image 字段透传）、重排对照.md、重排后/校验报告.txt
        │       └─ result.json（--case-id：模板套用记录逐页可查 + 不确定性）
        │
        ├─▶ deck_overflow.py 重排后/slides.md 规范.yaml [--out-dir 目录] [--fix]   （v5：溢出预检+字号阶梯）
        ├─▶ deck_template_adapter.py 模板规范.yaml 文本稿.yaml      （单独校验，含图表编号对账）
        ├─▶ deck_export.py 重排后/slides.md 规范.yaml --out final.pptx --pptx-template 真实模板.pptx
        │       [--figures 重排后/文本稿.yaml --page-numbers]      （v5：等比落图 + 页码 + 字体检查）
        ├─▶ deck_render.py final.pptx --out-dir 渲染               （v5：COM 渲染 PDF/PNG + 渲染记录）
        └─▶ deck_render_check.py final.pptx final.pdf [--out 报告.txt]（v6：渲染一致性逐页核对）
```
1. **摄取真实模板**：母版数、每个版式的名称与占位符（idx/type/几何，含继承母版标注）、主题字体/主题色；规范草案直接写入 `title_box:/body_box:` 可解析几何；版式限额按占位符几何推导，假设写进报告，可人工修订。
2. **摄取真实起始稿**：逐页版式名/标题/正文段/备注/**图片清单（名称/格式/尺寸/位置）** → deck_draft.yaml 直接进重排管线。
3. **重排**：布局不在模板 → `default_layout`；首页/末页按 rules 强制；单条要点超长保留前半句、全文移讲稿；条数超限拆续页；缺讲稿放占位「（待补讲稿）」并列入人工待办，**不编造**；标题超限默认列待办，`--fix-titles` 截断；正文页字号按阶梯减 2–4pt（最低 14pt）；**空要点页（图片页/章节页）保留**。
4. **溢出预检**（v5）：按版式几何估算每页标题/正文所需高度（公式全部打印：行容量=框宽 pt、中文当量 1.0×字号 / ASCII≈0.52、行高 1.35×字号 + 0.3 段距）；溢出 → 字号阶梯（-2pt 步进，最低 14pt）给出第一个放得下的字号，`--fix` 自动写/替换页 class 的 fsNN；阶梯到底仍溢出 → 建议移讲稿/拆页并列出最长要点。
5. **图表编号对账**：figures 登记表 × 正文 图N/表N 引用逐一对账；未登记 ✘（待确认）、已登记未引用 △。
6. **导出（推荐真实模板模式）**：按版式名匹配真实版式并 add_slide，标题/正文写进**真实占位符**（继承母版与主题），讲稿入备注；登记表带 image 的页面按容器**等比落图居中（位图不放大）**，缩放比例逐页记录；`--page-numbers` 优先用版式页码占位符，无则加手动页码框；版式匹配不上回退 `rules.default_layout` 并逐页记录；回读核对页数、版式继承序列、标题填充率、备注覆盖、整册标题框几何一致性、**字体可用性（与本机字体目录比对，缺失预警+回退链建议）**。
7. **渲染**：`deck_render.py` 用 PowerPoint COM 导出 PDF+PNG 并写渲染记录（页数核对一致 ✔）；无 COM 环境如实提示改用平台 office-renderer，**不伪造渲染记录**。
8. **渲染一致性核对（v6 新增）**：拿到渲染 PDF（本机 COM 或平台 office-renderer 产物）后运行 `deck_render_check.py final.pptx final.pdf --out 一致性报告.txt`——页数一致 + 逐页比对 pptx 标题是否出现在对应渲染页文本中；只能拿到逐页文本时用 `--pdf-text`（`---PAGE---` 分页）；pymupdf 不可用降级 pypdf 只核页数并如实注明；比对为文本包含判定，标题被改写但保留原标题字样时检不出来，此类漏检在报告与说明中已注明，需人工复核；不一致时 exit=1 并逐页列出，不掩盖。
9. **契约 result.json**：case_id、status（有未修复违规/待办/图号待确认即 partial）、main_result、template_application、figure_registry、**narrative_plan（页级主张与讲解顺序）、paper_mainline（论文主线覆盖）、page_evidence_map（页级证据映射）**（v6 新增）、render_and_versions、sources、uncertainty、change_log。

## v6 新增能力（只增不改，缺字段全走兜底）
- **页级主张（claim）**：文本稿页面可选 `claim:` 字段；缺省沿用标题（claim_source=title）；
- **论文主线（section）**：页面可选 `section:`（问题/方法/结果/限制）；缺省按标题+要点关键词自动归类（section_source=auto），归不了标 unresolved——所有兜底推断在 result.json uncertainty 与重排对照.md 中标「待确认」，**不编造**；
- **讲解顺序**：重排对照.md 新增「页级主张与讲解顺序」表（页序/主张/主线/图表引用/讲稿字数），result.json 新增 narrative_plan（每页 order/claim/section/figure_ref/note_chars）；
- **主线覆盖检查**：paper_mainline.coverage 统计四类页数，缺类（如无"限制"页）写入 uncertainty；
- **页级证据映射**：page_evidence_map 每页给出 claim 来源、图表引用与登记表 source 对接（如 图1→论文图3）；
- **渲染一致性检查**：deck_render_check.py，导出件与 pptx 渲染逐页核对（见步骤 8）。

## 输入格式
- 真实 pptx 模板/起始稿（python-pptx 可读即可）；或手写模板规范 YAML（嵌套 `style:{slide:{width}}` 或扁平 `slide.width:` 两种写法都支持）；
- 文本稿 YAML：`figures:` 登记表（no/title/source/image 可选）+ `pages:`（id/layout/**figure**/title/bullets/note）；要点内用中文逗号；
- slides.md 页面可用 `<!-- _figure: 图N -->` 指令标记图片页（重排自动透传）。

## 输出格式
- 摄取产物、重排稿、对照/校验/溢出预检报告、result.json 全为文本；pptx/PDF/PNG 为运行时二进制，只放临时目录，不进提交包；
- 演示稿源为 Marp 兼容 Markdown；真实模板模式下最终交付物是写入真实模板的 .pptx（可继续编辑，占位符继承可查）。

## 正式案例强执行流程（Harbor 运行时）
按顺序执行，每一步实际运行、留痕，不许跳步：
1. **读输入**：读 `/input/case.json` 与 `task.md`，确认输入形态——真实 pptx 模板 → 走 deck_ingest；只有规范 YAML → 直接重排。实际文件是事实依据，不依据标签补造数据。
2. **摄取**：模板与起始稿都先摄取留痕；版式名、占位符类型与几何以实际读取为准。
3. **登记图表**：按源材料补 figures 表（编号、标题、来源页码；有图片文件则填 image 路径）；图片页用 `figure: 图N` 标记，deck_report 的图片清单提供事实依据。
4. **重排前校验**：对原稿跑校验器留底（违规清单即"要修什么"的证据）。
5. **重排**：`deck_relayout.py --check --case-id`。
6. **溢出预检**：`deck_overflow.py … --fix`，复核"全部在版心内"或留人工待办。
7. **导出与渲染**：`--pptx-template` 写入真实模板并回读；`deck_render.py` 或平台 office-renderer 渲染 PDF/PNG，导出状态如实记入 result.json。
8. **交付**：最终产物放 `/app/output`；缺口如实写 uncertainty，部分完成也交付，不编造。

**异常处置**：
| 情况 | 处置 |
|---|---|
| 真实模板缺所需版式 / 版式名不匹配 | 导出回退 `rules.default_layout` 并逐页记录；校验器报错列出可用版式 |
| 版式有占位符但类型不是标题/正文 | 跳过该占位符并在回读报告注明；图片页无正文占位符 → 用规范版心区域落图并记录 |
| 模板主题未声明字体/色 | 摄取报告写"未声明"，规范草案给假设值并注明，可人工修订 |
| 起始稿某页无标题占位符 | 摄取记"标题 0 字"，重排按 default_layout 走，列入人工待办 |
| 字体缺失 | 导出后字体可用性检查预警 + 回退链建议（微软雅黑/等线）；真实模板模式继承主题字体不覆写 |
| 文本框溢出 | 溢出预检给出可解释估算 + 字号阶梯，`--fix` 自动降档；阶梯到底仍溢出 → 移讲稿/拆页待办 |
| 图片路径缺失/读取失败 | 跳过落图并逐页记录"登记表与文件需人工核对"，不硬造 |
| 导出失败（缺 python-pptx） | 跳过导出，uncertainty 写明，演示稿源与校验报告照常交付 |
| 渲染环境无 PowerPoint | exit=2，提示平台 office-renderer，不伪造渲染记录 |
| 渲染件页数与 pptx 不一致 / 标题未出现在渲染文本（v6） | deck_render_check 逐页列出，exit=1；字体替换/丢页/页序错位信号如实记录，不掩盖 |
| 渲染 PDF 文本不可提取（整页位图） | 降级为页数核对 + 人工核对提示，报告注明降级 |
| pymupdf 不可用（v6 渲染核对） | 降级 pypdf 只核页数，标题比对跳过并如实注明 |
| 图号与正文引用对不上 | 校验器 ✘ 列出未登记图号（待确认），修完再交付 |

## 边界与失败处理
- 摄取读取图片清单（名称/尺寸/位置）供适配参考；起始稿原图片**不自动搬运**，改由 figures 登记表 + `--figures` 在导出时按容器等比重排落图（位图不放大），原稿图片搬运仍需人工确认；
- 重排只动结构（布局/要点长度/条数/讲稿占位），不代写内容；校验器只查讲稿有无、不查质量；
- 溢出估算为工程近似（字符宽度按当量、行距按 1.35），边界页（余量 <3mm）会提示"字号勿再加大"；最终以渲染 PNG 人工复核；
- 模板规范/文本稿 YAML 为子集实现（标准库无 yaml 模块），复杂嵌套压平；
- 真实模板模式的"继承"指版式与占位符继承；母版上的装饰图形与 Logo 随模板文件本身保留，本工具不修改母版；
- 属性级模式保留可用，适合没有真实模板文件、只有规范要求的场景。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例（由 `示例构建_模拟模板.py` 生成），仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
