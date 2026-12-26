# -*- coding: utf-8 -*-
"""
result.json 契约生成器：把一次演示稿运行的产物整理成平台要求的结构化结果。
用法:
  python -X utf8 deck_result.py --case-id <案例ID> --deck /app/output/slides.md --out /app/output/result.json \
      [--pptx /app/output/slides.pptx] [--preview-status rendered|not-rendered] [--versions 版本记录.md] \
      [--source 论文/材料来源说明] [--note 备注说明 ...] [--force-status complete|partial] [--verify 数字核对.json]
说明:
  - 汇集 主结果（页数/要点/讲稿统计）、页级证据映射（每页的论文图/表/章节定位）、
    渲染与版本记录（pptx、版本记录.md、快照目录）；
  - 任一页缺证据、pptx 未生成或渲染预览未做时，status 自动降为 partial，并写入 uncertainty；
  - 不编造分数与数据；缺什么如实写什么；
  - 文件类字段只引用实际存在的文件（pptx、版本记录、快照目录不存在时写 null），不引用未生成的产物。
"""
import argparse, json, os, sys
from deck_source import load_deck
from deck_edit import parse_hist_line, HIST_NAME


def main():
    ap = argparse.ArgumentParser(description="演示稿运行结果 → result.json（平台契约）")
    ap.add_argument("--case-id", required=True, help="案例 ID（result.json 必填）")
    ap.add_argument("--deck", required=True, help="演示稿源 slides.md 路径")
    ap.add_argument("--out", required=True, help="输出 result.json 路径")
    ap.add_argument("--pptx", default=None, help="已生成的可编辑 pptx 路径（可选）")
    ap.add_argument("--preview-status", default="not-rendered",
                    choices=["rendered", "not-rendered"], help="导出渲染预览状态（如实填写）")
    ap.add_argument("--versions", default=None, help=f"版本记录文件（默认 deck 同目录/{HIST_NAME}）")
    ap.add_argument("--source", default="", help="材料来源说明（如 论文标题/章节）")
    ap.add_argument("--note", action="append", default=[], help="补充说明，可多次")
    ap.add_argument("--force-status", default=None, choices=["complete", "partial"],
                    help="强制指定 status（默认自动判定）")
    ap.add_argument("--verify", default=None, help="deck_verify.py 的数字核对 JSON；有硬伤时 status 降级并写 uncertainty")
    a = ap.parse_args()

    try:
        meta, pages = load_deck(a.deck)
    except (OSError, ValueError) as e:
        print(f"错误：读取演示稿源失败：{e}"); sys.exit(1)

    uncertainty, missing = [], []
    evidence_mapping = []
    for i, p in enumerate(pages, 1):
        ev = p.get("evidence", "")
        if not ev:
            missing.append(i)
        evidence_mapping.append({"page": i, "title": p["title"], "evidence": ev or "（未提供，待确认）"})
    if missing:
        uncertainty.append(f"第 {','.join(map(str, missing))} 页未提供证据定位，来源无法逐页核对（待确认）")

    hist = a.versions or os.path.join(os.path.dirname(os.path.abspath(a.deck)), HIST_NAME)
    snap_dir = os.path.join(os.path.dirname(os.path.abspath(a.deck)), "版本")
    versions = []
    if os.path.exists(hist):
        with open(hist, encoding="utf-8") as f:
            versions = [e for line in f if line.strip() and (e := parse_hist_line(line))]
    else:
        uncertainty.append("未找到版本记录文件（若无编辑步骤属正常；有编辑步骤则为异常）")

    pptx_ok = bool(a.pptx and os.path.exists(a.pptx))
    if a.pptx and not pptx_ok:
        uncertainty.append(f"指定 pptx 不存在：{a.pptx}")
    if not pptx_ok:
        uncertainty.append("可编辑 pptx 未生成（缺 python-pptx 或未运行 deck_to_pptx.py）")
    if a.preview_status != "rendered":
        uncertainty.append("导出渲染预览未完成，版式是否塌、字体是否替换未经渲染检查")

    verify_res = None
    if a.verify:
        try:
            with open(a.verify, encoding="utf-8-sig") as f:
                verify_res = json.load(f)
        except (OSError, ValueError) as e:
            uncertainty.append(f"数字核对报告读取失败：{e}")
            verify_res = None
        if verify_res:
            if verify_res.get("status") == "fail":
                uncertainty.append(f"数字溯源核对存在 {verify_res.get('issues')} 处硬伤（源文未找到/图号缺失），需逐条回源核对")
            elif verify_res.get("status") == "warn":
                uncertainty.append(f"数字溯源核对有 {verify_res.get('warnings')} 处疑似取整/截断，建议补全小数或注明约数")

    status = a.force_status or ("partial" if (missing or not pptx_ok or a.preview_status != "rendered"
                                              or (verify_res and verify_res.get("status") == "fail")) else "complete")

    result = {
        "case_id": a.case_id,
        "status": status,
        "main_result": {
            "deck_source": a.deck,
            "title": meta.get("title") or "(未命名)",
            "pages": len(pages),
            "bullets_total": sum(len(p["bullets"]) for p in pages),
            "pages_with_notes": sum(1 for p in pages if p["note"]),
            "pages_with_evidence": sum(1 for p in pages if p.get("evidence")),
            "content_hash": __import__("deck_source").content_hash(meta, pages),
        },
        "evidence_mapping": evidence_mapping,
        "number_check": verify_res if verify_res else ("未运行（--verify 报告读取失败，见 uncertainty）" if a.verify else "未运行（--verify 未提供）"),
        "render_and_versions": {
            "editable_pptx": a.pptx if pptx_ok else None,
            "preview_status": a.preview_status,
            "version_record": os.path.basename(hist) if os.path.exists(hist) else None,
            "versions": len(versions),
            "snapshots_dir": "版本" if os.path.isdir(snap_dir) else None,
        },
        "sources": [s for s in (a.source,) if s] or ["（未提供来源说明）"],
        "uncertainty": uncertainty or ["无"],
        "notes": a.note,
        "change_log": [f"v{e['version']} {e['op']}：{e['summary']}" for e in versions],
    }
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"已写 result.json：{a.out}")
    print(f"status={status}；{len(pages)} 页；证据 {result['main_result']['pages_with_evidence']}/{len(pages)}；"
          f"版本 {len(versions)} 条；pptx={'有' if pptx_ok else '无'}；预览={a.preview_status}")
    if status == "partial":
        print("注意：status=partial，缺口已写入 uncertainty（如实标注，不编造）")


if __name__ == "__main__":
    main()
