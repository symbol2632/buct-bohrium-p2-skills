# -*- coding: utf-8 -*-
"""
演示稿编辑器：对演示稿源（Marp 兼容 Markdown）做结构化编辑，并留版本记录
用法: python -X utf8 deck_edit.py <slides.md> <命令> [参数...] [--message 说明]
编辑命令（每次操作追加一条版本记录 + 一份快照）:
  add-page <位置|end> <标题> [--layout content] [--note 讲稿] [要点...]
  delete-page <页码>
  set-title <页码> <新标题>
  add-bullet <页码> <要点> [--at 序号]
  remove-bullet <页码> <序号>
  move-page <原页码> <目标页码>
  reorder <页码顺序，如 3,1,2,4>
只读命令:
  show                       打印页面清单
  export-slides <输出.md>    导出 '## 第N页' 文本稿（给 slide_diff_report.py 用）
  history                    打印版本记录
页码从 1 起，按文件中的先后顺序。纯标准库；产出纯文本。
"""
import argparse, datetime, hashlib, os, sys
from deck_source import load_deck, save_deck, save_text, export_slides_text, content_hash

MUTATING = {"add-page", "delete-page", "set-title", "add-bullet", "remove-bullet", "move-page", "reorder"}


HIST_NAME = "版本记录.md"   # 版本记录统一用 Markdown 纯文本（.jsonl 等格式不在提交包允许类型内）


def hist_line(entry):
    """一条版本记录 → Markdown 单行（| 分隔，便于人和程序都读）。"""
    parts = [f"v{entry['version']}", entry["time"], entry["op"],
             f"页数 {entry['pages_before']}→{entry['pages_after']}",
             entry["content_hash"], entry["summary"]]
    if entry.get("message"):
        parts.append(entry["message"])
    return "- " + " | ".join(parts) + "\n"


def parse_hist_line(line):
    """Markdown 单行 → dict（缺字段容错）。"""
    parts = [p.strip() for p in line.strip().split(" | ")]
    if parts and parts[0].startswith("- "):
        parts[0] = parts[0][2:].strip()
    if len(parts) < 6 or not parts[0].startswith("v"):
        return None
    e = {"version": int(parts[0][1:]), "time": parts[1], "op": parts[2]}
    m = parts[3]
    e["pages_before"], e["pages_after"] = (int(x) for x in m.replace("页数", "").split("→"))
    e["content_hash"], e["summary"] = parts[4], parts[5]
    e["message"] = parts[6] if len(parts) > 6 else ""
    return e


def get_page(pages, n, what="页码"):
    if not (1 <= n <= len(pages)):
        raise ValueError(f"{what} {n} 超出范围（当前共 {len(pages)} 页）")
    return pages[n - 1]


def show(meta, pages):
    print(f"《{meta.get('title') or '(未命名)'}》 共 {len(pages)} 页  {content_hash(meta, pages)}")
    for i, p in enumerate(pages, 1):
        print(f"  第{i}页 [{p['layout']}] {p['title'] or '(无标题)'}")
        for k, b in enumerate(p["bullets"], 1):
            print(f"      {k}. {b}")
        if p["note"]:
            print(f"      讲稿：{p['note'][:40]}{'…' if len(p['note']) > 40 else ''}")
        if p.get("evidence"):
            print(f"      证据：{p['evidence'][:40]}{'…' if len(p['evidence']) > 40 else ''}")
        else:
            print("      证据：（待补）")


def apply(pages, cmd, args):
    """返回 (新 pages, 变更摘要)。"""
    if cmd == "add-page":
        ap = argparse.ArgumentParser(prog="add-page", add_help=False)
        ap.add_argument("pos"); ap.add_argument("title"); ap.add_argument("bullets", nargs="*")
        ap.add_argument("--layout", default="content"); ap.add_argument("--note", default="")
        # argparse 的 nargs="*" 位置参数后跟选项再跟要点会解析失败（如 --note 讲稿 要点一），
        # 故用 parse_known_args 把选项后的要点收回；未知选项仍报错，不静默当要点
        a, extra = ap.parse_known_args(args)
        if any(x.startswith("--") for x in extra):
            raise ValueError(f"add-page 未知选项：{' '.join(extra)}")
        bullets = list(a.bullets) + extra
        if not a.title.strip():
            raise ValueError("新页标题不能为空")
        page = {"layout": a.layout, "title": a.title, "bullets": bullets, "note": a.note}
        if a.pos == "end":
            pages.append(page); pos = len(pages)
        else:
            pos = int(a.pos); get_page(pages, pos, "插入位置"); pages.insert(pos - 1, page)
        return pages, f"第{pos}页新增「{a.title}」（{len(bullets)} 条要点，layout={a.layout}）"
    if cmd == "delete-page":
        n = int(args[0]); p = get_page(pages, n); del pages[n - 1]
        return pages, f"删除第{n}页「{p['title']}」（{len(p['bullets'])} 条要点）"
    if cmd == "set-title":
        n = int(args[0]); new = " ".join(args[1:]).strip()
        if not new:
            raise ValueError("新标题不能为空")
        p = get_page(pages, n); old = p["title"]; p["title"] = new
        return pages, f"第{n}页标题「{old}」→「{new}」"
    if cmd == "remove-bullet":
        n, k = int(args[0]), int(args[1]); p = get_page(pages, n)
        if not (1 <= k <= len(p["bullets"])):
            raise ValueError(f"第{n}页只有 {len(p['bullets'])} 条要点，没有第 {k} 条")
        b = p["bullets"].pop(k - 1)
        return pages, f"第{n}页删除第{k}条要点「{b}」"
    if cmd == "move-page":
        src, dst = int(args[0]), int(args[1]); p = get_page(pages, src, "原页码"); get_page(pages, dst, "目标页码")
        pages.pop(src - 1); pages.insert(dst - 1, p)
        return pages, f"第{src}页「{p['title']}」移到第{dst}页"
    if cmd == "reorder":
        order = [int(x) for x in args[0].replace("，", ",").split(",")]
        if sorted(order) != list(range(1, len(pages) + 1)):
            raise ValueError(f"reorder 需给出 1..{len(pages)} 的一个排列")
        new = [pages[i - 1] for i in order]
        return new, f"页序调整为 {order}"
    raise ValueError(f"未知命令 {cmd}")


def main():
    ap = argparse.ArgumentParser(description="演示稿源编辑器（带版本记录）", add_help=True)
    ap.add_argument("deck"); ap.add_argument("cmd")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--message", default="", help="版本说明（如：按导师意见补 Q&A 页）")
    ap.add_argument("--history", default=None, help="版本记录文件（默认 <deck目录>/版本记录.md）")
    ap.add_argument("--no-snapshot", action="store_true", help="不写版本快照（只记版本记录.md）")
    a, unknown = ap.parse_known_args()   # 子命令自己的选项（--at/--layout/--note）交给下面处理
    a.args = list(a.args) + unknown

    try:
        meta, pages = load_deck(a.deck)
        if a.cmd == "show":
            show(meta, pages); return
        if a.cmd == "history":
            hist = a.history or os.path.join(os.path.dirname(os.path.abspath(a.deck)), HIST_NAME)
            if not os.path.exists(hist):
                print("（尚无版本记录）"); return
            with open(hist, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        e = parse_hist_line(line)
                        if e:
                            print(f"v{e['version']:<3} {e['time']}  {e['op']:<13} {e['summary']}" + (f"  ／{e['message']}" if e.get("message") else ""))
            return
        if a.cmd == "export-slides":
            if not a.args:
                print("用法：deck_edit.py <deck> export-slides <输出.md>"); sys.exit(2)
            save_text(a.args[0], export_slides_text(pages))
            print(f"已导出 '## 第N页' 文本稿：{a.args[0]}（{len(pages)} 页）"); return
        if a.cmd not in MUTATING:
            print(f"未知命令 {a.cmd!r}；可用：{', '.join(sorted(MUTATING))}, show, export-slides, history"); sys.exit(2)

        before = len(pages)
        # --at 交给 add-bullet 的 argparse，其余命令不认
        if a.cmd == "add-bullet":
            sub = argparse.ArgumentParser(prog="add-bullet", add_help=False)
            sub.add_argument("n", type=int); sub.add_argument("text", nargs="+"); sub.add_argument("--at", type=int, default=None)
            s = sub.parse_args(a.args)
            text = " ".join(s.text).strip()
            if not text:
                raise ValueError("要点不能为空")
            p = get_page(pages, s.n)
            k = s.at if s.at is not None else len(p["bullets"]) + 1
            if not (1 <= k <= len(p["bullets"]) + 1):
                raise ValueError(f"第{s.n}页的 --at 只能在 1..{len(p['bullets']) + 1}")
            p["bullets"].insert(k - 1, text)
            summary = f"第{s.n}页第{k}条位置插入要点「{text}」"
        else:
            pages, summary = apply(pages, a.cmd, a.args)
    except (ValueError, OSError) as e:
        print(f"错误：{e}"); sys.exit(1)

    deck_dir = os.path.dirname(os.path.abspath(a.deck))
    hist = a.history or os.path.join(deck_dir, HIST_NAME)
    versions = 0
    if os.path.exists(hist):
        with open(hist, encoding="utf-8") as f:
            versions = sum(1 for line in f if line.strip().startswith("- v"))
    snap_dir = os.path.join(deck_dir, "版本")
    if not a.no_snapshot:
        if versions == 0:   # 首次编辑前，把原始文件留底
            save_text(os.path.join(snap_dir, "v000.md"), open(a.deck, encoding="utf-8-sig").read())
        save_deck(os.path.join(snap_dir, f"v{versions + 1:03d}.md"), meta, pages)

    save_deck(a.deck, meta, pages)
    entry = {"version": versions + 1, "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "op": a.cmd, "args": [str(x) for x in a.args], "message": a.message, "summary": summary,
             "pages_before": before, "pages_after": len(pages), "content_hash": content_hash(meta, pages)}
    with open(hist, "a", encoding="utf-8", newline="\n") as f:
        f.write(hist_line(entry))
    print(f"v{entry['version']}  {summary}  （{before}→{len(pages)} 页，记录于 {os.path.relpath(hist, deck_dir)}）")


if __name__ == "__main__":
    main()
