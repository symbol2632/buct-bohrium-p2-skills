# 结构抽取师 · 使用说明（v5）

环境：Python 3.8+；`pdf_to_notes.py`/`paper_to_outline.py` 纯标准库（pypdf 可选，`pip install pypdf`）；`outline_to_pptx.py` 需要 `pip install python-pptx`（≥1.0）；`outline_render.py` 另需 Windows + PowerPoint（无则用平台 office-renderer）。Windows 建议加 `-X utf8`。

## 0. 推荐全流程（四段，每步留痕）
```bash
# 1) PDF → 笔记草案（已有笔记则跳过）
python -X utf8 pdf_to_notes.py 论文.pdf --out 论文笔记草案.md
#    ↓ 人工核对草案：分节 / 数字单位 / 图表登记 / 限制章节是否齐全
# 2) 笔记 → 大纲 + 六维自检 + result.json
python -X utf8 paper_to_outline.py 论文笔记草案.md --minutes 10 --max-slides 12 --audience 课题组组会 --review --case-id 案例01 --out slides.md
# 3) 大纲 → 可编辑 pptx（真实模板写入 + 字体检查）
python -X utf8 outline_to_pptx.py slides.md --out final.pptx --pptx-template 模板.pptx
# 4) 渲染复核 + 状态回填
python -X utf8 outline_render.py final.pptx --out-dir 渲染
python -X utf8 paper_to_outline.py 论文笔记草案.md --minutes 10 --max-slides 12 --audience 课题组组会 --case-id 案例01 --out slides.md --pptx final.pptx --preview-record 渲染/渲染记录.txt --result result.json
```

## 1. 场景路由
| 需求 | 命令 |
|---|---|
| 论文 PDF 提取笔记草案 | `pdf_to_notes.py 论文.pdf --out 笔记.md [--report 提取报告.txt]` |
| 按受众/时长/页数上限生成大纲 | `paper_to_outline.py 笔记.md --minutes 10 --max-slides 12 --audience 课题组组会 --out slides.md` |
| 上会前体检已有大纲 | `paper_to_outline.py --review-only 大纲.md` |
| 生成时顺带自检 | 加 `--review` |
| 输出平台契约 result.json | 加 `--case-id ID [--result result.json]` |
| 导出可编辑 pptx | `outline_to_pptx.py slides.md --out final.pptx` |
| 写进真实模板（推荐） | 加 `--pptx-template 模板.pptx` |
| 渲染 PDF/PNG 复核 | `outline_render.py final.pptx --out-dir 渲染` |
| 渲染状态回填契约 | paper_to_outline 加 `--pptx final.pptx --preview-record 渲染/渲染记录.txt` |

## 2. 退出码
- 0：完成；1：文件不存在、输入解析失败、页数超限无可删页（如实标注）、渲染页数核对不一致；
- 2：缺 pypdf / 缺 python-pptx / 缺 PowerPoint COM（提示平台工具，不伪造）。

## 3. 怎么读结果
- **提取报告**：逐页登记草案与分节留痕；分节靠关键词，草案必须人工核对原文（数字/单位/限制章节）；
- **大纲**：`<!-- 证据: … -->` 每页可回溯到笔记章节条序；`<!-- 讲稿: … -->` 引用本页要点与数字；结果页标题是主张句（v5），"研究局限与改进方向"页主动交代边界；
- **六维体检表**：按扣分排序的修改清单，改完再复核；"缺'研究局限'页 -3"提示限制没进主线；
- **导出回读**：版式继承序列、标题填充、备注覆盖、几何一致性、字体可用性逐项核对；"回读不一致 ✘"时不要交付；
- **渲染记录**：页数核对一致 ✔ 才算过；字体替换需打开 PDF 人工复核（如实标注局限）；
- result.json 的 status=partial 时 uncertainty 逐条列明缺口（超长行/待补数据/删页后仍超限/未渲染…）。

## 4. 文件
| 文件 | 作用 |
|---|---|
| `pdf_to_notes.py` | 论文 PDF → 笔记草案（IMRaD+L 分节 + 图表登记规范化 + 页码定位） |
| `paper_to_outline.py` | 笔记 → Marp 大纲（主张标题/局限页/证据映射/讲时/六维自检/删页/result.json） |
| `outline_to_pptx.py` | 大纲 → 可编辑 pptx（真实模板写入/新建 + 字体可用性检查） |
| `outline_render.py` | PowerPoint COM 渲染 PDF/PNG + 渲染记录（v5 新增） |
| `示例构建_模拟论文.py` | 生成自测用模拟 PDF/模板（运行时产物，不进提交包） |
| `示例输入/` | v3 起的笔记类模拟输入（自由格式/待检大纲等） |
| `示例输出.md` / `示例输出-模拟/` | v5 全链路实跑记录与产物文本 |

示例均为模拟数据，不是正式案例答案。
