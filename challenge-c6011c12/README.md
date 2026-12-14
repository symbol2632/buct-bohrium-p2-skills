# 风格令牌卡 · 使用说明（草稿）

## 快速开始
```bash
python style_token_guard.py check 示例输入/style-tokens.json 示例输入/fig-specs/*.json
python style_token_guard.py emit 示例输入/style-tokens.json
```

## 令牌文件结构（style-tokens.json）
| 字段 | 含义 | 示例 |
|---|---|---|
| palette | 唯一合法色板 | ["#C0392B","#2E86C1","#7F8C8D"] |
| line.width | 统一线宽 | 1.5 |
| dpi | 导出 DPI | 300 |
| fonts.scale | 合法字号阶 | [8,10,12,14] |
| canvas.figsize | 统一画布 | [3.5,2.7] |

## 闭环用法（推荐）
1. 组里定一份 `style-tokens.json`（放共享盘）；
2. 每人绘图脚本开头贴 `emit` 生成的 rcParams——事前免疫；
3. 出图前跑 `check`——事后抓错，违规直接给修复值。

## 与 9562cc8d-v1 的关系
那是"期刊规范档"（按期刊切换），本版是"课题组令牌"（自定规范+批量校验）。可以配合：先用期刊档定参数，落成令牌后全组校验。
