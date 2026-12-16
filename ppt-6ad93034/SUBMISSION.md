# SUBMISSION：演示稿生成与编辑器（ppt-6ad93034 v3）

## 好任务

- **作品名**：演示稿生成与编辑器（Deck Builder & Editor）
- **一句话**：大纲 JSON 一键生成为可编辑的演示稿源（每页挂论文图/表/章节级证据定位），之后用命令增删页、改标题要点、调页序，每一步自动留版本记录和快照，新旧版本可逐页 diff，最后汇总出符合平台契约的 result.json。
- **解决的问题**：学术 PPT 从大纲到成稿要反复"手动插页、拖顺序、改标题"，改完说不清哪版改了哪里、每页内容是论文里哪来的；本 Skill 把 PPT 当文本文件管理——生成、编辑、版本记录、改稿对照、证据映射、契约汇总六个环节都是纯文本命令，可重复、可回滚、可核验，最后可选转成真正可编辑的 .pptx。

## 好作品

- **使用方法**：
  1. `python -X utf8 deck_build.py 大纲.json --out slides.md --check`（或 `--from-slides 旧文本稿.md`）生成演示稿源（Marp 兼容 Markdown，`---` 分页，`# ` 标题，`- ` 要点，`<!-- -->` 讲稿，`<!-- 证据: … -->` 页级证据定位）；
  2. `python -X utf8 deck_edit.py slides.md <add-page|delete-page|set-title|add-bullet|remove-bullet|move-page|reorder> …` 编辑，每次操作追加 `版本记录.md` 并保存 `版本/vNNN.md` 快照，`history` 查看版本列表；
  3. `python -X utf8 slide_diff_report.py 旧版.md 新版.md` 生成逐页 diff（✅/✏️/➕/➖ + `+/-` 改动行 + 评审关注点），输入可为演示稿源或旧版 `## 第N页` 文本稿；
  4. `python -X utf8 deck_result.py --case-id <ID> --deck slides.md --out result.json [--pptx slides.pptx] --preview-status rendered` 汇总平台契约结果（case_id、主结果统计、页级证据映射、渲染与版本记录、不确定性、变更日志；有缺口自动标 partial 并如实列出）；
  5. 需要 pptx：`python -X utf8 deck_to_pptx.py slides.md --out slides.pptx`（需 python-pptx；文字为文本框，讲稿在备注栏）。
  - 正式案例的七步强执行流程（读输入→提主线→建页→编辑→逐页核对→产出渲染→交付）与异常处置矩阵见 `SKILL.md`。

- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/ppt-6ad93034

## 好效果

- **示例**（均为**模拟**数据，`示例输出.md` 为实际运行输出，2026-12-16 实跑）：
  - 生成：6 页大纲 JSON → `slides.md`，14 条要点、6/6 页带讲稿、6/6 页带证据定位，`--check` 回读一致（sha256:ecc85610c610）；
  - 编辑：连续 6 条命令（插入要点、改标题、末尾加要点、新增 Q&A 页、移页、删要点）→ 7 页，`版本记录.md` 记录 v1–v6（每条含时间、命令、页数前后、内容哈希、变更摘要），`版本/` 下 v000–v006 共 7 份快照；
  - 改稿对照：生成版 vs 编辑版 → 改动 5/7 页、13 行、变动率 57%，评审关注点按改动量排序；旧版 `## 第N页` 文本稿示例输出与 v1 完全一致（逐行比对 0 差异）；
  - 契约汇总：`deck_result.py` → `result-示例.json`，含 case_id、7 页统计、逐页证据映射（新加页缺证据自动标"待确认"）、6 条版本记录、3 条如实列出的不确定性，status 自动判定为 partial；
  - pptx 转换（可选）：编辑后 7 页 → `.pptx`，回读 14 个文本框、0 张图片、338×190 mm（python-pptx 1.0.2；产物放临时目录验证后删除，不进包）。
- **本轮修改（v3）**：版本记录由 `.jsonl` 改为 `版本记录.md`（Markdown 纯文本，修复提交包预检不支持 .jsonl 的问题，引用与 history 命令同步更新）；新增页级证据映射（大纲 `evidence` 字段 ↔ `<!-- 证据: … -->` 注释）；新增 `deck_result.py` 契约汇总脚本；SKILL.md 补七步强执行流程与异常处置矩阵。
- **局限**：
  - 编辑操作针对标题/要点/讲稿/页序等结构，不处理版式、配色、图片；
  - diff 按页码对齐，调页序会显示为"修改 + 新增/删除"，不跟踪页面身份；只比标题与要点；
  - Marp / pandoc 渲染转换路径本机未安装，未实跑；Marp 的 `--pptx` 导出是图片型幻灯片，文字不可编辑，需要文字型 pptx 请用 `deck_to_pptx.py`；
  - 版本记录是本地文件（Markdown + 快照），不是 git；多机协作仍建议配合 git。
