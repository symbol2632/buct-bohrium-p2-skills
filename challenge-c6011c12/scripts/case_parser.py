# -*- coding: utf-8 -*-
"""
case_parser.py —— 把系列图案例（/input/case.json + task.md）解析成统一的 case_plan.json
用法:
  python case_parser.py <case.json> [--task-md <task.md>] [--input-dir /input] [--out <case_plan.json>]

发现式解析，不假设 schema。按常见键名去找：
  case_id / 输出契约 / 图稿列表（路径、角色 keep|unify|add|replace、对象数量、布局方向、需保留内容）
  / 素材对应（对象→素材）/ 参考样式（色板、字体、线宽、画布、布局）/ 交付格式（svg、png）
每项记录来源路径；找不到的写进 unresolved 标「待确认」，由执行者阅读原文补齐。纯标准库。示例为模拟数据。
"""
import json
import os
import re
import sys

KEY_ID = ("case_id", "caseId", "id", "task_id")
KEY_CONTRACT = ("output_contract", "outputContract", "contract", "outputs", "output")
KEY_FIGS = ("figures", "figure_list", "images", "image_list", "figs", "panels", "drawings")
KEY_STYLE = ("style_reference", "style", "reference_style", "style_rules", "tokens", "style_tokens", "visual_style", "rules")
KEY_ASSETS = ("assets", "materials", "icons", "asset_mapping", "asset_map", "object_assets", "elements")
KEY_PATH = ("path", "file", "image", "src", "source", "figure", "input", "filename")
KEY_ROLE = ("role", "action", "type", "task", "mode", "operation")
KEY_COUNTS = ("objects", "object_counts", "nodes", "node_counts", "counts", "elements")
KEY_TOTAL = ("object_count", "node_count", "total_objects", "count", "对象数量", "节点数")
ORIENT_ALIAS = {"horizontal": "left-to-right", "lr": "left-to-right", "left_to_right": "left-to-right",
                "横向": "left-to-right", "从左到右": "left-to-right", "vertical": "top-to-bottom",
                "tb": "top-to-bottom", "top_to_bottom": "top-to-bottom", "纵向": "top-to-bottom",
                "竖排": "top-to-bottom", "从上到下": "top-to-bottom"}


def norm_orient(o):
    if isinstance(o, str):
        return ORIENT_ALIAS.get(o.strip().lower(), o.strip())
    return o
KEY_ORIENT = ("orientation", "layout", "layout_orientation", "direction", "flow")
KEY_KEEP = ("keep", "preserve", "must_keep", "retained", "unchanged", "note", "notes", "description", "desc")
ROLE_ALIAS = {"keep": "keep", "preserve": "keep", "unchanged": "keep", "retain": "keep", "existing": "keep",
              "unify": "unify", "restyle": "unify", "normalize": "unify", "统一": "unify",
              "add": "add", "new": "add", "append": "add", "新增": "add",
              "replace": "replace", "substitute": "replace", "替换": "replace"}


def walk(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}.{k}", k, v
            yield from walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield f"{path}[{i}]", None, v
            yield from walk(v, f"{path}[{i}]")


def find_first(d, keys):
    for k in keys:
        if isinstance(d, dict) and k in d:
            return d[k], "$." + k
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, dict):
                for kk in keys:
                    if kk in v:
                        return v[kk], f"$.{k}.{kk}"
    return None, None


def parse_contract(raw, path):
    fields = []
    if isinstance(raw, dict):
        req = raw.get("required") or raw.get("required_fields") or raw.get("fields")
        props = raw.get("properties") or raw.get("schema") or raw
        names = [str(x) for x in req] if isinstance(req, list) else ([str(k) for k in props] if isinstance(props, dict) else [])
        for n in names:
            p = props.get(n) if isinstance(props, dict) else None
            desc = " ".join(str(p[x]) for x in ("type", "description", "desc") if isinstance(p, dict) and x in p) if isinstance(p, dict) else (p if isinstance(p, str) else "")
            fields.append({"field": n, "desc": desc})
    elif isinstance(raw, list):
        fields = [{"field": str(x), "desc": ""} for x in raw]
    elif isinstance(raw, str):
        fields = [{"field": raw, "desc": "(契约为字符串，待确认)"}]
    return {"source_path": path, "required_fields": fields, "raw": raw}


def norm_counts(v):
    """对象数量：{对象:数量} 或 [{object/name, count}] → {对象:数量}"""
    out = {}
    if isinstance(v, dict):
        for k, x in v.items():
            if isinstance(x, (int, float)):
                out[k] = int(x)
            elif isinstance(x, dict):
                n = x.get("count", x.get("number", x.get("n")))
                if isinstance(n, (int, float)):
                    out[k] = int(n)
    elif isinstance(v, list):
        for item in v:
            if isinstance(item, dict):
                name = item.get("object") or item.get("name") or item.get("type") or item.get("id")
                n = item.get("count", item.get("number", item.get("n", 1)))
                if name:
                    out[str(name)] = out.get(str(name), 0) + (int(n) if isinstance(n, (int, float)) else 1)
    return out


def is_figure_entry(d):
    if not isinstance(d, dict):
        return False
    if any(k in d for k in KEY_COUNTS) or any(k in d for k in KEY_ROLE):
        return any(k in d for k in KEY_PATH) or any(k in d for k in KEY_COUNTS)
    return any(isinstance(d.get(k), str) and re.search(r"\.(svg|png|jpe?g|webp|pdf)$", d[k], re.I) for k in KEY_PATH)


def normalize_figure(d, path, input_dir):
    p, pkey = None, None
    for k in KEY_PATH:
        if isinstance(d.get(k), str):
            p, pkey = d[k], k
            break
    role_raw = next((str(d[k]).lower() for k in KEY_ROLE if k in d and isinstance(d[k], str)), None)
    role = ROLE_ALIAS.get(role_raw, None) if role_raw else None
    orient = next((d[k] for k in KEY_ORIENT if k in d and isinstance(d[k], (str, dict))), None)
    if isinstance(orient, dict):
        orient = orient.get("orientation") or orient.get("direction") or json.dumps(orient, ensure_ascii=False)
    counts = {}
    for k in KEY_COUNTS:
        if k in d:
            for name, n in norm_counts(d[k]).items():
                counts[name] = counts.get(name, 0) + n
    if not counts:
        for k in KEY_TOTAL:
            if isinstance(d.get(k), (int, float)):
                counts["_total"] = int(d[k])
                break
    keep = {k: d[k] for k in KEY_KEEP if k in d and isinstance(d[k], (str, list))}
    fid = d.get("figure_id") or d.get("id") or d.get("name") or (os.path.splitext(os.path.basename(p))[0] if p else path)
    return {"figure_id": str(fid), "path": p, "path_key": pkey,
            "exists": os.path.exists(os.path.join(input_dir, p)) if p else False,
            "role": role or "待确认", "role_raw": role_raw, "orientation": norm_orient(orient), "object_counts": counts,
            "keep": keep, "source_path": path, "other": {k: v for k, v in d.items() if k not in KEY_PATH + KEY_ROLE + KEY_ORIENT + KEY_COUNTS + KEY_KEEP + ("figure_id", "id", "name")}}


def normalize_asset(item, path):
    if isinstance(item, dict):
        obj = next((item[k] for k in ("object", "object_type", "target", "name", "for", "element") if k in item), None)
        asset = next((item[k] for k in ("asset", "path", "file", "icon", "src", "image", "id") if k in item), None)
        usage = next((item[k] for k in ("usage", "use", "note", "description", "rule") if k in item), "")
        return {"object": obj, "asset": asset, "usage": usage, "source_path": path, "raw": item}
    return None


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        sys.exit(2)
    case_path = a[0]
    task_md = a[a.index("--task-md") + 1] if "--task-md" in a else None
    input_dir = a[a.index("--input-dir") + 1] if "--input-dir" in a else (os.path.dirname(os.path.abspath(case_path)) or ".")
    out = a[a.index("--out") + 1] if "--out" in a else None
    try:
        with open(case_path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except Exception as e:  # noqa: BLE001
        print(f"错误：无法读取/解析 {case_path}: {e}")
        sys.exit(1)
    unresolved = []
    case_id, id_path = find_first(data, KEY_ID)
    if case_id is None:
        case_id = os.path.splitext(os.path.basename(case_path))[0] + "-待确认"
        unresolved.append("case_id：未找到，暂用文件名，请确认")
    contract_raw, c_path = find_first(data, KEY_CONTRACT)
    contract = parse_contract(contract_raw, c_path) if contract_raw is not None else {"source_path": None, "required_fields": [], "raw": None}
    if not contract["required_fields"]:
        unresolved.append("output_contract：未找到或为空，请阅读 case.json / task.md 确认 result.json 必填字段")
    if "case_id" not in [f["field"] for f in contract["required_fields"]]:
        contract["required_fields"].insert(0, {"field": "case_id", "desc": "平台统一要求"})

    # task.md
    task_lines, formats = [], []
    if task_md and os.path.exists(task_md):
        with open(task_md, encoding="utf-8") as f:
            t = f.read()
        task_lines = [s for s in t.splitlines() if s.strip()][:200]
        formats = sorted({m.lower() for m in re.findall(r"\b(svg|png|jpe?g|pdf)\b", t, re.I)})
    elif task_md:
        unresolved.append(f"task.md 不存在：{task_md}")

    # 图稿列表
    figs_raw, f_path = find_first(data, KEY_FIGS)
    figures = []
    if isinstance(figs_raw, list):
        for i, item in enumerate(figs_raw):
            if is_figure_entry(item):
                figures.append(normalize_figure(item, f"{f_path}[{i}]", input_dir))
    elif isinstance(figs_raw, dict):
        for k, item in figs_raw.items():
            if is_figure_entry(item):
                fig = normalize_figure(item, f"{f_path}.{k}", input_dir)
                fig["figure_id"] = fig["figure_id"] if fig["figure_id"] else k
                figures.append(fig)
    if not figures:
        # 兜底：扫描所有图片路径
        for p, k, v in walk(data):
            if isinstance(v, str) and re.search(r"\.(svg|png|jpe?g|webp)$", v, re.I) and not any(x["path"] == v for x in figures):
                figures.append({"figure_id": os.path.splitext(os.path.basename(v))[0], "path": v, "path_key": k, "exists": os.path.exists(os.path.join(input_dir, v)),
                                "role": "待确认", "role_raw": None, "orientation": None, "object_counts": {}, "keep": {}, "source_path": p, "other": {}})
    if not figures:
        unresolved.append("图稿列表：未识别，请阅读 case.json 并手工填写 figures（路径、角色、对象数量、布局方向）")
    for fg in figures:
        if not fg["exists"] and fg["role"] != "add":
            _dir_name = os.path.basename(input_dir.rstrip("\\/")) if isinstance(input_dir, str) else input_dir
            unresolved.append(f"{fg['figure_id']}：图稿路径 {fg['path']} 不存在或需换算（按 {_dir_name or '.'} 解析）")
        if fg["role"] == "待确认":
            unresolved.append(f"{fg['figure_id']}：角色未识别（keep/unify/add/replace）")
        if not fg["object_counts"]:
            unresolved.append(f"{fg['figure_id']}：无对象数量，请阅读原图数出并填写 object_counts")
        if not fg["orientation"]:
            unresolved.append(f"{fg['figure_id']}：无布局方向，请阅读原图填写 orientation")

    # 素材
    assets_raw, a_path = find_first(data, KEY_ASSETS)
    assets = []
    if isinstance(assets_raw, list):
        for i, item in enumerate(assets_raw):
            n = normalize_asset(item, f"{a_path}[{i}]")
            if n:
                assets.append(n)
    elif isinstance(assets_raw, dict):
        for k, v in assets_raw.items():
            if isinstance(v, str):
                assets.append({"object": k, "asset": v, "usage": "", "source_path": f"{a_path}.{k}", "raw": v})
            else:
                n = normalize_asset(v, f"{a_path}.{k}")
                if n:
                    n["object"] = n["object"] or k
                    assets.append(n)
    for x in assets:
        if x["asset"] and isinstance(x["asset"], str) and re.search(r"\.\w+$", x["asset"]):
            x["asset_exists"] = os.path.exists(os.path.join(input_dir, x["asset"]))
            if not x["asset_exists"]:
                unresolved.append(f"素材 {x['asset']} 不存在或需换算")
        else:
            x["asset_exists"] = None

    # 参考样式
    style_raw, s_path = find_first(data, KEY_STYLE)
    style = None
    if isinstance(style_raw, dict):
        style = style_raw.get("rules") if isinstance(style_raw.get("rules"), dict) else style_raw
        style_source = s_path + (".rules" if style is not style_raw else "")
    else:
        style_source = None
        if style_raw is not None:
            unresolved.append("参考样式不是结构化对象，请阅读参考图后手工填写 style_config")
    if style is None:
        unresolved.append("参考样式：未找到，请阅读参考图后手工填写 style_config（色板/字体/线宽/画布/布局）")
    elif not isinstance(style.get("palette"), dict):
        unresolved.append("参考样式缺 palette（对象→颜色），请补齐")

    deliver = sorted(set(formats + [k.lower() for f in contract["required_fields"] for k in re.findall(r"\b(svg|png)\b", f["desc"], re.I)]))
    if "svg" not in deliver:
        unresolved.append("交付格式：未在 task.md / 契约中找到 svg 要求；brief 要求可编辑 SVG + PNG 预览（如案例要求），请确认")

    _out_input_dir = input_dir
    if isinstance(_out_input_dir, str) and re.match(r"^[A-Za-z]:[\\/]", _out_input_dir):
        _out_input_dir = os.path.basename(_out_input_dir.rstrip("\\/")) or "."
    plan = {"schema": "series-case-plan/1", "case_id": case_id, "case_id_source": id_path,
            "output_contract": contract, "figures": figures, "assets": assets,
            "style_reference": style, "style_reference_source": s_path, "deliverables": deliver,
            "task_md_notes": task_lines, "input_dir": _out_input_dir, "unresolved": unresolved}
    out = out or os.path.join(os.path.dirname(case_path), "case_plan.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"case_id     : {case_id}")
    print(f"输出契约字段 : " + ", ".join(f["field"] for f in contract["required_fields"]) + f"  （来源 {contract['source_path']}）")
    print(f"交付格式     : {', '.join(deliver) or '待确认'}")
    print(f"图稿         : {len(figures)} 张")
    for fg in figures:
        print(f"  - {fg['figure_id']} [{fg['role']}] {fg['path']} [{'存在' if fg['exists'] else '缺失/待换算'}]  对象 {fg['object_counts'] or '待确认'}  方向 {fg['orientation'] or '待确认'}")
    print(f"素材对应     : {len(assets)} 条")
    for x in assets:
        print(f"  - {x['object']} → {x['asset']}  [{'存在' if x.get('asset_exists') else '待确认'}]")
    print(f"参考样式     : {'有' if style else '无'}  来源 {style_source or s_path}")
    print(f"\n待确认 {len(unresolved)} 项：")
    for u in unresolved:
        print(f"  ? {u}")
    print(f"\n已写出 {out}")
    sys.exit(0)


if __name__ == "__main__":
    main()
