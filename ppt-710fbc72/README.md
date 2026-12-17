# 模板适配器 · 使用说明

四步：摄取真实模板/起始稿 → 按模板重排 → 规范复核（含图表编号对账）→ 写进真实模板导出可编辑 pptx。全部纯文本产物，pptx 不进提交包。

## 1. 摄取（真实 pptx 模板 + 起始稿）
```bash
python -X utf8 deck_ingest.py --template 模板.pptx --deck 起始稿.pptx --out-dir 摄取产物
```
- 模板侧：母版/版式/占位符 idx·type·几何（"继承母版"逐项标注）、主题字体与主题色清单，推导假设（字号基准、bullets_max 估算）写进 `template_report.txt`，规范草案 `template_spec_draft.yaml`；
- 起始稿侧：逐页版式名/标题/要点/备注/图片计数 → `deck_report.txt`，文本稿草案 `deck_draft.yaml` 直接进重排管线。

## 2. 按模板重排
```bash
python -X utf8 deck_relayout.py 模板规范.yaml 文本稿.yaml --out-dir 输出 --check --case-id <案例ID>
```
长要点（超字数）压缩移讲稿、超条数拆页、缺讲稿占位、字号阶梯；产出重排稿 `slides.md`、逐页对照 `重排对照.md`、校验报告与 `result.json`（case_id + 契约字段 + 诚实 status/uncertainty/change_log）。

## 3. 规范复核
```bash
python -X utf8 deck_template_adapter.py 模板规范.yaml 输出/slides.yaml
```
逐页核对版式约束，含图表编号对账（正文引用的 图N/表N 是否都在登记表里，未登记标"待确认"）。

## 4. 导出可编辑 pptx（可选，需 python-pptx）
```bash
pip install python-pptx
python -X utf8 deck_export.py 输出/slides.md 模板规范.yaml --out final.pptx --pptx-template 模板.pptx
```
- **真实模板模式（v4 新增，brief 要求"继承真实发生"时必须用）**：按版式名 token 重组匹配真实版式，内容写进真实占位符（继承主题字体色），讲稿进备注，不改母版；回读逐页版式继承序列、标题填充率、备注覆盖、整册标题框几何一致性，不一致 exit 1；
- 版式名不在模板 → 回退 default_layout 并逐页记录；不给 `--pptx-template` 走 v3 属性级新建（16:9，回读尺寸/边距/字体/字号/颜色）。

## 文件
| 文件 | 作用 |
|---|---|
| `deck_ingest.py` | v4 新增：真实模板/起始稿摄取 → 报告 + 规范/文本稿草案 |
| `deck_relayout.py` | 按模板规范重排文本稿（拆页/移讲稿/占位）+ 校验 + result.json |
| `deck_template_adapter.py` | 重排稿对规范逐页复核（含图表编号对账） |
| `deck_export.py` | 导出可编辑 pptx（v4：--pptx-template 真实模板写入 + 回读；v3 属性级模式保留） |
| `deck_source.py` | 文本稿/规范读写（被各脚本共用） |

示例：`示例输入/`（模板规范、文本稿）→ `示例输出-模拟/`（重排对照、result、摄取产物），均为模拟数据；实跑记录见 `示例输出.md`。
