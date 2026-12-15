# -*- coding: utf-8 -*-
"""
case_parser.py —— 把 /input/case.json（必要时连同 task.md）解析成统一的 case_plan.json
用法:
  python case_parser.py <case.json> [--task-md <task.md>] [--input-dir /input] [--out <case_plan.json>]

设计原则：**发现式解析，不假设 schema**。
  - 只按常见键名模式去找 case_id / 语言版本 / 输出契约 / 标签修改项 / 原图路径；
  - 找到的每一项都记录来源路径（JSONPath 风格）；
  - 找不到或有冲突的一律写进 unresolved，标「待确认」，由执行者阅读原文后补齐；
  - 绝不根据标签名补造数据。
纯标准库。示例 case.json 为模拟数据。
"""
import json
import os
import re
import sys

IMG_EXT = (".png", ".jpg", ".jpeg", ".svg", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".pdf")

KEY_ID = ("case_id", "caseId", "id", "task_id")
KEY_CONTRACT = ("output_contract", "outputContract", "contract", "output_schema", "outputs", "output")
KEY_LANG = ("target_language", "output_language", "language", "lang", "language_version",
            "required_language", "languages", "output_languages", "lang_version")
KEY_NEW = ("new_text", "target_text", "correct_text", "corrected_text", "fixed_text",
           "replacement_text", "replacement", "new_label", "label_text", "text", "value")
KEY_OLD = ("old_text", "source_text", "original_text", "wrong_text", "current_text", "text_before", "before")
KEY_POS = ("position", "bbox", "box", "anchor", "region", "location", "coordinates", "where",
           "description", "x", "y", "width", "height", "w", "h")
KEY_FONT = ("font", "font_size", "fontsize", "size", "color", "colour", "align", "alignment",
            "font_family", "family", "weight", "max_lines", "max_width", "max_chars", "line_height")
KEY_LABEL_ID = ("label_id", "id", "element_id", "name", "key", "index")
KEY_STRUCT = ("description", "type", "note", "title", "name", "path", "file", "unit", "id", "schema", "version", "comment")
KEY_SKIP = set(KEY_CONTRACT) | {"glossary", "font_requirements", "fonts", "style", "assets", "resources", "environment"}

LANG_HINT = re.compile(r"(中英双语|双语|简体中文|中文|英文|英语|English|Chinese|Bilingual|bilingual|zh|en|\bCN\b|\bEN\b)")


def is_img_path(v):
    return isinstance(v, str) and v.lower().rstrip("?#").endswith(IMG_EXT) and len(v) < 300 and "\n" not in v


def walk(obj, path="$"):
    """递归遍历，产出 (path, key, value)。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path + "." + str(k), k, v
            yield from walk(v, path + "." + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield f"{path}[{i}]", None, v
            yield from walk(v, f"{path}[{i}]")


def find_first(d, keys):
    """按键名优先级在顶层（及一层嵌套 dict）里找，返回 (value, path) 或 (None, None)。"""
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
    """输出契约 → 必填字段清单（字段名 + 说明）。"""
    fields = []
    if isinstance(raw, dict):
        req = raw.get("required") or raw.get("required_fields") or raw.get("fields")
        props = raw.get("properties") or raw.get("schema") or raw
        if isinstance(req, list):
            names = [str(x) for x in req]
        elif isinstance(props, dict):
            names = [str(k) for k in props.keys()]
        else:
            names = []
        for n in names:
            desc = ""
            p = props.get(n) if isinstance(props, dict) else None
            if isinstance(p, dict):
                desc = " ".join(str(p[x]) for x in ("type", "description", "desc") if x in p)
            elif isinstance(p, str):
                desc = p
            fields.append({"field": n, "desc": desc})
    elif isinstance(raw, list):
        fields = [{"field": str(x), "desc": ""} for x in raw]
    elif isinstance(raw, str):
        fields = [{"field": raw, "desc": "(契约为字符串，字段待确认)"}]
    return {"source_path": path, "required_fields": fields, "raw": raw}


GLOSSARY_KEYS = {"zh", "en", "cn", "english", "chinese", "zh_text", "en_text", "term_zh", "term_en", "term", "translation", "中文", "英文"}


def looks_like_edit(d):
    if not isinstance(d, dict):
        return False
    ks = set(d.keys())
    return any(k in ks for k in KEY_NEW) and not any(k in ks for k in ("output_contract", "case_id"))


def extract_edits(obj, path="$"):
    edits, maps = [], []
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            if looks_like_edit(item):
                e = normalize_edit(item, f"{path}[{i}]")
                if e:
                    edits.append(e)
            else:
                sub_e, sub_m = extract_edits(item, f"{path}[{i}]")
                edits.extend(sub_e)
                maps.extend(sub_m)
    elif isinstance(obj, dict):
        # 形态 A：{"旧文字": "新文字"} 的纯映射
        str_pairs = {k: v for k, v in obj.items() if isinstance(k, str) and isinstance(v, str)}
        if str_pairs and len(str_pairs) == len(obj) and not any(k in obj for k in KEY_NEW + KEY_ID + KEY_LANG) \
                and not any(k.lower() in KEY_STRUCT for k in str_pairs) \
                and not set(k.lower() for k in str_pairs) <= GLOSSARY_KEYS:
            for k, v in str_pairs.items():
                maps.append({"old_text": k, "new_text": v, "source_path": f"{path}.{k}"})
        else:
            for k, v in obj.items():
                if isinstance(v, (dict, list)) and str(k).lower() not in KEY_SKIP:
                    sub_e, sub_m = extract_edits(v, f"{path}.{k}")
                    edits.extend(sub_e)
                    maps.extend(sub_m)
    return edits, maps


def normalize_edit(d, path):
    def pick(keys):
        for k in keys:
            if k in d and d[k] not in (None, ""):
                return d[k], k
        return None, None
    new_text, nk = pick(KEY_NEW)
    old_text, ok = pick(KEY_OLD)
    if not isinstance(new_text, str):
        return None
    label_id, _ = pick(KEY_LABEL_ID)
    # 位置/字体：既支持平铺键（bbox、font_size…），也支持嵌套对象（position:{...}、font:{...}），统一摊平一层
    position = {}
    for k in KEY_POS:
        if k in d and d[k] not in (None, ""):
            if isinstance(d[k], dict):
                position.update({kk: vv for kk, vv in d[k].items() if vv not in (None, "")})
            else:
                position[k] = d[k]
    font = {}
    for k in KEY_FONT:
        if k in d and d[k] not in (None, ""):
            if isinstance(d[k], dict):
                font.update({kk: vv for kk, vv in d[k].items() if vv not in (None, "")})
            else:
                font[k] = d[k]
    lang, _ = pick(KEY_LANG)
    note, _ = pick(("note", "reason", "issue", "problem", "comment"))
    return {
        "label_id": str(label_id) if label_id is not None else f"label-{path}",
        "old_text": old_text if isinstance(old_text, str) else "",
        "new_text": new_text,
        "new_text_key": nk,
        "position": position,
        "font": font,
        "language_override": lang if isinstance(lang, str) else None,
        "note": note if isinstance(note, str) else "",
        "source_path": path,
    }


def scan_task_md(txt):
    """从 task.md 里提取：语言要求线索、图片路径线索。"""
    hints = {"lang_sentences": [], "image_paths": []}
    for line in txt.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if LANG_HINT.search(s) and re.search(r"(语言|中文|英文|双语|language|version)", s, re.I):
            hints["lang_sentences"].append(s[:200])
        for m in re.findall(r"[\w\-./\\\u4e00-\u9fff]+\.(?:png|jpe?g|svg|webp|pdf)", s, re.I):
            hints["image_paths"].append(m)
    return hints


def norm_lang(v):
    """把各种语言写法归一为 zh / en / bilingual / other。"""
    s = (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)).lower()
    if "双语" in s or "bilingual" in s:
        return "bilingual"
    has_zh = bool(re.search(r"中文|chinese|(^|[^a-z])zh([^a-z]|$)", s))
    has_en = bool(re.search(r"英文|english|(^|[^a-z])en([^a-z]|$)", s))
    if has_zh and has_en:
        return "bilingual"
    return "zh" if has_zh else ("en" if has_en else "other")


def detect_language(d, task_hints):
    val, path = find_first(d, KEY_LANG)
    primary = [{"value": val if isinstance(val, str) else json.dumps(val, ensure_ascii=False), "source": path, "norm": norm_lang(val)}] if val is not None else []
    refs = [{"value": s, "source": "task.md", "norm": norm_lang(s)} for s in task_hints["lang_sentences"]]
    if primary:
        conflict = sorted({r["norm"] for r in refs if r["norm"] != "other" and r["norm"] != primary[0]["norm"]})
        return {"value": primary[0]["norm"] if primary[0]["norm"] != "other" else primary[0]["value"],
                "raw_value": primary[0]["value"], "candidates": primary + refs,
                "status": "confirmed",
                "note": "" if not conflict else f"注意：task.md 中另出现「{'/'.join(conflict)}」表述，可能是对个别标签的要求（如英文术语保持英文），请按标签的 language 字段执行"}
    norms = sorted({r["norm"] for r in refs if r["norm"] != "other"})
    return {"value": norms[0] if len(norms) == 1 else None, "raw_value": None, "candidates": refs,
            "status": "confirmed" if len(norms) == 1 else "待确认"}


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        sys.exit(2)
    case_path = args[0]
    task_md, input_dir, out = None, None, None
    i = 1
    while i < len(args):
        if args[i] == "--task-md":
            task_md = args[i + 1]; i += 2
        elif args[i] == "--input-dir":
            input_dir = args[i + 1]; i += 2
        elif args[i] == "--out":
            out = args[i + 1]; i += 2
        else:
            i += 1
    if input_dir is None:
        input_dir = os.path.dirname(os.path.abspath(case_path)) or "."

    try:
        with open(case_path, encoding="utf-8-sig") as f:
            raw_txt = f.read()
        data = json.loads(raw_txt)
    except Exception as e:  # noqa: BLE001
        print(f"错误：无法读取/解析 {case_path}: {e}")
        sys.exit(1)

    unresolved = []
    # 1. case_id
    case_id, id_path = find_first(data, KEY_ID)
    if case_id is None:
        case_id = os.path.splitext(os.path.basename(case_path))[0] + "-待确认"
        unresolved.append("case_id：未在 case.json 中找到，暂用文件名，请阅读原文确认")
    # 2. 输出契约
    contract_raw, c_path = find_first(data, KEY_CONTRACT)
    contract = parse_contract(contract_raw, c_path) if contract_raw is not None else {"source_path": None, "required_fields": [], "raw": None}
    if not contract["required_fields"]:
        unresolved.append("output_contract：未找到或为空，请阅读 case.json / task.md 确认 result.json 必填字段")
    if "case_id" not in [f["field"] for f in contract["required_fields"]]:
        contract["required_fields"].insert(0, {"field": "case_id", "desc": "平台统一要求"})
    # 3. task.md
    hints = {"lang_sentences": [], "image_paths": []}
    task_notes = []
    if task_md and os.path.exists(task_md):
        with open(task_md, encoding="utf-8") as f:
            t = f.read()
        hints = scan_task_md(t)
        task_notes = [s for s in t.splitlines() if s.strip()][:200]
    elif task_md:
        unresolved.append(f"task.md 不存在：{task_md}")
    # 4. 语言版本
    lang = detect_language(data, hints)
    if lang["status"] != "confirmed":
        unresolved.append("语言版本：未唯一确定，请阅读 case.json / task.md 后在 case_plan.json 的 language.value 填写 zh / en / bilingual（可按标签覆盖）")
    # 5. 原图与素材
    images = []
    for p, k, v in walk(data):
        if is_img_path(v):
            images.append({"path": v, "source": p, "exists": os.path.exists(os.path.join(input_dir, v))})
    for m in hints["image_paths"]:
        if m not in [x["path"] for x in images]:
            images.append({"path": m, "source": "task.md", "exists": os.path.exists(os.path.join(input_dir, m))})
    if not images:
        unresolved.append("原图：未在 case.json / task.md 中找到图片路径，请检查 /input 目录")
    for im in images:
        if not im["exists"]:
            unresolved.append(f"原图不存在或路径需换算：{im['path']}（来源 {im['source']}；已按 {input_dir} 解析）")
    # 6. 标签修改项
    edits, maps = extract_edits(data)
    for m in maps:
        edits.append({"label_id": "label-" + m["old_text"][:12], "old_text": m["old_text"], "new_text": m["new_text"],
                      "new_text_key": "(map)", "position": {}, "font": {}, "language_override": None, "note": "来自旧→新文字映射",
                      "source_path": m["source_path"]})
    if not edits:
        unresolved.append("标签修改项：未识别到结构化的修改清单，请阅读 case.json / task.md，把每个标签的 旧文字 / 正确文字 / 位置 手工填进 edits")
    for e in edits:
        if not e["position"]:
            unresolved.append(f"{e['label_id']}：无位置信息，需看原图确定位置（写进 position.description）")
        if not e["old_text"]:
            unresolved.append(f"{e['label_id']}：无旧文字，需看原图确认当前文字是否已正确")

    plan = {
        "schema": "text-fix-case-plan/1",
        "case_id": case_id,
        "case_id_source": id_path,
        "language": lang,
        "output_contract": contract,
        "images": images,
        "input_dir": input_dir,
        "edits": edits,
        "task_md_notes": task_notes,
        "unresolved": unresolved,
    }
    out = out or os.path.join(os.path.dirname(case_path), "case_plan.json")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    print(f"case_id     : {case_id}" + ("" if case_id.endswith("待确认") is False else "  ← 待确认"))
    print(f"语言版本     : {plan['language']['status']}  值={plan['language'].get('value')}"
          + (f"  （原文 {plan['language']['raw_value']}，来源 {lang['candidates'][0]['source']}）" if lang.get('raw_value') else ""))
    if lang.get("note"):
        print(f"  ! {lang['note']}")
    print(f"输出契约字段 : " + ", ".join(f["field"] for f in contract["required_fields"]) + f"  （来源 {contract['source_path']}）")
    print(f"原图/素材    : {len(images)} 个")
    for im in images:
        print(f"  - {im['path']}  [{'存在' if im['exists'] else '缺失/待换算'}]  来源 {im['source']}")
    print(f"标签修改项   : {len(edits)} 个")
    for e in edits:
        print(f"  - [{e['label_id']}] 「{e['old_text']}」→「{e['new_text']}」  位置:{'有' if e['position'] else '无'}  来源 {e['source_path']}")
    print(f"\n待确认 {len(unresolved)} 项：")
    for u in unresolved:
        print(f"  ? {u}")
    print(f"\n已写出 {out}")
    sys.exit(0)


if __name__ == "__main__":
    main()
