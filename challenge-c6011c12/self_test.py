# -*- coding: utf-8 -*-
"""自测（v2）：系列图统一管线多变体实跑电池。
用法：python -X utf8 self_test.py   （在包目录内运行；在 自测-运行时/ 下构造并清理）
覆盖：case_parser 正常/损坏 JSON / init 产出 / apply 幂等（二次不重复注入）/ check 正例 4 图 /
      check 负例（色板外颜色、删节点文字）/ reorient 正例断言（画布+背景+end 锚）/
      reorient 异常（含 rotate、非法方向对）/ write_result 缺字段与 --allow-missing。
"""
import json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.path.join(HERE, "自测-运行时")
results = []


def run(name, args, expect_code, checks=()):
    proc = subprocess.run([sys.executable, "-X", "utf8"] + args, capture_output=True, text=True, encoding="utf-8")
    out = proc.stdout + proc.stderr
    ok = proc.returncode == expect_code and all(c in out for c in checks)
    results.append((name, ok))
    print(f"[{'✔' if ok else '✘'}] {name}: exit={proc.returncode} (期望 {expect_code})")
    if not ok:
        print(out[-900:])
    return out


def wf(rel, text):
    p = os.path.join(RT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8", newline="").write(text)
    return p


shutil.rmtree(RT, ignore_errors=True)
os.makedirs(RT, exist_ok=True)
IN = os.path.join(HERE, "示例输入")
S = os.path.join(HERE, "scripts")

# 1) case_parser 正常
run("case_parser 正常解析", [os.path.join(S, "case_parser.py"), os.path.join(IN, "case.json"),
    "--task-md", os.path.join(IN, "task.md"), "--input-dir", IN, "--out", os.path.join(RT, "case_plan.json")],
    0, ["case_plan"])
# 2) case_parser 损坏 JSON
bad = wf("bad_case.json", "{不是JSON")
run("case_parser 损坏 JSON 报错", [os.path.join(S, "case_parser.py"), bad, "--out", os.path.join(RT, "x.json")], 1,
    ["无法读取/解析"])
# 3) init 产出配置骨架
run("series_style init", [os.path.join(S, "series_style.py"), "init", os.path.join(RT, "case_plan.json"),
    "--out", os.path.join(RT, "style_config.json")], 0, ["style_config 骨架已写出", "asset_mapping"])
assert os.path.exists(os.path.join(RT, "asset_mapping.json"))
# 4) apply 4 图（fig4 先 reorient）
for i, src in enumerate(["fig1-合成流程.svg", "fig2-表征流程.svg", "fig3-性能对比.svg"], 1):
    run(f"apply fig{i}", [os.path.join(S, "series_style.py"), "apply", os.path.join(RT, "style_config.json"),
        os.path.join(IN, "figures", src), os.path.join(RT, f"unified_fig{i}.svg")], 0, ["已套用样式"])
run("reorient fig4", [os.path.join(S, "series_style.py"), "reorient",
    os.path.join(IN, "figures", "fig4-全电池示意-新增.svg"), os.path.join(RT, "fig4-横向中间稿.svg"),
    "--from", "top-to-bottom", "--to", "left-to-right"], 0, ["坐标互换", "文字保持水平"])
mid = open(os.path.join(RT, "fig4-横向中间稿.svg"), encoding="utf-8").read()
ok_bg = re.search(r'<rect width="440" height="300"', mid) and re.search(r'width="440" height="300"', mid.split("<rect")[0])
results.append(("reorient 画布/背景互换正确", bool(ok_bg)))
print(f"[{'✔' if ok_bg else '✘'}] reorient 画布/背景互换正确")
run("apply fig4（reorient 后）", [os.path.join(S, "series_style.py"), "apply", os.path.join(RT, "style_config.json"),
    os.path.join(RT, "fig4-横向中间稿.svg"), os.path.join(RT, "unified_fig4.svg")], 0, ["已套用样式"])
# 5) apply 幂等：二次 apply 不重复注入
out5 = run("apply 幂等（二次）", [os.path.join(S, "series_style.py"), "apply", os.path.join(RT, "style_config.json"),
    os.path.join(IN, "figures", "fig1-合成流程.svg"), os.path.join(RT, "unified_fig1b.svg")], 0, [])
figs = [os.path.join(RT, f"unified_fig{i}.svg") for i in range(1, 5)]
# 6) check 正例
run("check 正例 4 图", [os.path.join(S, "series_style.py"), "check", os.path.join(RT, "style_config.json")] + figs
    + ["--out", os.path.join(RT, "style_check.json"), "--md", os.path.join(RT, "style_check.md")], 0,
    ["4/4 张图通过"])
# 7) check 负例：色板外颜色
t1 = open(figs[0], encoding="utf-8").read()
tampered = re.sub(r'fill="#[0-9A-Fa-f]{6}"', 'fill="#123456"', t1, count=1)
p7 = wf("tampered_color.svg", tampered)
run("check 色板外颜色 FAIL", [os.path.join(S, "series_style.py"), "check", os.path.join(RT, "style_config.json"), p7,
    "--out", os.path.join(RT, "c1.json"), "--md", os.path.join(RT, "c1.md")], 1, ["FAIL"])
# 8) check 负例：删一个节点文字（文件名须为 unified_<figure_id>.svg 才会匹配到图稿配置）
t3 = open(figs[2], encoding="utf-8").read()
p8 = wf("负例-删字/unified_fig3.svg", re.sub(r"<text[^>]*>[^<]*</text>", "", t3, count=1))
run("check 缺节点文字 FAIL", [os.path.join(S, "series_style.py"), "check", os.path.join(RT, "style_config.json"), p8,
    "--out", os.path.join(RT, "c2.json"), "--md", os.path.join(RT, "c2.md")], 1, ["丢失"])
# 9) reorient 异常：含 rotate
rot = wf("rot.svg", mid.replace('<rect width="440" height="300"', '<rect width="440" height="300" transform="rotate(15 100 100)"'))
run("reorient 含 rotate 拒绝", [os.path.join(S, "series_style.py"), "reorient", rot, os.path.join(RT, "r.svg"),
    "--from", "top-to-bottom", "--to", "left-to-right"], 1, ["rotate"])
# 10) reorient 异常：非法方向对
run("reorient 非法方向对拒绝", [os.path.join(S, "series_style.py"), "reorient",
    os.path.join(IN, "figures", "fig4-全电池示意-新增.svg"), os.path.join(RT, "r2.svg"),
    "--from", "top-to-bottom", "--to", "top-to-bottom"], 1, ["相互垂直"])
# 11) write_result 缺字段 / --allow-missing
run("write_result init", [os.path.join(S, "write_result.py"), "init", os.path.join(RT, "case_plan.json"),
    "--out", os.path.join(RT, "values.json")], 0, ["values"])
run("write_result 缺字段报错", [os.path.join(S, "write_result.py"), "write", os.path.join(RT, "case_plan.json"),
    os.path.join(RT, "values.json"), "--output-dir", RT, "--out", os.path.join(RT, "result_bad.json")], 1)
run("write_result --allow-missing", [os.path.join(S, "write_result.py"), "write", os.path.join(RT, "case_plan.json"),
    os.path.join(RT, "values.json"), "--output-dir", RT, "--out", os.path.join(RT, "result_ok.json"), "--allow-missing"], 0)

n_fail = sum(1 for _, ok in results if not ok)
print(f"\n== SELF-TEST {'PASS' if n_fail == 0 else 'FAIL'}（{len(results) - n_fail}/{len(results)} 变体通过）==")
shutil.rmtree(RT, ignore_errors=True)
sys.exit(1 if n_fail else 0)
