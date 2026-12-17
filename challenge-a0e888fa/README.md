# 循环数据哨兵 v2 · 使用说明

## 这是什么
纯标准库 Python 脚本：把"脏"的序列数据 CSV（主键 + 数值 + 单位）审计式清洗成带 flag 的干净表，每条动作写带原始行号的审计日志，生成字段级质量报告并与清洗表一致性自检；**默认不插补、不推断缺失/非法源值**，可选六策略对比与趋势感知。

## 快速开始
```bash
# 推荐：外置规则（对应数据字典/清洗工单）+ 口径 + 结构化输出
python -X utf8 clean_loop_data.py 输入.csv 输出目录 --target-unit "mg/L" --rules rules.json --json result.json

# 常用开关
python -X utf8 clean_loop_data.py 输入.csv 输出目录 --dedup key --impute --compare --trend-aware
```

## 参数
| 参数 | 默认 | 作用 |
|---|---|---|
| `--target-unit` | mAh/g | 目标单位；非电化学数据设 mL、mg/L 等（配合列名/单位规则） |
| `--rules` | 内置 | 外置规则 JSON：synonyms / na_tokens / lod_tokens / unit_scale（承接数据字典与工单） |
| `--dedup` | key | key=按主键识别全部重复保留首条；adjacent=仅相邻完全重复；off=不去重 |
| `--impute` | 关 | 显式开启线性插补（默认缺失标 `missing` 保留，不插补不推断） |
| `--trend-aware` / `--trend-run` | 关 / 3 | 连续 ≥K 点同向越界视为疑似真实阶跃，改标 `trend` |
| `--compare` | 关 | 六策略对比表 + 结论稳健性判定（仅评估用） |
| `--json` / `--case-id` | 无 | 结构化结果输出 / 案例标识 |

## 输出文件
- `清洗后数据.csv`：cycle、数值、flag（ok/interpolated/outlier/trend/gap/pending/missing/below_lod/duplicate）、source_row；
- `audit_log.txt`：每条动作（行号/字段/原值/动作/理由），头部含输入 sha256 与策略；
- `quality_report.txt`：字段级统计 + 与清洗表逐行一致性自检；
- `--json`：结构化结果（status / uncertainty / sources）。

## 退出码
0 成功；1 数据/参数错误（缺列、质量缺失、全部行无效、编码不可解）；2 命令行用法错误。

## 怎么读结果
- 先看 `quality_report.txt` 的一致性自检是否"通过 ✓"；
- flag 不是 ok 的行都保留在表里——missing/below_lod/pending 等人工处理，outlier 结合物理上下限判断，duplicate 主键冲突要确认以哪条为准；
- 结论（保持率/衰减）只基于 ok/interpolated/trend 行；换 `--impute`/`--outlier 策略` 后结论是否变化，用 `--compare` 回答。
