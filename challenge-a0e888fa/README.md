# 循环数据哨兵 v2.4 · 使用说明

纯标准库 Python 脚本，把带故障的科研数据表做审计式清洗：**不插补、不推断、不删行**，每条动作写带原始行号的审计日志，生成字段级质量报告并与清洗后表格自检一致。规则来自数据字典与清洗工单（外置 `--rules`），单位只按字典换算并留可逆映射表。

## 快速开始
```bash
python -X utf8 clean_loop_data.py 数据.csv 输出目录 --target-unit "mg/L" --rules rules.json --json result_script.json --case-id case-01
```
- `--target-unit` 必填，取自数据字典（不设默认单位）。
- 输出目录必填，不要指向输入文件所在目录；输入文件不会被修改。

## 参数
| 参数 | 默认 | 作用 |
|---|---|---|
| `--target-unit` | 必填 | 目标单位，来自字典 |
| `--rules` | 内置 | 外置规则 JSON：`synonyms` / `na_tokens` / `lod_tokens` / `unit_scale` |
| `--dedup` | key | key=按主键识别全部重复（含大小写/空格/全角差异），保留首条；adjacent=仅相邻完全重复；off=不去重 |
| `--trend-aware` / `--trend-run` | 关 / 3 | 连续 ≥K 点同向越界改标 `trend`（疑似真实阶跃，需人工确认） |
| `--qc-min` / `--qc-max` | 无 | 字典 QC 上下限（目标单位口径，含边界）；换算后越界标 `qc_invalid`，不参与 MAD 与统计 |
| `--passthrough` | 关 | 宽表模式：清洗表原样保留全部原始列，再追加换算值、`flag`、`source_row` |
| `--merge` / `--merge-key` | 无 | 第二张表按主键跨表对齐，数值冲突逐条列出，不自动取舍 |
| `--json` / `--case-id` | 无 | 结构化结果输出路径 / 案例标识 |

## 输出文件
- `清洗后数据.csv`：`cycle`（主键）、换算后的数值列、`flag`、`source_row`（原始行号）。flag 取值：ok / trend / outlier / qc_invalid / below_lod / missing / pending / duplicate。加 `--passthrough` 时原始列全部保留在前。
- `audit_log.txt`：头部含版本、输入 sha256、规则来源、去重策略；每行 `行号 | 字段 | 原值 | 动作 | 理由`。
- `quality_report.txt`：行数、flag 分布、字段级计数、MAD 稳健界、单位换算映射表（factor/inverse）、统计口径与图表建议、一致性自检结果。
- `--json`：`case_id`、输入 sha256、编码、规则来源、flag 计数、`unit_map`、`merge`、`outputs`（仅文件名）、`status`、`uncertainty`、`sources`。

## 退出码
0 完成；1 数据或参数错误（缺文件、缺列、质量缺失、无有效数值、编码不可解）；2 命令行用法错误（如缺 `--target-unit`）。

## 多指标宽表
脚本一次处理一个数值列。对每个指标用 `--rules` 的 `synonyms` 把该列映射为 `cap_value`，加 `--passthrough`（保留全部原始列）与该指标的 `--qc-min/--qc-max` 分别运行，再合并各行的 flag 为 `<指标>_flag`。完整流程见 `SKILL.md`。

## 自查
```bash
python -X utf8 self_test.py
python -X utf8 clean_loop_data.py 示例输入/脏数据-模拟.csv 输出 --target-unit mg/L --rules 示例输入/rules-模拟.json --json result.json
```
`self_test.py` 14 个变体全部通过时打印 `SELF-TEST PASS`；示例输入与 `示例输出-模拟/` 均为模拟数据，仅说明用法。
