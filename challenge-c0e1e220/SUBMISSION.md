# SUBMISSION：实验组间裁判（challenge-c0e1e220 v3.2）

## 好任务

- **作品名**：实验组间裁判（Experiment Judge v3.2）
- **解决的问题**：科研人员拿到的是带缺失、重复、异常值的测量表或数据库导出，要回答"组间有没有差异、差异多大、有多确定"。常见失误包括：缺失值当 0 或整行删除不说明、异常值未识别直接进均值、三组数据塞进两样本 t 检验、正态性与方差齐性从未检验、只报 p 值不报效应量与置信区间、多重比较不校正、字段单位与类型无人交代。本作品把清洗口径、假设检验、检验选择、效应量、区间和结论放进同一份可复算的输出。

## 好作品

- **使用方法**：
  1. 读 `case.json`（output_contract）、`task.md` 与数据字典，核对字段单位与类型；
  2. 长表 `group,value` 直接运行；宽表先整理成长表（重复记录按宽表整行判定）；SQLite 用 `--sqlite --table … --group-col … --value-col …` 或 `--sql "SELECT 组列, 值列 FROM 表"` 直读；配对 `--paired`，分类 `--categorical`，相关 `--corr`；
  3. 组间比较一律加 `--auto`：`python experiment_judge.py 数据.csv --auto --unit "<单位>" --case-id <case_id> --json result_script.json`；
  4. 按 `output_contract` 写 `result.json`，只引用实际产出的文件。
- **关键设计**：
  - 清洗前置且默认只报告不删：缺失、非数字、同组同值（重复候选）、IQR 异常值逐行列出，`--dedup drop` / `--outlier drop` 才删除，口径与删除数量随结果输出；
  - 每次运行做 D'Agostino–Pearson K² 正态性（n<8 标注不可靠）与 Brown–Forsythe 方差齐性检验，`--auto` 按"配对结构 → 正态性 → 方差齐性"选检验并打印依据；
  - 检验覆盖 Welch t、Mann–Whitney U、配对 t + Wilcoxon、单因素 ANOVA、Kruskal–Wallis、卡方独立性、Pearson + Spearman 相关；效应量与设计匹配（d、dz、rank-biserial、η²/ω² 及 bootstrap CI、η²_H、Cramér's V、Fisher z CI），多组两两比较做 Bonferroni 校正；
  - p 值由不完全 Beta/Gamma 函数自算，数值积分与置换检验交叉核对；随机种子固定，纯标准库，换机复跑一致；
  - SQLite 直读并打印表/列/类型/NULL 计数的字段口径报告；连接、表、列错误均报错并列出实际表列。
- **适用条件**：两组或多组独立样本、配对设计、分类列联表、两列数值相关；数据为 CSV 或 SQLite。不适用：重复测量与协变量模型、实验设计与样本量估算。
- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/challenge-c0e1e220

## 好效果

以下为本机实跑（Python 3.12.14，纯标准库），完整记录见 `示例输出.md`，结构化 JSON 见 `示例输出-模拟/`：

- **两组**：涂层 A/B 保持率各 8 个样本 → K² 不拒绝正态、BF 判方差齐 → Welch t：t=−3.912、df=13.685、p=0.00163，均值差 95% CI [−3.97, −1.15]（保持率 %），d=−1.956（CI [−3.15, −0.77]）；数值积分 p 一致，置换 p=0.00330 方向相同。
- **清洗口径与检验选择联动**：脏数据（1 缺失 + 1 重复 + 异常值 99.9）在异常值保留时，样品A 标准差被撑到 36.37，Welch t 给出 p=0.427；假设检验判定"一组不可判定正态"后改走 Mann–Whitney U：p=0.0454、rank-biserial r=−0.667；`--outlier drop` 后 p=0.00431、r=−1.000。两个口径的决策依据与删除数量均打印。
- **三组大样本（n=40×3）**：异常值保留 → BF 判方差不齐 → Kruskal–Wallis（H=15.11，p=0.00052，η²_H=0.112）；异常值删除 → 正态且方差齐 → ANOVA（F=9.149，p=0.00020，η²=0.1362，bootstrap 95% CI [0.0415, 0.2765]）+ Bonferroni 两两比较。
- **偏态大样本**：三组指数分布 → Kruskal–Wallis H=24.19、p=0.00001、η²_H=0.151。
- **配对**：12 对含缺一侧与空值 → 有效 9 对，配对 t=−8.137、df=8、p=0.00004，差值 CI [−3.77, −2.11]，dz=−2.712；Wilcoxon p=0.00915。
- **分类与相关**：工艺×等级 χ²=10.05、p=0.0066、Cramér's V=0.224；40 对龄期-强度 Pearson r=+0.9368，95% CI [+0.883, +0.966]。
- **SQLite**：从文本 dump 建库后 `--sqlite` 读出 16 行，字段口径报告列出 2 张表共 5 列的类型与 NULL 计数，统计结果与 CSV 路径一致。
- **模拟隐藏案例**：宽表快照（61 行，注入缺失/重复/异常）按流程转长表运行，K² 判一组非正态 → Kruskal–Wallis H=49.94、η²_H=0.841；SQLite 路径复跑得到同一 H 值；result.json 按 output_contract 填值且只引用存在的文件。
- **精度对拍**：χ² 上尾 p 三组表值均 0.05000；t 临界值 df=10 为 2.228；F(3,20) 3.098 → 0.0500。
- **与基础 Agent 的差异**：基础 Agent 通常直接对原始数值做 t 检验并只报 p 值；加载本 Skill 后输出包含逐行清洗记录、假设检验、选检验依据、效应量与区间、校正后的两两比较和结构化 JSON。平台对照结果以正式评测为准，此处不预设分值。
- **局限**：p 值自算精度约 1e-5；卡方近似在期望频数 <5 时偏粗（已计数提示，Fisher 精确检验未实现）；Mann–Whitney/Wilcoxon 为正态近似，n<8 偏粗；ANOVA 为经典 F 检验，方差不齐时改走 Kruskal–Wallis，未实现 Welch ANOVA；长表下的"同组同值"只是重复候选，重复记录须按宽表整行判定。
