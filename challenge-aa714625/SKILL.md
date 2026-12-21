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
- 单案例限时 120 秒，无外网；仅依赖预装的 matplotlib / numpy / Pillow / pymupdf(fitz) / pypdf，pymupdf 缺失时自动降级为 pypdf 解析（文档结构+解压内容流：页面尺寸/页数/字体嵌入/最小线宽/透明位/可提取文本），pypdf 也缺失才退字节正则；降级均在报告 notes 注明。

## 三、强执行分步流程（按顺序走，不跳步）
1. **读输入**：读取平台给的要求 JSON 与作图脚本路径；不要假设字段值，以实际文件为准。
2. **字段校验**：12 字段契约（`file_name/format/width_mm/max_height_mm/dpi/color_mode/compression/transparency_allowed/fonts/min_line_width_pt/max_file_size_mb/journal`）。缺必要字段、格式不在 TIFF/PDF/EPS、扩展名与 format 不一致 → 中文报错退出（见异常矩阵），不猜、不造。
3. **导出前达标**：
   - `transparency_allowed=false`：所有半透明颜色按白底等效拼合 `c_out = a*c + (1-a)*1.0`，alpha 置 1；
   - PDF/EPS 且有 `min_line_width_pt`：把线、轴、刻度、网格、误差棒、图例框、柱边框、等高线及 errorbar 端帽（markeredgewidth）统一抬到要求线宽；
   - 版面：宽度锁定 `width_mm`（±0.5mm 容差），高度按原图纵横比，超过 `max_height_mm` 封顶；tightbbox 超出画布时按档位收缩重排避免裁边；
   - `fonts=embed` → pdf/ps fonttype 42（TrueType 可提取文字）；`fonts=outline` → 经 SVG `svg.fonttype='path'` 文字真转曲后由 pymupdf 转 PDF（EPS 用 ps.fonttype 3）。
4. **导出**：TIFF 按 `dpi` 真实渲染像素并写 dpi 标签，按需 `color_mode`（RGB/CMYK/Grayscale）与 `compression=LZW`；PDF/EPS 保持矢量不栅格化。
5. **实测**：用 pymupdf（PDF，缺失时 pypdf）/PIL（TIFF）/文本解析（EPS）读取真实落盘文件，逐项取 measured；PDF 内嵌位图时加测有效分辨率 dpi；报告裁边检测（内容矩形是否越出页面）供核对。
6. **写报告**：`preflight.json` 结构见下；`all_pass` 与各项 pass 一致；stdout 打印一行 JSON 摘要（file / all_pass / failed_checks）。
7. **result.json**：按平台统一约定补写 result.json（含 case_id 与案例 output_contract 要求的全部字段）。**本包无法预知各案例的字段清单，以上一步平台给出的 contract 为准；字段名拿不准时标「待确认」，不得编造。**

## 四、preflight.json 结构与必查键
```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format":            {"required": "PDF",    "measured": "PDF",     "pass": true},
    "width_mm":          {"required": 89,       "measured": 89.0,      "pass": true},
    "height_mm":         {"required": "<= 240", "measured": 55.18,     "pass": true},
    "fonts":             {"required": "embed",  "measured": "TrueType","pass": true},
    "min_line_width_pt": {"required": ">= 0.5", "measured": 0.5,       "pass": true},
    "transparency":      {"required": "none",   "measured": "none",    "pass": true},
    "file_size_mb":      {"required": "<= 5",   "measured": 0.0268,    "pass": true}
  },
  "all_pass": true,
  "notes": ["降级或限制说明"],
  "measured_raw": {"...原始量测，供人工核对..."}
}
```
必查键规则：
- 所有格式：`format`、`width_mm`、`height_mm`（required 写 `"<= <max_height_mm>"`）、`file_size_mb`（required 写 `"<= <上限>"`，1MB=1024×1024 字节）；
- TIFF：加 `dpi`、`color_mode`；`compression=="LZW"` 时加 `compression`；
- PDF/EPS：加 `fonts`、`min_line_width_pt`（required 写 `">= <值>"`）；PDF 含嵌入位图时加 `dpi`（位图有效分辨率）；
- `transparency_allowed==false` 时：加 `transparency`（PDF 扫 /SMask、/CA、/ca、Transparency 组与 fitz 透明度；TIFF 查 Alpha 通道）。

## 五、异常处置矩阵
| 情形 | 处理 | 退出码 |
|---|---|---|
| 要求文件不存在 / JSON 解析失败 / 顶层非对象 | 中文报错说明原因 | 2 |
| 缺必要字段（file_name/width_mm/dpi/max_file_size_mb） | 指明缺哪个字段 | 2 |
| format 不是 TIFF/PDF/EPS | 报不支持格式 | 2 |
| file_name 含路径分隔符或扩展名与 format 不一致 | 报契约错误 | 2 |
| 作图脚本不存在 / 无 make_figure() / 执行抛错 | 报脚本问题，不产文件 | 2 |
| 导出阶段异常（后端错误等） | 报导出失败原因 | 3 |
| 导出成功但有项不达标 | 正常写 preflight，对应项 pass=false，all_pass=false | 1 |
| 全部达标 | 写 preflight，all_pass=true | 0 |
| pymupdf 缺失 | 降级 pypdf 解析（页面/字体/线宽/透明/可提取文本；位图分辨率与裁边不测），notes 注明，不中断 | 同上 |

## 六、能力边界（诚实声明）
- 所有 measured 来自对真实生成文件的读取；不修改文件头 dpi 标签或插值放大来谎称"恢复原生高分辨率细节"；
- 未在外部软件（Illustrator/Photoshop 等）实测，绝不声称"已验证该软件兼容"；EPS 为 PostScript 文本级解析，无外部渲染器；
- `max_file_size_mb` 超限时如实报告 fail，不偷偷降 dpi 或改压缩方式掩盖；
- PNG/JPEG 等位图格式不在本题导出范围（brief 仅 TIFF/PDF/EPS）。

## 七、文件清单
- `export_artwork.py`：主入口（导出 + 实测 + preflight），评测直接调用；
- `fig_example.py`：示例作图脚本（含半透明、超细线、文字等易踩坑元素，用于自测）；
- `self_test.py`：6 个模拟隐藏案例变体自测（3 正常 + 3 异常输入），运行 `python -X utf8 self_test.py`；
- `要求_示例A/B/C.json`：TIFF / PDF / EPS 三份示例要求；
- `示例输出-模拟/`：三份真实运行产出的 preflight 报告（二进制图文件按提交规则不入包）；
- `export_checker.py`、`make_sample_figs.py`、`示例输入/`：批量投稿前质检辅助工具（PNG/JPEG 直读 + 规则库），与本题主入口独立，可选用；
- `README.md` / `SUBMISSION.md`：使用说明与提交说明。

## 八、平台运行时约定（Harbor）
- 先读平台给定输入（以案例实际文件为准，不依据标签补造数据）；工作文件放 `/app/work`，最终结果与可编辑产物放 `/app/output`；
- 示例输入/输出为自备模拟样例，仅说明用法，不是正式案例答案；正式案例必须实际运行本 Skill 脚本生成结果；
- 结果中如实标注来源、不确定性与限制；部分完成也要交付并说明缺口，不编造分数或数据。
