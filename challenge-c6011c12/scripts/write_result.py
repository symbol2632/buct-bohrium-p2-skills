# -*- coding: utf-8 -*-
"""
write_result.py —— 按案例 output_contract 生成 /app/output/result.json（必填字段逐项核对，缺的如实留空）
用法:
  python write_result.py init  <case_plan.json> [--out values.json]          # 生成待填模板（字段 + 说明）
  python write_result.py write <case_plan.json> <values.json> [--output-dir /app/output] [--out /app/output/result.json]

write：case_id 自动取 case_plan；契约中每个必填字段都必须在 values 里给出非空值，否则 exit 1 并列出缺项；
      值是 /app/output 下的相对路径时检查文件是否存在；--allow-missing 时缺失字段写 null 并在终端提醒（不编造）。
纯标准库。示例数据为模拟数据。
"""
import json
import os
import sys


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def cmd_init(args):
    plan = load(args[0])
    out = args[args.index("--out") + 1] if "--out" in args else os.path.join(os.path.dirname(os.path.abspath(args[0])), "result_values.json")
    fields = plan.get("output_contract", {}).get("required_fields", [])
    values = {"case_id": plan.get("case_id")}
    for f in fields:
        if f["field"] != "case_id":
            values[f["field"]] = None
    with open(out, "w", encoding="utf-8") as fo:
        json.dump(values, fo, ensure_ascii=False, indent=2)
    print(f"契约必填字段 {len(fields)} 个 → 模板 {out}（null 处需填写）：")
    for f in fields:
        print(f"  - {f['field']}: {f.get('desc') or '(无说明，按案例要求填)'}")
    sys.exit(0)


def cmd_write(args):
    plan, values = load(args[0]), load(args[1])
    out_dir = args[args.index("--output-dir") + 1] if "--output-dir" in args else "/app/output"
    out = args[args.index("--out") + 1] if "--out" in args else os.path.join(out_dir, "result.json")
    allow = "--allow-missing" in args
    if not values.get("case_id"):
        values["case_id"] = plan.get("case_id")
    missing, path_warn = [], []
    for f in plan.get("output_contract", {}).get("required_fields", []):
        k = f["field"]
        v = values.get(k)
        if v in (None, "", [], {}):
            missing.append(k)
        elif isinstance(v, str) and " " not in v.strip() and not v.startswith(("http://", "https://")) \
                and ("/" in v or v.lower().endswith((".png", ".jpg", ".svg", ".json", ".md", ".txt", ".csv"))):
            if not os.path.exists(os.path.join(out_dir, v)):
                path_warn.append(f"{k}={v} 在 {out_dir} 下不存在")
    if missing and not allow:
        print("✘ 必填字段缺失：" + ", ".join(missing))
        print("  请补齐后重跑；确实无法完成的字段请如实填写说明，不要编造。")
        sys.exit(1)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fo:
        json.dump(values, fo, ensure_ascii=False, indent=2)
    print(f"result.json 已写出 {out}：字段 {len(values)} 个；" + (f"缺失（null）：{', '.join(missing)}" if missing else "必填字段齐全"))
    for w in path_warn:
        print(f"  ! {w}")
    sys.exit(0 if not path_warn else 1)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("init", "write"):
        print(__doc__)
        sys.exit(2)
    (cmd_init if sys.argv[1] == "init" else cmd_write)(sys.argv[2:])
