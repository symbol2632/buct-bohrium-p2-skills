# 结构抽取师 · 使用说明（v6）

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

## v6 增补（只加不减）

### 新增 1：check_numbers.py —— 数字与单位一致性核查（brief 点名失败模式对症）

brief 明确点名失败模式「数值与单位在搬运中被改写」。v5 无任何核查手段。v6 新增独立脚本：

```powershell
python -X utf8 check_numbers.py slides.md 论文笔记.md --out 数字核查.txt
```

- 用 `NUM_TOKEN_RE` 从 slides.md 抽取「数字+单位」token（如 `141.2 mAh/g`、`93.4%`、`3 wt%`）；
- 每个 token 归一化后在论文笔记原文（归一化后）中做子串回溯；找不到 → 标 ✘「疑似改写/编造，上片前核对」；
- 裸数字（无单位）不查，避免「结果 1」「图 2」类标签误报；
- 退出码：0 全部可溯源 / 1 有疑似改写 / 2 输入缺失或参数错误。

自测三变体（2026-12-21 本机实跑）：
1. 正例：v6 示例大纲 vs 笔记 → 4/4 可溯源，PASS，exit=0；
2. 负例：把大纲中 `93.4%` 篡改为 `93.9%` → 检出 `93.9%` 不可溯源，FAIL，exit=1，其余 3 个 token 仍可溯源（核查按 token 回溯、不猜测语义）；
3. 异常：笔记文件不存在 → exit=2。

示例输出见 `示例输出-模拟/数字核查-模拟.txt`。

### 新增 2：paper_to_outline.py --review 第七维「备注独立性」

v5 讲稿生成恰是「引用页面要点」型，而 brief 要求讲解备注复述页面文字是扣分点。v6 在 --review 中新增第七维：

- 逐页统计备注中复述页面要点（要点前 10 字命中讲稿）的比例，>50% 记 -2 分；
- 扣分同时给出改写建议：「过渡衔接 + 强调点 + 被问时的补充证据」三段式，不复述页面文字；
- `--case-id` 时 result.json 的 main_result 新增 `review_score`、`notes_parroting_pages` 字段，命中页进 uncertainty，不编造。

模拟论文实跑：第 2、6 页各命中 2/3 条 → 各 -2 分，修改清单如实列出，result.json status=partial 含对应 uncertainty 条目。

### 新增 3：render_check.py + 页级金标准模板.json

- `render_check.py`（与 ppt-710fbc72 的 deck_render_check.py 同源）：pptx×渲染 PDF 逐页核对（页数 + 标题归一化子串比对）。pymupdf 优先，pypdf 降级仅核页数；支持 `--pdf-text` 传入 `---PAGE---` 分页的外部逐页文本。退出码 0/1/2。
- `页级金标准模板.json`：每页验收清单资源（标题/要点数/图表/数字核查项），可直接当 eco 贡献。

模拟论文全链路实跑（本机 PowerPoint COM 真渲染）：8 页 → final.pdf → render_check PASS（8/8 标题一致）。

### 兼容性

- v5 全部参数、输出、流程不变；v6 新维度只在 `--review` / `--case-id` 显式开启时启用；
- `review()` 返回值从 `total` 改为 `(total, n_parrot)`，仅 main() 内部消费，无外部脚本依赖。
