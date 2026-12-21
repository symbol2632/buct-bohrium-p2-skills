# SUBMISSION：结构抽取师（ppt-c7b80f0d v6）

## 好任务

- **作品名**：结构抽取师（Paper → Slides 全链路 v5）
- **一句话**：论文 PDF → 笔记草案（IMRaD+L 分节、图表登记规范化、页码定位、加密/扫描件如实报错）→ 主线大纲（**限制进主线**、结果页**页级主张标题**、页级证据映射、图表对账、讲稿引用本页数据、讲时估算、页数硬上限自动删页、**六维自检含限制覆盖**）→ 真实模板导出可编辑 pptx（占位符继承逐页可查 + **字体可用性检查**）→ **PowerPoint COM 渲染 PDF/PNG + 渲染记录回填契约**。
- **解决的问题**：brief 点名的翻车样本——"导出 PDF 后字体被替换"（v4 无字体检查，v5 导出后读模板主题字体与本机字体目录比对、缺失预警+回退链，首跑还修掉主题字体读空的真实缺陷）；"渲染检查"横切关注点（v4 result.json 的 preview_status 硬编码 not-rendered、渲染环节完全缺失，v5 新增 outline_render.py 实跑 COM 渲染且 `--preview-record` 如实回填契约）；另补齐 brief 明文要求但 v4 缺失的两处：**"提取研究问题、方法、结果和限制形成主线"中的"限制"没有进主线**（v4 无 limitations 识别，限制章节直接被丢弃）、**"设计页级主张"缺失**（v4 结果页标题是"结果 1（数据支撑）"类型标签而非主张句）。

## 好作品

- **使用方法**（四段管线，详见 `README.md`）：
  1. `pdf_to_notes.py 论文.pdf --out 论文笔记草案.md` → IMRaD+L 分节 + 图表登记（Figure/Table/Fig 规范化为 图N/表N）+ 逐要点页码定位；人工核对草案；
  2. `paper_to_outline.py 笔记.md --minutes 10 --max-slides 12 --audience 课题组组会 --review --case-id ID --out slides.md` → 主线大纲 + 逐页证据映射 + 讲时表 + 六维体检表 + result.json；
  3. `outline_to_pptx.py slides.md --out final.pptx --pptx-template 模板.pptx` → 写进真实模板 + 回读 + 字体检查；
  4. `outline_render.py final.pptx --out-dir 渲染` → PDF/PNG + 渲染记录；`paper_to_outline.py … --preview-record 渲染/渲染记录.txt` 回填契约。
- **关键设计（对照 brief 要素）**：
  - 论文主线：研究问题/方法/结果/**限制** 五桶分页（v5 把限制独立成"研究局限与改进方向"页，结论后 Q&A 前，删页保护——页数硬上限下局限页不自动删，删无可删时如实标注超限）；
  - 页结构：封面→背景→方法→结果（数据点优先）→结论→局限→Q&A；缺章节预警/占位，降级分桶要求人工复核；
  - 页级主张：结果页标题从首条数据要点生成（如"结果 1：The reversible capacity reaches 141.2 mAh/g…"），证据映射逐条回溯；
  - 图表引用：登记表（含 PDF 提取自动登记）× 正文/讲稿 图N/表N 引用逐一对账，未登记→待确认入 uncertainty；
  - 讲解逻辑：讲稿引用本页实际要点与数字（结果页先结论句再指数据、方法页只列可比性条件、局限页主动交代边界），讲时估算+超时预警；
  - 模板约束：真实模板写入（版式名 add_slide + 真实占位符）、回读继承序列/标题填充/备注覆盖/几何一致性、字体可用性检查+回退链建议；
  - 导出渲染：COM 渲染 PDF/PNG + 页数核对 + 渲染记录留痕，契约 preview_status 如实回填。
- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/ppt-c7b80f0d

## 好效果

以下均为本机实跑（2026-12-19，Python 3.13.16 + python-pptx 1.0.2 + pypdf），完整记录见 `示例输出.md`，产物文本见 `示例输出-模拟/`；模拟输入由 `示例构建_模拟论文.py` 生成（2 页英文模拟论文，IMRaD+L 章节 + 图/表编号句 + 数据单位）：

- **PDF→笔记**：要点 21 条（背景 3/方法 3/结果 5/结论 3/**限制 3**/其他 4），图表登记 3 条（图1/表1/图2，英文编号已规范化）；
- **异常分支实测**：加密 PDF → `PDF 已加密且无空口令` exit=1；空白（扫描件）PDF → `疑似扫描件…走 OCR` exit=1，均不编造 ✔；
- **大纲**：8 页（主张标题"结果 1：The reversible capac…"、局限页"研究局限与改进方向"就位）；总讲时 7.3 分钟/目标 8；**六维自检 66/100**（数据支撑 25%<40% −8、13 条英文原句超 30 字逐条列出、讲稿 8/8、结构齐全、**限制覆盖：有局限页**）；evidence_mapping 8 页（封面/Q&A 如实标"备页"）；
- **导出**：真实模板模式 8/8 页（首页 Title Slide、其余 Section Header 逐页序列）、标题填充 8/8、备注 8/8、几何一致 ✔、回读一致 ✔、字体可用性 `Calibri 未见缺失 ✔（比对 %WINDIR%\Fonts 556 文件）`；
- **渲染**：COM 生成 PDF（245549 bytes）+ 8 PNG，页数核对一致 ✔，渲染记录留痕；`--preview-record` 回填后 result.json `preview_status: rendered（记录: 渲染记录.txt）`；
- **变体自测（模拟隐藏案例）**：
  1. `--max-slides 5`：自动删页（先删非数据结果页"结果 2（待补数据）"摘要移前页讲稿，再删方法页），余 6 页无可安全删页（**局限页受删页保护**），"页数 6 仍超上限 5 需人工处理"如实入 uncertainty，不硬塞 ✔；
  2. 自由格式笔记（无规范章节）：降级分桶警告 + `没有'限制/局限'章节` 提示 + 限制覆盖=缺（-3）+ uncertainty 含"无'研究局限'页" ✔；
  3. `--review-only` v3 回归：六维正常出分 50/100（新维度"缺'研究局限'页 -3"生效）✔。
- **对照**：基础 Agent 拿到论文 PDF 通常整段贴正文或只抄摘要，限制一节直接丢失、结果页标题是类型标签、导出后不渲染不查字体；本 Skill 每页可回溯（证据映射）、每页有主张（数据要点生成标题）、限制主动上片并受删页保护、导出后字体与页数自动核对且契约如实反映渲染状态。
- **本轮修掉的 3 个首跑真实缺陷**（v5 自测发现即修，详见 示例输出.md）：
  1. 主题字体读空——主题在母版 THEME 关系 part 而非母版 XML，首跑误判"未声明字体"，改 `part_related_by(RT.THEME)` 后 Calibri 检出 ✔；
  2. 渲染页数核对用递归 glob 重复计数（8 页记 16 张 PNG）→ 假"不一致 ✘"，改顶层一张/页 ✔；
  3. v4 result.json 硬编码 `preview_status: not-rendered`，渲染过也不反映 → `--preview-record` 如实回填 ✔。
- **局限**：分节靠关键词，跨节句子可能错桶（草案标注人工复核）；英文原句搬运普遍超 30 字行长，压缩属内容加工（不代写）；渲染字体替换需打开 PDF 人工复核；页数硬上限下局限页受保护，极端约束可能无法自动达标（如实标注）。

## v6 增补说明（2026-12-21）

本轮改动只加不减，v5 交付物与流程全部保留：

1. 新增 `check_numbers.py`：大纲中「数字+单位」token 逐一回溯论文笔记原文，对症 brief 点名失败模式「数值与单位在搬运中被改写」；exit 0/1/2；模拟论文正例 4/4 可溯源，篡改 `93.4%`→`93.9%` 负例 FAIL，笔记缺失 exit=2。
2. `paper_to_outline.py --review` 新增第七维「备注独立性」：备注复述页面要点 >50% 记 -2 分并给「过渡衔接+强调点+补充证据」三段式改写建议；`--case-id` 时 result.json 新增 `review_score`/`notes_parroting_pages`，命中页如实进 uncertainty。
3. 新增 `render_check.py`（pptx×渲染 PDF 逐页核对，页数+标题归一化子串，pymupdf 优先/pypdf 降级，`--pdf-text` 支持外部逐页文本）与 `页级金标准模板.json`（页级验收清单资源）。
4. 模拟论文全链路实跑（本机 PowerPoint COM 真渲染）：8 页 final.pdf，render_check PASS 8/8；--review 检出第 2、6 页备注复述各 -2 分，result.json status=partial 含对应 uncertainty。
5. 自测变体共 5 个（正例大纲/篡改数字/笔记缺失/渲染一致 PASS/渲染文件缺失 exit=2），全部符合预期。
