# -*- coding: utf-8 -*-
"""自测（v2）：pipeline_runner.py 多变体实跑电池。
用法：python -X utf8 self_test.py   （在包目录内运行；在 自测-运行时/ 下构造样例并清理）
覆盖：全链实跑 / 断点续跑全跳过 / --force 单步+下游智能跳过 / 上游产物篡改触发下游重跑 /
      步骤失败停止+日志落盘 / 检查点失败 / 依赖成环 / 未知依赖 / 状态文件损坏恢复 /
      未生成声明产物 / pipeline 文件缺失。
"""
import json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.path.join(HERE, "自测-运行时")
RUNNER = os.path.join(HERE, "pipeline_runner.py")
STEPS = os.path.join(HERE, "示例输入", "steps")
results = []


def run(name, yaml_path, workdir, extra=None, expect_code=0, checks=()):
    proc = subprocess.run([sys.executable, "-X", "utf8", RUNNER, yaml_path, "--workdir", workdir] + (extra or []),
                          capture_output=True, text=True, encoding="utf-8")
    out = proc.stdout + proc.stderr
    ok = proc.returncode == expect_code and all(c in out for c in checks)
    results.append((name, ok))
    print(f"[{'✔' if ok else '✘'}] {name}: exit={proc.returncode} (期望 {expect_code})")
    if not ok:
        print(out[-1000:])
    return out


def wf(rel, text):
    p = os.path.join(RT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8", newline="").write(text)
    return p


GOOD = """steps:
  - id: generate
    cmd: [python, "{steps}/s1_generate.py", "{work}/raw.csv"]
    deps: []
    outputs: [raw.csv]
  - id: clean
    cmd: [python, "{steps}/s2_clean.py", "{work}/raw.csv", "{work}/cleaned.csv"]
    deps: [generate]
    outputs: [cleaned.csv]
    check: [python, "{steps}/check_csv.py", "{work}/cleaned.csv", group, value]
  - id: report
    cmd: [python, "{steps}/s4_report.py", "{work}/cleaned.csv", "{work}/report.md"]
    deps: [clean]
    outputs: [report.md]
"""

shutil.rmtree(RT, ignore_errors=True)
os.makedirs(RT, exist_ok=True)
shutil.copytree(STEPS, os.path.join(RT, "steps"))  # {steps} 解析为 yaml 所在目录下的 steps/
y_good = wf("good.yaml", GOOD)

# 1) 全链实跑（含检查点与 report）
out1 = run("全链实跑（generate→clean+检查点→report）", y_good, os.path.join(RT, "w1"), expect_code=0,
           checks=["检查通过", "产物哈希链报告", "report.md"])
# 2) 断点续跑全跳过
run("断点续跑全跳过", y_good, os.path.join(RT, "w1"), expect_code=0, checks=["[跳过] generate", "[跳过] report"])
# 3) --force clean：重跑含检查点，report 产物未变 → 智能跳过
out3 = run("--force clean + 下游智能跳过", y_good, os.path.join(RT, "w1"), extra=["--force", "clean"],
           expect_code=0, checks=["[强制] clean", "检查通过", "[跳过] report"])
# 4) 篡改下游产物 → report 重跑（clean 等上游哈希未变跳过）
report_md = os.path.join(RT, "w1", "report.md")
with open(report_md, "w", encoding="utf-8") as _f:
    _f.write("# 被篡改的报告\n")
out4 = run("篡改 report.md → report 重跑", y_good, os.path.join(RT, "w1"), expect_code=0,
           checks=["[执行] report", "[跳过] generate", "[跳过] clean"])
# 5) 步骤失败停止 + 日志落盘
y_fail = wf("fail.yaml", GOOD.replace("s2_clean.py", "s2_not_exist.py"))
out5 = run("步骤失败停止下游 + 日志", y_fail, os.path.join(RT, "w2"), expect_code=1,
           checks=["执行失败", "下游不执行"])
assert os.path.exists(os.path.join(RT, "w2", "logs", "clean.log")), "失败日志未落盘"
# 6) 检查点失败
y_chk = wf("chk.yaml", GOOD.replace('check: [python, "{steps}/check_csv.py", "{work}/cleaned.csv", group, value]',
                                    'check: [python, "{steps}/check_csv.py", "{work}/cleaned.csv", 不存在的列]'))
run("检查点失败停止", y_chk, os.path.join(RT, "w3"), expect_code=1, checks=["检查点校验未通过", "缺少必需列"])
# 7) 依赖成环
y_cyc = wf("cyc.yaml", """steps:
  - id: a
    cmd: [python, "{steps}/s1_generate.py", "{work}/a.csv"]
    deps: [b]
    outputs: [a.csv]
  - id: b
    cmd: [python, "{steps}/s1_generate.py", "{work}/b.csv"]
    deps: [a]
    outputs: [b.csv]
""")
run("依赖成环报错", y_cyc, os.path.join(RT, "w4"), expect_code=1, checks=["依赖成环"])
# 8) 未知依赖
y_unk = wf("unk.yaml", GOOD.replace("deps: [generate]", "deps: [不存在的步骤]", 1))
run("未知依赖报错", y_unk, os.path.join(RT, "w5"), expect_code=1, checks=["依赖不存在的步骤"])
# 9) 状态文件损坏恢复
st_path = os.path.join(RT, "w1", "pipeline_state.json")
with open(st_path, "w", encoding="utf-8") as _f:
    _f.write("{这不是JSON")
out9 = run("状态文件损坏 → 重建全量重跑", y_good, os.path.join(RT, "w1"), expect_code=0,
           checks=["状态文件损坏", "[执行] generate"])
assert os.path.exists(st_path + ".corrupt"), "损坏现场未保留"
# 10) exit=0 但未生成声明产物
y_no = wf("noout.yaml", GOOD.replace('"report.md"\n    deps: [clean]', '"report.md"\n    deps: [clean]').replace("s4_report.py", "s1_generate.py"))
run("未生成声明产物明确报错", y_no, os.path.join(RT, "w6"), expect_code=1, checks=["未生成声明产物"])
# 11) pipeline 文件不存在
run("pipeline 文件缺失", os.path.join(RT, "不存在.yaml"), os.path.join(RT, "w7"), expect_code=1, checks=["找不到 pipeline"])

n_fail = sum(1 for _, ok in results if not ok)
print(f"\n== SELF-TEST {'PASS' if n_fail == 0 else 'FAIL'}（{len(results) - n_fail}/{len(results)} 变体通过）==")
shutil.rmtree(RT, ignore_errors=True)
sys.exit(1 if n_fail else 0)
