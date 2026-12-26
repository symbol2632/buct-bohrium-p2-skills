# 演示稿生成与编辑器 · 使用说明（v6）

五步：生成 → 编辑（带版本记录）→ 改稿对照 → 数字溯源核对 → 汇总 result.json（可选：转成可编辑 pptx，支持真实模板）。命令在包根目录执行（脚本与 `SKILL.md` 同目录；Harbor 下为 `/skills/weekly-skill/`）。Skill 资源包全部为文本；运行时生成的 .pptx 与渲染预览放在 `/app/output`。

## 1. 生成演示稿源
```bash
python -X utf8 deck_build.py 示例输入/大纲-模拟.json --out slides.md --check
```
大纲 JSON（`evidence` 是本页对应的论文图/表/章节定位，用于页级证据映射）：
```json
{
  "title": "演示标题",
  "meta": { "presenter": "张三", "date": "2026-12-14", "theme": "default" },
  "pages": [
    { "id": "p1", "layout": "title",   "title": "封面标题", "bullets": ["汇报人：张三"], "note": "开场讲稿", "evidence": "论文标题页" },
    { "id": "p2", "layout": "content", "title": "研究背景", "bullets": ["要点一", "要点二"], "note": "讲稿", "evidence": "论文第1章" },
    { "id": "p3", "layout": "end",     "title": "致谢",     "bullets": ["联系方式"] }
  ]
}
```
已有 PowerPoint 大纲视图复制出来的 `## 第N页` 文本稿：
```bash
python -X utf8 deck_build.py --from-slides 示例输入/旧版-模拟.md --title 钠离子电池正极研究 --out slides.md
```

## 2. 编辑（页码从 1 起）
```bash
python -X utf8 deck_edit.py slides.md show
python -X utf8 deck_edit.py slides.md add-page end "Q&A 备用页" --note "可能被问的问题" 问题一 问题二
python -X utf8 deck_edit.py slides.md set-title 3 "实验方法：固相法合成"
python -X utf8 deck_edit.py slides.md add-bullet 3 "升温速率 5 度每分钟" --at 3
python -X utf8 deck_edit.py slides.md remove-bullet 2 3 --message "背景页太挤"
python -X utf8 deck_edit.py slides.md move-page 7 6
python -X utf8 deck_edit.py slides.md delete-page 5
python -X utf8 deck_edit.py slides.md reorder 1,3,2,4
python -X utf8 deck_edit.py slides.md history
```
每次编辑：先改内存中的结构 → 写入 `slides.md` → 追加一行 `版本记录.md`（Markdown 单行：序号/时间/命令/页数/哈希/摘要）→ 存一份 `版本/vNNN.md` 快照（首次编辑前另存 `版本/v000.md` 原件）。要回滚就把对应快照复制回 `slides.md`。

## 3. 改稿对照
```bash
python -X utf8 slide_diff_report.py 示例输出-模拟/slides.md 示例输出-模拟/编辑后/slides.md
python -X utf8 slide_diff_report.py 示例输入/旧版-模拟.md 示例输入/新版-模拟.md     # 旧格式照常可用
```
| 标记 | 含义 |
|---|---|
| ✅ | 未改动 |
| ✏️ | 修改（相似度 + `- 旧 / + 新`） |
| ➕ / ➖ | 新增页 / 删除页 |

## 4. 数字溯源核对（防"按印象取整/抄错数字"）
```bash
python -X utf8 deck_verify.py slides.md 论文源文-模拟.txt --out 数字核对报告.txt --json 数字核对报告.json
```
先用 pdf-text-tool 等把论文正文提取成 txt，再逐页核对页面里的数字与 图N/表N 引用：
| 标记 | 含义 |
|---|---|
| ✔ | 数字/图号均可在源文找到（全半角/千分位自动归一） |
| ⚠ | 疑似取整/四舍五入（源文 182.6，页面写 183；源文 15.23，页面写 15） |
| ✘ | 源文未找到该数字 / 图号在源文中不存在（疑似抄错或编造） |

exit 0 无硬伤；exit 1 有 ✘——必须逐条回源改正后重跑，不带硬伤交付。

## 5. 汇总 result.json（平台契约）
```bash
python -X utf8 deck_result.py --case-id <案例ID> --deck slides.md --out result.json --pptx slides.pptx --preview-status rendered --source "论文标题" --verify 数字核对报告.json
```
汇集主结果统计、页级证据映射、数字核对结论（number_check）、渲染与版本记录；缺证据/缺 pptx/未渲染/数字核对有硬伤时 status 自动降为 partial，缺口写进 uncertainty。`--verify` 传 deck_verify 的 **JSON** 文件。文件类字段只引用实际存在的文件（pptx、版本记录、快照目录不存在时为 null）。`result.json` 的字段名与必填项以案例 `output_contract` 为准，脚本未覆盖的契约字段按实际产物补齐。

## 6. 转成可编辑 pptx（可选）
```bash
pip install python-pptx
python -X utf8 deck_to_pptx.py slides.md --out slides.pptx                         # 独立 16:9
python -X utf8 deck_to_pptx.py slides.md --out slides.pptx --pptx-template 模板.pptx  # 写入真实模板
```
文字是文本框、讲稿在备注栏；模板模式按占位符类型挑版式写入真实模板、继承母版字体/配色/页脚（封面页的要点写入副标题占位符），不改母版，模板文件里原有的内容页被移除（成品页数 = 演示稿源页数），并逐页回读核对（页数/版式继承/标题填充/要点写入/备注/几何一致性）。版式缺标题或正文占位符时该页不填充，回读核对不一致、exit 1，并在输出中报出"标题填充 x/y 页；要点写入 x/y 页"。产物不放进 Skill 资源包；正式运行时写入 `/app/output` 并保留。渲染预览可用 Marp CLI（`marp slides.md --pdf`），本机未安装未实跑。

## 文件
| 文件 | 作用 |
|---|---|
| `deck_build.py` | 大纲 JSON / 文本稿 → 演示稿源（含页级证据） |
| `deck_edit.py` | 结构化编辑 + 版本记录.md + 快照 |
| `slide_diff_report.py` | 新旧版本逐页 diff（原功能，兼容新旧两种格式） |
| `deck_verify.py` | 逐页数字/图号与论文原文溯源核对 |
| `deck_result.py` | 汇总 result.json（case_id / 证据映射 / 数字核对 / 渲染与版本记录 / 不确定性） |
| `deck_to_pptx.py` | 可选：演示稿源 → 可编辑 pptx（独立 16:9 或 --pptx-template 真实模板） |
| `deck_source.py` | 演示稿源读写（被上面各脚本共用） |
