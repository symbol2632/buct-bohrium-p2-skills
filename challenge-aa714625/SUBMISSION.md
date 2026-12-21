# SUBMISSION：规范导出与文件检查（challenge-aa714625）

## 好任务

- **面向任务**："规范导出与文件检查"——给定期刊式技术要求 JSON（12 字段：file_name、format、width_mm、max_height_mm、dpi、color_mode、compression、transparency_allowed、fonts、min_line_width_pt、max_file_size_mb、journal）与提供 `make_figure()` 的 matplotlib 作图脚本，导出符合规范的 TIFF/PDF/EPS 图稿并附**基于实测**的预检报告。
- **典型输入/输出**：输入 = 要求 JSON + 作图脚本；输出 = 指定名称与格式的图文件 + `preflight.json`（每项 required/measured/pass + all_pass）。
- **明确不处理**：新增科学数据分析或重新设计科研内容；导出 PNG/JPEG 等位图；依赖 Ghostscript/Inkscape 等外部程序。
- **为什么值得做**：科研图预览正常、导出后边缘文字被裁、符号缺失、尺寸/线宽/色彩不达标是投稿常态痛点；"导出后逐项实测、报告如实"正是评测的关键维度，也是人工最容易漏的环节。

## 好作品

- **分工**：
  - `SKILL.md`：入口与 frontmatter；强执行分步流程（读输入→字段校验→导出前达标→导出→实测→写报告→result.json）；异常处置矩阵（8 种情形对应退出码）；preflight 必查键规则；诚实声明边界。
  - `export_artwork.py`：主入口，评测器直接运行。核心设计：
    - **导出前主动达标**：半透明颜色按白底等效拼合（`c_out = a*c + (1-a)*1.0`）；所有描边（线/轴/刻度/网格/误差棒/图例框/柱边框/等高线，含 errorbar 端帽的 markeredgewidth）线宽抬到要求值；宽度锁定 width_mm、高度按纵横比封顶 max_height_mm，tightbbox 越界时分档收缩重排防裁边；
    - **导出**：TIFF 真实渲染像素并写 dpi 标签 + 色彩模式转换 + LZW；PDF/EPS 保持矢量；fonts=embed 用 TrueType（fonttype 42）；fonts=outline 经 SVG `svg.fonttype='path'` 文字真转曲再由 pymupdf 转 PDF（无字体对象、无可提取文字）；
    - **实测**：pymupdf 读 PDF（页面尺寸、字体嵌入、get_drawings 线宽、/SMask 与 ExtGState 透明、嵌入位图有效分辨率、内容越界检测），PIL 读 TIFF（format/dpi 标签/色彩/压缩），EPS 字节解析（BoundingBox/setlinewidth）；pymupdf 缺失自动降级字节解析并在 notes 注明。
  - `fig_example.py` + `要求_示例A/B/C.json` + `self_test.py`：自备样例与 6 变体自测脚本。
  - `export_checker.py` 等：批量投稿前质检辅助工具（上一版保留，独立可选）。
- **如何复用**：新案例只需新的要求 JSON 与作图脚本，命令不变；评测时 AI 按 SKILL.md 第三节的分步流程执行，无需改代码。

## 好效果

- **实际验证（2026-12-21 本机实跑，Python 3.13 / matplotlib 3.11 / Pillow 13 / pymupdf 2.3）**：
  - 三个示例格式全部 all_pass=true：TIFF（183mm/600dpi/RGB/LZW，实测 182.96mm、600.0、RGB、LZW、0.65MB）；PDF（89mm/embed/线宽≥0.5，实测 89.0mm、TrueType、min 线宽 0.5pt、无透明、0.027MB）；EPS（89mm/embed/线宽≥0.4，实测 89.0mm、TrueType(PS)、0.4pt、0.104MB）。样例图故意含 0.25pt 网格、0.3pt 误差棒与端帽、alpha=0.15~0.35 半透明元素，验证达标逻辑确实生效；
  - `self_test.py` 6 变体全过：PDF 转曲、TIFF Grayscale/1200dpi/无压缩、EPS 允许透明 3 个正常变体；不支持格式、缺 file_name、扩展名与 format 不一致 3 个异常输入均中文报错并以退出码 2 退出。
- **已知失败/限制**：
  - matplotlib 的 PDF fonttype=3 会留下 Type 3 字体对象且文字仍可部分提取，因此 outline 采用 SVG 转曲方案；pymupdf 不可用时该方案退化为 Type 3 并如实报告（可能不达标）；
  - 未在外部商业软件实测兼容性；EPS 线宽/字体为文本级解析，精度有限；文件大小超限时如实报 fail，不偷偷降 dpi。
