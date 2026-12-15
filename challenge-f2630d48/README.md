# 文字修正与中英双语排版 Skill · 使用说明

入口 `SKILL.md`（强执行型流程：读案例 → 排版计划 → 调生图模型修图 → 脚本逐字核对 → 重试/兜底 → result.json）。

## 快速开始（平台运行时）

```bash
# 1 解析案例（/input 下有 case.json、task.md、原图）
python scripts/case_parser.py /input/case.json --task-md /input/task.md --input-dir /input --out /app/work/case_plan.json
# 2 排版计划（换行 / 字号）
python scripts/label_guard.py plan /app/work/case_plan.json --out /app/work/label_plan.json
# 3 按 SKILL.md 3.2 模板写提示词，调用生图模型修图 → /app/output/fixed_xxx.png
# 4 读图填 readings.json 后核对
python scripts/label_guard.py verify /app/work/label_plan.json /app/work/readings.json --out /app/output/label_check.json --md /app/output/label_check.md
# 5 兜底（原图 SVG 时最精确）
python scripts/fix_svg_text.py /app/work/label_plan.json /input/原图.svg /app/output/fixed_原图.svg --emit-readings /app/work/readings_svg.json
# 6 result.json
python scripts/write_result.py init /app/work/case_plan.json --out /app/work/result_values.json
python scripts/write_result.py write /app/work/case_plan.json /app/work/result_values.json --output-dir /app/output
```

## 文件分工

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 执行流程、硬规则、提示词模板、核对清单、重试与兜底、产出清单 |
| `scripts/case_parser.py` | 发现式解析 case.json / task.md，列出「待确认」 |
| `scripts/label_guard.py` | `plan` 换行与字号计划；`verify` 逐字核对 + 语言 + 残留 + 非目标视觉项 |
| `scripts/fix_svg_text.py` | SVG 直接改字（兜底①） |
| `scripts/overlay_text.py` | 位图原位盖写（兜底②，需 Pillow；`demo` 自测） |
| `scripts/write_result.py` | 按 output_contract 生成 / 校验 result.json |
| `示例输入/` | 模拟 case.json、task.md、原图 SVG |
| `示例输出.md` / `示例输出-模拟/` | 实跑记录与产物 |

## 适用范围
- 适用：按给定正确文字 / 中英对照表修标签、单位与上下标纠正、长标签换行、中英双语版本排版
- 不处理：自行翻译术语、为缩短文字删减内容、重绘或改动非目标图形

完整实跑记录见 `示例输出.md`。
