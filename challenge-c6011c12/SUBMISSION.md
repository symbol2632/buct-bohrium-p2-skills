# SUBMISSION：风格令牌卡（challenge-c6011c12 v1）

## 好任务

- **作品名**：风格令牌卡（Style Token Guard）
- **一句话**：把绘图规范写成设计令牌 JSON，批量校验每张图是否合规（违规给改法），再从令牌生成 rcParams 代码从源头免疫。
- **解决的问题**：系列图风格漂移——同一篇论文的图出自不同人/不同时间，配色、字号、DPI 各不相同，返工成本高；本工具让"规范"从口头约定变成机器可校验的令牌文件。

## 好作品

- **使用方法**：
  - 校验：`python style_token_guard.py check style-tokens.json fig1.json fig2.json ...`
  - 生成：`python style_token_guard.py emit style-tokens.json`（输出 rcParams 代码，粘贴进绘图脚本）

- **GitHub 公开链接**：https://github.com/symbol2632/buct-bohrium-p2-skills/tree/main/challenge-c6011c12（仓库建好推送后请未登录打开验证）

## 好效果

- **示例**：令牌 JSON + 3 张图 spec（**模拟**，1 张埋 8 类违规）→ `示例输出.md`。
- **局限**：
  - 校验对象是绘图 spec JSON，不直接读 .py/.ipynb 里的绘图代码（需先把参数整理成 spec，或配合 emit 的 rcParams 从源头避免）；
  - 令牌 schema 固定 5 类（色板/线宽/DPI/字号/画布），更多维度需改代码；
  - 颜色识别支持 hex 与常见色名，matplotlib 全量命名空间未覆盖。
