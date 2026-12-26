# 实验组间裁判 v3.2 · 使用说明

环境：Python 3.8+，仅标准库（不依赖 scipy/numpy）。Windows 建议加 `-X utf8`。

## 0. 推荐命令
```bash
python experiment_judge.py 数据.csv --auto --unit "保持率 %" --case-id 案例01 --json result.json
python experiment_judge.py 数据.db --sqlite --sql "SELECT 组列, 值列 FROM 表" --auto --unit "MPa" --json result.json
```
输出顺序：环境头 → 数据清洗报告（缺失/重复候选/IQR 异常值，默认只报告不删）→ 字段口径 → 分组统计 → 统计假设检验（K² 正态性 + Brown-Forsythe 方差齐性）→ 自动选检验依据 → 验算区 → 置信区间 → 交叉核对（数值积分 + 置换检验）→ 效应量含 CI → 两两比较 → 结论 → 图表选择建议 → `--json`。

## 1. 数据形态路由
| 数据形态 | 命令 |
|---|---|
| 两组/多组独立样本（`group,value` 长表） | `experiment_judge.py 数据.csv --auto --unit … --case-id … --json …` |
| 宽表快照（多数值列 + 类别列） | 先整理成 `group,value` 长表再运行；重复记录按宽表整行判定 |
| 配对设计（`pair,group,value` 三列） | `experiment_judge.py 数据.csv --paired --auto` |
| 分类数据 | `experiment_judge.py 数据.csv --categorical`（或自动识别） |
| 两列数值的相关 | `experiment_judge.py 数据.csv --corr`（取前两列） |
| SQLite | `experiment_judge.py 数据.db --sqlite --table 表 --group-col 列 --value-col 列` 或 `--sql "SELECT 组列, 值列 FROM 表"` |

## 2. 参数
| 参数 | 默认 | 作用 |
|---|---|---|
| `--auto` | 关 | 按正态性/方差齐性/配对结构自动选检验，决策依据打印并写入 JSON；组间比较建议始终开启 |
| `--unit` / `--case-id` | 无 | 单位口径与案例标识，随统计量输出 |
| `--dedup` / `--outlier` | report | 重复记录/异常值处理：report 只报告 / drop 删除 |
| `--paired` / `--categorical` / `--corr` | 关 | 配对 / 分类 / 相关模式 |
| `--sqlite` / `--table` / `--group-col` / `--value-col` / `--sql` | 无 | SQLite 数据源（自动打印字段口径报告） |
| `--alpha` | 0.05 | 显著性水平，检验与置信区间同步使用 |
| `--nboot` / `--seed` | 2000 / 42 | η² bootstrap 次数与随机种子 |
| `--skip-perm` / `--nperm` | 关 / 10000 | 置换检验开关与次数 |
| `--json` | 无 | 结构化结果输出路径 |

## 3. 退出码
0：计算完成；1：数据文件不存在、组数/配对数不足、方差为 0、非数字值、数据库连接/表/列错误、参数取值非法；2：命令行用法错误。

## 4. 怎么读结果
- 先看清洗报告与字段口径：缺了什么、删了什么、单位对不对；
- 再看假设检验与选检验依据：脚本选了什么检验、为什么；不同意可不用 `--auto` 手动指定；
- 显著时看哪组高、差多少、效应量及其 CI；不显著时看置信区间——区间窄且贴 0 才可说"基本没差别"；
- 多组报 η²/ω²（或 η²_H），分类报 Cramér's V，相关报 r 及其 CI；`--json` 可直接作为复核与归档依据。

## 文件
| 文件 | 作用 |
|---|---|
| `experiment_judge.py` | 主脚本（纯标准库） |
| `示例输入/` | 8 个模拟样例：两组保持率、脏数据、三组大样本正态/偏态、配对设计、分类偏好、相关数据、数据库-模拟.sql |
| `示例输出.md` | 实跑记录 |
| `示例输出-模拟/` | 7 份结构化 result JSON |

示例均为模拟数据，不是正式案例答案。
