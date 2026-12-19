# -*- coding: utf-8 -*-
"""
pdf_to_notes：论文 PDF → 论文笔记 Markdown 草案（v4 新增，补齐"论文 PDF → 笔记"断点）
用法:
  python -X utf8 pdf_to_notes.py 论文.pdf --out 笔记草案.md [--report 提取报告.txt]
行为:
  - 逐页提取文本，按 IMRaD+L 关键词把行分入 背景/方法/结果/结论/限制 章节（不能识别的进"其他"，要求人工复核）；
  - 每条要点末尾标注 (p页码)——页级来源定位，与 paper_to_outline 的证据映射衔接；
  - 含"图N/表N"的句子自动进「图表登记」草案（编号规范化为 图N/表N，Figure/Table/Fig 同步映射；截断句作标题草案）；
  - 加密 PDF → 明确报错并提示解密；损坏/扫描件（零文本）→ 报"未能提取，疑似扫描件，走 OCR"；
  - 无 pypdf 时退出码 2 并提示改用平台 pdf-text-tool 提取文本后整理。
依赖: pypdf（可选，pip install pypdf）。示例与自测用程序化模拟 PDF，正式案例以 /input 实际文件为准。
"""
import argparse, os, re, sys

IMRAD = {
    "背景": ("引言", "背景", "研究现状", "introduction", "related work"),
    "方法": ("方法", "实验", "合成", "制备", "表征", "methods", "experimental", "materials"),
    "结果": ("结果", "讨论", "性能分析", "results", "discussion"),
    "结论": ("结论", "总结", "展望", "conclusion", "summary"),
    "限制": ("限制", "局限", "不足", "limitations", "drawback"),
}
FIG_SENT_RE = re.compile(r"(图|表|Figure|Table|Fig\.?)\s*([0-9]+)")
FIG_HEAD_RE = re.compile(r"^(图|表|Figure|Table|Fig\.?)\s*([0-9]+)")
BULLET_LEN = 60


def heading_sec(line):
    """仅当行像章节标题时才改判分节（短行、非图注句、含 IMRaD 关键词），避免正文句误分节。"""
    if len(line) > 30 or FIG_HEAD_RE.match(line):
        return None
    low = line.lower()
    for sec, keys in IMRAD.items():
        if any(k in low for k in keys):
            return sec
    return None


def main():
    ap = argparse.ArgumentParser(description="论文 PDF → 笔记 Markdown 草案")
    ap.add_argument("pdf")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default=None, help="提取报告输出路径（默认 <out 去掉扩展名>_提取报告.txt）")
    a = ap.parse_args()
    if not os.path.exists(a.pdf):
        sys.exit(f"错误：找不到输入文件 {a.pdf}")
    try:
        from pypdf import PdfReader
    except ImportError:
        print("未安装 pypdf（pip install pypdf）；或改用平台 pdf-text-tool 提取文本后按笔记格式整理")
        sys.exit(2)
    try:
        reader = PdfReader(a.pdf)
    except Exception as e:
        print(f"错误：PDF 无法打开（{e}），可能损坏；不凭标签编造内容")
        sys.exit(1)
    if reader.is_encrypted:
        ok = False
        try:
            ok = reader.decrypt("")
        except Exception:
            pass
        if not ok:
            print("错误：PDF 已加密且无空口令，无法提取；请先解密或使用平台工具处理")
            sys.exit(1)
    pages_text, empty = [], 0
    for pg in reader.pages:
        try:
            t = pg.extract_text() or ""
        except Exception:
            t = ""
        pages_text.append(t)
        if not t.strip():
            empty += 1
    if sum(len(t) for t in pages_text) < 50:
        print("错误：未能提取到文本（疑似扫描件/图片型 PDF）——请走 OCR 工具，不凭空补造内容")
        sys.exit(1)

    title = ""
    for ln in pages_text[0].splitlines()[:5]:
        s = ln.strip()
        if len(s) >= 8 and not s.startswith(("http", "doi")):
            title = s[:80]
            break
    cur = "其他"
    secs = {}
    figs = []
    seen_fig = set()
    rep = ["== PDF 提取报告 ==", f"文件: {os.path.basename(a.pdf)}", f"页数: {len(pages_text)}（空文本页 {empty}）",
           f"标题草案: {title or '未识别'}", ""]
    for pno, text in enumerate(pages_text, 1):
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            if len(line) < 4 or re.fullmatch(r"[\d\s]+", line):
                continue
            m = FIG_HEAD_RE.match(line)
            if m and len(line) < 120:
                # v5：登记编号规范化为 图N/表N——下游 paper_to_outline 的登记与对账只认中文编号，
                # Figure/Table/Fig 原样登记会整条丢失（v4 真实断链，英文论文登记全空）。
                kind_cn = {"图": "图", "表": "表", "Figure": "图", "Table": "表", "Fig.": "图", "Fig": "图"}[m.group(1)]
                key = f"{kind_cn}{m.group(2)}"
                if key not in seen_fig:
                    seen_fig.add(key)
                    figs.append(f"- {key}：{line[:40]}")
                    rep.append(f"第 {pno} 页登记草案: {key} ← {line[:40]}")
            hs = heading_sec(line)
            if hs:
                cur = hs
            pt = line if len(line) <= BULLET_LEN else line[:BULLET_LEN - 1] + "…"
            secs.setdefault(cur, []).append(f"{pt} (p{pno})")
    out = [f"# {title or '（未识别标题，人工补）'}", ""]
    for sec in ("背景", "方法", "结果", "结论", "限制", "其他"):
        pts = secs.get(sec) or []
        if sec == "其他" and not pts:
            continue
        if sec == "限制" and not pts:
            continue
        out.append(f"## {sec}" + ("（分节来自关键词识别，须人工复核）" if sec == "其他" else ""))
        for p in pts[:40]:
            out.append(f"- {p}")
        out.append("")
    out.append("## 图表登记")
    out.extend(figs or ["- （未自动识别到图表编号句，人工按论文补登记）"])
    out.append("")
    out.append("> 草案说明：本文件由 pdf_to_notes.py 自动生成，分节靠关键词，数值/结论在搬运中可能截断——")
    out.append("> 上屏前必须人工核对原文；正式汇报的每条要点以论文原文为准，不改写数字与单位。")
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    rep_path = a.report or (os.path.splitext(a.out)[0] + "_提取报告.txt")
    with open(rep_path, "w", encoding="utf-8") as f:
        f.write("\n".join(rep) + "\n")
    n_pts = sum(len(v) for v in secs.values())
    print(f"笔记草案 → {a.out}")
    print(f"提取报告 → {rep_path}")
    print(f"要点 {n_pts} 条（背景 {len(secs.get('背景', []))} / 方法 {len(secs.get('方法', []))} / "
          f"结果 {len(secs.get('结果', []))} / 结论 {len(secs.get('结论', []))} / "
          f"限制 {len(secs.get('限制', []))} / 其他 {len(secs.get('其他', []))}），图表登记草案 {len(figs)} 条")


if __name__ == "__main__":
    main()
