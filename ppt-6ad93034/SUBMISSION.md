# SUBMISSION：演示稿生成与编辑器（ppt-6ad93034 v2）

## 好任务

- **作品名**：演示稿生成与编辑器（Deck Builder & Editor）
- **一句话**：大纲 JSON 一键生成为可编辑的演示稿源，之后用命令增删页、改标题要点、调页序，每一步自动留版本记录和快照，新旧版本还能做逐页 diff。
- **解决的问题**：学术 PPT 从大纲到成稿要反复"手动插页、拖顺序、改标题"，改完说不清哪版改了哪里；本 Skill 把 PPT 当文本文件管理——生成、编辑、版本记录、改稿对照四个环节都是纯文本命令，可重复、可回滚，最后可选转成真正可编辑的 .pptx。

## 好作品

- **使用方法**：
  1. `python -X utf8 deck_build.py 大纲.json --out slides.md --check`（或 `--from-slides 旧文本稿.md`）生成演示稿源（Marp 兼容 Markdown，`---` 分页，`# ` 标题，`- ` 要点，`<!-- -->` 讲稿）；
  2. `python -X utf8 deck_edit.py slides.md <add-page|delete-page|set-title|add-bullet|remove-bullet|move-page|reorder> …` 编辑，每次操作追加 `版本记录.jsonl` 并保存 `版本/vNNN.md` 快照，`history` 查看版本列表；
  3. `python -X utf8 slide_diff_report.py 旧版.md 新版.md` 生成逐页 diff（✅/✏️/➕/➖ + `+/-` 改动行 + 评审关注点），输入可为演示稿源或旧版 `## 第N页` 文本稿；
  4. 需要 pptx：`python -X utf8 deck_to_pptx.py slides.md --out slides.pptx`（需 python-pptx；文字为文本框，讲稿在备注栏）。

- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/ppt-6ad93034

## 好效果

- **示例**（均为**模拟**数据，`示例输出.md` 为实际运行输出）：
  - 生成：6 页大纲 JSON → `slides.md`，14 条要点、6/6 页带讲稿，`--check` 回读一致；
  - 编辑：连续 6 条命令（插入要点、改标题、末尾加要点、新增 Q&A 页、移页、删要点）→ 7 页，`版本记录.jsonl` 记录 v1–v6（每条含时间、命令、变更摘要、页数前后、内容哈希），`版本/` 下 v000–v006 共 7 份快照；
  - 改稿对照：生成版 vs 编辑版 → 改动 5/7 页、13 行、变动率 57%，评审关注点按改动量排序；旧版 `## 第N页` 文本稿示例输出与 v1 完全一致（逐行比对 0 差异）；
  - pptx 转换（可选）：编辑后 7 页 → `.pptx`，回读 14 个文本框、0 张图片、338×190 mm，讲稿写入备注（python-pptx 1.0.2；产物放临时目录验证后删除，不进包）。
- **局限**：
  - 编辑操作针对标题/要点/讲稿/页序等结构，不处理版式、配色、图片；
  - diff 按页码对齐，调页序会显示为"修改 + 新增/删除"，不跟踪页面身份；只比标题与要点；
  - Marp / pandoc 渲染转换路径本机未安装，未实跑；Marp 的 `--pptx` 导出是图片型幻灯片，文字不可编辑，需要文字型 pptx 请用 `deck_to_pptx.py`；
  - 版本记录是本地文件（jsonl + 快照），不是 git；多机协作仍建议配合 git。
