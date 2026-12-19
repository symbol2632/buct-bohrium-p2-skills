# -*- coding: utf-8 -*-
"""
deck_overflow：文本框溢出预检 + 可解释的字号/间距阶梯（v5 新增，brief 方向 2）
用法:
  python -X utf8 deck_overflow.py 重排后/slides.md 模板规范.yaml --out-dir 输出目录
  python -X utf8 deck_overflow.py 重排后/slides.md 模板规范.yaml --fix      # 建议可行时直接修订 slides.md 的 fsNN
估算模型（全部打印，可手算核对，不求完美求可解释）:
  - 行宽容量：框宽 mm → pt（×72/25.4）。中文字符当量 1.0×字号，ASCII 当量 ≈0.52×字号；
  - 行数：每条要点 ceil(字符当量×字号 / 行宽 pt)，标题同法；
  - 行高：字号 × 行距 1.35；段间距：每条要点另加 0.3×字号；
  - 可用几何：优先用规范/摄取草案里该版式的 body_box/title_box（deck_ingest 已写入），
    缺省回退 style 页边距推导（正文框 = 页宽-左右边距，高 = 页高-上边距-标题 20mm-间隙 6mm-下边距）；
  - 判定：所需高度 > 可用高度 → 溢出 X mm；字号阶梯 body → -2 → -4 → … 最低 14pt，
    第一个放得下的字号即建议（写入页 class fsNN）；全部放不下 → 建议移讲稿/拆页（列出超长要点）。
纯标准库；示例数据为模拟数据。
"""
import argparse, math, os, sys

TITLE_H_MM, GAP_MM = 20.0, 6.0      # 与 deck_relayout 的标题框常量一致
LINE_SPACING = 1.35
PARA_SPACING_EM = 0.3
MIN_FS = 14


def char_units(text):
    """字符宽度当量：全角/CJK=1.0，ASCII≈0.52（近似，宽字符如大写 W 偏差可接受）。"""
    return sum(1.0 if ord(ch) > 0x2E80 else 0.52 for ch in str(text))


def n_lines(text, fs, box_w_mm):
    line_w_pt = box_w_mm * 72.0 / 25.4
    need_pt = char_units(text) * fs
    return max(1, math.ceil(need_pt / line_w_pt)) if line_w_pt > 0 else 999


def needed_height_mm(texts, fs, box_w_mm):
    """文本块所需高度：行数×行高 + 段间距。"""
    lines = sum(n_lines(t, fs, box_w_mm) for t in texts)
    return (lines * fs * LINE_SPACING + len(texts) * fs * PARA_SPACING_EM) * 25.4 / 72.0


def style_of(tpl):
    st = tpl.get("style", {}) or {}
    sl, mg = st.get("slide", {}) or {}, st.get("margins", {}) or {}

    def mm(v, d):
        try:
            return float(v)
        except (TypeError, ValueError):
            return float(d)
    return {"w": mm(sl.get("width"), 338), "h": mm(sl.get("height"), 190),
            "top": mm(mg.get("top"), 16), "right": mm(mg.get("right"), 20),
            "bottom": mm(mg.get("bottom"), 16), "left": mm(mg.get("left"), 20),
            "title_size": int(float(mm(st.get("fonts", {}).get("title_size"), 32) if st.get("fonts") else 32)),
            "body_size": int(float(mm(st.get("fonts", {}).get("body_size"), 22) if st.get("fonts") else 22))}


def parse_box(v):
    """'x,y,w×h' → (x, y, w, h)；解析失败返回 None。"""
    try:
        x, y, wh = str(v).split(",")
        w, h = wh.split("x")
        return tuple(float(t) for t in (x, y, w, h))
    except Exception:
        return None


def boxes_for(lay, S):
    """该版式的 (title_box, body_box, 来源说明)：优先规范里的几何，缺省按页边距推导。"""
    tb = parse_box(lay.get("title_box", "")) if lay else None
    bb = parse_box(lay.get("body_box", "")) if lay else None
    if tb is not None and bb is not None:
        src = "版式几何（摄取）"
    elif tb is not None:
        src = "标题框取自摄取几何，正文框按页边距推导"
    else:
        src = "页边距推导（规范无版式几何）"
    if tb is None:
        tb = (S["left"], S["top"], S["w"] - S["left"] - S["right"], TITLE_H_MM)
    if bb is None:
        bb = (S["left"], S["top"] + TITLE_H_MM + GAP_MM,
              S["w"] - S["left"] - S["right"],
              S["h"] - S["top"] - TITLE_H_MM - GAP_MM - S["bottom"])
    return tb, bb, src


def page_of_class(p):
    """class 里除 fsNN 外的 token 是版式名。"""
    toks = (p.get("layout") or "").split()
    fs = next((int(t[2:]) for t in toks if t.startswith("fs") and t[2:].isdigit()), None)
    name = " ".join(t for t in toks if not (t.startswith("fs") and t[2:].isdigit()))
    return name, fs


def main():
    from deck_source import load_deck, save_text
    from deck_template_adapter import parse_mini_yaml
    from deck_relayout import style_of
    ap = argparse.ArgumentParser(description="文本框溢出预检 + 字号阶梯建议")
    ap.add_argument("deck", help="重排后/slides.md（Marp 兼容）")
    ap.add_argument("template", help="模板规范 YAML（或 deck_ingest 生成的规范草案）")
    ap.add_argument("--out-dir", default=None, help="溢出预检报告输出目录（缺省打印到控制台）")
    ap.add_argument("--fix", action="store_true", help="建议可行时直接把 fsNN 写进 slides.md 的页 class（原样备份 .bak）")
    a = ap.parse_args()
    try:
        meta, pages = load_deck(a.deck)
        tpl = parse_mini_yaml(open(a.template, encoding="utf-8").read())
    except OSError as e:
        print(f"错误：{e}")
        sys.exit(1)
    layouts = {l["name"]: l for l in tpl.get("layouts", [])}
    S = style_of(tpl)
    lines = ["== 溢出预检报告（估算模型可解释，全部公式见脚本头注释）==",
             f"deck: {os.path.basename(a.deck)}；规范: {os.path.basename(a.template)}；"
             f"字号基准 标题 {S['title_size']}pt / 正文 {S['body_size']}pt；阶梯步长 2pt，最低 {MIN_FS}pt", ""]
    fixed, warns, overflow_pages = 0, [], []
    for i, p in enumerate(pages, 1):
        name, fs_cur = page_of_class(p)
        lay = layouts.get(name) or {}
        tb, bb, src = boxes_for(lay, S)
        title = str(p.get("title", ""))
        bullets = [str(b) for b in (p.get("bullets", []) or [])]
        body_fs = fs_cur or S["body_size"]
        t_lines = n_lines(title, S["title_size"], tb[2]) if title else 0
        t_need = t_lines * S["title_size"] * 1.2 * 25.4 / 72.0
        b_need = needed_height_mm(bullets, body_fs, bb[2]) if bullets else 0.0
        head_t, head_b = tb[3] - t_need, bb[3] - b_need
        row = [f"== 第 {i} 页 [{name or 'content'}]（几何来源：{src}）=="]
        if title:
            ok_t = head_t >= 0
            row.append(f"标题框 {tb[2]:.0f}×{tb[3]:.0f}mm：{t_lines} 行 × {S['title_size']}pt×1.2 → 需 {t_need:.1f}mm / 可用 {tb[3]:.0f}mm → "
                       + ("余量 %.1fmm ✔" % head_t if ok_t else f"溢出 {-head_t:.1f}mm ✘（建议压缩标题或该版式加高标题框）"))
            if not ok_t:
                warns.append(f"第 {i} 页标题溢出 {-head_t:.1f}mm（{len(title)} 字）")
        if bullets:
            fit = body_fs if head_b >= 0 else None
            ladder = []
            if fit is None:
                for fs in range(body_fs - 2, MIN_FS - 1, -2):
                    h = needed_height_mm(bullets, fs, bb[2])
                    ladder.append((fs, bb[3] - h))
                    if h <= bb[3]:
                        fit = fs
                        break
            row.append(f"正文框 {bb[2]:.0f}×{bb[3]:.0f}mm，{len(bullets)} 条要点，字号 {body_fs}pt："
                       f"需 {b_need:.1f}mm / 可用 {bb[3]:.0f}mm → " + ("余量 %.1fmm ✔" % head_b if head_b >= 0 else "溢出 %.1fmm ✘" % -head_b))
            if fit is not None and head_b < 0:
                row.append(f"→ 字号阶梯建议：降到 {fit}pt 可容纳（阶梯试算 " +
                           "，".join(f"{fs}pt 余{head:+.1f}mm" for fs, head in ladder[:len(ladder)]) + "）")
                fixed += 1
                overflow_pages.append((i, fit))
                warns.append(f"第 {i} 页正文溢出 {-head_b:.1f}mm → 建议字号 {fit}pt（阶梯自动）")
            elif fit is None:
                longest = sorted(bullets, key=len, reverse=True)[:2]
                row.append("→ 阶梯到最低字号仍溢出 → 建议移讲稿/拆页；最长要点：" +
                           "；".join(f"「{b[:20]}…」({len(b)} 字)" for b in longest))
                warns.append(f"第 {i} 页正文降字号仍溢出，需移讲稿/拆页")
            elif head_b >= 0 and head_b < 3:
                warns.append(f"第 {i} 页正文余量仅 {head_b:.1f}mm（<3mm），字号勿再加大")
        lines += row + [""]

    lines.append("== 汇总 ==")
    if not warns:
        lines.append(f"{len(pages)} 页全部在版心内 ✔（估算余量见上，公式可复核）")
    else:
        for w in warns:
            lines.append("⚠️ " + w)
        lines.append(f"共 {len(warns)} 项提示；其中 {fixed} 页可用字号阶梯自动修复" + ("（--fix 已/可自动写入 fsNN）" if overflow_pages else "，其余需人工移讲稿/拆页"))

    report = "\n".join(lines) + "\n"
    if a.out_dir:
        save_text(os.path.join(a.out_dir, "溢出预检.txt"), report)
    print(report, end="")
    if overflow_pages and a.fix:
        bak = a.deck + ".bak"
        raw = open(a.deck, encoding="utf-8").read()
        open(bak, "w", encoding="utf-8").write(raw)
        mrows = raw.splitlines()
        n = 0
        for idx, (page_no, fs) in enumerate(overflow_pages, 1):
            cnt = 0
            for j, l in enumerate(mrows):
                if l.startswith("<!-- _class:"):
                    cnt += 1
                    if cnt == page_no:
                        toks = l[:-4].split()[2:]   # 去掉 " -->" 后的 class token 序列
                        old_fs = next((t for t in toks if t.startswith("fs") and t[2:].isdigit()), None)
                        if old_fs is None:
                            mrows[j] = l[:-4] + f" fs{fs}" + " -->"
                            n += 1
                        elif int(old_fs[2:]) != fs:   # 已有字号标记：替换为阶梯建议值（相邻档位则不动）
                            mrows[j] = l[:-4].replace(old_fs, f"fs{fs}") + " -->"
                            n += 1
        save_text(a.deck, "\n".join(mrows))
        print(f"--fix：{n} 页 class 已写入字号阶梯（原稿备份 {os.path.basename(bak)}）")
    sys.exit(0 if not warns else 1)


if __name__ == "__main__":
    main()
