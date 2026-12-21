# 模板适配器 · 使用说明（v6）

环境：Python 3.8+，脚本主体纯标准库；摄取/导出/渲染需要 `pip install python-pptx`（≥1.0）；渲染另需 Windows + PowerPoint（无则提示平台 office-renderer）。Windows 建议加 `-X utf8`。

## 0. 推荐全流程（五步，每步留痕）
```bash
# 1) 摄取（模板+起始稿 → 规范草案 + 文本稿草案）
python -X utf8 deck_ingest.py --template 模板.pptx --deck 起始稿.pptx --out-dir 摄取
# 2) 补 figures 登记表（编号/标题/来源/图片路径）与图片页 figure: 图N —— 人工对照源材料
# 3) 重排 + 自检 + result.json
python -X utf8 deck_relayout.py 摄取/template_spec_draft.yaml 文本稿.yaml --out-dir 重排 --check --case-id 案例01
# 4) 溢出预检 + 字号阶梯自动修复
python -X utf8 deck_overflow.py 重排/重排后/slides.md 摄取/template_spec_draft.yaml --out-dir 重排/重排后 --fix
# 5) 导出（真实模板 + 等比落图 + 页码 + 字体检查）与渲染
python -X utf8 deck_export.py 重排/重排后/slides.md 摄取/template_spec_draft.yaml --out final.pptx ^
       --pptx-template 模板.pptx --figures 重排/重排后/文本稿.yaml --page-numbers
python -X utf8 deck_render.py final.pptx --out-dir 渲染
```

## 1. 场景路由
| 需求 | 命令 |
|---|---|
| 读真实模板结构（母版/版式/占位符/主题） | `deck_ingest.py --template 模板.pptx --out-dir 目录` |
| 读真实起始稿（逐页文本/备注/图片清单） | `deck_ingest.py --deck 起始稿.pptx --out-dir 目录` |
| 按模板重排文本稿 | `deck_relayout.py 规范.yaml 文本稿.yaml --out-dir 目录 --check --case-id ID` |
| 超长标题自动截断 | relayout 加 `--fix-titles` |
| 溢出预检/字号阶梯 | `deck_overflow.py slides.md 规范.yaml [--fix]` |
| 单独校验 + 图号对账 | `deck_template_adapter.py 规范.yaml 文本稿.yaml` |
| 导出可编辑 pptx | `deck_export.py slides.md 规范.yaml --out final.pptx --pptx-template 模板.pptx` |
| 只有规范要求、没有模板文件 | 同上去掉 `--pptx-template`（属性级落地） |
| 等比落图 | figures 登记表带 `image:` 路径 + 页面 `figure: 图N`，导出加 `--figures 文本稿.yaml` |
| 页码 | 导出加 `--page-numbers`（优先版式页码占位符） |
| 渲染 PDF/PNG | `deck_render.py final.pptx --out-dir 渲染` |

## 2. 退出码
- 0：完成（deck_overflow 有提示但 --fix 已处理时也为 0；有未人工处理的溢出/待办为 1）；
- 1：文件不存在、规范/文本稿缺关键字段、数据异常（附行号或可用版式清单）；
- 2：缺 python-pptx / 缺 PowerPoint COM（提示平台工具，不伪造记录）。

## 3. 怎么读结果
- **摄取报告**：版式名/占位符几何以实际读取为准，推导假设（字号基准、bullets_max）已标注，可人工修订草案；
- **重排对照**：逐页"前 → 后"处理记录（布局、要点数、字号、讲稿字数）+ 人工待办清单——待办是给内容作者的，不是失败；
- **溢出预检**：每个估算都给了公式（行容量、当量、行高），复核就是代入手算；`fsNN` 已自动写入页 class；
- **导出回读**：版式继承序列、标题填充率、备注覆盖、字体可用性逐项核对；"回读不一致 ✘"时不要交付；
- **渲染记录**：PDF/PNG 页数核对；字体替换与备注错位需人工在 PDF/备注视图复核（如实标注局限）；
- result.json 的 status=partial 时，uncertainty 逐条列明缺口。

## 4. 文件
| 文件 | 作用 |
|---|---|
| `deck_ingest.py` | 真实模板/起始稿摄取器 |
| `deck_source.py` | Marp 兼容 deck 源读写（含 `_figure` 指令） |
| `deck_relayout.py` | 按模板重排 + 对照 + result.json |
| `deck_overflow.py` | 溢出预检 + 字号阶梯（v5） |
| `deck_template_adapter.py` | 逐页校验 + 图号对账 |
| `deck_export.py` | 导出 pptx（真实模板写入/属性级 + 落图 + 页码 + 字体检查） |
| `deck_render.py` | PowerPoint COM 渲染 PDF/PNG + 渲染记录（v5） |
| `示例构建_模拟模板.py` | 生成自测用模拟 pptx/PNG（运行时产物，不进提交包） |
| `示例输出.md` / `示例输出-模拟/` | v5 全链路实跑记录与产物文本 |

示例均为模拟数据，不是正式案例答案。

## v6 新增（只增不减）

1. **页级主张 claim / 论文主线 section**：文本稿页面可选 `claim:` 与 `section:`（问题/方法/结果/限制）字段；缺省 claim 沿用标题、section 按关键词自动归类——所有兜底推断在 result.json `uncertainty` 与重排对照.md 标「待确认」，不编造。result.json 新增 `narrative_plan`（讲解顺序：order/claim/section/figure_ref/note_chars）、`paper_mainline`（四类覆盖统计与缺类）、`page_evidence_map`（页级证据映射，图表引用对接登记表 source）。
2. **deck_render_check.py**：pptx × 渲染 PDF 一致性逐页核对（页数 + 标题是否出现在对应渲染页文本）。`python -X utf8 deck_render_check.py final.pptx final.pdf --out 一致性报告.txt`；只能拿逐页文本时 `--pdf-text`（`---PAGE---` 分页）；pymupdf 缺失降级 pypdf 只核页数并注明。exit：0 一致 / 1 不一致 / 2 输入错误。
3. 示例：`示例输出-模拟/文本稿-v6示例.yaml`（含 given 与缺省兜底两种页）、`result-v6.json`、`重排对照-v6.md`、`渲染一致性报告.txt`。
