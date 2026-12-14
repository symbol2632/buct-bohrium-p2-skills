---
name: deck-builder-editor
description: 学术 PPT 生成与编辑工具：把结构化大纲（JSON）或 "## 第N页" 文本稿生成为可编辑的演示稿源（Marp 兼容 Markdown，纯文本），再用命令做增删页、改标题/要点、调顺序等编辑并自动留版本记录与快照；新旧版本可做 git 式逐页 diff；可选转成真正可编辑的 .pptx。适合组会/答辩 PPT 从大纲到改稿的全流程，不产二进制进包。
---

# SKILL：演示稿生成与编辑器（学术 PPT · 生成 / 编辑 / 改稿对照）



## 触发场景
- 有了大纲或论文笔记，要先出一版能放映的 PPT 骨架，后面再慢慢改；
- 导师/合作者提了修改意见，要增删页、改标题、补要点、调页序，并留下"每一版改了什么"的记录；
- 改完要给导师一份"这版改了哪几页"的对照报告。

## 正式入口与流程
```
大纲 JSON ──deck_build.py──▶ slides.md（演示稿源，Marp 兼容 Markdown）
                                 │
            deck_edit.py ◀───────┘  每次编辑自动追加 版本记录.jsonl + 版本/vNNN.md 快照
   add-page / delete-page / set-title / add-bullet / remove-bullet / move-page / reorder / show / history
                                 │
            slide_diff_report.py ◀── 新旧两版 slides.md（或 "## 第N页" 文本稿）→ 逐页 diff 报告
                                 │
            deck_to_pptx.py（可选，需 python-pptx）──▶ 真正可编辑的 .pptx（文字为文本框）
```
1. **生成**：`python -X utf8 deck_build.py 示例输入/大纲-模拟.json --out slides.md --check`
   - 大纲 schema：`{title, meta:{presenter,date,theme}, pages:[{id, layout, title, bullets:[…], note}]}`；layout 取 `title / content / section / end`；
   - 已有 `## 第N页` 文本稿（PowerPoint 大纲视图复制）：`python -X utf8 deck_build.py --from-slides 旧版.md --title 标题 --out slides.md`；
   - `--check` 写出后回读，核对标题/要点/讲稿一致。
2. **编辑**（页码从 1 起，按文件顺序）：
   - `python -X utf8 deck_edit.py slides.md add-page end "Q&A 备用页" --note "…" 要点一 要点二`
   - `python -X utf8 deck_edit.py slides.md set-title 3 "新标题"`
   - `python -X utf8 deck_edit.py slides.md add-bullet 3 "升温速率 5 度每分钟" --at 3`
   - `python -X utf8 deck_edit.py slides.md remove-bullet 2 3`
   - `python -X utf8 deck_edit.py slides.md delete-page 5` / `move-page 7 6` / `reorder 1,3,2,4`
   - `--message "按导师意见…"` 写进版本记录；`show` 看当前结构，`history` 看版本列表。
   - 版本记录：`版本记录.jsonl` 每行一个版本（序号、时间、命令、参数、变更摘要、页数前后、内容哈希）；`版本/v000.md` 为首次编辑前的原件，之后每个版本一份完整快照，可直接回滚（复制回来即可）。
3. **改稿对照**：`python -X utf8 slide_diff_report.py 旧版.md 新版.md > 改稿报告.txt`
   - 两版可以是演示稿源，也可以是 `## 第N页` 文本稿（自动识别）；演示稿源按页序编号，标题 + 要点参与比对，讲稿不参与。
4. **转成 .pptx（可选）**：`python -X utf8 deck_to_pptx.py slides.md --out slides.pptx`（需 `pip install python-pptx`）
   - 产出 16:9，标题/要点为可编辑文本框，讲稿写入备注栏；脚本回读核对"文本框数/图片数"。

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
---
```
- 用 `---` 分页，`# ` 是标题，`- ` 是要点，`<!-- … -->` 是讲稿（Marp 会把它放进演讲者备注）。
- 渲染/转换路径：**Marp CLI**（`marp slides.md --pdf / --pptx / --html`，本机未安装，未实跑；注意其 `--pptx` 导出为图片型幻灯片，文字不可在 PowerPoint 内编辑）；**pandoc**（`pandoc slides.md -o slides.pptx`，本机未安装，未实跑）；需要真正可编辑的文字型 pptx 用本包的 `deck_to_pptx.py`（已实跑）。按比赛要求，转换产物不放进提交包。

## 输出格式
- `slides.md` 演示稿源、`版本记录.jsonl`、`版本/vNNN.md`、改稿报告 txt，均为纯文本；不产 .pptx 进包。

## 边界与失败处理
- 大纲缺 title / layout 不在四类之内 / bullets 非字符串数组：报错并列出所有问题，不写文件；
- 页码越界、reorder 不是 1..N 的排列、空标题/空要点：报错，不写文件（编辑前先校验，文件不会被改一半）；
- 文本稿缺 `## 第N页` 结构或页码重复：报错并指出行号；两版页码完全不相交：仍输出全删/全增报告；
- 页序调整在 diff 中显示为"修改 + 新增/删除"（diff 按页码对齐，不跟踪页面身份）；只比标题与要点，配色/版式/图片不在范围；
- 演示稿源里以 `# ` 开头但不是首个标题的行按要点处理；讲稿里的 `-->` 会提前结束注释，写入前请避免。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
