# SUBMISSION：出版级曲线工坊（challenge-9562cc8d v3）

## 好任务

- **作品名**：出版级曲线工坊（Pub-Grade Curve Kit）
- **一句话**：一条命令把循环 / CV / 充放电数据变成"尺寸字号配色有出处、灰度能分辨、质量有提示"的绘图代码，多图自动加面板编号并出绑定数据哈希的图注，图文不符一键查出。
- **解决的问题**：科研绘图最耗时的不是画图，是对着期刊要求反复调尺寸字号，且同一篇论文各图风格漂移；灰度打印后相邻曲线难分；数据改版后图注经常忘记同步；多图组合图忘了加 (a)(b)(c) 面板编号。本 Skill 把期刊规范固化成有来源的风格档，输出读 CSV 的可复现代码，自动做灰度检查、数据质量检查与面板编号，并用数据哈希守住图注与数据的一致性。

## 好作品

- **使用方法**：
  1. 准备 CSV（循环 `cycle, capacity_mAh_g, cell_id`；CV `voltage_V, current_mA, scan_rate`；充放电 `capacity_mAh_g, voltage_V, sample_id`）；
  2. `python -X utf8 make_plot_spec.py 数据.csv --style joule`，复制 `plot_code.py` 本地运行（需 matplotlib）得到 PNG/PDF；
  3. 多图：写 `figures.yaml`，`python -X utf8 make_plot_spec.py 目录 --out 输出目录` 批量生成规格、代码（含面板编号与线型轮换）与 `captions.md`；
  4. `--render` 实跑绘图代码出 PNG/PDF 并回读核对；`--case-id` 写平台契约 `result.json`；
  5. 数据改动后 `python -X utf8 make_plot_spec.py 目录 --check 输出目录/captions.md` 校验图注。

- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/challenge-9562cc8d（仓库建好推送后请未登录打开验证）

## 好效果

- **示例**：`示例输入/` 下三组**模拟**数据（3 条循环曲线、3 个扫描速率 CV、2 个样品充放电）→ `示例输出.md`（四幕，全部实跑）：
  - 单图模式三种图型各出规格 + 完整代码 + 图注：CV 图注自动给出氧化峰 4.00 V / 还原峰 3.40 V / ΔEp 0.60 V；循环图注声明误差线口径并提示"有效点仅 4 个"；joule 档灰度检查报警告（亮度差 0.061 < 0.10）、CV 通过（0.232）；
  - 多图模式一次生成 3 张图，绘图代码自动加 `(a)(b)(c)` 面板编号、线型轮换 `- / -- / -. / :`；
  - `--render` 三个绘图脚本子进程实跑 exit=0，各得 PNG（300 dpi）+ PDF（Type 42 字体嵌入），回读核对通过（PNG/PDF 为二进制产物，验证后不进交付目录）；
  - `--case-id CASE-DEMO-001` 写 `result.json`：status=partial、4 条缺口如实列出；单图 CASE-DEMO-002 无缺口 → status=complete；
  - 给 fig1 副本追加一行后 `--check` 报"图 1 需更新"（退出码 1）；边界用例：未知风格档退出码 2、缺列 CSV 报错不猜、负容量点与重复点均被 dq 检查捕获。
- **局限**：
  - `--render` 的 PNG/PDF 是运行时二进制产物，不进提交包（提交包只收文本）；交付目录的 `示例输出-模拟/` 只含规格 / 代码 / 图注文本；
  - 风格档尺寸 / 字号来自 2026-12-14 核对的 Nature 与 Cell Press 公开作者指南，学位论文档为示例值；brief 是否指定目标期刊与尺寸待确认，投稿前以当期指南为准；
  - 图型覆盖循环容量、CV、充放电三种，EIS（Bode/Nyquist）、XRD 等需扩展列定义；
  - CV 峰位置直接取电流极值点，不做平滑与本底扣除；图注哈希只保证图注与数据版本一致，不保证图注内容正确；灰度检查基于配色档的理论亮度差，实际打印效果仍需人工核灰度稿。
