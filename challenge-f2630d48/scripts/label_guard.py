# -*- coding: utf-8 -*-
"""
label_guard.py —— 标签修改计划（换行/字号）与生成后核对
用法:
  python label_guard.py plan   <case_plan.json> [--default-font 14] [--default-box 200] [--default-max-lines 2]
                               [--default-min-font 10] [--out label_plan.json]
  python label_guard.py verify <label_plan.json> <readings.json> [--out label_check.json] [--md label_check.md]

plan   ：把每个标签的「正确文字」按文本框宽度排版——估算文字宽度、按词/字换行、必要时逐级缩小字号；
         输出每行文字与字号，供写提示词和兜底脚本使用。**不删减任何文字**（brief：不得为缩短文字删掉科学限定语）。
verify ：把执行者从生成图上逐字读出的文字（readings.json）与正确文字逐字比对，并检查语言版本、旧文字残留、
         非目标图形保持情况；全部通过 exit 0，否则 exit 1。
readings.json 格式：
  {"labels": [{"label_id": "legend-1", "observed_text": "Coulombic Efficiency"}, ...],
   "visual_checks": {"canvas_size_same": true, "non_target_text_same": true, "graphics_count_same": true,
                     "colors_same": true, "no_overlap_or_occlusion": true}}
纯标准库。示例数据为模拟数据。
"""
import json
import os
import sys
import unicodedata

CJK_RANGES = ((0x2E80, 0x2FDF), (0x3000, 0x303F), (0x3040, 0x30FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF),
               (0xF900, 0xFAFF), (0xFF00, 0xFFEF), (0xAC00, 0xD7AF))
SUBSCRIPTS = set("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺₋")


def is_cjk(ch):
    o = ord(ch)
    return any(a <= o <= b for a, b in CJK_RANGES)


def has_cjk(s):
    return any(is_cjk(c) for c in s)


def lang_of(s):
    cjk = has_cjk(s)
    latin = any(("a" <= c.lower() <= "z") for c in s)
    if cjk and latin:
        return "bilingual"
    return "zh" if cjk else ("en" if latin else "unknown")


def char_em(ch):
    """单字宽度（em）：CJK 1.0，小写 0.52，大写/数字 0.62，空格 0.28，下标 0.35，其他 0.6。近似值。"""
    if is_cjk(ch):
        return 1.0
    if ch in SUBSCRIPTS:
        return 0.35
    if ch == " ":
        return 0.28
    if ch.islower():
        return 0.52
    if ch.isupper() or ch.isdigit():
        return 0.62
    if ch in ".,;:'|!i l":
        return 0.28
    return 0.6


def text_em(s):
    return sum(char_em(c) for c in s)


def tokenize(s):
    """CJK 逐字切分，拉丁按词（保留词后空格），便于换行不拆英文单词。"""
    tokens, buf = [], ""
    for ch in s:
        if is_cjk(ch) or ch in SUBSCRIPTS and not buf:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        elif ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        else:
            buf += ch
    if buf:
        tokens.append(buf)
    return tokens


def wrap(text, box_w, font_px):
    """贪心换行：返回行列表。英文在空格处断，中文可任意处断；词后空格在行尾去掉。"""
    lines, cur = [], ""
    for tok in tokenize(text):
        cand = cur + tok
        if text_em(cand.rstrip()) * font_px <= box_w or not cur:
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = "" if tok == " " else tok
    lines.append(cur.rstrip())
    return [l for l in lines if l]


def layout_label(edit, defaults):
    text = edit["new_text"]
    font = edit.get("font") or {}
    pos = edit.get("position") or {}
    font_px = float(font.get("size") or font.get("font_size") or defaults["font"])
    min_px = float(font.get("min_size") or defaults["min_font"])
    max_lines = int(font.get("max_lines") or defaults["max_lines"])
    bbox = pos.get("bbox")
    if bbox and len(bbox) == 4:
        box_w = float(bbox[2])
    elif font.get("max_width"):
        box_w = float(font["max_width"])
    elif font.get("max_chars"):
        box_w = float(font["max_chars"]) * font_px * 0.6
    else:
        box_w = defaults["box"]

    warnings, status = [], "OK"
    forced = "\n" in text
    paragraphs = [p for p in text.split("\n")]
    if forced:
        lines, used_px = paragraphs, font_px
        for p in paragraphs:
            if text_em(p) * used_px > box_w:
                warnings.append(f"案例给定换行后某行仍超出文本框宽度 {box_w:.0f}px（约 {text_em(p) * used_px:.0f}px）→ 需按案例允许缩小字号或确认框宽")
                status = "NEEDS-CONFIRM"
        if len(lines) > max_lines:
            warnings.append(f"案例给定 {len(lines)} 行，超过 max_lines={max_lines} → 按案例为准，标记待确认")
            status = "NEEDS-CONFIRM"
    else:
        used_px = font_px
        lines = wrap(text, box_w, used_px)
        while len(lines) > max_lines and used_px > min_px + 1e-6:
            used_px = max(min_px, round(used_px * 0.9, 1))
            lines = wrap(text, box_w, used_px)
        if len(lines) > max_lines:
            status = "OVERFLOW"
            warnings.append(f"文字在最小字号 {min_px:g}px 下仍需 {len(lines)} 行 > {max_lines} 行；"
                            f"不得删减文字 → 待确认：允许扩大文本框/行数，或确认可用的更小字号")
        elif used_px < font_px:
            warnings.append(f"为放进文本框宽度 {box_w:.0f}px，字号由 {font_px:g}px 降为 {used_px:g}px（不低于最小字号 {min_px:g}px）")
            status = "FONT-REDUCED"
    # 高度溢出时先逐级缩字号（不低于最小字号）再判 OVERFLOW
    if bbox and len(bbox) == 4:
        while round(used_px * 1.25, 1) * len(lines) > float(bbox[3]) * 1.15 and used_px > min_px + 1e-6:
            used_px = max(min_px, round(used_px * 0.9, 1))
            if not forced:
                lines = wrap(text, box_w, used_px)
        if used_px < font_px and status == "OK":
            warnings.append(f"为放进文本框高度 {bbox[3]}px，字号由 {font_px:g}px 降为 {used_px:g}px（不低于最小字号 {min_px:g}px）")
            status = "FONT-REDUCED"
    line_h = round(used_px * 1.25, 1)
    block_h = line_h * len(lines)
    if bbox and len(bbox) == 4 and block_h > float(bbox[3]) * 1.15:
        warnings.append(f"文字块高 {block_h:.0f}px 超过文本框高 {bbox[3]}px 的 15% 容差 → 需下移/扩大框或缩小字号，待确认")
        status = "OVERFLOW" if status == "OK" else status
    if not bbox and not font.get("max_width") and not font.get("max_chars"):
        warnings.append("案例未给文本框宽度，按默认宽度估算；实际以原图同层标签宽度为准")
    return {"lines": lines, "font_px": used_px, "original_font_px": font_px, "box_width": box_w,
            "line_height": line_h, "block_height": round(block_h, 1), "align": font.get("align", "left"),
            "color": font.get("color"), "forced_break": forced, "status": status, "warnings": warnings}


def lang_check(text, want):
    """返回 (是否合规, 说明)。zh：必须含中文（允许单位/符号含拉丁字母）；en：不得含中文；
    bilingual：图稿级要求，以每个标签给定的文字为准（单个标签可只含一种语言），不判失败。"""
    want = (want or "").strip().lower()
    got = lang_of(text)
    if want in ("zh", "chinese", "中文"):
        return (has_cjk(text), "要求中文版本" if has_cjk(text) else f"要求中文，但读出的文字不含中文（识别为 {got}）")
    if want in ("en", "english", "英文"):
        return (not has_cjk(text), "要求英文版本，图上不得出现中文" if not has_cjk(text) else "要求英文版本，但文字含中文")
    if "bi" in want or "双语" in want:
        return (True, "中英双语版本：以每个标签给定的文字为准，不额外增删语言")
    if not want:
        return (False, "语言版本未确定 → 待确认")
    return (True, f"语言要求「{want}」按标签文字为准")


def cmd_plan(args):
    path = args[0]
    defaults = {"font": 14.0, "min_font": 10.0, "max_lines": 2, "box": 200.0}
    out = None
    i = 1
    while i < len(args):
        k = args[i]
        if k == "--default-font":
            defaults["font"] = float(args[i + 1]); i += 2
        elif k == "--default-min-font":
            defaults["min_font"] = float(args[i + 1]); i += 2
        elif k == "--default-max-lines":
            defaults["max_lines"] = int(args[i + 1]); i += 2
        elif k == "--default-box":
            defaults["box"] = float(args[i + 1]); i += 2
        elif k == "--out":
            out = args[i + 1]; i += 2
        else:
            i += 1
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    plan_lang = (plan.get("language") or {}).get("value")
    labels = []
    for e in plan.get("edits", []):
        r = layout_label(e, defaults)
        ok, msg = lang_check(e["new_text"], e.get("language_override") or plan_lang)
        if not ok and "待确认" not in msg:
            r["warnings"].append(f"语言版本不符：{msg}")
            r["status"] = "FAIL"
        elif not ok:
            r["warnings"].append(msg)
            if r["status"] == "OK":
                r["status"] = "NEEDS-CONFIRM"
        labels.append({**{k: e[k] for k in ("label_id", "old_text", "new_text", "position", "language_override", "source_path") if k in e},
                       "language": e.get("language_override") or plan_lang, "language_note": msg,
                       "render": r, "status": r["status"], "warnings": r["warnings"]})
    out = out or os.path.join(os.path.dirname(os.path.abspath(path)), "label_plan.json")
    doc = {"schema": "label-plan/1", "case_id": plan.get("case_id"), "language": plan.get("language"),
           "defaults": defaults, "labels": labels}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(f"== 标签排版计划（{len(labels)} 个标签）==")
    bad = 0
    for lb in labels:
        r = lb["render"]
        print(f"[{lb['status']:<13}] {lb['label_id']}: " + " ⏎ ".join(r["lines"]) +
              f"  ｜ {len(r['lines'])} 行 字号 {r['font_px']:g}px 框宽 {r['box_width']:.0f}px 语言 {lb['language']}")
        for w in lb["warnings"]:
            print(f"      ! {w}")
        if lb["status"] in ("FAIL", "OVERFLOW"):
            bad += 1
    print(f"\n已写出 {out}；FAIL/OVERFLOW {bad} 个（需处理后再生成图稿）")
    sys.exit(1 if bad else 0)


def norm(s):
    return "\n".join(" ".join(l.split()) for l in s.strip().splitlines())


def cmd_verify(args):
    plan_path, read_path = args[0], args[1]
    out = md = None
    i = 2
    while i < len(args):
        if args[i] == "--out":
            out = args[i + 1]; i += 2
        elif args[i] == "--md":
            md = args[i + 1]; i += 2
        else:
            i += 1
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    with open(read_path, encoding="utf-8") as f:
        readings = json.load(f)
    obs = {r.get("label_id"): r.get("observed_text", "") for r in readings.get("labels", [])}
    visual = readings.get("visual_checks", {})
    plan_lang = (plan.get("language") or {}).get("value")
    rows = []
    for lb in plan["labels"]:
        expected = lb["render"]["lines"]
        expected_text = "\n".join(expected)
        observed = obs.get(lb["label_id"])
        row = {"label_id": lb["label_id"], "expected": expected_text, "observed": observed, "status": "FAIL", "problems": []}
        if observed is None:
            row["problems"].append("未提供读出的文字（未核对）")
        else:
            o = norm(observed)
            if o == norm(expected_text):
                row["text_match"] = "exact"
            elif unicodedata.normalize("NFKC", o) == unicodedata.normalize("NFKC", norm(expected_text)):
                row["text_match"] = "nfkc-equal"
                row["problems"].append("全角/半角或兼容字符与目标不一致（如 － vs -），建议改为逐字一致")
            else:
                row["text_match"] = "mismatch"
                # 找第一处差异
                a, b = norm(expected_text), o
                k = next((j for j in range(min(len(a), len(b))) if a[j] != b[j]), min(len(a), len(b)))
                row["problems"].append(f"文字不一致：第 {k + 1} 个字符起 期望「{a[max(0, k - 4):k + 8]}」实得「{b[max(0, k - 4):k + 8]}」".replace("\n", "⏎"))
            old_flat = lb["old_text"].replace("\n", " ")
            new_flat = lb["new_text"].replace("\n", " ")
            if old_flat and old_flat != new_flat and old_flat not in new_flat and old_flat in o.replace("\n", " "):
                row["problems"].append(f"旧文字「{lb['old_text']}」仍残留")
            ok, msg = lang_check(o, lb.get("language") or plan_lang)
            row["language_ok"] = ok
            if not ok:
                row["problems"].append(f"语言版本不符：{msg}")
            if row["text_match"] in ("exact", "nfkc-equal") and not any(p.startswith(("文字不一致", "旧文字", "语言版本")) for p in row["problems"]):
                row["status"] = "PASS" if row["text_match"] == "exact" else "PASS-WARN"
        rows.append(row)
    vis = {k: visual.get(k) for k in ("canvas_size_same", "non_target_text_same", "graphics_count_same", "colors_same", "no_overlap_or_occlusion")}
    missing_vis = [k for k, v in vis.items() if v is not True]
    n_fail = sum(1 for r in rows if r["status"] == "FAIL")
    overall = "FAIL" if n_fail or missing_vis else "PASS"
    doc = {"schema": "label-check/1", "case_id": plan.get("case_id"), "overall": overall,
           "labels": rows, "visual_checks": vis, "visual_checks_missing": missing_vis,
           "summary": {"total": len(rows), "pass": sum(1 for r in rows if r["status"].startswith("PASS")), "fail": n_fail}}
    out = out or os.path.join(os.path.dirname(os.path.abspath(plan_path)), "label_check.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    lines = [f"# 标签核对结果（{plan.get('case_id')}）", "", f"总体：**{overall}**（通过 {doc['summary']['pass']} / 共 {len(rows)}）", "",
             "| 标签 | 期望文字 | 图上读出 | 结果 | 问题 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['label_id']} | {r['expected'].replace(chr(10), ' ⏎ ')} | {(r['observed'] or '—').replace(chr(10), ' ⏎ ')} | {r['status']} | {'；'.join(r['problems']) or '-'} |")
    lines += ["", "## 非目标图形保持（视觉对比）"]
    for k, v in vis.items():
        lines.append(f"- {k}: {'✓' if v is True else ('未填/否' if v is None else '✗')}")
    if missing_vis:
        lines.append(f"- 未完成项：{', '.join(missing_vis)}（需实际对比原图后填写）")
    md = md or os.path.splitext(out)[0] + ".md"
    with open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n已写出 {out} 与 {md}")
    sys.exit(0 if overall == "PASS" else 1)


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("plan", "verify"):
        print(__doc__)
        sys.exit(2)
    (cmd_plan if sys.argv[1] == "plan" else cmd_verify)(sys.argv[2:])


if __name__ == "__main__":
    main()
