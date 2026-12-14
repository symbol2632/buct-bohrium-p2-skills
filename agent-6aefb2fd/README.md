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
