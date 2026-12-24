# SUBMISSION：循环数据哨兵（challenge-a0e888fa v2.4）

## 好任务

- **作品名**：循环数据哨兵（Cycle Data Sentinel v2.4）
- **解决的问题**：转录或仪器导出的科研数据表在进入统计前带有存储/编码类故障——全角数字、千分位、编码回退、缺失写法不一、`ND` 与真值 0 混同、重复录入、同一指标单位混录、报告数字与结果表对不上。常见做法是按均值一填、整行删除或直接覆盖原文件，使下游分析把清洗差异误当成实验现象。本作品把清洗决策全部显式化：每个字段的处理有规则和依据，每条动作带原始行号可回溯，报告数字与结果表逐行对账。

## 好作品

- **使用方法**：
  1. 读案例的 `case.json`（output_contract）、`task.md`、数据字典与清洗工单，再读数据文件本身；
  2. 把字典写进 `rules.json`（`synonyms` / `na_tokens` / `lod_tokens` / `unit_scale`，填法见 `数据字典模板.json`）；
  3. 运行 `python -X utf8 clean_loop_data.py 数据.csv 输出目录 --target-unit <字典给定单位> --rules rules.json --json result_script.json --case-id <case_id>`；多指标宽表逐指标以 `--passthrough` 运行（保留全部原始列）后合并 flag，字典 QC 上下限以 `--qc-min/--qc-max` 传入；
  4. 按 `output_contract` 写 `result.json`，只引用实际产出的文件。
- **关键设计**：
  - 不插补、不推断、不删行：缺失 `missing`、低于检出限 `below_lod`、单位待确认 `pending`、异常 `outlier`、QC 越界 `qc_invalid`、重复 `duplicate` 全部保留并以 flag 标记；
  - 重复按规范化主键（大小写/空格/全角）识别，含非相邻重复；主键相同而内容不同时提示人工确认；
  - 单位只按字典倍率换算，报告给出 factor/inverse 成对映射表；未登记单位标 `pending`；
  - 编码按 UTF-8(BOM)/UTF-8/GBK 回退并记录；全角、千分位、科学计数法可解析；行列数不符的损坏行截断并计数；
  - 质量报告的计数由清洗后表格重新统计对账，不一致时 status 如实降级为 `partial_report_mismatch`；
  - `--target-unit` 必填且来自字典，输出目录必填，输入文件只读。
- **适用条件**：带数据字典与清洗工单的表格型科研数据；"主键 + 数值 + 单位"序列可直接运行，多指标宽表按 SKILL.md 流程逐指标处理。
- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/challenge-a0e888fa

## 好效果

以下为本机实跑（Python 3.12.14，纯标准库），完整记录见 `示例输出.md`：

- **默认口径**（循环容量模拟数据 11 行）：mAh→mAh/g 按质量换算并留映射表；2 缺失标 `missing`、1 非相邻重复标 `duplicate`、2 异常标 `outlier`，11 行全部保留；报告与清洗表一致性自检通过，status=ok。
- **外置规则**（脏数据模拟）：千分位与全角解析成功；`ND`、`<0.01` 标 `below_lod` 区别于缺失；非相邻重复抓出；ug/mL→mg/L 按规则换算；不给规则时同一数据 4 行全部 `pending` 拒绝换算（对照说明"单位不明不硬算"）。
- **模拟隐藏案例**（多指标宽表，注入 9 类故障）：按 SKILL.md 流程执行，全角、千分位、近似重复、缺失写法、检出限写法、未登记单位、超 QC 范围、分布异常全部识别且原值未改动，报告计数与清洗表自检通过，result.json 按 output_contract 填值且只引用存在的文件。
- **自测**：`self_test.py` 14 个变体全部通过，覆盖正常路径与缺文件、空文件、损坏行、全缺失、单位不明、缺参数等降级路径。
- **与基础 Agent 的差异**：基础 Agent 通常给出一段通用脚本并直接输出清洗后的数值；加载本 Skill 后产出"清洗表（含 flag 与原始行号）+ 审计日志 + 字段级质量报告 + 规则文件 + result.json"，缺失与未检出不被填补或混同，报告数字可按行核对。平台对照结果以正式评测为准，此处不预设分值。
- **局限**：异常判定为单变量 MAD，物理上下限只按字典给定的 QC 范围判定、不自行推断；宽表仍逐指标运行后合并 flag；单位换算仅支持线性倍率与按质量换算；分隔符错位不可识别。
