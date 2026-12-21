# README：规范导出与文件检查（challenge-aa714625）

一个可复用的 Skill：按期刊式技术要求 JSON 导出科研图稿（TIFF / PDF / EPS），并对**真实生成文件**逐项实测，产出预检报告 `preflight.json`。

## 快速开始

```bash
# 主入口（平台评测直接运行这个）
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

# 自测（6 个模拟变体，含 3 个异常输入）
python -X utf8 self_test.py
```

作图脚本需提供 `make_figure()` 返回 matplotlib Figure。

## 输入：要求 JSON（12 字段）

`journal / file_name / format(TIFF|PDF|EPS) / width_mm / max_height_mm / dpi / color_mode / compression / transparency_allowed / fonts(embed|outline) / min_line_width_pt / max_file_size_mb`

示例见 `要求_示例A.json`（TIFF 600dpi LZW）、`要求_示例B.json`（PDF 嵌入字体）、`要求_示例C.json`（EPS）。

## 输出

- `<file_name>`：导出图文件（宽度精确到 width_mm ±0.5mm，高度按原图纵横比、不超 max_height_mm，内容不裁边）；
- `preflight.json`：每项 `required / measured / pass` + 顶层 `all_pass`，measured 全部来自对落盘文件的真实读取。

## Skill 会主动做的达标处理

- 半透明颜色按白底等效拼合（transparency_allowed=false 时）；
- 全部描边（含误差棒端帽）线宽抬到 min_line_width_pt；
- 字体：embed=嵌入 TrueType 可提取文字；outline=文字转曲（SVG path → PDF，无字体无文字残留）；
- TIFF 按要求 dpi 真实渲染、写 dpi 标签、转 RGB/CMYK/Grayscale、LZW 压缩。

## 适用与不适用

- 适用：从已有 matplotlib 作图脚本出发，按刊要求导出并检查；支持案例间格式、尺寸、dpi、色彩、字体要求变化。
- 不适用：从数据重新作图 / 改科研内容；导出 PNG/JPEG；Ghostscript/Inkscape 等外部渲染器不可用（本包不依赖）。

## 已知限制（如实）

- 未在外部商业软件实测兼容性，报告中不会出现这类声明；
- EPS 为 PostScript 文本级解析，线宽与字体判断精度有限；
- pymupdf 缺失时降级为 pypdf 解析（页面尺寸/页数/字体嵌入/最小线宽/透明位/可提取文本；位图分辨率与裁边不测），notes 会注明；
- 文件大小超限时如实报 fail，不偷偷改 dpi 或压缩。
