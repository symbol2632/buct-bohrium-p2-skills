# -*- coding: utf-8 -*-
"""自测（v5）：make_plot_spec.py 多变体实跑电池。
用法：python -X utf8 self_test.py   （在包目录内运行；在 自测-运行时/ 下构造样例并清理）
覆盖：通用 CSV 正常 / 组间显著性（置换检验进图注与绘图代码）/ --render 实跑回读 /
      --colorblind 色盲安全色板 / pie 拒绝 / 中文列名字体回退 / 类别过多 top-N /
      电池曲线 cycle 分支 / figures.yaml 批量 / 空文件与数值列不足报错 / --check 过期图注。
"""
import json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.path.join(HERE, "自测-运行时")
M = os.path.join(HERE, "make_plot_spec.py")
IN = os.path.join(HERE, "示例输入")
results = []


def run(name, args, expect_code, checks=(), cwd=None):
    proc = subprocess.run([sys.executable, "-X", "utf8", M] + args, capture_output=True, text=True, encoding="utf-8", cwd=cwd or RT)
    out = proc.stdout + proc.stderr
    ok = proc.returncode == expect_code and all(c in out for c in checks)
    results.append((name, ok))
    print(f"[{'✔' if ok else '✘'}] {name}: exit={proc.returncode} (期望 {expect_code})")
    if not ok:
        print(out[-900:])
    return out, proc


def wf(rel, text):
    p = os.path.join(RT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8-sig", newline="").write(text)
    return p


def glob_first(d, pat):
    import glob as _g
    hits = _g.glob(os.path.join(d, pat))
    return hits[0] if hits else ""


shutil.rmtree(RT, ignore_errors=True)
os.makedirs(RT, exist_ok=True)

# 1) 通用 CSV 正常（示例 iris_like：相关/分组散点）
run("通用 CSV 正常", [os.path.join(IN, "iris_like.csv"), "--out", "o1"], 0, ["plot_spec", "caption"])

# 2) 组间显著性：分组重复数据 → bar + 置换检验
sigcsv = wf("sig.csv", "cat,value\n" + "".join(
    f"{g},{10 + gi * 3 + (i % 3) * 0.2 + gi}\n" for gi, g in enumerate(["A", "B", "C"]) for i in range(6)))
out2, _ = run("组间显著性（置换检验）", ["sig.csv", "--kind", "bar", "--out", "o2"], 0,
              ["置换检验", "seed=20260621"])
cap2 = open(os.path.join(RT, "o2", "captions.md"), encoding="utf-8").read() if os.path.exists(os.path.join(RT, "o2", "captions.md")) else out2
assert "p<" in cap2 or "p=" in cap2, "图注缺 p 值"
spec2 = json.load(open(os.path.join(RT, "o2", "plot_spec.json"), encoding="utf-8"))
sig_spec = spec2["figures"][0]["significance"] if "figures" in spec2 else spec2.get("significance")
if sig_spec is None and "figures" in spec2:
    sig_spec = next((f.get("significance") for f in spec2["figures"] if f.get("significance")), None)
results.append(("spec 含 significance 字段", bool(sig_spec)))
print(f"[{'✔' if sig_spec else '✘'}] spec 含 significance 字段")
code2 = open(glob_first(os.path.join(RT, "o2"), "plot_code_*.py"), encoding="utf-8").read() if os.path.exists(os.path.join(RT, "o2")) else ""
assert "perm_p" in code2 and "sig_pairs" in code2, "绘图代码缺显著性逻辑"
results.append(("绘图代码含置换检验+括线", True))
print("[✔] 绘图代码含置换检验+括线")

# 3) --render 实跑回读（断言 PNG/PDF 产物真实存在）
out3, _ = run("--render 实跑", ["sig.csv", "--kind", "bar", "--out", "o3", "--render"], 0)
pngs = [f for f in os.listdir(os.path.join(RT, "o3")) if f.endswith((".png", ".pdf"))]
results.append(("--render 产物 PNG/PDF 存在", bool(pngs)))
print(f"[{'✔' if pngs else '✘'}] --render 产物 PNG/PDF 存在: {pngs}")

# 4) --colorblind
out4, _ = run("--colorblind 色盲安全色板", ["sig.csv", "--kind", "bar", "--out", "o4", "--colorblind"], 0,
              ["Okabe-Ito"])
code4 = open(glob_first(os.path.join(RT, "o4"), "plot_code_*.py"), encoding="utf-8").read()
results.append(("--colorblind 色板进绘图代码", "#56B4E9" in code4))
print(f"[{'✔' if '#56B4E9' in code4 else '✘'}] --colorblind 色板进绘图代码")

# 5) pie 拒绝
run("pie 拒绝", ["sig.csv", "--kind", "pie"], 1, ["pie"])

# 6) 中文列名
cn = wf("中文.csv", "月份,销售额（万元）\n2025-01,120\n2025-02,135\n2025-03,128\n2025-04,150\n2025-05,142\n2025-06,160\n")
run("中文列名", ["中文.csv", "--out", "o6"], 0, ["SimHei"])

# 7) 类别过多 top-N
many = wf("many.csv", "category,value\n" + "".join(f"c{i:02d},{50 - i + (i % 4)}\n" for i in range(15)))
run("类别过多 top-N", ["many.csv", "--kind", "bar", "--out", "o7"], 0, ["前 12"])

# 8) 电池 cycle 分支
run("电池 cycle 分支", [os.path.join(IN, "fig1_cycle.csv"), "--out", "o8"], 0, ["cycle"])

# 9) figures.yaml 批量
run("figures.yaml 批量", [os.path.join(IN, "figures.yaml"), "--out", "o9"], 0, ["fig"])

# 10) 空文件
empty = wf("empty.csv", "")
run("空文件报错", ["empty.csv"], 1)

# 11) 数值列不足
nonum = wf("nonum.csv", "name,city\na,bj\nb,sh\nc,gz\n")
run("数值列不足报错", ["nonum.csv"], 1)

# 12) --check 过期图注（改数据后哈希失配 → exit1；未改数据 → exit0）
run("--check 图注未过期", ["sig.csv", "--check", os.path.join(RT, "o2", "captions.md")], 0)
open(os.path.join(RT, "sig.csv"), "a", encoding="utf-8-sig").write("D,40.0\nD,41.5\n")
run("--check 过期图注", ["sig.csv", "--check", os.path.join(RT, "o2", "captions.md")], 1)


n_fail = sum(1 for _, ok in results if not ok)
print(f"\n== SELF-TEST {'PASS' if n_fail == 0 else 'FAIL'}（{len(results) - n_fail}/{len(results)} 变体通过）==")
shutil.rmtree(RT, ignore_errors=True)
sys.exit(1 if n_fail else 0)
