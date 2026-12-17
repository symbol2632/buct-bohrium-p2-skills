# 系列图素材与风格统一 Skill · 使用说明

入口 `SKILL.md`（强执行型流程：读案例 → 固化样式配置 → 逐图统一 → 脚本核对 → 重试 → PNG 预览与 result.json）。

## 快速开始（平台运行时）

```bash
# 1 解析案例
python scripts/case_parser.py /input/case.json --task-md /input/task.md --input-dir /input --out /app/work/case_plan.json
# 2 生成样式配置与素材对应（填写待确认项后删除 _todo）
python scripts/series_style.py init /app/work/case_plan.json --out /app/output/style_config.json
# 3 逐图统一：SVG 用 apply；位图 / 新增图按 SKILL.md 3.1/3.2 模板调生图模型，SVG 结果再 apply
python scripts/series_style.py apply /app/output/style_config.json /input/figures/fig1.svg /app/output/figures/unified_fig1.svg
# 4 核对
python scripts/series_style.py check /app/output/style_config.json /app/output/figures/unified_*.svg --out /app/output/style_check.json --md /app/output/style_check.md
# 5 PNG 预览（案例要求时）
python scripts/series_style.py png /app/output/figures/unified_fig1.svg /app/output/figures/unified_fig1.png
# 6 result.json
python scripts/write_result.py init /app/work/case_plan.json --out /app/work/result_values.json
python scripts/write_result.py write /app/work/case_plan.json /app/work/result_values.json --output-dir /app/output
```

## 文件分工

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 执行流程、硬规则、两张提示词模板、核对清单、重试、产出清单 |
| `scripts/case_parser.py` | 发现式解析 case.json / task.md（图稿列表、素材、参考样式、交付格式） |
| `scripts/series_style.py` | `init` 配置骨架（含素材注入开关）；`apply` 确定性套用样式到 SVG 并注入素材图标；`check` 逐图核对（含素材落实与圆角）；`png` 转预览 |
| `scripts/write_result.py` | 按 output_contract 生成 / 校验 result.json |
| `示例输入/` | 模拟 case.json、task.md、4 张图稿 SVG、2 个图标素材 |
| `示例输出.md` / `示例输出-模拟/` | 实跑记录与产物（统一后 4 张 SVG、配置、素材对应、核对报告、result.json、提示词示例） |

## 适用范围
- 适用：多张科研图的配色 / 字体 / 线宽 / 画布 / 对象画法统一，素材（图标）复用，新增或替换图沿用已确认样式
- 不处理：创造科学内容、改写文字、改变案例指定的布局方向与节点数量

完整实跑记录见 `示例输出.md`。
