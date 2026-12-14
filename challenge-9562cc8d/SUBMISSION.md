# SUBMISSION：出版级曲线工坊（challenge-9562cc8d 定稿）

## 好任务

- **作品名**：出版级曲线工坊（Pub-Grade Curve Kit）
- **一句话**：一条命令把循环 / CV / 充放电数据变成"尺寸字号配色有出处"的绘图代码，多图批量出图注并绑定数据哈希，图文不符一键查出。
- **解决的问题**：科研绘图最耗时的不是画图，是对着期刊要求反复调尺寸字号，且同一篇论文各图风格漂移；数据改版后图注经常忘记同步。本 Skill 把期刊规范固化成有来源的风格档，输出读 CSV 的可复现代码，并用数据哈希守住图注与数据的一致性。

## 好作品

- **使用方法**：
  1. 准备 CSV（循环 `cycle, capacity_mAh_g, cell_id`；CV `voltage_V, current_mA, scan_rate`；充放电 `capacity_mAh_g, voltage_V, sample_id`）；
  2. `python -X utf8 make_plot_spec.py 数据.csv --style joule`，复制 `plot_code.py` 本地运行（需 matplotlib）得到 PNG/PDF；
  3. 多图：写 `figures.yaml`，`python -X utf8 make_plot_spec.py 目录 --out 输出目录` 批量生成规格、代码与 `captions.md`；
  4. 数据改动后 `python -X utf8 make_plot_spec.py 目录 --check 输出目录/captions.md` 校验图注。

- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/challenge-9562cc8d（仓库建好推送后请未登录打开验证）

## 好效果

- **示例**：`示例输入/` 下三组**模拟**数据（3 条循环曲线、3 个扫描速率 CV、2 个样品充放电）→ `示例输出.md`：单图模式三种图型各出规格 + 完整代码 + 图注（如 CV 图注自动给出氧化峰 4.00 V / 还原峰 3.40 V / ΔEp 0.60 V）；多图模式一次生成 3 张图；给 fig1 追加一行后 `--check` 报"图 1 需更新"。三个生成的绘图脚本已实跑出图成功。
- **局限**：
  - 只输出绘图规格、代码与图注文本（上传渠道限制），不直接产出图片；
  - 风格档尺寸 / 字号来自 2026-12-14 核对的 Nature 与 Cell Press 公开作者指南，学位论文档为示例值；brief 是否指定目标期刊与尺寸待确认，投稿前以当期指南为准；
  - 图型覆盖循环容量、CV、充放电三种，EIS（Bode/Nyquist）、XRD 等需扩展列定义；
  - CV 峰位置直接取电流极值点，不做平滑与本底扣除；图注哈希只保证图注与数据版本一致，不保证图注内容正确。
