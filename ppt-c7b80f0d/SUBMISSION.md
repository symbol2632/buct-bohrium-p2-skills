# SUBMISSION：结构抽取师（ppt-c7b80f0d v4）

## 好任务

- **作品名**：结构抽取师（Paper-to-Outline v4 全链路）
- **一句话**：论文 PDF → 笔记草案（IMRaD 分节 + 图表登记 + 页码定位）→ Marp 大纲（页级证据映射 + 引用实际数据的讲稿 + 讲时/页数/受众硬约束）→ 写进真实模板的可编辑 pptx（占位符继承真实发生、逐页回读）。
- **解决的问题**：论文是连续叙述、PPT 是页级离散表达，转换不是"把段落切成行"而是结构重写。常见翻车：按段落顺序贴页、主线丢失；图号与正文引用错位；数值单位搬运中被改写；页数/时长超限靠现场砍；导出的 pptx 是空模板仿制、版式面板对不上。v4 把"PDF 进、可讲可核验的 pptx 出"做成全链路，每一步留痕可复核。

## 好作品

- **使用方法**：
  1. `python -X utf8 pdf_to_notes.py 论文.pdf --out 笔记草案.md`（加密报错、扫描件提示走 OCR；IMRaD 分节 + 图N/表N 登记草案 + 每条要点带页码）；
  2. `python -X utf8 paper_to_outline.py 笔记.md --minutes 10 --max-slides 12 --audience 课题组组会 --review --case-id <ID> --out slides.md`（主线分页 + 证据映射 + 图号对账 + 五维自检 + 页数硬上限自动删页）；
  3. `python -X utf8 outline_to_pptx.py slides.md --out final.pptx --pptx-template 模板.pptx`（写进真实模板，首页标题版式/正文版式，讲稿与证据进备注，回读一致）。
- **关键设计**：
  - 证据可回溯：每页 `<!-- 证据: 「章节」第N条 -->` + result.json 的 evidence_mapping，封面/Q&A 如实标"无正文对应"；PDF 提取的要点自带 (p页码)；
  - 备注与页面分离：讲稿引用本页实际要点与数字（"先给结论句…再指着数据说差距：1520 mAh/g、88.3%"），不重复页面文字；
  - 约束硬执行：`--max-slides` 超限自动删页（合并续页 → 删非数据结果页 → 删背景/方法页），删了什么进 change_log 与删页提示；`--audience` 入封面页；
  - 图号不张冠李戴：图表登记表 × 正文引用逐一对账，未登记 → "待确认"警告并写入 uncertainty；
  - 真实模板写入：按版式名 add_slide、内容写进真实占位符（继承主题字体色），回读版式继承序列/标题填充/备注覆盖/整册几何一致性。
- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/ppt-c7b80f0d

## 好效果

- **示例**（模拟论文 PDF 全链路实跑，2026-12-17；产物文本见 `示例输出-模拟/`）：
  - **PDF→笔记**：4 页模拟论文 → 26 条要点（背景 4 / 方法 5 / 结果 11 / 结论 4 / 其他 2），图表登记草案 3 条（图1/图2/图3），每条带 (p页码)；提取报告逐条留痕；
  - **大纲+约束**：`--max-slides 6 --audience 课题组组会` → 8 页草案自动裁到 6 页，change_log 记录 3 次删页（合并"方法（续）"、删 2 页"待补数据"结果页，要点摘要保留在前页讲稿）；讲稿引用本页数据（1520 mAh/g、88.3%）；五维自检 4 条行长扣分如实列出，result.json status=partial（缺口不粉饰）；
  - **真实模板导出**：6 页 → 逐页版式继承 ['Title Slide','Section Header'×5]，标题填充 6/6、备注 6/6，整册几何一致，回读"一致 ✔"；v3 新建模式回归 ✔。
- **对照**：基础 Agent 拿到论文 PDF 通常从摘要开始逐段贴页；本 Skill 输出的大纲每一页都能回答"这页讲什么主张、数据在哪、来自论文哪一节哪几条、图用哪张、讲多久"，且页数/时长/受众是硬约束不是建议，最终 pptx 在版式面板可见真实继承的版式名。
- **本轮修改（v4）**：新增 `pdf_to_notes.py`（补齐 PDF→笔记断点）；`--max-slides` 硬约束与删页策略（brief"fixed slide count"）；`--audience` 受众入口（brief"fixed audience"）；`outline_to_pptx.py --pptx-template` 真实模板写入（brief 方向5/6）；result.json 路径相对化。
- **局限**：
  - PDF 分节靠关键词，跨节句子可能错桶，草案必须人工核对（提取报告与草案均标注）；pypdf 为可选依赖，无则提示平台 pdf-text-tool；
  - 大纲版不接管模板样式（字号阶梯按 brief 是否指定：待确认）；真实模板模式不改母版装饰与 Logo；
  - 渲染 PDF/PNG 预览需平台 office-renderer（本机未做，result.json 的 preview_status=not-rendered 如实标注）；
  - 评分是启发式，不判断内容正确性；删页摘要进讲稿可能需要人工顺句。
