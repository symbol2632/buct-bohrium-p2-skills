# -*- coding: utf-8 -*-
"""render_check.py（v6 新增，与 ppt-710fbc72 的 deck_render_check 同源）：pptx 与导出 PDF/PNG 渲染件的一致性检查。

用法:
    python -X utf8 deck_render_check.py final.pptx rendered.pdf [--out 报告.txt] [--pdf-text render_text.txt]
说明:
- 逐页比对：pptx 每页标题（占位符文本）是否出现在渲染 PDF 对应页文本中；页数是否一致；
- PDF 文本提取用 pymupdf（平台预装）；缺失时降级用 pypdf 数页数，标题比对跳过并如实注明；
- 若渲染管线只能给逐页文本（如平台 pdf-text-tool 的输出），可传 --pdf-text 直接用文本比对；
- 退出码：0 全部一致；1 存在不一致；2 输入错误。示例报告为模拟数据。
"""
import argparse
import os
import re
import sys

WS = re.compile(r"\s+")


def norm(s):
    return WS.sub("", str(s or "")).lower()


def slide_titles(path):
    """从 pptx 逐页取标题占位符文本；无标题占位符的页返回 ""。"""
    from pptx import Presentation
    prs = Presentation(path)
    titles = []
    for slide in prs.slides:
        t = ""
        for ph in slide.placeholders:
            try:
                if ph.placeholder_format.type in (13,) or not ph.has_text_frame:
                    continue  # 13 = PICTURE
            except Exception:
                continue
            txt = ph.text_frame.text.strip()
            if txt and not t:
                t = txt
            # 标题占位符优先
            try:
                if ph.placeholder_format.idx == 0 and txt:
                    t = txt
                    break
            except Exception:
                pass
        titles.append(t)
    return titles


def pdf_pages_text(path):
    """PDF → 每页文本列表（pymupdf 优先，pypdf 降级只给 None 文本）。"""
    try:
        import pymupdf
        doc = pymupdf.open(path)
        return [p.get_text() for p in doc], "pymupdf"
    except Exception:
        pass
    try:
        from pypdf import PdfReader
        r = PdfReader(path)
        return [(p.extract_text() or "") for p in r.pages], "pypdf"
    except Exception as e:
        raise RuntimeError("PDF 解析失败（pymupdf/pypdf 均不可用）：%s" % e)


def main():
    ap = argparse.ArgumentParser(description="pptx 与导出 PDF 的一致性检查")
    ap.add_argument("pptx")
    ap.add_argument("pdf")
    ap.add_argument("--out", default=None, help="报告输出路径（txt）")
    ap.add_argument("--pdf-text", default=None,
                    help="已由外部工具提取的逐页文本文件（用 ---PAGE--- 分页）；提供时跳过 PDF 解析")
    a = ap.parse_args()

    for p in (a.pptx, a.pdf if not a.pdf_text else None):
        if p and not os.path.isfile(p):
            print("错误：输入文件不存在：%s" % p)
            sys.exit(2)

    try:
        titles = slide_titles(a.pptx)
    except Exception as e:
        print("错误：pptx 读取失败：%s" % e)
        sys.exit(2)

    degraded = None
    if a.pdf_text:
        blocks = open(a.pdf_text, encoding="utf-8").read().split("---PAGE---")
        pages, engine = [b for b in blocks if b.strip()], "pdf-text(tool)"
    else:
        try:
            pages, engine = pdf_pages_text(a.pdf)
        except Exception as e:
            print("错误：%s" % e)
            sys.exit(2)

    lines = ["# 渲染一致性检查（pptx × 渲染 PDF）", "",
             f"- pptx：{os.path.basename(a.pptx)}（{len(titles)} 页）；PDF：{os.path.basename(a.pdf)}"
             f"（{len(pages)} 页，文本引擎 {engine}）"]
    issues = []
    if len(titles) != len(pages):
        issues.append(f"页数不一致：pptx {len(titles)} 页 vs PDF {len(pages)} 页")
        lines.append(f"✘ {issues[-1]}")
    else:
        lines.append(f"✔ 页数一致：{len(pages)} 页")

    checked = 0
    for i, (t, ptxt) in enumerate(zip(titles, pages), 1):
        if not t:
            lines.append(f"△ 第{i}页：pptx 无标题占位符文本，跳过比对（如图片页/章节页，需人工确认）")
            continue
        if not str(ptxt):
            if engine != "pdf-text(tool)":
                degraded = "PDF 文本不可提取（可能整页位图渲染），标题比对降级为人工核对"
                lines.append(f"△ 第{i}页：{degraded}")
                continue
        checked += 1
        if norm(t) in norm(ptxt):
            lines.append(f"✔ 第{i}页：标题「{t}」在渲染文本中")
        else:
            issues.append(f"第{i}页标题「{t}」未出现在渲染文本中（字体替换/内容丢失/页序错位的可能信号）")
            lines.append(f"✘ {issues[-1]}")

    if degraded:
        lines.insert(2, f"- 降级说明：{degraded}")
    lines += ["", "== 汇总 ==",]
    lines.append(f"标题比对 {checked} 页，✔ {checked - len([i for i in issues if '标题' in i])}，"
                 f"✘ {len([i for i in issues if '标题' in i])}")
    if issues:
        lines.append("结论：FAIL（" + "；".join(issues[:3]) + ("…" if len(issues) > 3 else "") + "）")
    else:
        lines.append("结论：PASS（页数与可比对标题全部一致）")
    report = "\n".join(lines) + "\n"
    if a.out:
        d = os.path.dirname(os.path.abspath(a.out))
        os.makedirs(d, exist_ok=True)
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(report)
    print(report, end="")
    sys.exit(1 if issues else 0)


if __name__ == "__main__":
    main()
