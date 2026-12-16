# 模板适配器 · 使用说明

主流程：模板规范 + 文本稿 → 按模板重排出演示稿源 → 前后对照 → 自检 → result.json →（可选）导出可编辑 pptx。校验器可单独使用。

## 1. 按模板重排（主流程）
```bash
python -X utf8 deck_relayout.py 示例输入/模板规范-模拟.yaml 示例输入/文本稿-待重排-模拟.yaml --out-dir 示例输出-模拟 --check --case-id <案例ID>
```
`--case-id` 会额外写出 `result.json`（平台契约：模板套用记录逐页可查、图表登记表、人工待办、不确定性；有缺口自动标 partial；`--result` 可改路径）。输出目录内：
| 文件 | 内容 |
|---|---|
| `重排前/slides.md` | 原稿按声明布局直接转成演示稿源（无模板样式） |
| `重排后/slides.md` | 按模板重排的演示稿源：每页布局/字号/配色/字体/页边距来自模板 |
| `重排后/文本稿.yaml` | 重排后的页面内容（含 figures 登记表，校验器输入格式） |
| `重排对照.md` | 逐页"前 → 后"对照表、页面几何、人工待办 |
| `重排后/校验报告.txt` | `--check` 调用原校验器的结果 |
| `result.json` | 平台契约结果（给了 --case-id 时） |

重排做什么、不做什么：
- 做：修正布局、长要点压缩并移入讲稿、超量要点拆续页、缺讲稿放占位、按要点密度调字号；
- 不做：不编讲稿、不改标题用词（`--fix-titles` 可选截断）、不动配色以外的母版元素。

## 2. 单独校验（含图表编号对账）
```bash
python -X utf8 deck_template_adapter.py 示例输入/模板规范-模拟.yaml 示例输入/文本稿-模拟.yaml
```
文本稿顶层可写 `figures:` 登记表（`- no: 图3` / `title:` / `source:`）；校验器扫描标题/要点/讲稿中的 图N/表N 引用：未登记 → ✘（待确认），已登记未引用 → △ 提示。

## 3. 导出可编辑 pptx（可选，模板属性落地）
```bash
pip install python-pptx
python -X utf8 deck_export.py 重排后/slides.md 模板规范.yaml --out slides.pptx
```
页面尺寸/边距/字体/字号/颜色/背景来自模板规范，回读逐项核对（页数、尺寸、字体、字号）；产物放临时目录，不进提交包。

## 模板规范 schema（YAML 子集）
```yaml
layouts:
  - name: content
    title_max: 20        # 标题字数上限（可省）
    bullets_max: 6       # 要点条数上限（可省）
    bullet_max: 30       # 单条要点字数上限（可省）
    note_required: true  # 必须带讲稿（可省）
rules:
  first_layout: title    # 首页布局（可省）
  last_layout: end       # 末页布局（可省）
  default_layout: content  # 布局不在模板中时的兜底（可省，默认第一个布局）
style:                   # 重排用；校验器忽略此段（颜色值要加引号）
  slide:
    width: 338           # 页面尺寸 mm
    height: 190
  margins:               # 页边距 mm
    top: 16
    right: 20
    bottom: 16
    left: 20
  fonts:
    title: "Microsoft YaHei"
    body: "Microsoft YaHei"
    title_size: 32
    body_size: 22
  colors:
    background: "#FFFFFF"
    title: "#1F3864"
    body: "#333333"
    accent: "#C00000"
```

## 文本稿 schema
```yaml
figures:                      # 可选：图表登记表（校验器用它对账正文引用）
  - no: 图3
    title: 循环 200 次充放电曲线
    source: 论文图3
pages:
  - id: p2
    layout: content
    title: 页面标题
    bullets: [要点一, 要点二]   # 方括号流式列表；要点内不要用英文逗号
    note: 讲稿备注
```

## 文件
| 文件 | 作用 |
|---|---|
| `deck_relayout.py` | 按模板重排，产出演示稿源 + 对照 + 自检 + result.json（--case-id） |
| `deck_template_adapter.py` | 模板规范校验（含图表编号对账） |
| `deck_export.py` | 可选：演示稿源 + 模板规范 → 可编辑 pptx（模板属性落地并回读核对） |
| `deck_source.py` | 演示稿源（Marp 兼容 Markdown）读写模块 |
