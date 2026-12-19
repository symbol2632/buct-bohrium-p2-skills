# 实验组间裁判 · 使用说明（v3）

环境：Python 3.8+，仅标准库（不依赖 scipy/numpy）。Windows 建议加 `-X utf8`。

## 0. 推荐命令（清洗 + 假设检验 + 自动选检验 + 结构化输出一步到位）
```bash
python experiment_judge.py 数据.csv --auto --unit "保持率 %" --case-id 案例01 --json result.json
```
输出顺序：环境头 → **数据清洗报告**（缺失值/重复记录/IQR 异常值，默认只报告不删）→ 字段口径 → 分组统计 → **统计假设检验**（K² 正态性 + Brown-Forsythe 方差齐性）→ **自动选检验（决策依据）** → 验算区（可手算核对）→ 置信区间 → 交叉核对（数值积分 + 置换检验）→ 效应量含 CI → 人话结论 → 图表选择建议 → 功效/样本量附录 → `--json` 结构化结果。

## 1. 场景路由
| 数据形态 | 命令 |
|---|---|
| 两组/多组独立样本 | `experiment_judge.py 数据.csv --auto --unit … --case-id … --json …` |
| 配对设计（pair,group,value 三列） | `experiment_judge.py 数据.csv --paired --no-plan` |
| 三组及以上 | 同独立样本命令，脚本自动 ANOVA/Kruskal–Wallis + Bonferroni 两两比较 |
| 分类数据（合格/偏好等） | `experiment_judge.py 数据.csv --categorical`（或自动识别） |
| 两列数值的相关 | `experiment_judge.py 数据.csv --corr` |
| SQLite 数据库 | `experiment_judge.py 数据.db --sqlite --table 表 --group-col 列 --value-col 列` |
| 自定义查询 | `… 数据.db --sqlite --sql "SELECT 组列, 值列 FROM 表"` |
| 只做功效规划 | `experiment_judge.py --plan --delta 2.5 --sd 1.3` 或 `--plan 预实验.csv` |

## 2. 常用参数
| 参数 | 默认 | 作用 |
|---|---|---|
| `--auto` | 关（推荐开启） | 按正态性/方差齐性/配对结构自动选检验，决策依据打印并写入 JSON |
| `--unit` / `--case-id` | 无 | 单位口径与案例标识，全程随统计量输出 |
| `--dedup` / `--outlier` | report | 重复记录/异常值处理策略：report 只报告 / drop 删除 |
| `--paired` / `--categorical` / `--corr` | 关 | 配对设计 / 强制分类（卡方+Cramér's V）/ 相关分析模式 |
| `--sqlite` / `--table` / `--group-col` / `--value-col` / `--sql` | 无 | SQLite 数据源（自动打印字段口径报告） |
| `--alpha` | 0.05 | 显著性水平，置信区间与检验同步使用 |
| `--nboot` / `--seed` | 2000 / 42 | η² bootstrap 次数与随机种子（seed 固定保证复跑一致） |
| `--skip-perm` / `--nperm` | 关 / 10000 | 置换检验开关与次数 |
| `--no-plan` / `--power` / `--nlist` | 关 / 0.8 / 4,…,20 | 功效附录开关与参数 |

## 3. 退出码
- 0：计算完成；
- 1：数据文件不存在、组数/配对数不足、方差为 0、非数字值（数值模式报错带行号并提示 --categorical）、数据库连接/表/列错误（附实际表列清单）、参数取值非法；
- 2：命令行用法错误。

## 4. 怎么读结果
- 先看**清洗报告**与**字段口径报告**：缺什么、删了什么、单位对不对——口径不同结论可能不同，两版都跑并对照；
- 再看**统计假设检验**与**自动选检验依据**：脚本选了什么检验、为什么选，JSON 的 `assumption_checks`/`test_selection` 可复核；不同意可以不用 `--auto`，手动指定路径；
- 人话结论：显著时看哪组高、差多少、效应量及其 CI；不显著时看置信区间——区间窄且贴 0 才敢说"基本没差别"；
- 多组结果报 η²/ω²（或 η²_H），分类报 Cramér's V，相关报 r 及其 CI——口径在输出里都写明；
- 报告引用数字时带上 `--unit` 的单位口径；`--json` 可直接作为复核与归档依据。

## 文件
| 文件 | 作用 |
|---|---|
| `experiment_judge.py` | 主脚本（纯标准库） |
| `示例输入/` | 10 个模拟样例：两组/三组配方/预实验/脏数据（v2 沿用），三组大样本正态/偏态、配对设计、分类偏好、相关数据、数据库-模拟.sql（v3 新增） |
| `示例输出.md` | 八个场景实跑记录 + 分布函数对拍 + 边界测试 |
| `示例输出-模拟/` | 八份结构化 result JSON |

示例均为模拟数据，不是正式案例答案。
