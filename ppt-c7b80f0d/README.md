# 结构抽取师 · 使用说明

## 这是什么
把论文笔记 Markdown 变成带讲稿、页级证据定位、配图建议和讲时的 Marp 汇报大纲，图表编号与正文引用自动对账，能给大纲打分列出该改哪里，并按平台契约汇总 result.json；可选导出可编辑 pptx。

## 快速开始（在本目录下）
```bash
# 生成大纲（默认目标 10 分钟；这里按 6 分钟示例），--case-id 同时写 result.json
python -X utf8 paper_to_outline.py 示例输入/论文笔记-模拟.md --minutes 6 --out 示例输出-模拟/slides.md --case-id <案例ID> --result 示例输出-模拟/result.json
# 生成后自动五维自检
python -X utf8 paper_to_outline.py 示例输入/论文笔记-模拟.md --minutes 6 --review
# 只体检一份已有 Marp 大纲
python -X utf8 paper_to_outline.py --review-only 示例输入/大纲-待检-模拟.md
# 可选：导出可编辑 pptx（需 pip install python-pptx；产物放临时目录，不进提交包）
python -X utf8 outline_to_pptx.py 示例输出-模拟/slides.md --out slides.pptx
```
完整实际输出见 `示例输出.md`。

## 笔记写法约定
```markdown
# 论文标题
## 背景   （或 引言）
## 方法   （或 实验 / 合成）
## 结果   （或 讨论）
## 结论   （或 总结）
## 图表登记   （可选，逐条登记图表编号：图3：首圈充放电曲线）
```
- 要点用 `- ` 开头；含数字+测量单位（158.3 mAh/g、96.5%、0.21 V）的行识别为数据支撑点，排页时优先。
- 「图表登记」章节：`图N：标题` 逐条登记论文图表编号；正文/讲稿中的 图N/表N 引用会逐一对账，未登记的编号打"待确认"警告；结果页配图建议优先引用登记编号。
- 每页大纲自动带 `<!-- 证据: … -->`，注明该页内容来自笔记哪个章节哪几条原文（备页如实标"无正文对应"）。
- 没有 `## 章节` 的自由格式文本会按关键词降级分桶，并打印警告——分页结果务必人工复核。
- 输入是整理好的笔记，不是 PDF；手头只有 PDF 时先转文本整理成上述格式。

## 参数
| 参数 | 默认 | 说明 |
|---|---|---|
| `--minutes` | 10 | 目标讲时 |
| `--rate` | 200 | 语速（字/分钟） |
| `--review` | 关 | 生成后五维自检 |
| `--out 文件` | 不写文件 | 落盘 Marp 大纲（不带代码围栏） |
| `--review-only 大纲.md` | — | 只体检，不生成 |
| `--case-id` | — | 写 result.json（平台契约：证据映射/图表登记/不确定性） |
| `--result 文件` | out 同目录 result.json | 契约文件路径 |
| `--pptx 文件` | — | 已导出的 pptx 路径，如实写入契约 |

## 讲时怎么算
（讲稿字数 + 页面要点字数）÷ 语速。超出 `--minutes` 输出删减建议，不足一半输出补充建议。

## 输出如何变成 PPT
把 `--out` 写出的 `slides.md` 用 [Marp](https://marp.app/) / VSCode Marp 插件 / Slidev 打开即可渲染放映；`<!-- 讲稿: … -->` 进入演讲者备注；`_配图位：…_` 是提示文字，插图后删掉；`<!-- 证据: … -->` 是页级来源定位，检查完可保留（渲染时进备注）。需要 .pptx 时用 `outline_to_pptx.py` 导出。

## result.json 契约
`--case-id` 给出时写出：`case_id`、`status`（图号未登记/降级分桶/无结果页/要点超长/pptx 未导出 → partial 并逐条列出）、`main_result`（页数/要点/讲稿与证据覆盖）、`evidence_mapping`（逐页来源定位 + 图表引用）、`figure_registry`（登记表）、`render_and_versions`、`sources`、`uncertainty`。缺口如实列出，不编造。

## 五维自检口径
要点 >5 条/页每超 1 条 −3；行长 >30 字每条 −2；数据页占比 <40% 每差 10% −4；缺讲稿每页 −5；缺背景/结果/结论/Q&A 各 −5。启发式评分，不判断内容对错。

## 已知边界
见 SUBMISSION.md「局限」。示例数据均为模拟数据。
