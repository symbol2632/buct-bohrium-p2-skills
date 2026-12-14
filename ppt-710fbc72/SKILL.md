---
name: deck-template-adapter
description: 学术 PPT 模板与格式适配工具：把课题组/期刊汇报模板写成"模板规范"YAML（每类页面的标题长度、要点条数/字数、讲稿要求、首末页布局，以及配色、字体、页边距、页面尺寸），先按模板把已有文本稿重排成演示稿源（修正布局、压缩长要点、拆页、补占位），输出重排前后逐页对照，再用同一份规范对结果逐页校验自检。收稿不再人工挑错，也不用来回打回重改。
---

# SKILL：模板适配器（学术 PPT · 按模板重排 + 规范校验）



## 触发场景
- 组里统一了汇报模板（每页不超过 6 条要点、必须有讲稿、固定配色字体页边距），手上有一份没按模板写的稿子，要一键套模板出稿；
- 学术会议投稿对页面结构有硬性要求（首页必须封面、末页必须致谢/Q&A），交稿前要自查；
- 收稿时要批量挑出不符合模板的页面并给可执行的修复建议。

## 正式入口与流程
```
模板规范.yaml（layouts + rules + style）
        │
        ├─▶ deck_relayout.py 模板规范.yaml 文本稿.yaml --out-dir 输出目录 --check
        │       ├─ 重排前/slides.md        原稿直接转成演示稿源（无模板样式，对照用）
        │       ├─ 重排后/slides.md        按模板重排的演示稿源（Marp 兼容 Markdown，样式=模板的字体/配色/边距/尺寸）
        │       ├─ 重排后/文本稿.yaml      重排后的页面内容（校验器输入格式）
        │       ├─ 重排对照.md             逐页"前 → 后"对照 + 页面几何 + 人工待办
        │       └─ 重排后/校验报告.txt     （--check）调用 deck_template_adapter.py 自检
        │
        └─▶ deck_template_adapter.py 模板规范.yaml 文本稿.yaml      （原校验功能，单独可用）
```
1. **写模板规范**（YAML 子集，`layouts` 每类布局的 `title_max / bullets_max / bullet_max / note_required`，`rules` 的 `first_layout / last_layout / default_layout`，`style` 的页面尺寸、页边距、字体字号、配色）；
2. **重排**：`python -X utf8 deck_relayout.py 示例输入/模板规范-模拟.yaml 示例输入/文本稿-待重排-模拟.yaml --out-dir 示例输出-模拟 --check`
   - 布局不在模板中 → 用 `default_layout`；首页/末页按 `rules` 强制；
   - 单条要点超 `bullet_max` → 保留前半句作要点（优先在标点处断，断不开则截断加"…"），全文移入讲稿；
   - 要点条数超 `bullets_max` → 拆成续页，标题加"（续n）"；
   - `note_required` 而原稿无讲稿 → 放占位「（待补讲稿）」并列入人工待办，**不编造讲稿**；
   - 标题超 `title_max` → 默认只列待办；`--fix-titles` 时截断为上限字数（含省略号）；
   - 正文页要点 ≥5 条或含 ≥20 字要点时字号减 2–4pt（最低 14pt），通过 `_class` 与 `style:` 实现；
   - `--check` 用原校验脚本对 `重排后/文本稿.yaml` 自检，报告写入 `重排后/校验报告.txt`。
3. **单独校验**（原功能）：`python -X utf8 deck_template_adapter.py 模板规范.yaml 文本稿.yaml` → 逐页 PASS/违规 + 可执行修复建议 + 首末页全局校验 + 汇总。

## 输入格式（本工具支持的 YAML 子集）
- 模板规范：`layouts:` 列表 + `rules:` 映射 + `style:` 映射（`slide.width/height` mm、`margins.top/right/bottom/left` mm、`fonts.title/body/title_size/body_size`、`colors.background/title/body/accent`，颜色值需加引号如 `"#1F3864"`）；没有 `style` 时用内置默认值（338×190 mm，边距 16/20/16/20，22pt/32pt，黑白灰）；
- 文本稿：`pages:` 列表（每页 `id / layout / title / bullets`（方括号列表）/ `note`）；要点中不要出现英文逗号（会被列表解析拆开），用中文逗号。

## 输出格式
- 演示稿源为 Marp 兼容 Markdown（`---` 分页，`<!-- _class: 布局 -->` 指定布局，frontmatter `style:` 内嵌由模板生成的 CSS），可用 Marp CLI 渲染（`marp slides.md --pdf`，本机未安装，未实跑）；对照报告与校验报告为纯文本/Markdown。不产 .pptx。

## 边界与失败处理
- 页面引用了模板中不存在的 layout：校验器报错并列出可用布局；重排器改用 `default_layout` 并在对照中注明；
- 模板规范缺少 first_layout/last_layout：跳过全局校验并提示；缺少 `style`：用默认样式并在对照里如实写出；
- 重排只动结构（布局/要点长度/条数/讲稿占位），不代写内容：缺讲稿、续页过渡、超长标题都列入「人工待办」，由作者补；
- YAML 为子集实现（标准库无 yaml 模块），复杂嵌套请用方括号列表压平；
- 校验器只查"讲稿是否存在"，不查质量；重排后的占位讲稿会通过校验，所以必须同时看「人工待办」。

## 平台运行时约定（Harbor）

- 正式测试时先读平台给定的输入（如 `/input/case.json` 与 `task.md`，以案例实际文件为准），不要假设输入内容；实际文件是事实依据，不依据标签补造数据。
- 工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`，并按案例 output_contract 写 `result.json`（含 case_id 与全部必需字段）。
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 的脚本/流程生成结果。
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
