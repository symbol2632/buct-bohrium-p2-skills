# -*- coding: utf-8 -*-
"""
生成直读模式演示用的模拟图件（纯标准库，不需要 Pillow）：
  python make_sample_figs.py <输出目录>
产出 4 个文件：
  fig1_cycle_curve.png   2165×1350 300 dpi RGB   → 全部合规
  图2 EIS对比.png         1200×900  300 dpi RGB   → 命名违规（中文+空格）
  fig3_xrd.png            2000×1500 72 dpi  RGB   → DPI 违规
  fig4_cv.jpg             仅文件头的 JPEG（1800×1200 300 dpi RGB），不可解码，仅用于演示直读
图件内容为渐变色块（模拟数据），不代表真实实验结果。
"""
import os, struct, sys, zlib


def png_chunk(typ, data):
    return struct.pack(">I", len(data)) + typ + data + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)


def write_png(path, w, h, dpi):
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw += bytes((x * 255 // w, y * 255 // h, 128))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    phys = struct.pack(">IIB", round(dpi / 0.0254), round(dpi / 0.0254), 1)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", ihdr) + png_chunk(b"pHYs", phys)
                + png_chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + png_chunk(b"IEND", b""))


def write_jpeg_header(path, w, h, dpi):
    """SOI + APP0(JFIF, dpi) + SOF0 + EOI，没有熵编码数据，图片查看器打不开是正常的。"""
    app0 = b"JFIF\0" + bytes((1, 1, 1)) + struct.pack(">HHB", dpi, dpi, 0)
    app0 = struct.pack(">H", len(app0) + 2) + app0
    sof = struct.pack(">BHHB", 8, h, w, 3) + bytes((1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0))
    sof = struct.pack(">H", len(sof) + 2) + sof
    with open(path, "wb") as f:
        f.write(b"\xff\xd8" + b"\xff\xe0" + app0 + b"\xff\xc0" + sof + b"\xff\xd9")


def main():
    if len(sys.argv) != 2:
        sys.exit("用法：python make_sample_figs.py <输出目录>")
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    write_png(os.path.join(d, "fig1_cycle_curve.png"), 2165, 1350, 300)
    write_png(os.path.join(d, "图2 EIS对比.png"), 1200, 900, 300)
    write_png(os.path.join(d, "fig3_xrd.png"), 2000, 1500, 72)
    write_jpeg_header(os.path.join(d, "fig4_cv.jpg"), 1800, 1200, 300)
    print(f"已生成 4 个模拟图件到 {d}")


if __name__ == "__main__":
    main()
