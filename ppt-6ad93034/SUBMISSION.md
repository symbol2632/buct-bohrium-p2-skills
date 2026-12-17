# SUBMISSION：演示稿生成与编辑器（ppt-6ad93034 v4）

## 好任务

- **作品名**：演示稿生成与编辑器（Deck Builder & Editor）
- **一句话**：大纲 JSON 一键生成为可编辑的演示稿源（每页挂论文图/表/章节级证据定位），之后用命令增删页、改标题要点、调页序，每一步自动留版本记录和快照，新旧版本可逐页 diff，页面数字/图号逐条与论文原文溯源核对，最后汇总出符合平台契约的 result.json，并可写入真实 pptx 模板成稿。
- **解决的问题**：学术 PPT 从大纲到成稿要反复"手动插页、拖顺序、改标题"，改完说不清哪版改了哪里、每页内容是论文里哪来的；最要命的是"关键数字按印象取整、图注和图对不上"这类硬伤没人核对。本 Skill 把 PPT 当文本文件管理——生成、编辑、版本记录、改稿对照、证据映射、**数字溯源**、契约汇总七个环节都是纯文本命令，可重复、可回滚、可核验，最后可在既定母版下转成真正可编辑的 .pptx。

## 好作品

- **使用方法**：
  1. `python -X utf8 deck_build.py 大纲.json --out slides.md --check`（或 `--from-slides 旧文本稿.md`）生成演示稿源（Marp 兼容 Markdown，`---` 分页，`# ` 标题，`- ` 要点，`<!-- -->` 讲稿，`<!-- 证据: … -->` 页级证据定位）；
  2. `python -X utf8 deck_edit.py slides.md <add-page|delete-page|set-title|add-bullet|remove-bullet|move-page|reorder> …` 编辑，每次操作追加 `版本记录.md` 并保存 `版本/vNNN.md` 快照，`history` 查看版本列表；
  3. `python -X utf8 slide_diff_report.py 旧版.md 新版.md` 生成逐页 diff（✅/✏️/➕/➖ + `+/-` 改动行 + 评审关注点），输入可为演示稿源或旧版 `## 第N页` 文本稿；
  4. `python -X utf8 deck_verify.py slides.md 论文源文本.txt --out 数字核对报告.txt --json 数字核对报告.json` 逐页数字/图号溯源（✔ 可溯源 / ⚠ 疑似取整或四舍五入 / ✘ 源文未找到或图号缺失；exit 1 有硬伤必须改完再交付）；
  5. `python -X utf8 deck_result.py --case-id <ID> --deck slides.md --out result.json [--pptx slides.pptx] [--verify 数字核对报告.json] --preview-status rendered` 汇总平台契约结果（case_id、主结果统计、页级证据映射、number_check、渲染与版本记录、不确定性、变更日志；有缺口自动标 partial 并如实列出）；
  6. 需要 pptx：`python -X utf8 deck_to_pptx.py slides.md --out slides.pptx [--pptx-template 模板.pptx]`（需 python-pptx；独立 16:9 或按版式写入真实模板继承母版样式，逐页回读核对）。
  - 正式案例的七步强执行流程（读输入→提主线→建页→编辑→逐页核对→产出渲染→交付）与异常处置矩阵见 `SKILL.md`。

- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/ppt-6ad93034

## 好效果

- **示例**（均为**模拟**数据，`示例输出.md` 为实际运行输出，2026-12-17 实跑）：
  - 生成：6 页大纲 JSON → `slides.md`，14 条要点、6/6 页带讲稿、6/6 页带证据定位，`--check` 回读一致（sha256:ecc85610c610）；
  - 编辑：连续 6 条命令 → 7 页，`版本记录.md` 记录 v1–v6，`版本/` 下 v000–v006 共 7 份快照；
  - 改稿对照：生成版 vs 编辑版 → 改动 5/7 页、13 行、变动率 57%；旧版 `## 第N页` 文本稿输出与 v1 逐行一致；
  - 契约汇总：`deck_result.py` → `result-示例.json`（case_id、7 页统计、逐页证据映射、版本记录、3 条不确定性，status=partial）；
  - 数字溯源核对（v4 新增）：4 页模拟演示稿 vs 模拟论文源文 → 含错版检出 ✘2（「250」源文未找到、「图5」源文无图5）+ ⚠1（「183」疑似四舍五入，源文 182.6），exit 1；干净版 0✘ 0⚠，exit 0；报告与 JSON 在 `示例输出-模拟/数字核对/`；
  - 真实模板 pptx（v4 新增，临时目录实跑）：用程序化构造的 338×190mm 11 版式真实母版模板，6 页全部按版式写入（首页 Title Slide、正文 Title and Content），标题填充 6/6、备注 6/6、整册正文页标题框几何一致，母版未改动，回读核对 ✔；独立 16:9 模式回归 ✔（python-pptx 1.0.2；产物不进包）。
- **本轮修改（v4）**：新增 `deck_verify.py` 数字/图号溯源核对（全半角/千分位归一、截断/四舍五入取整判定、图号核对，报告+JSON，exit 1 有硬伤）；`deck_to_pptx.py` 新增 `--pptx-template` 真实模板写入 + 逐页回读（版式继承序列/标题填充/备注覆盖/几何一致性），独立模式保留；`deck_result.py` 新增 `--verify` 挂钩（number_check 进 result.json，硬伤降级 partial 并写 uncertainty）；SKILL.md 七步流程补数字核对步骤与异常处置行。
- **本轮修改（v3）**：版本记录由 `.jsonl` 改为 `版本记录.md`（Markdown 纯文本，修复提交包预检不支持 .jsonl 的问题）；新增页级证据映射；新增 `deck_result.py` 契约汇总脚本；SKILL.md 补七步强执行流程与异常处置矩阵。
- **局限**：
  - 编辑操作针对标题/要点/讲稿/页序等结构，不处理版式、配色、图片；
  - diff 按页码对齐，调页序会显示为"修改 + 新增/删除"；只比标题与要点；
  - 数字溯源按字符串/取整关系匹配，同义改写（如"百分之九十一"替代 91.4%）检不出；单位换算（mg→g）不在核对范围；
  - 模板模式按占位符类型选版式并继承模板样式，不做版式级别的精调；模板版式缺标题/正文占位符时该页跳过填充并如实标注；
  - Marp / pandoc 渲染转换路径本机未安装，未实跑；需要文字型 pptx 请用 `deck_to_pptx.py`；
  - 版本记录是本地文件（Markdown + 快照），不是 git；多机协作仍建议配合 git。
