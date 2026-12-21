# SUBMISSION：规范导出与文件检查（challenge-aa714625）

## 好任务

- **面向任务**："规范导出与文件检查"——给定期刊式技术要求 JSON（12 字段：file_name、format、width_mm、max_height_mm、dpi、color_mode、compression、transparency_allowed、fonts、min_line_width_pt、max_file_size_mb、journal）与提供 `make_figure()` 的 matplotlib 作图脚本，导出符合规范的 TIFF/PDF/EPS 图稿并附**基于实测**的预检报告。
- **典型输入/输出**：输入 = 要求 JSON + 作图脚本；输出 = 指定名称与格式的图文件 + `preflight.json`（每项 required/measured/pass + all_pass）。
- **明确不处理**：新增科学数据分析或重新设计科研内容；导出 PNG/JPEG 等位图；依赖 Ghostscript/Inkscape 等外部程序。
- **为什么值得做**：科研图预览正常、导出后边缘文字被裁、符号缺失、尺寸/线宽/色彩不达标是投稿常态痛点；"导出后逐项实测、报告如实"正是评测的关键维度，也是人工最容易漏的环节。

## 好作品

- **分工**：
  - `SKILL.md`：入口与 frontmatter；强执行分步流程（读输入→字段校验→导出前达标→导出→实测→写报告→result.json）；异常处置矩阵（10 种情形对应退出码）；preflight 必查键规则；诚实声明边界。
  - `export_artwork.py`：主入口，评测器直接运行。核心设计：
    - **导出前主动达标**：半透明颜色按白底等效拼合（artist alpha × 颜色 alpha 合并后 `c_out = k*c + (1-k)*1.0`，RGBA 数组逐点拼合，rasterized 对象改矢量，EPS 始终拼合）；所有描边（线/轴脊线/刻度线/网格/误差棒与端帽/图例框/柱边框/等高线/表格/注释箭头）线宽抬到要求值；宽度锁定 width_mm（不用 bbox_inches='tight'），高度按纵横比封顶 max_height_mm 并重排子图间距，tightbbox 按实际越界量收缩防裁边；
    - **导出**：TIFF 真实渲染像素并写 dpi 标签 + RGB/CMYK（标准 UCR 公式）/Grayscale 转换 + LZW + 去 Alpha；PDF/EPS 保持矢量，内嵌位图按 ceil(1.02×dpi) 渲染；fonts=embed 用 TrueType（fonttype 42）；fonts=outline 对每个文字用 `TextPath` 生成字形轮廓 `PathPatch` 替换（含刻度标签、图例、等高线标签、表格、注释衬底），无字体对象、无可提取文字；
    - **实测**：pymupdf 读 PDF（页面尺寸、字体类型、get_drawings 线宽、原始字节扫 /SMask /ca /CA、嵌入位图有效 dpi、可提取文本），pypdf 降级；PIL 读 TIFF（mode/dpi 标签/压缩标签/Alpha）；EPS 字节解析（HiResBoundingBox/setlinewidth/FontType/show 算子/位图放置矩阵）。
  - `fig_example.py`、`fig_hidden_cases.py` + `要求_示例A/B/C.json` + `self_test.py`：自备样例与 16 变体自测脚本（每例再独立复核 preflight 数值）。
  - `export_checker.py` 等：批量投稿前质检辅助工具（上一版保留，独立可选）。
- **如何复用**：新案例只需新的要求 JSON 与作图脚本，命令不变；评测时 AI 按 SKILL.md 第三节的分步流程执行，无需改代码。

## 好效果

- **实际验证（2026-12-21 本机实跑，Python 3.13 / matplotlib 3.11 / numpy 2.5 / Pillow 13 / pymupdf 2.3 / pypdf 7.4）**：
  - 三个示例格式全部 all_pass=true：TIFF（183mm/600dpi/RGB/LZW，实测 182.96mm、600.0、RGB、LZW、无 Alpha、0.69MB）；PDF（89mm/embed/线宽≥0.5，实测 89.0mm、TrueType、min 线宽 0.5pt、无透明、0.022MB）；EPS（89mm/embed/线宽≥0.4，实测 89.0mm、TrueType(Type42)、0.4pt、无 setalpha、0.087MB）。样例图故意含 0.25pt 网格、0.3pt 误差棒与端帽、alpha=0.15~0.35 半透明元素，验证达标逻辑确实生效；
  - `self_test.py` 16 变体全过：12 个正常变体（PDF outline、TIFF Grayscale/1200dpi、EPS 允许透明、TIFF RGB/CMYK/Gray × LZW/无压缩、PDF embed/outline × 透明禁/允、EPS embed/outline、超高图封顶）每例 all_pass 且独立复核一致；4 个异常输入（不支持格式、缺 file_name、扩展名不一致、无 make_figure）均中文报错、退出码 2、不产图文件；
  - 自建隐藏案例模拟矩阵 29 例（TIFF 三色模式 × 压缩、PDF embed/outline × 透明禁/允 × 内嵌位图、EPS embed/outline、细线图、半透明图、超高/超宽图）全部 all_pass，preflight 数值与独立实现（pymupdf/PIL/EPS 字节解析）读数一致。
- **已知失败/限制**：
  - usetex 文本无法转曲（fonts=outline 时如实报告该项不通过）；高度封顶使纵横比大变的图内容不裁边但标签可能拥挤；
  - 未在外部商业软件实测兼容性；EPS 为 PostScript 文本级解析（无外部渲染器）；pymupdf 缺失时降级 pypdf/字节解析并在 notes 注明；文件大小超限时如实报 fail，不偷偷降 dpi。
