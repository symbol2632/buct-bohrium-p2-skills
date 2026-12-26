# 流水线编排器 · 使用说明（v3）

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
    check: [python, "{steps}/check_csv.py", "{work}/cleaned.csv", group, value]   # 可选检查点
```
- `{steps}` → pipeline.yaml 同级的 steps 目录；`{work}` → `--workdir` 目录。
- `cmd` 首项为 `python`/`python3` 时由当前解释器执行；子进程在 `{work}` 下运行，输出按 UTF-8 记录。

## 断点续跑的判断逻辑（三条件全满足才跳过）
1. 状态文件里有该步记录；
2. 依赖产物的哈希未变（上游真的没变）；
3. 自身产物哈希未变（产物没被改动过）。

`--force clean` 强制重跑清洗；如果清洗是确定性的、产物内容不变，下游自动跳过。判断依据是内容哈希，不是"执行过没有"。

## 每一步留下的证据
| 证据 | 位置 | 用途 |
|---|---|---|
| 产物哈希 | 哈希链报告、`pipeline_state.json` | 报告数字可回到确切版本的数据文件 |
| 执行日志 | `{work}/logs/<id>.log`（完整命令、stdout/stderr、退出码） | 失败定位；他人复跑时对照 |
| 检查点结果 | 步骤 `check` 字段；`示例输入/steps/check_csv.py` 可复用 | 清洗表非空、必需列齐全等契约校验，不通过即停止 |
| 耗时 | 哈希链报告 | 判断哪一步耗时最多 |

## 状态文件
`{work}/pipeline_state.json`，记录每步的依赖哈希与产物哈希。删掉它 = 全量重跑；文件损坏时自动改名 `.corrupt` 并全量重跑。

## 自测与示例
```bash
python -X utf8 self_test.py                                                    # 11 个变体：正常链路、断点续跑、各类失败路径
python -X utf8 pipeline_runner.py 示例输入/pipeline.yaml --workdir 输出-演示    # 五段链实跑
```
示例为模拟数据：`示例输入/` 五段链 generate → clean(+检查点) → summarize → plot → report；`示例输出.md` 为实际运行输出（首次执行、断点续跑、--force、检查点失败后续跑、自测结果），数据产物在 `示例输出-模拟/演示工作目录/`。

## 文件
| 文件 | 作用 |
|---|---|
| `pipeline_runner.py` | 编排器：解析、拓扑排序、断点续跑、日志、检查点、哈希链报告 |
| `示例输入/pipeline.yaml`、`示例输入/steps/` | 五段链示例与可复用的 `check_csv.py` |
| `self_test.py` | 11 个变体的自测 |
| `示例输出.md`、`示例输出-模拟/` | 实际运行输出与数据产物（模拟） |

正式案例的执行步骤（读 case.json → 写步骤脚本 → 运行 → 写 result.json）见 `SKILL.md`。
