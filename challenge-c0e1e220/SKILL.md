---
name: experiment-judge
description: 科研组间比较的统计分析 Skill（v3.1）。触发：案例给出带缺失/重复/异常值的实验或公开数据快照（CSV 宽表、group,value 长表或 SQLite），要求回答"组间有没有差异、差异多大、多确定"，并交付可复核的描述统计、假设检验、效应量、置信区间与结论解释。做法：先逐行报告缺失/重复/异常（默认只报告不删），做 K² 正态性与 Brown-Forsythe 方差齐性检验，按结果自动选 Welch t / Mann–Whitney U / 配对 t+Wilcoxon / ANOVA / Kruskal–Wallis / 卡方 / 相关分析，输出效应量与置信区间，p 值纯标准库自算并交叉核对，字段单位与数据库字段口径随行输出，结果写入 --json。
---

# SKILL：实验组间裁判（科研统计分析 v3.1）

## 触发条件
- 任务是比较两组或多组（独立、配对）的某个指标，分析两列数值的相关，或检验分类变量之间的关联；
- 数据来自实验记录、公开数据快照（宽表：多个数值列 + 一个类别列）、数据库导出或 SQLite 文件；
- 要求交付：描述统计（含单位）、假设检验、效应量与置信区间、p 值、可直接写进报告的结论，以及可复算的清洗与检验记录。

不适用：实验方案设计与样本量估算（本 Skill 不做功效规划）、重复测量/协变量模型、论文写作。

## 输入与读取顺序
平台运行时输入：`/input/case.json`（含 case_id 与 output_contract）、`task.md`、数据文件、数据字典。先读完 `case.json` 与 `task.md`，再按字典核对每个字段的单位与类型，最后看数据文件本身；字段单位拿不到时在 `--unit` 留空并在结果中如实标注，不猜。

## 数据形态路由
| 数据形态 | 处理 |
|---|---|
| 长表 `group,value`（每行一个观测） | 直接运行脚本 |
| 宽表（多个数值列 + 类别列，如公开数据快照） | 先在 `/app/work` 把"类别列 + 目标数值列"整理成长表（`group,value`），保持行序并记录转换；**重复记录按宽表整行判定**（脚本在长表下报出的"同组同值"只是重复候选，数值型数据同组同值很常见） |
| 两列数值的相关 | `--corr`，取 CSV 前两列 |
| 配对设计 | 整理成 `pair,group,value` 三列，加 `--paired` |
| 分类数据 | `--categorical`，或由脚本按非数值占比自动识别 |
| SQLite 文件 | `--sqlite --table 表 --group-col 列 --value-col 列`，或 `--sqlite --sql "SELECT 组列, 值列 FROM 表"`（宽表可直接查两列，无需转长表；行号为查询结果序号） |
| JSON 内嵌数据 | 落成临时 CSV 后按上述路径处理 |

## 命令
```bash
python -X utf8 experiment_judge.py 数据.csv --auto --unit "保持率 %" --case-id <case_id> --json result_script.json
python -X utf8 experiment_judge.py 数据.db --sqlite --sql "SELECT 组列, 值列 FROM 表" --auto --unit "<单位>" --json result_script.json
```
- 组间比较一律加 `--auto`：按"配对结构 → 正态性 → 方差齐性"选检验并打印依据；不加 `--auto` 时两组固定 Welch t、多组固定 ANOVA，仅在任务明确指定方法时使用。
- `--dedup drop` / `--outlier drop` 才删除重复或 IQR 异常值，默认只报告。清洗口径会改变检验选择与结论，口径及删除数量必须写进结果。
- 置换检验（默认 10000 次）与 η² bootstrap 的随机种子固定为 42，复跑一致；样本量大时可用 `--skip-perm` 节省时间。

## 输出
每次运行依次给出：数据清洗报告（缺失、非数字、重复候选、IQR 异常值及处置口径，逐行列出、超 10 行截断但完整保存在 JSON）→ 字段口径（单位、来源；SQLite 另有表/列/类型/NULL 计数报告）→ 分组统计 → 统计假设检验（各组 K² 正态性，n<8 标注不可靠；Brown-Forsythe 方差齐性）→ 自动选检验依据 → 检验中间量（SE、df、t/F/H/χ²）→ p 值（不完全 Beta/Gamma 自算，数值积分交叉核对，置换检验作非参数参考）→ 均值差/差值 CI → 效应量及 CI（Cohen's d、dz、rank-biserial、η²/ω² 与 η² bootstrap CI、η²_H、Cramér's V、Fisher z CI）→ 两两比较（Bonferroni 校正）→ 结论表述（哪组高、差多少、区间、效应量；不显著时给出区间并说明不显著≠无差异）→ 图表选择建议。

`--json` 结构：`schema`、`case_id`、`input`、`unit`、`environment`、`args_echo`、`cleaning`（逐行日志与策略）、`mode`、`result`（统计量、`assumption_checks`、`test_selection`）、`status`（`ok` / `ok_not_significant`）、`uncertainty`、`sources`。

## 退出码与失败处理
| 情况 | 处置 |
|---|---|
| 文件不存在、数据库无法连接、表或列名错误 | 报错退出（exit 1），列出实际表/列，不硬算；result.json 写 `failed` 与原因 |
| CSV 表头无 `group`/`value` 列 | 报错并提示先整理成长表或改用 `--sqlite --sql` |
| 组数不足、组内样本 <2、组内方差为 0 | 报错退出，说明数据退化，不给结论 |
| 数值列混入非数字 | 带行号报错；若该列本就是分类字段，改用 `--categorical` |
| 样本量小（n<8）、期望频数 <5、Mann–Whitney 正态近似 | 如实标注"近似偏粗/不可靠"，以效应量方向与区间为主，写入 uncertainty |
| 字段单位或口径不明 | `--unit` 留空，输出提示"未提供单位"，在结果 uncertainty 中注明 |
| 任务要求的比较无法由数据支持（如重复测量、协变量） | 不套用不匹配的方法；在 result.json 说明限制并给出可做的部分结果 |

## result.json 写法
- 以 `case.json` 的 `output_contract` 为骨架逐字段填值（如描述统计、假设检验、所用检验及依据、效应量与 CI、p 值、清洗记录、结论、待确认事项），加 `case_id`、`status`、`sources`、`uncertainty`、`change_records`；脚本 JSON 复制到 `/app/output` 后以相对路径引用。
- 只引用本次运行实际产出且存在的文件；未产出或失败的字段写 `null` 并说明原因。
- 案例要求出图时，按图表选择建议用运行环境已有的绘图库绘制并保存到 `/app/output`，在 result.json 中引用相对路径；无法绘制则写明。
- 任何文件、日志、示例中不得出现本机绝对路径。

## 包内文件
`experiment_judge.py`（主脚本，纯标准库）、`README.md`、`示例输入/`（8 个模拟样例，含 SQLite 文本 dump）、`示例输出-模拟/`（7 份结构化结果 JSON）、`示例输出.md`（实跑记录）。示例均为模拟数据，不是正式案例答案。
