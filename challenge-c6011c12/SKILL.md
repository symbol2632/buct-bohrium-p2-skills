---
name: series-figure-style-unifier
description: 科研系列图素材与风格统一执行流程。读取 /input/case.json 与 task.md，把图稿列表、对象→素材对应、对象数量、布局方向和参考样式整理成可执行的 style_config.json，逐图调用生图模型（或对 SVG 确定性套用）统一配色、字体、线宽、画布与对象画法，新增/替换图沿用同一配置，再用脚本核对对象数量、颜色、字体、布局方向和原有文字，产出统一后的系列图（SVG + PNG 预览）、素材对应关系、样式配置、核对报告与 result.json。不创造科学内容。触发词：系列图统一、风格统一、配色统一、图标/素材复用、新增图保持一致、多图画风统一。
---

# 科研系列图素材与风格统一 · 执行流程

本 Skill 指导 AI **实际生成**统一后的系列图稿，并交付：① 每张图的图稿（案例要求时为可编辑 SVG + PNG 预览）、② 可复用的素材对应关系与样式配置、③ 核对报告、④ `result.json`。全程分 7 步，每步有输入、输出和脚本。

## 0. 硬规则（任何步骤不得违反）

1. **内容不变**：每张图的标题、节点/对象数量与顺序、节点文字、箭头方向、注释必须与原图（或案例说明）一致；不创造科学内容，不改写、翻译或删除文字。
2. **对象与素材用对**：案例指定的对象、数量、素材对应关系必须逐项落实；图标只是辅助，不得替代节点文字；不使用案例未提供的素材。
3. **规则唯一来源是 style_config.json**：配色、字体、线宽、画布、布局方向、对象画法全部从案例的参考样式抽取并固化到配置；所有图（含新增/替换图）只按这份配置生成与核对，色板外颜色一律视为违规。
4. **布局方向与节点数保持**：统一风格不改布局方向、不增减节点；新增/替换图按案例指定的方向与节点数绘制。
5. **如实报告**：核对未通过的图、未能生成的 PNG 预览、无法确定的样式项，在核对报告与 result.json 中如实写明。

运行约定：输入 `/input/case.json`、`/input/task.md`（及同目录图稿、素材）；工作目录 `/app/work`；结果目录 `/app/output`；本 Skill 脚本在 `/skills/weekly-skill/scripts/` 下，命令按此完整路径运行；参考预算 64 次模型请求 / 900 秒，每张图最多重试 2 次。

## 1. 读案例 → `/app/work/case_plan.json`

**输入**：case.json、task.md、图稿与素材文件。
**动作**：
1. `python /skills/weekly-skill/scripts/case_parser.py /input/case.json --task-md /input/task.md --input-dir /input --out /app/work/case_plan.json`
   脚本按常见键名找出：case_id、输出契约字段、图稿列表（路径 / 角色 keep·unify·add·replace / 对象数量 / 布局方向 / 需保留内容）、素材对应、参考样式、交付格式；每项记录来源路径。
2. 逐条处理 `unresolved`（待确认）：阅读原文与原图，补齐角色、对象数量（从原图数出来）、布局方向、参考样式；原文没有的标「待确认」，不要猜。
3. 打开每张原图看一遍：确认对象类型、数量、文字；参考图（案例指定或默认第一张合规图）用来确认字体、线宽、配色。

**输出**：case_plan.json（`figures[]`、`assets[]`、`style_reference`、`deliverables`）。

## 2. 固化样式配置 → `/app/output/style_config.json` + `/app/output/asset_mapping.json`

**输入**：case_plan.json。**动作**：
1. `python /skills/weekly-skill/scripts/series_style.py init /app/work/case_plan.json --out /app/output/style_config.json`
   生成配置骨架：`canvas`（画布与背景）、`palette`（对象→颜色）、`font`（字体族、标题/节点/注释字号）、`line`（线宽、颜色、箭头）、`layout`（方向、节点形状、圆角）、`objects`（每类对象的颜色、文字颜色、素材、用法）、`figures`（每张图的角色、对象数量、方向、需保留文字）、`assets`（素材目录与注入开关：`embed` 是否由 apply 注入图标、`size_px` 图标边长、`required` 缺图标是否算 FAIL——案例明确"必须使用素材"时改 true，写"可选"时保持 false）；同时写出 asset_mapping.json。脚本会自动读取每张原图的文字写进 `figures[i].labels`。
2. 填写终端列出的「待确认」项（看参考图确定字体族、字号、线宽、画布、方向；看原图数出对象数量）。填完后删除 `_todo` 字段。
3. 自检配置：每个案例里出现的对象都要在 `objects` 中有颜色；`font.family` 必须是具体字体族（不能只写字号）；`layout.orientation` 必须与案例一致。

**输出**：style_config.json、asset_mapping.json —— 这就是「可继续复用的素材对应关系和样式配置」。

## 3. 逐图生成统一图稿 → `/app/output/figures/unified_<figure_id>.svg`（+ PNG 预览）

按每张图的角色选择路径，**所有路径都以 style_config.json 为唯一依据**：

| 角色 | 做法 |
|---|---|
| keep | 不改内容；跑 check 确认已符合配置，不符合也只统一样式（同 unify） |
| unify（原图是 SVG） | **优先** `python /skills/weekly-skill/scripts/series_style.py apply /app/output/style_config.json /input/<原图>.svg /app/output/figures/unified_<id>.svg`：确定性上色、统一字体字号线宽圆角画布、**并把配置的素材图标注入对应对象组**（嵌套 `<svg data-asset>`，颜色经 currentColor 跟随对象色；素材目录不对时加 `--assets-dir /input`），内容原样保留 |
| unify（原图是位图） | 用下方模板 A 调用生图模型（原图作参考），输出保存到 `/app/output/figures/unified_<id>.png`，案例要 SVG 时再让模型按同一提示词输出 SVG 版本并 apply |
| add / replace | 布局方向与案例不一致时**优先用确定性变换** `python /skills/weekly-skill/scripts/series_style.py reorient <原图>.svg <中间稿>.svg --from top-to-bottom --to left-to-right`（坐标互换+画布互换+背景 rect 互换+右缘文字改 end 锚，文字保持水平；含 rotate/skew 或非垂直方向对时明确拒绝）；然后按模板 B 调整内容（或直接用中间稿），再用 `apply` 套用样式 \|

### 3.1 提示词模板 A —— 统一已有图（图生图 / 局部编辑）

```
【任务】把所附图稿改成与参考系列一致的版本；保留全部科学内容与布局，只统一视觉样式。
【画布】宽 {W} × 高 {H} px，背景 {background}，布局方向：{从左到右 / 从上到下}。
【对象与画法】（从 style_config.objects 逐项复制）
- 「{对象}」：{圆角矩形/圆形/…，圆角 {rx}}，填充 {color}，描边 {line.color} {stroke_px}px，{label_color} 节点文字 {label_px}px{；可选素材 {asset}（置于节点左上角，不替代文字）}
【字体】{family}；标题 {title_px}px（{text_color}），节点文字 {label_px}px，注释 {note_px}px。
【线条】{line.color}，{stroke_px}px，箭头为实心三角。
【必须保留】标题、节点数量与顺序、每个节点的文字（逐字）、箭头方向、注释文字；不新增、不删除、不改任何文字。
【输出】与原图同构图的一张图片。
```

### 3.2 提示词模板 B —— 新增 / 替换图（按系列样式新画）

```
【任务】按下面的系列样式绘制一张新的科研示意图，输出可编辑 SVG，并给出 PNG 预览。
【画布】宽 {W} × 高 {H} px，背景 {background}，布局方向：{orientation}。
【字体】{family}；标题 {title_px}px（{text_color}），节点文字 {label_px}px（{label_color}），注释 {note_px}px。
【线条】{line.color}，{stroke_px}px，箭头为实心三角。
【对象与画法】（同模板 A）
【内容】标题「{标题}」；{n} 个节点按方向排列、箭头连接，依次为「{节点1}」→「{节点2}」→ …；注释「{注释}」。
【要求】只用上表中的对象与颜色，不得出现色板外的颜色；不要添加案例没有的节点或文字；文字逐字照抄；SVG 中每个节点用 <g data-object="对象名"> 包裹，便于脚本核对。
```

### 3.3 生成后立即做的事
1. 保存本轮提示词到 `/app/work/prompts/<figure_id>-round-{k}.md`；
2. 看输出图：画布、方向、节点数是否对；明显跑偏 → 回到第 5 节重试，不做细节核对；
3. 输出文件按 `/app/output/figures/unified_<figure_id>.svg`（或 .png）命名，案例另有要求时以案例为准。

## 4. 核对 → `/app/output/style_check.json` + `.md`

**动作**：
1. `python /skills/weekly-skill/scripts/series_style.py check /app/output/style_config.json /app/output/figures/unified_*.svg --out /app/output/style_check.json --md /app/output/style_check.md`
   脚本逐图核对：画布尺寸、对象填充色是否等于配置、线宽、**圆角 rx**、对象数量是否等于案例、布局方向、字体族与字号、原图文字是否全部保留、是否出现色板外颜色，以及**素材落实**（配置了素材的对象缺图标 → `assets.required=true` 时 FAIL，否则提示 △；素材出现在未配置素材的对象上 → FAIL；对象组只有图标没有文字 → FAIL，素材不得替代节点文字）。**exit 0 才算通过**。素材几何 / 颜色 / 圆角核对均跳过图标内部（`data-asset` 子树），只核对节点本体。
2. 位图输出无法被脚本解析时，逐项目视核对并把结果写进 `style_check.md`（每项写 ✓ / ✗ / 看不清）：
   - [ ] 对象类型与数量 = 案例（逐个数）
   - [ ] 每个节点文字与原图逐字一致，没有多出或缺失的文字
   - [ ] 布局方向与系列一致
   - [ ] 颜色只出自色板，同类对象颜色相同
   - [ ] 字体族、字号与参考图一致
   - [ ] 线宽、箭头样式一致
   - [ ] 素材用对（案例指定了素材时，图标出现在指定对象上且不遮字）
   - [ ] 画布尺寸一致

## 5. 不通过时的处理（按顺序）

1. SVG 图：直接重新 `apply`（样式问题都能被确定性修正）；对象数量 / 文字 / 方向错误 → 修内容后重新 apply；
2. 位图图或新增图：用同一提示词重试，最多 2 次，每轮重新 check；
3. 仍不通过：保留最接近配置的一轮，在 style_check.md 与 result.json 中如实列出未通过项。

## 6. PNG 预览与 result.json

1. PNG 预览（案例要求时）：`python /skills/weekly-skill/scripts/series_style.py png /app/output/figures/unified_<id>.svg /app/output/figures/unified_<id>.png`，脚本依次尝试 cairosvg / rsvg-convert / inkscape / magick；都不可用时用生图模型「按 SVG 原样渲染」或在 result.json 中说明未生成；
2. `python /skills/weekly-skill/scripts/write_result.py init /app/work/case_plan.json --out /app/work/result_values.json`，按输出契约填写（常见字段：每张图的 SVG / PNG 相对路径、样式配置文件、素材对应关系文件、核对报告、方法与限制）；
3. `python /skills/weekly-skill/scripts/write_result.py write /app/work/case_plan.json /app/work/result_values.json --output-dir /app/output --out /app/output/result.json`，必填字段齐全才通过。

## 7. 交付前核对清单（全部满足才结束）

- [ ] 每张图都有统一后的图稿文件（SVG + PNG 预览，按案例要求），画布一致
- [ ] 对象类型、数量、文字与案例一致（style_check 中数量与文字项全部通过）
- [ ] 颜色只出自色板；字体族 / 字号 / 线宽与配置一致；布局方向一致
- [ ] 新增 / 替换图按同一配置生成并通过 check
- [ ] style_config.json、asset_mapping.json、style_check.json/.md 已输出；result.json 含 case_id 与契约全部字段
- [ ] notes 写明使用的工具、重试次数、未完成项（如未生成的 PNG）

## 附 A：产出文件清单

| 文件 | 位置 | 说明 |
|---|---|---|
| unified_<figure_id>.svg / .png | /app/output/figures/ | 统一后的系列图（可编辑 SVG + PNG 预览） |
| style_config.json | /app/output/ | 可复用的样式配置（画布、色板、字体、线宽、布局、对象画法） |
| asset_mapping.json | /app/output/ | 对象 → 素材对应关系 |
| style_check.json / .md | /app/output/ | 一致性核对报告 |
| result.json | /app/output/ | case_id + output_contract 全部字段 |
| case_plan.json、prompts/ | /app/work/ | 过程文件 |

## 附 B：脚本一览（纯标准库；png 子命令依赖外部转换器）

| 脚本 | 作用 |
|---|---|
| `scripts/case_parser.py` | 解析 case.json / task.md → case_plan.json，列出待确认项 |
| `scripts/series_style.py init` | 生成 style_config.json 与 asset_mapping.json 骨架，自动读入原图文字；素材清单与目录（assets.dir / embed / size_px / required）写进配置 |
| `scripts/series_style.py apply` | 把样式配置确定性套用到一张 SVG（颜色 / 字体 / 字号 / 线宽 / 圆角 / 画布），并把配置的素材图标注入对应对象组（幂等，已有 data-asset 的组跳过） |
| `scripts/series_style.py check` | 逐图核对画布 / 颜色 / 字体 / 线宽 / 圆角 / 对象数量 / 方向 / 原有文字 / 素材落实（缺图标、素材用错对象、素材替代文字） |
| `scripts/series_style.py png` | SVG → PNG 预览（依次尝试 cairosvg / resvg_py / svglib / rsvg-convert / inkscape / magick） |
| `scripts/write_result.py` | 按 output_contract 生成并校验 result.json |

## 附 C：限制

- 脚本核对针对 SVG；位图输出需要目视核对并如实记录；
- `apply` 只统一样式与注入素材，不改变布局与内容；需要改布局的新增 / 替换图由执行者按模板 B 生成后再 apply；
- 素材注入仅支持 SVG 图标（内嵌为嵌套 `<svg data-asset>`）；位图素材由执行者在生成时放置，check 只提示不核对；
- 对象识别依赖 `data-object` 属性；案例原图没有该属性时，执行者需先给对象组补上（或在 check 时按颜色 / 文字人工核对）；
- 颜色允许 40（RGB 距离）的容差，以容纳导出时的色值偏差。

## v2 增补（2026-12-21，只增不减）

### 新增 1：reorient 确定性布局方向变换（add/replace 图的布局缺口对症）
`series_style.py reorient <in.svg> <out.svg> --from top-to-bottom --to left-to-right`：
- 实现为纯几何坐标互换（x↔y、cx↔cy、x1↔y1、x2↔y2、translate(a,b)→(b,a)），文字保持水平，不增删改任何内容；
- 画布 width/height 与 viewBox 同步互换；根级全幅背景 rect 宽高互换（节点 rect 保持原形状）；
- 互换后贴右缘、估算会溢出的 start 锚文字自动改 end 锚防裁切；
- 含 rotate/skew 变换或非相互垂直方向对 → 明确拒绝不猜（提示按模板 B 重新生成）。
意义：v1 的 add/replace 图改布局完全依赖执行者/模型手改 SVG（不确定性来源）；reorient 把最常见的"竖排改横排"变成确定性操作，改动后再 apply + check，全链可核验。

### 新增 2：self_test.py 自测电池（18 变体）
case_parser 正常/损坏 JSON、init 产出、apply×4、reorient 正例（断言画布与背景 rect 互换）、apply 幂等（二次不重复注入）、check 正例 4 图、check 负例（色板外颜色 FAIL / 删标题 FAIL）、reorient 异常（含 rotate 拒绝 / 非法方向对拒绝）、write_result init/缺字段报错/--allow-missing。本机实跑 18/18 PASS。

### 调试修复（自引入，如实记录）
- reorient 背景 rect 互换的读后写 bug（set("width") 后立刻 get("width") 拿到新值导致高度未换），先取旧值再写修复；
- 自测两处设计错误：①负例文件名必须为 unified_<figure_id>.svg 才能匹配图稿配置（check 按文件名关联），改放到 负例-删字/unified_fig3.svg；②损坏 JSON 报错文案断言按实际输出修正。

### 兼容性
v1 全部子命令、配置 schema、核对规则不变；reorient 为纯新增子命令，不影响既有流程。