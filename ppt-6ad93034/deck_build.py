# -*- coding: utf-8 -*-
"""
演示稿生成器：结构化大纲（JSON）→ 可编辑演示稿源（Marp 兼容 Markdown）
用法:
  python -X utf8 deck_build.py 大纲.json --out slides.md [--theme default] [--check]
  python -X utf8 deck_build.py --from-slides 旧文本稿.md --title 标题 --out slides.md
纯标准库；产出纯文本，不产 .pptx（需要 pptx 见 deck_to_pptx.py）。示例数据为模拟数据。
"""
import argparse, json, sys
from deck_source import parse_deck, dump_deck, import_slides_text, save_deck, load_deck, content_hash

LAYOUTS = ("title", "content", "section", "end")


def load_outline(path):
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    problems = []
    if not isinstance(data, dict):
        print("错误：大纲顶层必须是 JSON 对象（含 title、meta、pages）"); sys.exit(1)
    pages = data.get("pages")
    if not isinstance(pages, list) or not pages:
        problems.append("大纲缺少非空的 pages 列表")
        pages = []
    for i, p in enumerate(pages, 1):
        pid = p.get("id", f"p{i}")
        if not str(p.get("title", "")).strip():
            problems.append(f"{pid}: 缺 title")
        lay = p.get("layout", "content")
        if lay not in LAYOUTS:
            problems.append(f"{pid}: layout={lay!r} 不在 {LAYOUTS}")
        b = p.get("bullets", [])
        if not isinstance(b, list) or any(not isinstance(x, str) for x in b):
            problems.append(f"{pid}: bullets 必须是字符串数组")
        e = p.get("evidence", "")
        if e is not None and not isinstance(e, str):
            problems.append(f"{pid}: evidence 必须是字符串（论文图/表/章节/数据定位）")
    if problems:
        print("错误：大纲不符合 schema：\n  " + "\n  ".join(problems)); sys.exit(1)
    norm = []
    for i, p in enumerate(pages, 1):
        norm.append({"layout": p.get("layout", "content"), "title": str(p["title"]).strip(),
                     "bullets": [x.strip() for x in p.get("bullets", []) if str(x).strip()],
                     "note": str(p.get("note", "")).strip(),
                     "evidence": str(p.get("evidence", "") or "").strip()})
    meta = {"marp": "true", "theme": data.get("meta", {}).get("theme", "default"), "paginate": "true"}
    if data.get("title"):
        meta["title"] = data["title"]
    for k in ("presenter", "date"):
        if data.get("meta", {}).get(k):
            meta["author" if k == "presenter" else "date"] = data["meta"][k]
    return meta, norm, [p.get("id", f"p{i}") for i, p in enumerate(pages, 1)]


def summarize(meta, pages, ids):
    n_notes = sum(1 for p in pages if p["note"])
    n_evid = sum(1 for p in pages if p.get("evidence"))
    print(f"已生成 {len(pages)} 页：")
    for pid, p in zip(ids, pages):
        flags = ""
        if not p["note"]:
            flags += "  ⚠ 无讲稿"
        if not p.get("evidence"):
            flags += "  ⚠ 无证据"
        print(f"  {pid:<4} [{p['layout']:<7}] {p['title'] or '(无标题)'} · 要点 {len(p['bullets'])} 条{flags}")
    print(f"要点合计 {sum(len(p['bullets']) for p in pages)} 条；带讲稿 {n_notes}/{len(pages)} 页；带证据 {n_evid}/{len(pages)} 页；{content_hash(meta, pages)}")


def main():
    ap = argparse.ArgumentParser(description="结构化大纲 → 可编辑演示稿源")
    ap.add_argument("outline", nargs="?", help="大纲 JSON 文件")
    ap.add_argument("--out", required=True, help="输出的演示稿源 .md")
    ap.add_argument("--theme", default=None, help="Marp 主题（默认取大纲 meta.theme，否则 default）")
    ap.add_argument("--from-slides", action="store_true", help="输入改为 '## 第N页' 文本稿（Markdown）")
    ap.add_argument("--title", default=None, help="--from-slides 时的演示标题")
    ap.add_argument("--check", action="store_true", help="写出后回读，核对标题/要点/讲稿一致")
    a = ap.parse_args()
    if not a.outline:
        ap.print_help(); sys.exit(2)
    try:
        if a.from_slides:
            with open(a.outline, encoding="utf-8-sig") as f:
                pages = import_slides_text(f.read())
            if not pages:
                print("错误：文本稿未找到任何 '## 第N页' 结构"); sys.exit(1)
            meta = {"marp": "true", "theme": a.theme or "default", "paginate": "true"}
            if a.title:
                meta["title"] = a.title
            ids = [f"p{i}" for i in range(1, len(pages) + 1)]
        else:
            meta, pages, ids = load_outline(a.outline)
            if a.theme:
                meta["theme"] = a.theme
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"错误：{e}"); sys.exit(1)

    save_deck(a.out, meta, pages)
    summarize(meta, pages, ids)
    if a.check:
        m2, p2 = load_deck(a.out)
        same = (len(p2) == len(pages) and all(
            x["title"] == y["title"] and x["bullets"] == y["bullets"] and x["note"] == y["note"] and x["layout"] == y["layout"]
            for x, y in zip(pages, p2)))
        print("回读核对：" + ("一致 ✔" if same else "不一致 ✘（请检查标题/要点是否含特殊符号）"))
        if not same:
            sys.exit(1)


if __name__ == "__main__":
    main()
