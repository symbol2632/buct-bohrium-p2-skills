# 导出质检员 · 使用说明

环境：Python 3.8+，仅标准库（演示图件生成也不需要 Pillow）。Windows 建议加 `-X utf8` 避免中文乱码。

## 1. 清单模式（图件是任意格式）
```bash
python export_checker.py 示例输入/导出清单-模拟.csv 示例输入/rules.yaml --out 报告.md
```
清单列固定为 `file_name, format, width_px, height_px, dpi, color_mode`。自己的规则库照 `rules.yaml` 的格式改即可，**阈值请按目标期刊的 author guidelines 替换并注明来源**。

## 2. 直读模式（图件是 PNG / JPEG）
先生成演示图件（模拟数据，放到任意临时目录）：
```bash
python make_sample_figs.py /tmp/my_figs
```
再扫目录：
```bash
python export_checker.py --dir /tmp/my_figs --rules 示例输入/rules.yaml --merge 示例输入/补充清单-模拟.csv --out 报告.md
```
- PNG / JPEG 的宽、高、DPI、色彩模式直接从文件头读取；
- `--merge` 可选：目录里不直读的格式（如 bmp/tif）用清单补属性，没补的列为 SKIP。

## 3. 看报告
- 目录树：一眼看哪张 PASS / HOLD；
- 逐文件明细：每条违规给出实际值、期望值和修复建议；
- 健康分：按分组扣分（分辨率 −15、格式 −15、色彩 −10、命名 −5、其他 −10），100 封顶 0 保底；
- 重命名计划：只是建议，**不会改你的文件**；纯中文名会提示"人工定名"。

## 4. 规则库写法
```yaml
- id: DPI300
  field: dpi
  op: ">="
  value: 300
  group: resolution
  fix: 导出时把分辨率设为 300 dpi 以上重导
```
`op` 可用：`>=` `<=` `in`（`png|tif|pdf|svg`）`regex` `between`（`8|12`）`ratio`（宽高比 `0.3|4.0`）。

## 退出码
- 0：检查完成（无论是否违规）；
- 1：文件/目录不存在、清单缺列、规则库无法解析；
- 2：命令行参数错误。

## 常见问题
- **DPI 显示为空**：PNG 没有 pHYs 块或单位不是"像素/米"，JPEG 没有 JFIF 密度段（只有 EXIF 分辨率）。这时相关规则记 SKIP，不会误判；需要的话用清单模式手动补 DPI。
- **JPEG 打不开**：`make_sample_figs.py` 生成的 `fig4_cv.jpg` 只是文件头，用于演示直读，不是真图。
- **目录里没有图**：会提示"没有可检查的图件"，结论为"无内容"，不会给一个假的 100 分 PASS。
