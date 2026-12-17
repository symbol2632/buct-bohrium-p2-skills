# 结构抽取师（论文→大纲→PPT）· 使用说明

三步全链路：论文 PDF → 笔记草案 → Marp 大纲（约束硬执行）→ 写进真实模板的可编辑 pptx。全部纯文本产物，pptx 不进提交包。

## 1. PDF → 笔记草案
```bash
python -X utf8 pdf_to_notes.py 论文.pdf --out 笔记草案.md
```
IMRaD 四节分节（背景/方法/结果/结论）+ 图N/表N 登记草案 + 每条要点带 (p页码)；加密 PDF 报错、扫描件提示走 OCR；提取报告逐条留痕。需 `pip install pypdf`（可选依赖，无则提示用平台 pdf-text-tool）。

## 2. 笔记 → Marp 大纲（页数/时长/受众硬约束）
```bash
python -X utf8 paper_to_outline.py 笔记.md --minutes 10 --max-slides 12 --audience 课题组组会 --review --case-id <案例ID> --out slides.md
```
- 主线分页 + 页级证据映射（`<!-- 证据: 「章节」第N条 -->`）+ 讲稿引用本页实际数据（不重复页面文字）；
- `--max-slides` 超限自动删页（合并续页 → 删非数据结果页 → 删背景/方法页），删页记入 change_log；`--audience` 写入封面页；
- 图表登记 × 正文引用逐一对账，未登记标"待确认"并写入 uncertainty；五维自检行长/密度等如实扣分；
- 自由格式笔记/已有大纲可用 `--from-notes`/校验模式接入（见 `--help`）。

## 3. 大纲 → 可编辑 pptx（可选，需 python-pptx）
```bash
pip install python-pptx
python -X utf8 outline_to_pptx.py slides.md --out final.pptx --pptx-template 模板.pptx
```
- **真实模板模式（v4 新增）**：按版式名 add_slide，内容写进真实占位符（继承主题字体色），讲稿与证据进备注，不改母版；回读逐页版式继承序列、标题填充、备注覆盖、整册几何一致性；
- 不给 `--pptx-template` 走 v3 新建模式（16:9 属性级）。

## 文件
| 文件 | 作用 |
|---|---|
| `pdf_to_notes.py` | v4 新增：论文 PDF → IMRaD 笔记草案（图表登记 + 页码定位） |
| `paper_to_outline.py` | 笔记 → Marp 大纲（证据映射 + 约束硬执行 + 自检 + result.json） |
| `outline_to_pptx.py` | 大纲 → pptx（v4：--pptx-template 真实模板写入 + 回读；v3 模式保留） |

示例：`示例输入/`（论文笔记、自由格式笔记、待检大纲）→ `示例输出-模拟/`（笔记草案、slides、提取报告、result），均为模拟数据；实跑记录见 `示例输出.md`。
