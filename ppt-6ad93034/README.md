# 演示稿生成与编辑器 · 使用说明

四步：生成 → 编辑（带版本记录）→ 改稿对照 → 汇总 result.json。全部纯文本，不产 .pptx 进包。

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

## 4. 汇总 result.json（平台契约）
```bash
python -X utf8 deck_result.py --case-id <案例ID> --deck slides.md --out result.json --pptx slides.pptx --preview-status rendered --source "论文标题"
```
汇集主结果统计、页级证据映射、渲染与版本记录；缺证据/缺 pptx/未渲染时 status 自动降为 partial，缺口写进 uncertainty。

## 5. 转成可编辑 pptx（可选）
```bash
pip install python-pptx
python -X utf8 deck_to_pptx.py slides.md --out slides.pptx
```
文字是文本框、讲稿在备注栏；产物不要放进提交包。渲染预览可用 Marp CLI（`marp slides.md --pdf`），本机未安装未实跑。

## 文件
| 文件 | 作用 |
|---|---|
| `deck_build.py` | 大纲 JSON / 文本稿 → 演示稿源（含页级证据） |
| `deck_edit.py` | 结构化编辑 + 版本记录.md + 快照 |
| `slide_diff_report.py` | 新旧版本逐页 diff（原功能，兼容新旧两种格式） |
| `deck_result.py` | 汇总 result.json（case_id / 证据映射 / 渲染与版本记录 / 不确定性） |
| `deck_to_pptx.py` | 可选：演示稿源 → 可编辑 pptx |
| `deck_source.py` | 演示稿源读写（被上面五个脚本共用） |
