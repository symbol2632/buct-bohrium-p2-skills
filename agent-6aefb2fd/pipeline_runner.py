# -*- coding: utf-8 -*-
"""
流水线编排器：YAML 步骤 DAG + 断点续跑（哈希判断）+ 产物哈希链 + 步骤日志落盘 + 检查点校验
用法: python pipeline_runner.py <pipeline.yaml> --workdir <dir> [--force step_id]
  - 每步 stdout/stderr、完整命令与退出码写入 {work}/logs/<id>.log，日志哈希进入哈希链报告
  - 步骤可选 `check` 命令：执行成功后自动跑校验，非零退出视为该步失败
  - 步骤 exit=0 但未生成全部声明产物 → 明确报错并列出缺失产物
  - 状态文件损坏 → 改名 .corrupt 保留现场并重建（全量重跑）
  - 每步耗时记录
纯标准库实现；YAML 解析为子集实现（仅支持本工具 schema）。示例数据为模拟数据。
"""
import argparse, hashlib, json, os, subprocess, sys, time

VERSION = "pipeline-runner/3"

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def parse_mini_yaml(text):
    """解析本工具 schema 所需的 YAML 子集：steps: 列表，每步 id/cmd/deps/outputs。"""
    steps, cur, top_ok = [], None, False
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        s = line.strip()
        if indent == 0:
            k, _, v = s.partition(":")
            if k.strip() == "steps" and not v.strip():
                top_ok = True
            else:
                print(f"YAML 子集警告：顶层仅支持 'steps:'，忽略 {s!r}")
            continue
        if indent == 2 and s.startswith("- "):
            cur = {}
            steps.append(cur)
            s = s[2:].strip()
        if cur is None:
            print(f"YAML 子集错误：步骤字段缩进需为 4 空格: {s!r}"); sys.exit(1)
        k, _, v = s.partition(":")
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            cur[k] = [x.strip().strip("\"'") for x in v[1:-1].split(",") if x.strip()]
        else:
            cur[k] = v.strip("\"'")
    if not top_ok:
        print("YAML 子集错误：缺少顶层 'steps:'"); sys.exit(1)
    return steps

def topo_sort(steps):
    ids = [s["id"] for s in steps]
    if len(ids) != len(set(ids)):
        print("错误：存在重复的步骤 id"); sys.exit(1)
    for s in steps:
        for d in s.get("deps", []):
            if d not in ids:
                print(f"错误：步骤 {s['id']} 依赖不存在的步骤 {d!r}"); sys.exit(1)
    indeg = {i: 0 for i in ids}
    out_edges = {i: [] for i in ids}
    for s in steps:
        for d in s.get("deps", []):
            indeg[s["id"]] += 1
            out_edges[d].append(s["id"])
    order, queue = [], [i for i in ids if indeg[i] == 0]
    while queue:
        cur = queue.pop(0)
        order.append(cur)
        for nxt in out_edges[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if len(order) != len(ids):
        cyc = [i for i in ids if i not in order]
        print(f"错误：依赖成环，涉及步骤: {cyc}"); sys.exit(1)
    return order

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pipeline", help="pipeline.yaml 路径")
    ap.add_argument("--workdir", default="work", help="产物工作目录")
    ap.add_argument("--force", help="强制重跑指定步骤 id")
    args = ap.parse_args()

    yaml_dir = os.path.dirname(os.path.abspath(args.pipeline))
    args.workdir = os.path.abspath(args.workdir)  # 子进程 cwd=workdir，命令里 {work} 需与其一致，相对路径必须先转绝对
    os.makedirs(args.workdir, exist_ok=True)
    if not os.path.exists(args.pipeline):
        sys.exit(f"错误：找不到 pipeline 文件 {args.pipeline}")
    if not os.path.isfile(args.pipeline):
        sys.exit(f"错误：pipeline 路径不是文件：{args.pipeline}")
    steps = parse_mini_yaml(open(args.pipeline, encoding="utf-8").read())
    if not steps:
        sys.exit("错误：pipeline 中没有定义任何步骤（steps: 列表为空）")
    order = topo_sort(steps)
    by_id = {s["id"]: s for s in steps}

    state_path = os.path.join(args.workdir, "pipeline_state.json")
    state = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as _f:
                state = json.load(_f)
        except json.JSONDecodeError as e:
            corrupt = state_path + ".corrupt"
            os.replace(state_path, corrupt)
            print(f"警告：状态文件损坏（{e}），已保留现场为 {os.path.basename(corrupt)}，本次全量重跑")
            state = {}

    logs_dir = os.path.join(args.workdir, "logs")
    os.makedirs(logs_dir, exist_ok=True)

    print(f"== 拓扑序 ==\n{' → '.join(order)}\n")
    for sid in order:
        s = by_id[sid]
        deps = s.get("deps", [])
        outs = s.get("outputs", [])
        # 依赖产物当前哈希链
        dep_hash_src = "".join(sha256_file(os.path.join(args.workdir, o)) for d in deps for o in by_id[d].get("outputs", []))
        dep_hash = hashlib.sha256(dep_hash_src.encode()).hexdigest()[:16] if deps else "-"
        st = state.get(sid)
        outs_exist = all(os.path.exists(os.path.join(args.workdir, o)) for o in outs)
        out_ok = outs_exist and st and st.get("out_hashes") == {o: sha256_file(os.path.join(args.workdir, o)) for o in outs}
        deps_ok = st and st.get("dep_hash") == dep_hash
        if sid != args.force and st and out_ok and deps_ok:
            print(f"[跳过] {sid}（断点续跑：依赖哈希 {dep_hash} 未变，产物哈希未变）")
            continue
        if sid == args.force:
            print(f"[强制] {sid}（--force）")
        cmds = {"cmd": s["cmd"], "check": s.get("check", [])}
        if not cmds["cmd"]:
            print(f"错误：步骤 {sid} 的 cmd 为空"); sys.exit(1)
        t0 = time.time()
        log_lines = []
        for phase in ("cmd", "check"):
            if not cmds[phase]:
                continue
            cmd = [c.format(steps=os.path.join(yaml_dir, "steps"), work=args.workdir) for c in cmds[phase]]
            if cmd and cmd[0] in ("python", "python3"):
                cmd[0] = sys.executable  # 用当前解释器执行步骤，避免环境里没有 python/python3 别名
            print(f"[执行] {sid}{'' if phase == 'cmd' else ' · 检查点'}: {' '.join(cmd)}")
            # 子进程统一 UTF-8 输出，避免 Windows 下按本地代码页打印导致日志与检查结果乱码
            r = subprocess.run(cmd, cwd=args.workdir, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            log_lines.append(f"$ {' '.join(cmd)}\n--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}--- exit {r.returncode} ---\n")
            if r.stdout:
                print(r.stdout.rstrip())
            if r.stderr:
                print(r.stderr.rstrip(), file=sys.stderr)
            if r.returncode != 0:
                log_path = os.path.join(logs_dir, f"{sid}.log")
                open(log_path, "w", encoding="utf-8").write("\n".join(log_lines))
                tag = "检查点校验未通过" if phase == "check" else "执行失败"
                print(f"\n错误：步骤 {sid} {tag}（退出码 {r.returncode}），停止（下游不执行）。"
                      f"已完成步骤已记录，日志见 logs/{sid}.log，修复后重跑即断点续跑。")
                sys.exit(1)
        # exit=0 但声明产物缺失 → 明确报错
        outs = s.get("outputs", [])
        missing = [o for o in outs if not os.path.exists(os.path.join(args.workdir, o))]
        if missing:
            log_path = os.path.join(logs_dir, f"{sid}.log")
            open(log_path, "w", encoding="utf-8").write("\n".join(log_lines))
            print(f"\n错误：步骤 {sid} 退出码 0 但未生成声明产物 {missing}（outputs 与实际不符或步骤有误），停止。日志见 logs/{sid}.log")
            sys.exit(1)
        dur = round(time.time() - t0, 3)
        log_path_rel = os.path.join("logs", f"{sid}.log")
        open(os.path.join(args.workdir, log_path_rel), "w", encoding="utf-8").write("\n".join(log_lines))
        state[sid] = {"dep_hash": dep_hash, "duration_sec": dur, "log": log_path_rel,
                      "out_hashes": {o: sha256_file(os.path.join(args.workdir, o)) for o in outs}}
        json.dump(state, open(state_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print(f"\n== 产物哈希链报告（SHA-256 前 8 位，可追溯；含步骤日志与耗时）==")
    for sid in order:
        st = state.get(sid) or {}
        for o, h in (st.get("out_hashes") or {}).items():
            print(f"{sid:<10} {o:<14} {h[:8]}" + (f"  ({st['duration_sec']}s)" if st.get("duration_sec") is not None else ""))
        if st.get("log"):
            lp = os.path.join(args.workdir, st["log"])
            lh = sha256_file(lp)[:8] if os.path.exists(lp) else "-"
            print(f"{sid:<10} {st['log']:<14} {lh}  （步骤执行日志）")
    print(f"\n状态文件：{state_path}（断点续跑依据，删除即全量重跑）")

if __name__ == "__main__":
    main()
