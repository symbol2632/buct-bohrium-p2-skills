---
name: figure-text-fix-bilingual
description: 科研图文字修正与中英双语排版执行流程。读取 /input/case.json 与 task.md，把每个标签的「旧文字 → 正确文字、语言版本、位置、字号」解析成修改计划，按模板写提示词调用生图模型修图，再用脚本逐字核对文字/符号、语言版本、换行与旧文字残留，产出修正图稿 + label_check + result.json 到 /app/output。适用于错别字、科学符号或单位遗漏、长标签换行、中英双语版本排版；不自行翻译术语、不删减文字、不改非目标图形。触发词：图稿改字、标签修正、错字、单位上下标、双语图、长标签换行、文字遮挡。
---

# 科研图文字修正与中英双语排版 · 执行流程

本 Skill 指导 AI **实际生成**修正后的图稿（不是给建议），并交付：① 修正图、② 标签核对结果、③ `result.json`。全程分 7 步，每步有输入、输出和脚本；任何一步不通过都不得跳过。

## 0. 硬规则（任何步骤不得违反）

1. **文字逐字以案例为准**：只能写入 case.json / task.md 给出的正确文字或中英对照表；不翻译、不改写、不缩写、不补词；**不得为了缩短文字删掉科学限定语**。
2. **语言版本 = 案例要求**：输出只做案例要求的语言版本（zh / en / bilingual），**不要额外生成未要求的语言版本**。提示词是中文，不代表要把英文图改成中文；要求保持英文的标签必须保持英文。
3. **非目标不变**：除目标标签外，图形结构、颜色、线条、坐标轴、图例、箭头、其他文字、画布尺寸与比例一律保持不变。
4. **版面可读**：文字不得重叠、拥挤或遮挡关键图形；换行不得拆开英文单词、不得把标点放到行首。
5. **如实报告**：核对未通过、未做或无法做的项，在 label_check 与 result.json 中如实写明，不编造。
6. 运行约定：输入 `/input/case.json`、`/input/task.md`（以及同目录下的原图/素材）；工作目录 `/app/work`；结果目录 `/app/output`；本 Skill 脚本在 `/skills/weekly-skill/scripts/` 下，命令按此完整路径运行；参考预算 64 次模型请求 / 900 秒，单次生成最多重试 2 次。

## 1. 读案例 → `/app/work/case_plan.json`

**输入**：`/input/case.json`、`/input/task.md`、原图文件。
**动作**：
1. 运行 `python /skills/weekly-skill/scripts/case_parser.py /input/case.json --task-md /input/task.md --input-dir /input --out /app/work/case_plan.json`
   脚本是发现式解析：按常见键名找 case_id、语言版本、output_contract 必填字段、原图路径和标签修改项（支持列表形态和「旧文字→新文字」映射形态），每项都记录来源路径。
2. 通读终端输出与 case_plan.json 的 `unresolved`（待确认）列表，**逐条阅读原文补齐**：给标签补位置描述、确认语言版本、补全输出契约字段。原文没有的信息标「待确认」，不要猜。
3. 看一遍原图：确认每个标签的当前文字（与 `old_text` 是否一致）、所在位置、同层标签的字号与颜色；不一致的写进 case_plan.json 的 `edits[i].position.description`。

**输出**：`case_plan.json`，其中 `edits[]` 每项至少有 `label_id / old_text / new_text / position / font / language_override`。

## 2. 制定排版计划 → `/app/work/label_plan.json`

**输入**：case_plan.json。
**动作**：运行 `python /skills/weekly-skill/scripts/label_guard.py plan /app/work/case_plan.json --out /app/work/label_plan.json`
脚本对每个标签：估算文字宽度 → 在文本框宽度内换行（英文按词断行，中文按字断行）→ 行数超过上限时字号按 0.9 逐级缩小（不低于最小字号）→ 给出每行文字、字号、行高、对齐与颜色。
**换行与字号规则**（脚本已实现，手工调整时同样遵守）：
- 文本框宽度优先取案例 `bbox` 宽度，其次 `max_width / max_chars`，都没有时取原图同层标签的宽度；
- 行数上限取案例 `max_lines`，未给时默认 2 行；字号取案例 `font.size`，未给时与原图同层标签一致；缩小字号不低于 10 px（或案例给定最小值）；
- 双语标签默认「中文在上、英文在下」（案例另有要求时以案例为准），两种语言字号相同；
- 仍放不下：**不删字**，标记 OVERFLOW 并在 notes 中说明「需扩大文本框 / 允许更多行 → 待确认」。

**输出**：`label_plan.json`，每个标签的 `render.lines / font_px / line_height / align / color`；终端显示 FAIL / OVERFLOW 数量，不为 0 先处理（修计划或标待确认）再生成。

## 3. 调用生图模型修正图稿 → `/app/output/<案例要求的文件名>`

**输入**：原图 + label_plan.json。**工具**：运行环境提供的生图/修图模型（以 environment/resources.yaml 或工具列表为准，记录工具名）。优先使用**图像编辑 / 图生图**模式并传入原图；只有文生图时把原图作为参考图传入。

### 3.1 分批策略
- 目标标签 ≤ 6 个：一次生成，全部写进提示词；
- 目标标签 > 6 个：分批，每批 ≤ 6 个，**上一批的输出图作为下一批的输入图**，避免模型顾此失彼。

### 3.2 提示词模板（逐项填充后使用，不要省略【必须保持不变】段）

```
【任务】在所附原图基础上，只修改下列文字标签，输出一张与原图同尺寸、同构图、同风格的图片。
【语言要求】输出图稿的语言版本为「{zh|en|bilingual}」。{en：所有文字保持英文，图中不得出现中文；zh：所有文字保持中文；bilingual：只按清单给定的双语文字书写，其他标签保持原样，不要把其他标签翻译成另一种语言}
【修改清单】共 {n} 处，逐字照抄「」内的文字：
1. {label_id}｜位置：{position.description}｜把原文「{old_text}」改为「{new_text}」｜{行数} 行，写作「{第1行}」⏎「{第2行}」（{中文在上、英文在下 / 按案例}）｜字号 {font_px}px（与原图同层标签一致）｜颜色 {color}｜对齐 {align}｜文本框 {bbox 或 原位置}
2. …
【书写要求】逐字照抄，包括大小写、空格、标点、单位与上下标（如 ⁻¹、²、³、μm、°C、±、×）；不要翻译、缩写、改写或补充任何文字；不要新增标签、图例或注释。
【版面要求】文字完整位于原文本框内，行距均匀，不与其他文字、线条、图形重叠或遮挡。
【必须保持不变】除上述文字外，图中的所有图形、曲线、线条、节点、坐标轴、刻度、图例框与色块、箭头、颜色、字体风格、其他文字、画布尺寸与比例均与原图完全一致；不新增、不删除、不移动任何元素。
```

### 3.3 生成后立即做的三件事
1. 看输出图是否与原图同尺寸、同构图；明显跑偏（整图重绘、元素增删）→ 直接进入第 5 节重试，不做细节核对；
2. 把本轮提示词保存到 `/app/work/prompts/round-{k}.md`，便于追溯；
3. 输出图保存到 `/app/output/`，文件名按案例要求；案例未要求时用 `fixed_<原文件名>`（PNG）；若原图是 SVG，输出 SVG，并在案例要求 PNG 时按第 5.4 节转 PNG。

## 4. 核对 → `/app/output/label_check.json` + `.md`

**输入**：label_plan.json + 生成图。**动作**：
1. **逐字读图**：对每个目标标签，从生成图上读出文字，按行写入 `/app/work/readings.json`：
   `{"labels":[{"label_id":"legend-1","observed_text":"Coulombic Efficiency"}, …], "visual_checks":{…}}`
2. **非目标视觉对比**（与原图并排看，逐项填 true/false，看不清填 null，不要默认 true）：
   `canvas_size_same`（画布尺寸）、`non_target_text_same`（非目标文字逐个一致）、`graphics_count_same`（曲线/节点/箭头/图例项/面板数量一致）、`colors_same`（主色一致）、`no_overlap_or_occlusion`（无重叠遮挡）
3. 运行 `python /skills/weekly-skill/scripts/label_guard.py verify /app/work/label_plan.json /app/work/readings.json --out /app/output/label_check.json --md /app/output/label_check.md`
   脚本逐字比对（大小写、空格、上下标、全角半角），检查语言版本、旧文字残留与视觉项；**exit 0 才算通过**。

**符号核对清单**（读图时逐项看，最容易错的地方）：
- 上下标：⁻¹、²、³、₁、₂ 与括号写法（mAh g⁻¹ vs mAh g-1），以案例给定的写法为准；
- 希腊字母：μ 与 u、α/β/γ/δ/θ/λ；
- 单位与符号：°C（不是 ℃ 或 C）、±、×、– vs -、% 与空格；
- 大小写与空格：Coulombic efficiency / Coulombic Efficiency；中英文之间的空格；
- 中文错别字与英文拼写：逐字母核对，生图模型常漏字母。

## 5. 不通过时的处理（按顺序）

### 5.1 重试生图（最多 2 次）
- 单个标签错 → **只重生该标签**：以当前输出图为输入，提示词只列这 1 处修改；
- 多个标签错 → 回到原图，用同一模板重生整图（不要在错图上连续叠加多次修改）；
- 每轮都重新读图并跑 verify，记录 `round-{k}` 的通过数；选通过最多的一轮作为当前结果。

### 5.2 兜底 ①：原图是 SVG（或案例提供了可编辑源）→ 直接改字（最精确，非目标 100% 不变）
`python /skills/weekly-skill/scripts/fix_svg_text.py /app/work/label_plan.json /input/<原图>.svg /app/output/fixed_<原图>.svg --emit-readings /app/work/readings_svg.json`
按标签 id 或旧文字匹配 `<text>` 元素逐字替换，多行自动写成 tspan，其余字节原样保留。读出文字后仍需补 visual_checks 再跑 verify。

### 5.3 兜底 ②：原图是位图、标签有 bbox、且模型多次写错 → 脚本盖写
`python /skills/weekly-skill/scripts/overlay_text.py apply /app/work/label_plan.json /input/<原图>.png /app/output/fixed_<原图>.png`
用 Pillow 在原位盖写正确文字（底色取文本框外沿中位色，其余像素不动）；无 bbox 的标签跳过（仍用生图结果）。Pillow 不存在时退出码 3，改回 5.1 或在 result.json 中说明。

### 5.4 SVG → PNG（案例要求 PNG 预览时）
依次尝试：`cairosvg`、`rsvg-convert`、`inkscape`、`magick`；都不可用时用生图模型「按原样渲染」并在 notes 中说明渲染方式。

## 6. 写 result.json → `/app/output/result.json`

1. `python /skills/weekly-skill/scripts/write_result.py init /app/work/case_plan.json --out /app/work/result_values.json` → 按输出契约生成待填模板；
2. 逐字段填写（字段含义以 case.json 的 output_contract 为准），常用的有：输出图相对路径、语言版本、修改标签数、核对结果文件、非目标是否保持、方法与限制说明；
3. `python /skills/weekly-skill/scripts/write_result.py write /app/work/case_plan.json /app/work/result_values.json --output-dir /app/output --out /app/output/result.json`
   脚本检查必填字段非空、引用的文件存在；缺失 exit 1，**必须补齐或如实填写说明**，不要编造。

## 7. 交付前核对清单（全部满足才结束）

- [ ] `/app/output/` 有修正图（文件名、格式符合案例），与原图同尺寸
- [ ] 每个目标标签文字与正确文字逐字一致（label_check 中 PASS）
- [ ] 图稿语言版本与案例要求一致，没有多出的语言版本
- [ ] 无文字重叠 / 遮挡；长标签按计划换行、字号不低于下限
- [ ] 非目标图形、颜色、其他文字与原图一致（visual_checks 全 true）
- [ ] `label_check.json/.md` 已输出；`result.json` 含 case_id 与契约全部字段
- [ ] notes 写明使用的工具、重试次数、兜底方式与未完成项

## 附 A：产出文件清单

| 文件 | 位置 | 说明 |
|---|---|---|
| 修正图 | /app/output/ | 案例要求的格式与文件名 |
| label_check.json / .md | /app/output/ | 标签核对结果（逐标签期望/实得/结论 + 非目标保持） |
| result.json | /app/output/ | case_id + output_contract 全部字段 |
| case_plan.json、label_plan.json、readings.json、prompts/ | /app/work/ | 过程文件，便于追溯 |

## 附 B：脚本一览（纯标准库；overlay_text.py 需 Pillow）

| 脚本 | 作用 |
|---|---|
| `scripts/case_parser.py` | 解析 case.json/task.md → case_plan.json，列出待确认项 |
| `scripts/label_guard.py plan` | 换行与字号计划 → label_plan.json |
| `scripts/label_guard.py verify` | 逐字核对读出文字 + 语言 + 残留 + 视觉项 → label_check |
| `scripts/fix_svg_text.py` | 兜底①：SVG 直接改字 |
| `scripts/overlay_text.py` | 兜底②：位图原位盖写（含 demo 自测） |
| `scripts/write_result.py` | 按 output_contract 生成并校验 result.json |

## 附 C：限制

- 文字宽度按字符宽度经验值估算（CJK 1.0 em、拉丁 0.5–0.6 em），实际以读图核对为准；
- 位图经生图模型修改时，非目标区域可能有细微差异，必须用第 4 节视觉项如实记录；
- 执行者若无法查看图片，则无法完成逐字读图核对，需在 result.json 中如实说明；
- 竖排（rotate）标签只支持单行替换；案例要求多行时标「待确认」。
