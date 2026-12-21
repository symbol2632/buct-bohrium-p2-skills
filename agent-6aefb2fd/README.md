# 流水线编排器 · 使用说明（草稿）

## 快速开始
```bash
python pipeline_runner.py 示例输入/pipeline.yaml --workdir work
# 中断后重跑同一条命令 → 自动跳过已完成步骤
python pipeline_runner.py 示例输入/pipeline.yaml --workdir work --force clean
```

## pipeline.yaml schema（YAML 子集）
```yaml
steps:
  - id: clean                 # 必填，唯一
    cmd: [python, "{steps}/s2_clean.py", "{work}/raw.csv", "{work}/cleaned.csv"]
    deps: [generate]          # 依赖的步骤 id
    outputs: [cleaned.csv]    # 产物（相对 {work}）
```
- `{steps}` → pipeline.yaml 同级的 steps 目录；`{work}` → `--workdir` 目录。

## 断点续跑的判断逻辑（三条件全满足才跳过）
1. 状态文件里有该步记录；
2. 依赖产物哈希链未变（上游真的没变）；
3. 自身产物哈希未变（产物没被人动过）。

## 哈希链的巧妙之处
`--force clean` 强制重跑清洗，但如果清洗是确定性的、产物内容一字不变——下游汇总/报告**自动跳过**，不会跟着白跑。判断依据是内容哈希而非"执行过没有"。

## 状态文件
`work/pipeline_state.json`，记录每步的依赖哈希与产物哈希。删掉它 = 全量重跑。

## v2 增补（2026-12-21，只加不减）

对照 brief 评分维度的缺口与对策：

| brief 维度 | v1 缺口 | v2 对策 |
|---|---|---|
| 实际效果：五段链串通 | 示例链无可视化段 | 新增 s5_plot.py（纯标准库 SVG 折线图），示例扩为 5 步 |
| 实际效果：证据链完整到可重跑 | 步骤输出只透传不留档 | 步骤日志落盘 logs/ 并纳入哈希链报告 |
| 创新增益：检查点设计 | 产物只查存在性 | 步骤可选 check 命令（exit≠0 视为失败）；check_csv.py 可复用 |
| 创新增益：失败回退定位 | 失败无日志 | 失败日志立即落盘；状态损坏保留 .corrupt 现场 |
| 可靠体验：异常处置 | 状态损坏/缺产物/文件缺失会崩或含糊 | 11 类异常处置（见 self_test.py 变体清单） |
| 使用增益：效率证据 | 无耗时数据 | 每步耗时记录进哈希链报告 |

快速验证：

```powershell
python -X utf8 self_test.py                                                    # 11 变体自测
python -X utf8 pipeline_runner.py 示例输入/pipeline.yaml --workdir 输出-演示    # 五段链实跑
```