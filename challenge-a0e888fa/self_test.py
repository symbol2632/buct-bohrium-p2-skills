# -*- coding: utf-8 -*-
"""
自测（v2.1）：clean_loop_data.py 多变体实跑电池。
用法：python -X utf8 self_test.py   （在包目录内运行；自动在 自测-运行时/ 下构造样例并清理式运行）
覆盖：正常清洗 / GBK 编码回退 / 未知单位 pending / 质量缺失按质量换算报错 / 数值列全空 /
      空文件 / 损坏行截断 / --rules 外置规则 / --impute / --merge 跨表对齐（含单位口径不同跳过）。
每变体断言退出码与关键输出，全过打印 SELF-TEST PASS，任一失败打印 FAIL 并退出 1。
"""
import json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.path.join(HERE, "自测-运行时")
SCRIPT = os.path.join(HERE, "clean_loop_data.py")
results = []


def run(name, args, expect_code, checks):
    """运行一个变体并断言退出码 + stdout/质量报告/审计日志包含 checks 关键词。"""
    proc = subprocess.run([sys.executable, "-X", "utf8", SCRIPT] + args, capture_output=True, text=True, encoding="utf-8")
    out = proc.stdout + proc.stderr
    outdir = args[1] if len(args) > 1 and not str(args[1]).startswith("-") else None
    for fname in ("quality_report.txt", "audit_log.txt"):
        p = os.path.join(outdir, fname) if outdir else None
        if p and os.path.exists(p):
            out += "\n" + open(p, encoding="utf-8").read()
    ok = proc.returncode == expect_code and all(c in out for c in checks)
    results.append((name, ok, proc.returncode, expect_code))
    print(f"[{'✔' if ok else '✘'}] {name}: exit={proc.returncode} (期望 {expect_code})")
    if not ok:
        print(out[-1200:])
    return out


def wf(rel, text, enc="utf-8"):
    p = os.path.join(RT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding=enc, newline="") as f:
        f.write(text)
    return p


shutil.rmtree(RT, ignore_errors=True)
os.makedirs(RT, exist_ok=True)

# ---------- 变体 1：正常清洗（含重复/LOD/单位换算/异常） ----------
csv1 = wf("v1.csv", "cycle,cap_value,unit,active_mass_mg,note\n"
                   "1,0.1812,mAh,2.01,首圈\n2,0.1805,mAh,2.01,\n3,,mAh,2.01,缺失\n"
                   "4,0.1789,mAh/g,2.01,\n5,0.1791,mAh,2.01,\n5,0.1791,mAh,2.01,重复\n"
                   "6,9.9999,mAh,2.01,离群\n7,ND,mAh,2.01,未检出\n")
out1 = run("正常清洗（重复+LOD+换算+离群）", [csv1, os.path.join(RT, "o1")], 0,
           ["duplicate", "below_lod", "单位换算映射", "统计假设与图表选择记录", "一致性自检: 通过"])

# ---------- 变体 2：GBK 编码回退 ----------
csv2 = wf("v2_gbk.csv", "cycle,cap_value,unit,note\n1,18.3,mL,平行样\n2,,mL,漏记\n3,18.5,mL,正常\n", enc="gbk")
run("GBK 编码回退", [csv2, os.path.join(RT, "o2")], 0, ["编码", "gbk", "一致性自检: 通过"])

# ---------- 变体 3：未知单位 → pending，不换算不猜 ----------
csv3 = wf("v3.csv", "cycle,cap_value,unit\n1,5.0,mol/L\n2,4.8,mol/L\n3,4.9,mol/L\n4,5.1,mol/L\n5,5.0,mol/L\n")
out3 = run("未知单位 pending", [csv3, os.path.join(RT, "o3")], 0, ["pending", "不换算、不插补"])

# ---------- 变体 4：按质量换算但质量列缺失 → 报错 ----------
csv4 = wf("v4.csv", "cycle,cap_value,unit\n1,0.18,mAh\n2,0.179,mAh\n3,0.181,mAh\n")
run("质量缺失按质量换算报错", [csv4, os.path.join(RT, "o4")], 1, ["需要按质量换算", "active_mass_mg"])

# ---------- 变体 5：数值列全空 → 全部 missing，无有效值报错 ----------
csv5 = wf("v5.csv", "cycle,cap_value,unit\n1,\nmL\n2,\nmL\n3,\nmL\n")
run("数值列全空报错", [csv5, os.path.join(RT, "o5")], 1, ["没有一行可得到有效数值"])

# ---------- 变体 6：空文件 ----------
csv6 = wf("v6.csv", "   \n")
run("空文件", [csv6, os.path.join(RT, "o6")], 1, ["输入 CSV 为空"])

# ---------- 变体 7：损坏行（列数与表头不符）截断继续 ----------
csv7 = wf("v7.csv", "cycle,cap_value,unit\n1,10.0,mg/L,多余列\n2,10.5,mg/L\n3,10.2,mg/L\n4,10.1,mg/L\n5,10.3,mg/L\n")
out7 = run("损坏行截断继续", [csv7, os.path.join(RT, "o7"), "--target-unit", "mg/L"], 0, ["疑似损坏", "截断", "一致性自检: 通过"])

# ---------- 变体 8：--rules 外置规则生效 ----------
rules8 = wf("rules8.json", json.dumps({"synonyms": {"浓度": "cap_value"}, "na_tokens": ["tbd"],
                                       "lod_tokens": ["n.d."], "unit_scale": {"ug/mL": {"to": "mg/L", "factor": 0.001}}}, ensure_ascii=False))
csv8 = wf("v8.csv", "样品编号,浓度,unit\n1,tbd,ug/mL\n2,120.5,ug/mL\n3,n.d.,ug/mL\n4,121.0,ug/mL\n5,120.8,ug/mL\n6,121.2,ug/mL\n")
run("--rules 外置规则", [csv8, os.path.join(RT, "o8"), "--rules", rules8, "--target-unit", "mg/L"], 0,
    ["外置规则配置生效", "mg/L"])

# ---------- 变体 9：--impute 显式插补 ----------
out9 = run("--impute 线性插补", [csv1, os.path.join(RT, "o9"), "--impute"], 0, ["interpolated", "插补: 开"])

# ---------- 变体 10：--merge 跨表对齐（含单位口径不同跳过 + 冲突） ----------
csvA = wf("mA.csv", "cycle,cap_value,unit\n1,140.0,mAh/g\n2,139.5,mAh/g\n3,139.0,mAh/g\n4,138.5,mAh/g\n5,138.0,mAh/g\n")
csvB = wf("mB.csv", "cycle,capacity,unit\n1,140.1,mAh/g\n3,99.0,mAh/g\n4,138.4,mAh/g\n7,137.0,mAh/g\n2,1.23,mAh\n")
out10 = run("--merge 跨表对齐", [csvA, os.path.join(RT, "o10"), "--merge", csvB], 0,
           ["跨表对齐", "数值冲突 1", "单位口径不同跳过比对 1", "仅在主表 1", "仅在第二表 1"])

# ---------- 变体 11：--merge 主键列不存在 → 报错 ----------
run("--merge 主键列缺失报错", [csvA, os.path.join(RT, "o11"), "--merge", csvB, "--merge-key", "样品号"], 1, ["找不到主键列"])

# ---------- 汇总 ----------
n_fail = sum(1 for _, ok, _, _ in results if not ok)
print(f"\n== SELF-TEST {'PASS' if n_fail == 0 else 'FAIL'}（{len(results) - n_fail}/{len(results)} 变体通过）==")
shutil.rmtree(RT, ignore_errors=True)
sys.exit(1 if n_fail else 0)
