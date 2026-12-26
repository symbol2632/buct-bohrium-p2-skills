# -*- coding: utf-8 -*-
"""
一页纸改稿器：新旧两版 PPT 文本稿的 git 式逐页 diff
用法: python slide_diff_report.py <旧版.md> <新版.md>
支持两种输入（自动识别）:
  1) 文本稿：每页以 `## 第N页` 开头，页内首行标题、其余为要点；
  2) 演示稿源（deck_build.py / deck_edit.py 产出的 Marp 兼容 Markdown）：以 `---` 分页，
     页码按先后顺序 1..N，标题 + 要点参与比对，讲稿不参与。
纯标准库实现（difflib）；纯文本输出，不产 .pptx。示例数据为模拟数据。
"""
import difflib, re, sys
from deck_source import parse_deck

PAGE_RE = re.compile(r"^##\s*第(\d+)页")


def parse_slides(path):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    if text.lstrip().startswith("---"):          # 演示稿源格式
        _, pages = parse_deck(text)
        if not pages:
            print(f"错误：{path} 演示稿源没有任何页面"); sys.exit(1)
        return {i: ([p["title"]] if p["title"] else []) + p["bullets"] for i, p in enumerate(pages, 1)}
    pages, cur = {}, None
    for i, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        m = PAGE_RE.match(line.strip())
        if m:
            num = int(m.group(1))
            if num in pages:
                print(f"错误：{path} 第 {i} 行页码重复（第{num}页）"); sys.exit(1)
            cur = pages.setdefault(num, [])
        elif cur is not None:
            s = line.strip()
            if s and not s.startswith("#"):
                cur.append(s)
    if not pages:
        print(f"错误：{path} 未找到任何 '## 第N页' 结构"); sys.exit(1)
    return pages

def main():
    if len(sys.argv) < 3:
        print("用法: python slide_diff_report.py <旧版.md> <新版.md>"); sys.exit(1)
    old, new = parse_slides(sys.argv[1]), parse_slides(sys.argv[2])
    all_nums = sorted(set(old) | set(new))

    total_lines = sum(len(v) for v in new.values()) or 1
    changed_lines = 0
    churn = []  # (改动行数, 页码, 类型)

    print("== 逐页 diff（git 式）==")
    for n in all_nums:
        if n not in old:
            print(f"\n➕ 第{n}页（新增，{len(new[n])} 条要点）")
            for b in new[n]:
                print(f"  + {b}")
            changed_lines += len(new[n]); churn.append((len(new[n]), n, "新增"))
            continue
        if n not in new:
            print(f"\n➖ 第{n}页（整页删除，原 {len(old[n])} 条要点）")
            for b in old[n]:
                print(f"  - {b}")
            changed_lines += len(old[n]); churn.append((len(old[n]), n, "删除"))
            continue
        o, w = old[n], new[n]
        if o == w:
            print(f"\n✅ 第{n}页：未改动")
            continue
        sm = difflib.SequenceMatcher(None, o, w)
        print(f"\n✏️ 第{n}页：修改（相似度 {sm.ratio():.0%}）")
        page_chg = 0
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            for b in o[i1:i2]:
                print(f"  - {b}"); page_chg += 1
            for b in w[j1:j2]:
                print(f"  + {b}"); page_chg += 1
        changed_lines += page_chg; churn.append((page_chg, n, "修改"))

    print("\n== 汇总 ==")
    print(f"改动页数 {len(churn)}/{len(all_nums)}；改动行数 {changed_lines}；内容变动率 {changed_lines/total_lines:.0%}")

    if churn:
        print("\n== 评审关注点（按改动量从大到小）==")
        for c, n, kind in sorted(churn, reverse=True):
            print(f"第{n}页（{kind}，{c} 行改动）")

if __name__ == "__main__":
    main()
