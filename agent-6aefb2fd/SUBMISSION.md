# SUBMISSION：流水线编排器（agent-6aefb2fd v4）

## 好任务

- **作品名**：流水线编排器（Pipeline Runner）
- **一句话**：用 YAML 定义多步骤分析的步骤 DAG，按依赖顺序执行；按产物 SHA-256 断点续跑，上游产物没变下游不重跑；每步留下日志、检查点结果和哈希，收尾给出可追溯的产物哈希链报告。
- **解决的问题**：科研数据分析通常是"导入 → 清洗 → 统计 → 作图 → 报告"的多步链条，中途失败就要从头再来；报告只给结论时，说不清清洗掉了多少行、基于哪一版数据。本工具让每一步的输入、规则脚本、产物和执行记录都留下来，报告数字可以沿哈希链回到具体的数据文件。

## 好作品

- **使用方法**：
  - 写 `pipeline.yaml`（每步 `id`/`cmd`/`deps`/`outputs`，可选 `check`），步骤脚本放 `steps/`；
  - 脚本与 `SKILL.md` 同目录（Harbor 下为 `/skills/weekly-skill/`）；`python pipeline_runner.py pipeline.yaml --workdir work`；中断或失败后重跑同一条命令，自动跳过已完成且产物未变的步骤；
  - `--force <步骤 id>` 强制重跑某步，下游按产物哈希决定是否重跑。
- **输出**：各步产物、`logs/<id>.log`、`pipeline_state.json`，以及 stdout 中的产物哈希链报告（步骤 → 产物 → SHA-256 前 8 位、日志哈希、耗时）。
- **正式案例**：按 `SKILL.md` 的执行流程——读 `/input/case.json` 与 `task.md` 及数据字典，在 `/app/work` 下写步骤脚本与 pipeline 并运行，产物放入 `/app/output`，按案例 `output_contract` 写 `result.json`（文件字段只引用实际生成的文件，缺失与失败分别说明）。
- **依赖**：Python 3 标准库，无第三方包。
- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/agent-6aefb2fd

## 好效果

- **示例**（模拟数据，`示例输出.md` 为 2026-12-26 实际运行输出）：
  - 五段链 generate → clean(+检查点) → summarize → plot → report 首次执行 exit=0，哈希链列出 5 个数据产物与 5 份步骤日志；
  - 同一命令再跑一次，5 步全部跳过；
  - `--force clean` 后清洗重跑，`cleaned.csv` 哈希不变，summarize/plot/report 跳过；
  - 检查点不通过时在 clean 停止、下游不执行，日志落盘；修正后重跑，generate 跳过、其余步骤执行完成。
- **自测**：`self_test.py` 覆盖 11 个变体（正常链路、断点续跑、--force、产物篡改、步骤失败、检查点失败、依赖成环、未知依赖、状态文件损坏、缺声明产物、pipeline 文件缺失），2026-12-26 实跑 11/11 通过，输出见 `示例输出.md`。
- **对照**：本包未自带与基础 Agent 的对照结果；平台固定案例上的对照由平台生成，此处不列自评分数。
- **局限**：
  - YAML 解析为子集实现，仅支持本工具 schema；
  - 哈希链只覆盖步骤间数据产物，不跟踪步骤脚本本身的改动（改脚本后需 `--force`）；
  - 步骤需写成幂等，非幂等步骤重跑会产生副作用；
  - 编排器不提供清洗规则与统计方法，口径由各案例的步骤脚本决定。
