# -*- coding: utf-8 -*-
"""
fix_svg_text.py —— 兜底方案 ①：原图是 SVG 时，直接按标签 ID（或旧文字）逐字替换 <text> 内容
用法:
  python fix_svg_text.py <label_plan.json> <in.svg> <out.svg> [--emit-readings readings.json]

规则：只改目标 <text> 元素的文字内容与 font-size（可选 fill），其余字节原样保留（正则定点替换，不重排文档）。
  - 多行：第一个 tspan 延用原 x/y，后续行 y += line_height；
  - 带 rotate 的竖排标签只支持单行（多行会提示「待确认」）；
  --emit-readings：从输出 SVG 读出每个标签的实际文字，生成 readings.json 供 label_guard.py verify 使用。
纯标准库。示例数据为模拟数据。
"""
import json
import re
import sys
import xml.etree.ElementTree as ET

TEXT_RE = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.S | re.I)


def attrs(s):
    return {k.lower(): v for k, v in re.findall(r'([\w:-]+)\s*=\s*"([^"]*)"', s)}


def inner_text(s):
    return "".join(re.findall(r">(?:<!--.*?-->)?([^<]*)<", "<x>" + s + "</x>")) if "<" in s else s


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        print(__doc__)
        sys.exit(2)
    plan_path, in_svg, out_svg = a[0], a[1], a[2]
    emit = a[a.index("--emit-readings") + 1] if "--emit-readings" in a else None
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    with open(in_svg, encoding="utf-8") as f:
        svg = f.read()

    notes, done = [], []
    for lb in plan["labels"]:
        lid, r = lb["label_id"], lb["render"]
        target = None
        for m in TEXT_RE.finditer(svg):
            at = attrs(m.group(1))
            if at.get("id") == lid or (lb["old_text"] and norm(inner_text(m.group(2))) == norm(lb["old_text"])):
                target = m
                break
        if target is None:
            notes.append(f"✘ {lid}: 未找到 id='{lid}' 且旧文字为「{lb['old_text']}」的 <text> 元素")
            continue
        at = attrs(target.group(1))
        x, y = at.get("x", "0"), at.get("y", "0")
        if "transform" in at and "rotate" in at["transform"] and len(r["lines"]) > 1:
            notes.append(f"✘ {lid}: 竖排(rotate)标签不支持多行，待确认（可改为横排或扩大框）")
            continue
        # 重建属性串：只改 font-size / fill，其余原样
        attr_str = target.group(1)
        if f'font-size="' in attr_str:
            attr_str = re.sub(r'font-size="[^"]*"', f'font-size="{r["font_px"]:g}"', attr_str, count=1)
        else:
            attr_str = attr_str + f' font-size="{r["font_px"]:g}"'
        if r.get("color"):
            if 'fill="' in attr_str:
                attr_str = re.sub(r'fill="[^"]*"', f'fill="{r["color"]}"', attr_str, count=1)
            else:
                attr_str = attr_str + f' fill="{r["color"]}"'
        lines = r["lines"]
        if len(lines) == 1:
            body = esc(lines[0])
        else:
            body = "".join(f'<tspan x="{x}" y="{float(y) + i * r["line_height"]:g}">{esc(t)}</tspan>' for i, t in enumerate(lines))
        new_el = f"<text{attr_str}>{body}</text>"
        svg = svg[:target.start()] + new_el + svg[target.end():]
        done.append(lid)
    # 校验仍为合法 XML
    try:
        ET.fromstring(svg.encode("utf-8"))
    except ET.ParseError as e:
        print(f"错误：输出 SVG 不是合法 XML：{e}")
        sys.exit(1)
    with open(out_svg, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"已替换 {len(done)} 个标签：{', '.join(done)} → {out_svg}")
    for n in notes:
        print(n)
    if emit:
        readings = {"labels": [], "visual_checks": {}}
        for lb in plan["labels"]:
            for m in TEXT_RE.finditer(svg):
                if attrs(m.group(1)).get("id") == lb["label_id"]:
                    seg = m.group(2)
                    parts = [inner_text(t) for t in re.findall(r"<tspan[^>]*>(.*?)</tspan>", seg, re.S)] if "<tspan" in seg else [inner_text(seg)]
                    readings["labels"].append({"label_id": lb["label_id"], "observed_text": "\n".join(parts)})
        with open(emit, "w", encoding="utf-8") as f:
            json.dump(readings, f, ensure_ascii=False, indent=2)
        print(f"已从输出 SVG 读出 {len(readings['labels'])} 个标签文字 → {emit}（visual_checks 需人工对比后填写）")
    sys.exit(1 if notes else 0)


def norm(s):
    return " ".join(s.split())


if __name__ == "__main__":
    main()
