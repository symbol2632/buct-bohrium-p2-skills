# -*- coding: utf-8 -*-
"""
示例构建脚本：生成 v5 自测所需的模拟 pptx（模板 + 起始稿）与示例图片 PNG。
产物为二进制（pptx/png），只放运行目录（如 ./运行时），不进提交包。
用法: python -X utf8 示例构建_模拟模板.py 运行时
依赖: python-pptx
"""
import os, struct, sys, zlib


def make_png(path, w=480, h=360):
    """纯标准库 PNG 写入：横向渐变 + 色块，模拟一张实验曲线图。"""
    rows = b""
    for y in range(h):
        row = b"\x00"
        for x in range(w):
            r = 40 + 180 * x // w
            g = 90 + 100 * (w - x) // w
            b = 200 - 120 * y // h
            if (x - w * 2 // 3) ** 2 + (y - h * 2 // 3) ** 2 < (h // 6) ** 2:
                r, g, b = 220, 60, 60
            row += struct.pack("BBB", r, g, b)
        rows += row

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    open(path, "wb").write(png)


def build(outdir):
    os.makedirs(outdir, exist_ok=True)
    from pptx import Presentation
    from pptx.util import Mm, Pt

    img = os.path.join(outdir, "模拟图1.png")
    make_png(img)
    print(f"图片 → {img}")

    tpl = Presentation()
    tpl.save(os.path.join(outdir, "模拟模板.pptx"))
    print(f"模板 → {os.path.join(outdir, '模拟模板.pptx')}（python-pptx 默认 11 版式，原生 254×190mm 4:3）")

    d = Presentation()
    lays = d.slide_layouts
    s1 = d.slides.add_slide(lays[0])
    s1.shapes.title.text = "高性能水凝胶制备工艺优化研究"
    s1.placeholders[1].text_frame.text = "课题组中期汇报 · 2026-12"
    s2 = d.slides.add_slide(lays[1])
    s2.shapes.title.text = "制备工艺路线"
    s2.placeholders[1].text_frame.text = "\n".join([
        "预交联：NIPAM 单体 12wt%，40℃ 水浴搅拌 2h",
        "引发剂 APS 0.15wt%、TEMED 0.6vol% 逐滴加入",
        "交联剂 MBAA 0.06wt%，氮气保护 30min",
        "注模：硅橡胶模具，真空脱泡 15min",
        "凝胶化：55℃ 恒温 12h，氩气氛围",
        "洗涤：去离子水 48h，每 8h 换水，溶出残留单体",
        "冻融循环：-20℃/25℃ 三次循环提升物理交联密度",
        "冻干：-56℃ 冷阱 36h 得干凝胶样品"])
    s2.notes_slide.notes_text_frame.text = "工艺路线沿用组内 2025 年协议，本次将交联剂浓度从 0.08 降到 0.06。"
    s3 = d.slides.add_slide(lays[5])   # Title Only：图片页
    s3.shapes.title.text = "图1 不同交联剂浓度下的溶胀率曲线"
    s3.shapes.add_picture(img, Mm(110), Mm(35), width=Mm(140))
    s4 = d.slides.add_slide(lays[1])
    s4.shapes.title.text = "力学性能初步结果"
    s4.placeholders[1].text_frame.text = ("压缩模量 0.86 MPa（0.06wt% MBAA），较上一批提升 18%，压缩应变 60% 时未出现脆性开裂，"
                                          "循环加载 1000 次后残余应变 4.2%，能量耗散稳定")
    s5 = d.slides.add_slide(lays[1])
    s5.shapes.title.text = "小结与下一步"
    s5.placeholders[1].text_frame.text = "溶胀率与力学性能达预期\n下一步：搭建细胞实验评价体系"
    deck = os.path.join(outdir, "模拟起始稿.pptx")
    d.save(deck)
    print(f"起始稿 → {deck}（5 页：含 1 张图、1 页备注、1 条 100+ 字超长要点、8 条要点页）")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "运行时")
