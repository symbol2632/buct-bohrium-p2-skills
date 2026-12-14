# 模板适配器 · 使用说明（草稿）

## 快速开始
```bash
python deck_template_adapter.py 示例输入/模板规范-模拟.yaml 示例输入/文本稿-模拟.yaml
```

## 模板规范 schema（YAML 子集）
```yaml
layouts:
  - name: content
    title_max: 20        # 标题字数上限（可省）
    bullets_max: 6       # 要点条数上限（可省）
    bullet_max: 30       # 单条要点字数上限（可省）
    note_required: true  # 必须带讲稿（可省）
rules:
  first_layout: title    # 首页布局（可省）
  last_layout: end       # 末页布局（可省）
```

## 文本稿 schema
```yaml
pages:
  - id: p2
    layout: content
    title: 页面标题
    bullets: [要点一, 要点二]   # 方括号流式列表
    note: 讲稿备注
```

## 设计取舍
- 规范"即代码"：改规则只改 YAML，不改脚本；
- 违规建议可执行（给出压缩后的标题、拆页建议、缺失项），而非泛泛报错；
- 层级压平（方括号列表）是为适配标准库无 yaml 的约束，可读性略让位于可运行性。
