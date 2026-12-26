---
name: deck-builder-editor
description: 学术 PPT 生成与编辑工具：把结构化大纲（JSON）或 "## 第N页" 文本稿生成为可编辑的演示稿源（Marp 兼容 Markdown，纯文本），每页可挂论文图/表/章节级证据定位；再用命令做增删页、改标题/要点、调顺序等编辑并自动留版本记录与快照；新旧版本可做 git 式逐页 diff；逐页数字/图号与论文原文溯源核对（防按印象取整）；一键汇总 result.json（含 case_id、证据映射、数字核对、渲染与版本记录、不确定性）；可选转成真正可编辑的 .pptx（独立 16:9，或 --pptx-template 写入真实模板继承母版样式）。适合组会/答辩 PPT 从大纲到改稿的全流程，不产二进制进包。
---

# SKILL：演示稿生成与编辑器（学术 PPT · 生成 / 编辑 / 改稿对照 · v6）

脚本与本文件同目录（Harbor 下为 `/skills/weekly-skill/`）；下文命令在包根目录执行，或写脚本的实际路径。

## 触发场景
- 有了大纲或论文笔记，要先出一版能放映的 PPT 骨架，后面再慢慢改；
- 导师/合作者提了修改意见，要增删页、改标题、补要点、调页序，并留下"每一版改了什么"的记录；
- 改完要给导师一份"这版改了哪几页"的对照报告；
- 正式案例要求每页内容能回溯到论文的图/表/章节，并按平台契约交付 result.json。

## 正式入口与流程
```
大纲 JSON ──deck_build.py──▶ slides.md（演示稿源，Marp 兼容 Markdown）
                                 │
            deck_edit.py ◀───────┘  每次编辑自动追加 版本记录.md + 版本/vNNN.md 快照
   add-page / delete-page / set-title / add-bullet / remove-bullet / move-page / reorder / show / history
                                 │
            slide_diff_report.py ◀── 新旧两版 slides.md（或 "## 第N页" 文本稿）→ 逐页 diff 报告
                                 │
            deck_verify.py ◀────── slides.md + 论文源文本 → 逐页数字/图号溯源核对（防"按印象取整"）
                                 │
            deck_result.py ──▶ result.json（case_id + 主结果 + 页级证据映射 + 数字溯源核对 + 渲染/版本记录 + 不确定性）
                                 │
            deck_to_pptx.py（可选，需 python-pptx）──▶ 真正可编辑的 .pptx
              （独立新建 16:9 模式，或 --pptx-template 写入真实模板、继承母版样式）
```
1. **生成**：`python -X utf8 deck_build.py 示例输入/大纲-模拟.json --out slides.md --check`
   - 大纲 schema：`{title, meta:{presenter,date,theme}, pages:[{id, layout, title, bullets:[…], note, evidence}]}`；
     layout 取 `title / content / section / end`；`evidence` 是本页对应的论文定位（图/表/章节/数据），缺省时生成后标 ⚠ 无证据；
   - 已有 `## 第N页` 文本稿（PowerPoint 大纲视图复制）：`python -X utf8 deck_build.py --from-slides 旧版.md --title 标题 --out slides.md`；
   - `--check` 写出后回读，核对标题/要点/讲稿一致。
2. **编辑**（页码从 1 起，按文件顺序）：
   - `python -X utf8 deck_edit.py slides.md add-page end "Q&A 备用页" --note "…" 要点一 要点二`
   - `python -X utf8 deck_edit.py slides.md set-title 3 "新标题"`
   - `python -X utf8 deck_edit.py slides.md add-bullet 3 "升温速率 5 度每分钟" --at 3`
   - `python -X utf8 deck_edit.py slides.md remove-bullet 2 3`
   - `python -X utf8 deck_edit.py slides.md delete-page 5` / `move-page 7 6` / `reorder 1,3,2,4`
   - `--message "按导师意见…"` 写进版本记录；`show` 看当前结构（含每页证据），`history` 看版本列表。
   - 版本记录：`版本记录.md` 每行一个版本（`- v序号 | 时间 | 命令 | 页数前→后 | 内容哈希 | 变更摘要 | 说明`，Markdown 纯文本、人和程序都能直接读）；
     `版本/v000.md` 为首次编辑前的原件，之后每个版本一份完整快照，可直接回滚（复制回来即可）。
3. **改稿对照**：`python -X utf8 slide_diff_report.py 旧版.md 新版.md > 改稿报告.txt`
   - 两版可以是演示稿源，也可以是 `## 第N页` 文本稿（自动识别）；演示稿源按页序编号，标题 + 要点参与比对，讲稿不参与。
4. **页级证据映射**：演示稿源每页可写 `<!-- 证据: 论文图3 / 第4章 4.2节 -->`（生成时由大纲 `evidence` 字段自动写入）；
   `deck_result.py` 汇总为逐页 evidence_mapping，缺证据的页自动标"待确认"并把 status 降为 partial。
5. **数字溯源核对（防"按印象取整/抄错数字"）**：
   `python -X utf8 deck_verify.py slides.md 论文源文本.txt --out 数字核对报告.txt [--json 数字核对.json]`
   - 先用 pdf-text-tool 等提取论文正文存成 txt，再逐页核对页面里的数字与 图N/表N/Fig.N 引用；
   - 全半角/千分位自动归一；页面数字在源文找不到 → ✘ 源文未找到；页面写 183 而源文是 182.6 → ⚠ 疑似四舍五入；
     源文 15.23 页面写 15 → ⚠ 疑似取整；页面引用的图号表号源文中不存在 → ✘；
   - exit 0 无硬伤；exit 1 有 ✘（此时必须逐条回源改正，不许带着硬伤交付）。
6. **汇总 result.json（平台契约）**：
   `python -X utf8 deck_result.py --case-id <案例ID> --deck slides.md --out result.json [--pptx slides.pptx] --preview-status rendered --source "论文标题" [--verify 数字核对报告.json]`
   - 字段：`case_id`、`status`（complete/partial，自动判定）、`main_result`（页数/要点/讲稿统计/内容哈希）、
     `evidence_mapping`（逐页证据定位）、`number_check`（数字溯源核对结论，未运行时如实标注）、`render_and_versions`（pptx、预览状态、版本记录、快照目录）、
     `sources`、`uncertainty`（缺口如实列出）、`change_log`（版本记录摘要）。
   - `--verify` 接 deck_verify.py 的 JSON：核对有硬伤（✘）时 status 降为 partial 并写 uncertainty。
7. **转成 .pptx（可选）**：`python -X utf8 deck_to_pptx.py slides.md --out slides.pptx`（需 `pip install python-pptx`）
   - 独立模式：16:9，标题/要点为可编辑文本框，讲稿写入备注栏；脚本回读核对页数，并确认成品不含图片。
   - **模板模式**（案例要求"既定母版下成稿"时必须用）：`python -X utf8 deck_to_pptx.py slides.md --out slides.pptx --pptx-template 模板.pptx`
     —— 页面按占位符类型写入真实模板（封面页→首个含标题占位符的版式，封面的要点写入副标题占位符；其余页→首个同时含标题与正文占位符的版式），继承母版字体/配色/页脚，**不修改任何母版与版式**，模板文件里原有的内容页被移除（成品页数 = 演示稿源页数），讲稿进备注；
     生成后逐页回读：版式继承序列、标题填充、要点写入、备注覆盖、整册正文页标题框几何一致性；核对不一致 exit 1。

## 演示稿源格式（Marp 兼容，纯文本）
```markdown
---
marp: true
theme: default
paginate: true
---
<!-- _class: content -->
# 页面标题
- 要点一
- 要点二
<!-- 讲稿备注 -->
<!-- 证据: 论文图3 / 第2章 2.1 节 -->
---
```
- 用 `---` 分页，`# ` 是标题，`- ` 是要点，`<!-- … -->` 是讲稿（Marp 会把它放进演讲者备注）；
  以 `证据:` 开头的注释是页级证据定位，不进讲稿。
- 渲染/转换路径：**Marp CLI**（`marp slides.md --pdf / --pptx / --html`，注意其 `--pptx` 导出为图片型幻灯片，文字不可在 PowerPoint 内编辑）；**pandoc**（`pandoc slides.md -o slides.pptx`）；
  需要真正可编辑的文字型 pptx 用本包的 `deck_to_pptx.py`。Skill 资源包只收文本文件；正式运行时在 `/app/output` 生成的 .pptx 与 PDF/PNG 预览是交付物，应一并保留。

## 输出格式
- `slides.md` 演示稿源、`版本记录.md`、`版本/vNNN.md`、改稿报告 txt、`result.json`，均为纯文本；运行时另产出 .pptx 与渲染预览（二进制，只放 `/app/output`，不进 Skill 资源包）。

## 正式案例强执行流程（Harbor 运行时）
按顺序执行，每一步都要实际运行、留痕，不许跳步：
1. **读输入**：读 `/input/case.json` 与 `task.md`（以案例实际文件为准），确认论文/材料、页数上限、受众、模板要求；用平台工具（pdf-text-tool 等）提取正文与图表标注，不要凭标签猜内容。
2. **提主线**：从正文划出问题、方法、关键结果、限制，列出每个结果对应的图/表/数据位置（这决定每页 evidence）。
3. **建页**：写大纲 JSON（每页含 title/bullets/note/evidence），`deck_build.py --check` 生成并回读；核对页数不超上限、每页一个主张。
4. **编辑迭代**：按案例指令用 `deck_edit.py` 逐条执行，每步留版本记录与快照；改动来源写进 `--message`。
5. **逐页核对**：`slide_diff_report.py` 对照改前改后；`deck_verify.py` 逐页核对数字/单位/图号与论文正文一致（与原文比对，不按印象取整；有 ✘ 必须改到 0 处再交付）。
6. **产出与渲染**：案例给了模板 pptx 则 `deck_to_pptx.py --pptx-template` 在既定母版下成稿（改一页不改坏母版）；没给模板可用独立 16:9 模式。用平台 office-renderer 渲染 PDF/PNG 预览，检查塌版/字体替换/裁切，预览状态如实填 `--preview-status`。
7. **交付**：最终产物放 `/app/output`，`deck_result.py` 写 `result.json`（含 case_id 与全部契约字段）。字段名与必填项以 case.json 的 `output_contract` 为准：脚本已给出的字段保留，脚本未覆盖的契约字段按实际产物补齐。文件类字段只引用 `/app/output` 中本次实际生成的文件，未生成的产物不引用；缺口写进 uncertainty，部分完成也交付，不编造分数或数据。

**异常处置**：
| 情况 | 处置 |
|---|---|
| 论文缺图 / 图为位图无法取数 | 该页 evidence 标"位图，无法重取数据，仅引用原图"；不凭空生成曲线 |
| 案例给出带内容页的起始稿（要求在其基础上改编） | 起始稿是内容依据：读出各页标题、要点与讲稿写入大纲或演示稿源，再按指令编辑。起始稿为 .pptx 时用 python-pptx 逐页读出（见下方代码），`evidence` 仍回论文补；`--pptx-template` 只用模板文件，起始稿即使被当作模板传入，其原有内容页也不会进入成品 |
| 页数超上限 | 合并支撑页（方法页、次要结果），在版本记录 `--message` 里写明合并原因 |
| 数字核对报 ✘ | 该数字回源改正或删除，不按印象取整；改正后重跑 deck_verify.py 至 0 处硬伤 |
| 数字核对报 ⚠ 取整 | 补全小数或改写为"约 183 mAh/g"并在讲稿注明是约数 |
| python-pptx 不可用 | 跳过 pptx，result.json 的 uncertainty 写明，演示稿源照常交付 |
| 渲染预览不可用 | `--preview-status not-rendered`，uncertainty 写明未做渲染检查 |
| 模板版式里找不到标题/正文占位符 | 该页跳过填充（不硬造文本框破坏版式）；`deck_to_pptx.py` 回读核对不一致并 exit 1，输出中"标题填充 x/y 页；要点写入 x/y 页"给出未填充的页数。把未填充页写进 uncertainty，或改用独立 16:9 模式 |
| 模板文件损坏 / 不是 pptx | 报错退出；退回独立 16:9 模式并在 uncertainty 写明"未在既定母版下成稿" |
| 运行中途失败 | 版本快照保证回到上一版；失败步骤如实写进 uncertainty |

读取 .pptx 起始稿的标题、要点与讲稿（需 python-pptx；按输出写大纲 JSON 的 `title`/`bullets`/`note`）：
```python
from pptx import Presentation
prs = Presentation("/input/起始稿.pptx")
for n, s in enumerate(prs.slides, 1):
    title = s.shapes.title.text if s.shapes.title is not None else ""
    body = [p.text for p in s.placeholders if p.placeholder_format.idx != 0 and p.has_text_frame and p.text.strip()]
    note = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""
    print(n, title, body, note)
```

## 边界与失败处理
- 大纲顶层不是 JSON 对象：报错；缺 pages / 缺 title / layout 不在四类之内 / bullets 非字符串数组 / evidence 非字符串：报错并列出所有问题，不写文件；
- 页码越界、reorder 不是 1..N 的排列、set-title 与 add-page 的空标题、add-bullet 的空要点：报错，不写文件（编辑前先校验，文件不会被改一半）；
- 文本稿缺 `## 第N页` 结构：报错；页码重复：`slide_diff_report.py` 报错并指出行号，`deck_build.py --from-slides` 按出现顺序导入、不检查页码重复；两版页码完全不相交：仍输出全删/全增报告；
- 带 UTF-8 BOM 的演示稿源、`## 第N页` 文本稿与大纲 JSON 可正常读入；
- 页序调整在 diff 中显示为"修改 + 新增/删除"（diff 按页码对齐，不跟踪页面身份）；只比标题与要点，配色/版式/图片不在范围；
- 演示稿源里以 `# ` 开头但不是首个标题的行按要点处理；讲稿里的 `-->` 会提前结束注释，写入前请避免；
- 新增页（add-page）不带证据，需要补 `<!-- 证据: … -->` 或在 result.json 里接受"待确认"标记；
- 脚本只写文字与备注，不插入图片、不处理版式配色；案例要求在页面放论文原图时，需用平台工具另行插入，并在 result.json 的 uncertainty 中写明哪些页未插图；
- 不适用：论文精读与文献综述、科研绘图的数据可视化算法本身、学术文字润色。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
