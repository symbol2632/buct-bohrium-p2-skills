# -*- coding: utf-8 -*-
"""
示例构建：程序化生成自测用模拟输入（运行时产物放命令行指定的输出目录，不进提交包）
用法:
  python -X utf8 示例构建_模拟论文.py <输出目录>
生成:
  模拟论文.pdf       2 页英文模拟论文（IMRaD+L 章节、图/表编号句、数据+单位），纯标准库最小 PDF
  模拟论文-加密.pdf   用 pypdf 加口令加密（测"加密 PDF 明确报错"分支）
  模拟论文-空白.pdf   零文本页（测"疑似扫描件走 OCR"分支）
  模拟模板.pptx       python-pptx 默认模板另存（测真实模板写入模式）
示例仅为自测样例，不是正式案例答案。
"""
import os, sys

PAGE1 = [
    "High-Rate LiFePO4/C Cathode with a Carbon Nanotube Network",
    "",
    "We report a sol-gel LiFePO4/C cathode with 3 wt% carbon coating.",
    "It delivers 152.7 mAh/g at 0.1C and 93.4% retention after 500 cycles.",
    "Charge transfer resistance decreases from 210 ohm to 96 ohm.",
    "1. Introduction",
    "Commercial cathodes suffer from poor rate capability and fast fade.",
    "Improving electronic pathways is a key direction for olivine materials.",
    "2. Experimental Methods",
    "LiFePO4 was synthesized via sol-gel and annealed at 700 C for 8 h.",
    "Carbon coating was 3 wt%; cells were assembled in an argon glovebox.",
    "3. Results and Discussion",
    "Figure 1: cycling performance at 1C over 500 cycles.",
    "Table 1: rate capability comparison with recent reports.",
]
PAGE2 = [
    "Figure 2: Nyquist plots before and after cycling.",
    "The reversible capacity reaches 141.2 mAh/g at 5C.",
    "4. Conclusions",
    "In summary, the CNT network enables 93.4% retention after 500 cycles.",
    "Future work will extend cycling to 2000 cycles.",
    "5. Limitations and future work",
    "Only 500 cycles were tested; calendar aging was not evaluated.",
    "Rate tests above 5C were limited by the cycler current range.",
]


def esc(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def content_stream(lines):
    body = ["BT", "/F1 11 Tf", "14 TL", "72 730 Td"]
    for i, ln in enumerate(lines):
        if i:
            body.append("T*")
        body.append(f"({esc(ln) if ln else ''}) Tj")
    body.append("ET")
    return "\n".join(body).encode("latin-1")


def build_pdf(path, pages_lines):
    objs = {}
    n_pages = len(pages_lines)
    # 1 Catalog, 2 Pages, 3..2+n Page, 之后 content stream + font
    page_ids = [3 + i for i in range(n_pages)]
    stream_ids = [3 + n_pages + i for i in range(n_pages)]
    font_id = 3 + 2 * n_pages
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{p} 0 R" for p in page_ids)
    objs[2] = f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode()
    for i, pid in enumerate(page_ids):
        objs[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                     f"/Contents {stream_ids[i]} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>").encode()
    for i, sid in enumerate(stream_ids):
        data = content_stream(pages_lines[i])
        objs[sid] = b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream"
    objs[font_id] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for oid in sorted(objs):
        offsets[oid] = len(out)
        out += f"{oid} 0 obj\n".encode() + objs[oid] + b"\nendobj\n"
    xref_pos = len(out)
    max_id = max(objs)
    out += f"xref\n0 {max_id + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for oid in range(1, max_id + 1):
        out += f"{offsets.get(oid, 0):010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF").encode()
    with open(path, "wb") as f:
        f.write(bytes(out))
    return path


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else "示例运行"
    os.makedirs(outdir, exist_ok=True)
    p_main = build_pdf(os.path.join(outdir, "模拟论文.pdf"), [PAGE1, PAGE2])
    print(f"模拟论文.pdf → {p_main}（2 页，IMRaD+L 章节 + 图表编号句）")
    # 加密变体：pypdf 加口令
    try:
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter()
        for pg in PdfReader(p_main).pages:
            w.add_page(pg)
        w.encrypt("secret")
        p_enc = os.path.join(outdir, "模拟论文-加密.pdf")
        with open(p_enc, "wb") as f:
            w.write(f)
        print(f"模拟论文-加密.pdf → {p_enc}（口令 secret，测加密报错分支）")
    except ImportError:
        print("未装 pypdf，跳过加密变体（正式自测需要）")
    # 空白变体：零文本页
    p_blank = build_pdf(os.path.join(outdir, "模拟论文-空白.pdf"), [[""]])
    print(f"模拟论文-空白.pdf → {p_blank}（零文本，测扫描件报错分支）")
    # 模拟模板：python-pptx 默认模板另存
    try:
        from pptx import Presentation
        p_tpl = os.path.join(outdir, "模拟模板.pptx")
        Presentation().save(p_tpl)
        print(f"模拟模板.pptx → {p_tpl}（真实模板写入模式用）")
    except ImportError:
        print("未装 python-pptx，跳过模拟模板（导出与渲染自测需要）")


if __name__ == "__main__":
    main()
