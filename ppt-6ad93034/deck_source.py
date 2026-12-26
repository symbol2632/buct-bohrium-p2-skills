# -*- coding: utf-8 -*-
"""
演示稿源（deck source）读写模块：Marp 兼容的纯文本 Markdown。
格式：
  ---                       ← frontmatter（marp/theme/title…，可为空）
  marp: true
  ---
  <!-- _class: content -->  ← 页面布局（title / content / end …）
  # 页面标题
  - 要点一
  - 要点二
  <!-- 讲稿备注 -->
  ---
纯标准库；不产二进制。
"""
import hashlib, os, re, tempfile

CLASS_RE = re.compile(r"^<!--\s*_class:\s*(.+?)\s*-->$")   # 可带多个 class，如 "content fs20"
META_ORDER = ("marp", "theme", "paginate", "size", "title", "author", "date")


EVIDENCE_PREFIX = "证据:"   # 页级证据注释：<!-- 证据: 论文图3 / 第4章 -->，进入页级证据映射


def parse_deck(text):
    """文本 → (meta: dict, pages: list[dict])。每页 {layout, title, bullets, note, evidence}。"""
    lines = text.replace("\r\n", "\n").split("\n")
    meta, i = {}, 0
    if lines and lines[0].strip() == "---":
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            s = lines[i].rstrip()
            if s.strip() and not s.strip().startswith("#") and ":" in s:
                k, _, v = s.strip().partition(":")
                k, v = k.strip(), v.strip()
                if k == "style" and v in ("", "|", ">"):
                    css = []
                    i += 1
                    while i < len(lines) and lines[i].startswith(" ") and lines[i].strip() != "---":
                        css.append(lines[i][2:] if lines[i].startswith("  ") else lines[i].lstrip())
                        i += 1
                    meta["style"] = "\n".join(css)
                    continue
                meta[k] = v
            i += 1
        i += 1
    slides, cur = [], []
    while i < len(lines):
        if lines[i].strip() == "---":
            slides.append(cur); cur = []
        else:
            cur.append(lines[i])
        i += 1
    slides.append(cur)

    pages = []
    for sl in slides:
        if not any(l.strip() for l in sl):
            continue
        page = {"layout": "content", "title": "", "bullets": [], "note": "", "evidence": ""}
        for l in sl:
            s = l.strip()
            if not s:
                continue
            m = CLASS_RE.match(s)
            if m:
                page["layout"] = m.group(1); continue
            if s.startswith("<!--") and s.endswith("-->"):
                c = s[4:-3].strip()
                if c.startswith("_"):           # 其他 Marp 指令，忽略
                    continue
                if c.startswith(EVIDENCE_PREFIX):
                    page["evidence"] = (page["evidence"] + " " + c[len(EVIDENCE_PREFIX):].strip()).strip()
                    continue
                page["note"] = (page["note"] + " " + c).strip()
                continue
            if s.startswith("# "):
                if not page["title"]:
                    page["title"] = s[2:].strip()
                else:
                    page["bullets"].append(s[2:].strip())
                continue
            if s.startswith("- "):
                page["bullets"].append(s[2:].strip()); continue
            page["bullets"].append(s)           # 裸文本行按要点收
        pages.append(page)
    return meta, pages


def dump_deck(meta, pages):
    out = ["---"]
    for k in META_ORDER:
        if meta.get(k) not in (None, ""):
            out.append(f"{k}: {meta[k]}")
    for k, v in meta.items():
        if k in META_ORDER or k == "style" or v in (None, ""):
            continue
        out.append(f"{k}: {v}")
    if meta.get("style"):
        out.append("style: |")
        out += ["  " + l for l in meta["style"].split("\n")]
    out.append("---")
    for p in pages:
        out += ["", f"<!-- _class: {p.get('layout') or 'content'} -->", ""]
        if p.get("title"):
            out += [f"# {p['title']}", ""]
        for b in p.get("bullets", []):
            out.append(f"- {b}")
        if p.get("note"):
            out += ["", f"<!-- {p['note']} -->", ""]
        if p.get("evidence"):
            out += ["", f"<!-- {EVIDENCE_PREFIX} {p['evidence']} -->", ""]
        out.append("---")
    return "\n".join(out).rstrip("\n") + "\n"


def load_deck(path):
    with open(path, encoding="utf-8-sig") as f:   # 容忍 UTF-8 BOM，否则首行 "---" 读不出来、frontmatter 会被当成正文
        return parse_deck(f.read())


def save_text(path, text):
    """原子写入：先写临时文件再替换，避免写一半被打断。固定 \\n 换行。"""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def save_deck(path, meta, pages):
    save_text(path, dump_deck(meta, pages))


def content_hash(meta, pages):
    return "sha256:" + hashlib.sha256(dump_deck(meta, pages).encode("utf-8")).hexdigest()[:12]


def export_slides_text(pages):
    """演示稿源 → '## 第N页' 文本稿（旧版改稿器的输入格式，兼容桥接）。"""
    out = []
    for n, p in enumerate(pages, 1):
        out.append(f"## 第{n}页")
        if p.get("title"):
            out.append(p["title"])
        out += list(p.get("bullets", []))
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def import_slides_text(text):
    """'## 第N页' 文本稿 → pages（首行作标题，其余作要点；布局一律 content）。"""
    pages, cur = [], None
    for i, raw in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^##\s*第(\d+)页", s)
        if m:
            if cur:
                pages.append(cur)
            cur = {"layout": "content", "title": "", "bullets": [], "note": "", "evidence": ""}
        elif cur is None:
            raise ValueError(f"第 {i} 行不在任何 '## 第N页' 之下：{s}")
        elif s.startswith("#"):
            continue
        elif not cur["title"]:
            cur["title"] = s
        else:
            cur["bullets"].append(s)
    if cur:
        pages.append(cur)
    return pages
