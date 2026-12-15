# -*- coding: utf-8 -*-
"""
overlay_text.py —— 兜底方案 ②：原图是位图（PNG/JPG）且生图模型多次写错字时，用脚本把正确文字直接盖写回原位
用法:
  python overlay_text.py apply <label_plan.json> <in.png> <out.png> [--font <字体文件>]
  python overlay_text.py demo  <out_dir>            # 自测：生成一张带错字的模拟 PNG，再套用覆盖流程

依赖 Pillow（运行环境若无，退出码 3，请在 result.json 中如实说明）。
规则：只处理带 bbox 的标签；用文本框外沿一圈像素的中位色作为底色盖掉旧文字，再按计划逐行写入正确文字；
      其余像素一律不动，因此非目标图形天然保持不变。
"""
import json
import os
import statistics
import sys

FONT_CANDIDATES = {
    "win32": [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf"],
    "linux": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"],
    "darwin": ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Helvetica.ttc"],
}


def load_pil():
    try:
        from PIL import Image, ImageDraw, ImageFont  # noqa: F401
        return Image, ImageDraw, ImageFont
    except ImportError:
        print("Pillow 未安装：无法使用覆盖兜底。请改用生图模型重试或改用 SVG 直接替换，并在 result.json 中说明。")
        sys.exit(3)


def find_font(explicit):
    Image, _, ImageFont = load_pil()
    cands = ([explicit] if explicit else []) + FONT_CANDIDATES.get(sys.platform, []) + [p for v in FONT_CANDIDATES.values() for p in v]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def bg_color(img, box):
    """文本框外沿 2px 一圈像素的中位色。"""
    x, y, w, h = [int(round(v)) for v in box]
    W, H = img.size
    px = []
    for xx in range(max(0, x - 2), min(W, x + w + 2)):
        for yy in (y - 2, y + h + 1):
            if 0 <= yy < H:
                px.append(img.getpixel((xx, yy))[:3])
    for yy in range(max(0, y - 2), min(H, y + h + 2)):
        for xx in (x - 2, x + w + 1):
            if 0 <= xx < W:
                px.append(img.getpixel((xx, yy))[:3])
    if not px:
        return (255, 255, 255)
    return tuple(int(statistics.median(c[i] for c in px)) for i in range(3))


def hex_rgb(h, default=(51, 51, 51)):
    if isinstance(h, str) and h.startswith("#") and len(h) == 7:
        try:
            return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            pass
    return default


def apply(plan_path, in_png, out_png, font_path=None):
    Image, ImageDraw, ImageFont = load_pil()
    with open(plan_path, encoding="utf-8") as f:
        plan = json.load(f)
    img = Image.open(in_png).convert("RGB")
    draw = ImageDraw.Draw(img)
    fp = find_font(font_path)
    if not fp:
        print("未找到可用字体文件；请用 --font 指定（需含中文字形）")
        sys.exit(3)
    done, skipped = [], []
    for lb in plan["labels"]:
        r, bbox = lb["render"], (lb.get("position") or {}).get("bbox")
        if not bbox or len(bbox) != 4:
            skipped.append(f"{lb['label_id']}（无 bbox，生图模型处理）")
            continue
        x, y, w, h = [int(round(v)) for v in bbox]
        bg = bg_color(img, (x, y, w, h))
        draw.rectangle([x, y, x + w, y + h], fill=bg)
        fnt = ImageFont.truetype(fp, int(round(r["font_px"])))
        color = hex_rgb(r.get("color"))
        lh = r["line_height"]
        total_h = lh * len(r["lines"])
        cy = y + (h - total_h) / 2
        for i, line in enumerate(r["lines"]):
            tw = draw.textlength(line, font=fnt)
            if (r.get("align") or "left") == "center":
                tx = x + (w - tw) / 2
            elif r.get("align") == "right":
                tx = x + w - tw
            else:
                tx = x
            draw.text((tx, cy + i * lh), line, font=fnt, fill=color)
        done.append(lb["label_id"])
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    img.save(out_png)
    print(f"已覆盖 {len(done)} 个标签：{', '.join(done)} → {out_png}（底色取文本框外沿中位色，其余像素不变）")
    for s in skipped:
        print(f"跳过 {s}")
    sys.exit(0)


def demo(out_dir):
    Image, ImageDraw, ImageFont = load_pil()
    fp = find_font(None)
    os.makedirs(out_dir, exist_ok=True)
    img = Image.new("RGB", (480, 260), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.line([(40, 220), (460, 220)], fill=(51, 51, 51), width=2)
    d.line([(40, 40), (40, 220)], fill=(51, 51, 51), width=2)
    d.line([(40, 60), (200, 70), (350, 120), (460, 150)], fill=(192, 57, 43), width=3)
    f = ImageFont.truetype(fp, 14)
    d.text((300, 40), "Coulomb Efficieny", font=f, fill=(46, 134, 193))  # 带拼写错误的模拟标签
    d.rectangle([296, 36, 436, 60], outline=(153, 153, 153))
    src = os.path.join(out_dir, "原图-模拟.png")
    img.save(src)
    plan = {"case_id": "overlay-demo-mock", "labels": [{
        "label_id": "legend-1", "old_text": "Coulomb Efficieny", "new_text": "Coulombic Efficiency",
        "position": {"bbox": [300, 40, 132, 20]}, "render": {"lines": ["Coulombic Efficiency"], "font_px": 12,
        "line_height": 15.0, "align": "left", "color": "#2E86C1"}}]}
    pp = os.path.join(out_dir, "label_plan-模拟.json")
    with open(pp, "w", encoding="utf-8") as fo:
        json.dump(plan, fo, ensure_ascii=False, indent=2)
    print(f"模拟 PNG 已生成：{src}（字体 {fp}）")
    apply(pp, src, os.path.join(out_dir, "修正图-模拟.png"))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "demo":
        demo(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "apply":
        fp = sys.argv[sys.argv.index("--font") + 1] if "--font" in sys.argv else None
        apply(sys.argv[2], sys.argv[3], sys.argv[4], fp)
    else:
        print(__doc__)
        sys.exit(2)
