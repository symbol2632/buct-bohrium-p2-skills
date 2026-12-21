---
name: spec-export-artwork
description: 按期刊/期刊式技术要求 JSON（12 字段：file_name、format、width_mm、max_height_mm、dpi、color_mode、compression、transparency_allowed、fonts、min_line_width_pt、max_file_size_mb、journal）导出科研图稿为 TIFF/PDF/EPS，并对真实生成文件逐项实测（格式、物理尺寸、分辨率、色彩、压缩、字体嵌入或转曲、最小线宽、透明度、文件大小），产出带 required/measured/pass 的 preflight.json。入口命令：python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>。仅用 matplotlib/numpy/Pillow/pymupdf/pypdf，无外网、无外部渲染器。
---

# SKILL：规范导出与文件检查（科研图稿按刊要求导出 + 实测预检）

## 一、什么时候用本 Skill
- 拿到一份技术要求 JSON（物理尺寸、dpi、色彩、字体、线宽、大小上限等）和一个提供 `make_figure()` 的作图脚本，需要产出**可直接投稿**的 TIFF/PDF/EPS 文件，并附一份**基于实测**的预检报告；
- 预览正常但导出后文字被裁、符号缺失、尺寸/线宽不达标——本 Skill 在导出前主动达标（抬线宽、拼合透明、锁定版面），导出后逐项实测，不达标项如实报告。

## 二、正式测试入口（评测器直接运行，必看）
```text
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```
- 脚本在包根目录，评测器直接查找并执行，AI 运行时不另写脚本；
- 输出目录内生成两个文件：`<file_name>` 导出图 + `preflight.json` 实测报告；
- 单案例限时 120 秒，无外网；仅依赖预装的 matplotlib / numpy / Pillow / pymupdf(fitz) / pypdf，pymupdf 缺失时自动降级为 pypdf 解析（文档结构+解压内容流），pypdf 也缺失才退字节正则；降级均在报告 notes 注明；
- 退出码：全部达标 0；导出成功但有项不达标 1；要求/脚本问题 2；导出阶段异常 3。

## 三、强执行分步流程（按顺序走，不跳步）
1. **读输入**：读取平台给的要求 JSON 与作图脚本路径；不要假设字段值，以实际文件为准。
2. **字段校验**：12 字段契约（`file_name/format/width_mm/max_height_mm/dpi/color_mode/compression/transparency_allowed/fonts/min_line_width_pt/max_file_size_mb/journal`）。数值字段接受字符串写法；缺 `file_name`/`width_mm`、格式不在 TIFF/PDF/EPS、扩展名与 format 不一致 → 中文报错退出（见异常矩阵），不猜、不造。其余字段缺省按保守默认（dpi 300、fonts=embed（PDF/EPS）、transparency_allowed=false、color_mode=RGB（TIFF）），并在 notes 注明。
3. **导出前达标**（全部在 matplotlib Figure 对象上完成，不改数据）：
   - `transparency_allowed=false`：先 `draw()` 实例化延迟对象，再对每个 artist 把 **artist alpha × 颜色 alpha** 合并成一个 k，按白底等效拼合 `c_out = k*c + (1-k)*1.0`、alpha 置 1（Collections 按逐点 RGBA 数组拼合；RGBA 图像数组同样拼白底）；`rasterized=True` 的对象改为矢量绘制（栅格化会在 PDF 里留下带 SMask 的位图）；EPS 后端本身不支持 alpha，始终拼合；
   - PDF/EPS 且有 `min_line_width_pt`：把线、轴脊线、刻度线、网格线、误差棒与端帽（markeredgewidth）、图例框、柱边框、等高线、表格边框、注释箭头及文字 bbox 衬底统一抬到要求线宽（0 宽度也抬），再导出；
   - 版面：宽度锁定 `width_mm`（不用 `bbox_inches='tight'`，它改尺寸），高度按原图纵横比、超过 `max_height_mm` 封顶；封顶使纵横比明显变化时先 `tight_layout` 重排子图间距；再用 tightbbox 按实际越界量收缩子图（迭代 ≤4 轮）保证不裁边；
   - `fonts=embed` → pdf/ps fonttype 42（TrueType，文字可提取）；
   - `fonts=outline` → 对每个 Text（轴标签、刻度标签、图例、等高线标签、表格、注释、fig.text/suptitle）按 matplotlib 自身排版得到的逐行基线位置，用 `TextPath` 生成字形轮廓 `PathPatch` 替换，原 Text 置空并停止绘制；只转曲当前视图范围内真正绘制的刻度（`Axis._update_ticks`），刻度定位器改 `FixedLocator` 固定（不用 `set_ticks`，它会重置 xlim）；文字 bbox 衬底同样脱离 Text 单独绘制；usetex 文本无法转曲，如实记 notes。
4. **导出**：TIFF 按 `dpi` 真实渲染像素并写 dpi 标签，按需 `color_mode`（RGB/CMYK/Grayscale，CMYK 用标准 UCR 公式真实转换）与 `compression=LZW`；PDF/EPS 保持矢量不栅格化，内嵌位图按 `ceil(1.02×dpi)` 渲染（`imshow(interpolation='none')` 改为按导出 dpi 重采样，并在 notes 说明这是插值，不代表原生细节）。
5. **实测**：pymupdf（PDF）/PIL（TIFF）/字节级解析（EPS）读取**真实落盘文件**，逐项取 measured：
   - PDF：页面对象尺寸、字体列表与类型、`get_drawings` 的描边线宽、原始字节扫 `/SMask`、`/ca`、`/CA`、透明组、可提取文本字符数、位图有效 dpi（像素数 ÷ 页面放置尺寸）；
   - EPS：`%%HiResBoundingBox`、`setlinewidth`、`/FontType`、`show/glyphshow` 算子、`findfont/%%BeginFont`、位图放置矩阵算有效 dpi；
   - TIFF：PIL 读 mode、dpi 标签、压缩标签（259）、Alpha 通道、像素尺寸换算物理尺寸。
6. **写报告**：`preflight.json` 结构见下；`all_pass` 与各项 pass 一致；stdout 打印一行 JSON 摘要（file / all_pass / failed_checks / preflight / measured_raw）。
7. **result.json**：按平台统一约定补写 result.json（含 case_id 与案例 output_contract 要求的全部字段）。**本包无法预知各案例的字段清单，以上一步平台给出的 contract 为准；字段名拿不准时标「待确认」，不得编造。**

## 四、preflight.json 结构与必查键
```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format":            {"required": "PDF",    "measured": "PDF",     "pass": true},
    "width_mm":          {"required": 89,       "measured": 89.0,      "pass": true},
    "height_mm":         {"required": "<= 240", "measured": 55.18,     "pass": true},
    "file_size_mb":      {"required": "<= 5",   "measured": 0.0216,    "pass": true},
    "fonts":             {"required": "embed",  "measured": "TrueType","pass": true},
    "min_line_width_pt": {"required": ">= 0.5", "measured": 0.5,       "pass": true},
    "transparency":      {"required": "none",   "measured": "none",    "pass": true}
  },
  "all_pass": true,
  "notes": []
}
```
必查键规则：
- 所有格式：`format`、`width_mm`、`height_mm`（required 写 `"<= <max_height_mm>"`）、`file_size_mb`（required 写 `"<= <上限>"`，1MB=1024×1024 字节）；
- TIFF：加 `dpi`、`color_mode`（measured 为 PIL 读到的 RGB/CMYK/Grayscale）；`compression=="LZW"` 时加 `compression`；
- PDF/EPS：加 `fonts`（embed 的 measured 为 `TrueType`（PDF）/`TrueType(Type42)`（EPS），outline 为 `outlines(no-fonts-no-text)`）、`min_line_width_pt`（required 写 `">= <值>"`）；含嵌入位图时加 `dpi`（位图有效分辨率，required 写 `">= <dpi>"`）；
- `transparency_allowed==false` 时：加 `transparency`（measured `none` 或列出的透明来源：SMask / ca / CA / setalpha / Alpha 通道）。
- `notes` 列出降级、缺省取值、重排说明与诚实限制；原始量测（measured_raw）只打到 stdout，不进 preflight。

## 五、异常处置矩阵
| 情形 | 处理 | 退出码 |
|---|---|---|
| 要求文件不存在 / JSON 解析失败 / 顶层非对象 | 中文报错说明原因 | 2 |
| 缺必要字段（file_name / width_mm） | 指明缺哪个字段 | 2 |
| 其余字段缺省或取值无法识别 | 按保守默认处理，notes 注明 | 视达标结果 |
| format 不是 TIFF/PDF/EPS | 报不支持格式 | 2 |
| file_name 含路径分隔符或扩展名与 format 不一致 | 报契约错误 | 2 |
| 作图脚本不存在 / 无 make_figure() / 执行抛错 | 报脚本问题，不产图文件 | 2 |
| 导出阶段异常（后端错误等） | 报导出失败原因 | 3 |
| 导出成功但有项不达标 | 正常写 preflight，对应项 pass=false，all_pass=false | 1 |
| 全部达标 | 写 preflight，all_pass=true | 0 |
| pymupdf 缺失 | 降级 pypdf 解析（页面/字体/线宽/透明/可提取文本），notes 注明，不中断 | 同上 |

## 六、能力边界（诚实声明）
- 所有 measured 来自对真实生成文件的读取；不修改文件头 dpi 标签或插值放大来谎称"恢复原生高分辨率细节"；
- 未在外部软件（Illustrator/Photoshop 等）实测，绝不声称"已验证该软件兼容"；EPS 为 PostScript 文本级解析，无外部渲染器；
- `max_file_size_mb` 超限时如实报告 fail，不偷偷降 dpi 或改压缩方式掩盖；
- 高度封顶导致纵横比大变的图（如 4 行超高图压进 60×90mm）内容不裁边，但字号相对偏大、标签可能拥挤，这是尺寸与原始设计的固有矛盾，不额外缩放字号；
- usetex 文本无法转曲（fonts=outline 时如实记 notes，该文字保留为字体对象，对应项不通过）；
- PNG/JPEG 等位图格式不在本题导出范围（brief 仅 TIFF/PDF/EPS）。

## 七、文件清单
- `export_artwork.py`：主入口（导出 + 实测 + preflight），评测直接调用；
- `fig_example.py`：示例作图脚本（含半透明、超细线、文字等易踩坑元素）；
- `fig_hidden_cases.py`：隐藏案例风格作图脚本（内嵌小位图、rasterized 曲线、artist alpha、颜色 alpha、0.2pt 网格、twinx、bbox 注释、英文图例；`HIDDEN_CASE=tall` 时为超高图）；
- `self_test.py`：16 个变体自测（12 正常 + 4 异常输入），每例真跑、再独立复核 preflight 数值，运行 `python -X utf8 self_test.py`；
- `要求_示例A/B/C.json`：TIFF / PDF / EPS 三份示例要求；
- `示例输出-模拟/`：三份真实运行产出的 preflight 报告（二进制图文件按提交规则不入包）；
- `export_checker.py`、`make_sample_figs.py`、`示例输入/`：批量投稿前质检辅助工具（PNG/JPEG 直读 + 规则库），与本题主入口独立，可选用；
- `README.md` / `SUBMISSION.md`：使用说明与提交说明。

## 八、平台运行时约定（Harbor）
- 先读平台给定输入（以案例实际文件为准，不依据标签补造数据）；工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`；
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 脚本生成结果；
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
