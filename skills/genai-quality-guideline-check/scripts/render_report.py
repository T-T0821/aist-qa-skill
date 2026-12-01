#!/usr/bin/env python3
"""判定済みJSONから Markdown レポートと Excel 検査表を作る。未判定の項目があればエラーで止める。

使い方:
  python3 scripts/render_report.py --results results.json --md report.md --xlsx report.xlsx
"""
import argparse
import collections
import json
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from matrix_util import SKILL_DIR, item_cells, load_matrix  # noqa: E402

JUDGEMENTS = ["不適合", "証跡なし", "一部適合", "テスト計画", "適合", "対象外"]
PRIORITY = {"不適合": 0, "証跡なし": 1, "一部適合": 2, "テスト計画": 3, "適合": 4, "対象外": 5}
LEVEL_ORDER = {"必須": 0, "推奨": 1}
SEVERITY_ORDER = {"高": 0, "中": 1, "低": 2, "": 1}
SYMBOL = {"不適合": "✕", "証跡なし": "?", "一部適合": "△", "テスト計画": "T", "適合": "○", "対象外": "-"}
GROUPS = [("P", "プロンプト"), ("IF", "入力フィルター"), ("OF", "出力フィルター"), ("RAG", "RAG"),
          ("LLM", "LLM選定"), ("FT", "追加学習データ"), ("SYS", "システム全体"), ("CMP", "コンポーネント全般"),
          ("HMI", "HMI"), ("S", "セキュリティ(システム/外部連携/HMI)"), ("SEC", "7章 セキュリティ"),
          ("OW", "付録3 OWASP(2025年版の補足を含む)"), ("MX", "表3から補った観点")]


def matrix_view(data):
    """マトリクスの各マスについて、当たる項目のうち最も悪い判定を返す。"""
    m, cells = load_matrix()
    chars = {c for c, _ in cells}
    items = {i["id"]: i for i in yaml.safe_load(
        (SKILL_DIR / "checklist" / "checklist.yaml").read_text(encoding="utf-8"))["items"]}
    worst = {}
    for r in data["results"]:
        it = items.get(r["id"])
        if not it:
            continue
        for cell in item_cells(it, chars):
            if cell in cells:
                cur = worst.get(cell)
                if cur is None or PRIORITY[r["judgement"]] < PRIORITY[cur]:
                    worst[cell] = r["judgement"]
    rows = list(m["component_quality"]) + [f"{k}(データ)" for k in m["data_quality"]]
    table = []
    for table_name in ("component_quality", "data_quality"):
        for char, comps in m[table_name].items():
            label = char if table_name == "component_quality" else f"{char}(データ)"
            table.append((label, [worst.get((char, c), "") if c in comps else None for c in m["components"]]))
    return m["components"], table


def validate(data):
    errors = []
    for r in data["results"]:
        j = r.get("judgement", "")
        if j not in JUDGEMENTS:
            errors.append(f"{r['id']}: 判定が未記入または不正 ({j!r})")
            continue
        if j in ("不適合", "一部適合", "証跡なし") and not r.get("recommendation"):
            errors.append(f"{r['id']}: {j} なのに改善案が空")
        if j in ("適合", "一部適合") and not r.get("evidence_quote"):
            errors.append(f"{r['id']}: {j} なのに根拠の引用が空")
        if r.get("severity", "") not in SEVERITY_ORDER:
            errors.append(f"{r['id']}: 影響度は 高/中/低 のいずれか")
        if j == "テスト計画" and r.get("method") != "test_plan":
            errors.append(f"{r['id']}: doc_review 項目に「テスト計画」は使えない")
    return errors


def esc(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def render_md(data):
    res = data["results"]
    sysinfo = data["system"]
    count = collections.Counter(r["judgement"] for r in res)
    must_ng = [r for r in res if r["level"] == "必須" and r["judgement"] in ("不適合", "証跡なし")]
    actions = sorted(
        [r for r in res if r["judgement"] in ("不適合", "証跡なし", "一部適合")],
        key=lambda r: (SEVERITY_ORDER.get(r.get("severity", ""), 1), PRIORITY[r["judgement"]], LEVEL_ORDER[r["level"]], r["id"]))

    out = []
    out.append(f"# 生成AI品質検査レポート: {sysinfo.get('name','')}\n")
    out.append(f"- 検査日: {sysinfo.get('review_date','')}")
    out.append(f"- 基準: 産総研 生成AI品質マネジメントガイドライン第1版 (チェックリスト v{sysinfo.get('checklist_version','')})")
    out.append(f"- 対象資料: {', '.join(sysinfo.get('reviewed_documents', []))}")
    out.append("- 範囲: 6章の全管理策(6.1〜6.9、5章のデータ品質を含む)、7章、付録3、付録 表3・表4")
    out.append("- 位置づけ: " + UNOFFICIAL_NOTE)
    out.append("- 注意: 文書による静的レビューの結果であり、システムの実際の振る舞いを保証するものではありません。最終判断は担当者が行ってください。\n")

    out.append("## サマリー\n")
    out.append(f"{len(res)} 項目を判定し、改善が必要な項目は {len(actions)} 件、うち必須項目の不適合・証跡なしは {len(must_ng)} 件です。\n")
    out.append("| 判定 | 件数 |\n| --- | --- |")
    for j in JUDGEMENTS:
        out.append(f"| {j} | {count.get(j, 0)} |")
    if data.get("skipped_by_profile"):
        out.append(f"\nプロファイルにより対象外とした項目: {', '.join(data['skipped_by_profile'])}")

    out.append("\n## コンポーネント別の状況\n")
    by_comp = collections.defaultdict(collections.Counter)
    for r in res:
        by_comp[r["id"].split("-")[0]][r["judgement"]] += 1
    out.append("| 区分 | " + " | ".join(JUDGEMENTS) + " |")
    out.append("| --- | " + " | ".join("---" for _ in JUDGEMENTS) + " |")
    for k, name in GROUPS:
        if k in by_comp:
            out.append(f"| {name} | " + " | ".join(str(by_comp[k].get(j, 0)) for j in JUDGEMENTS) + " |")

    comps, table = matrix_view(data)
    out.append("\n## 検査マトリクス(付録 表3・表4)\n")
    out.append("各マスは、そのマスに当たる項目のうち最も悪い判定です。✕ 不適合、? 証跡なし、△ 一部適合、T テスト計画、○ 適合、- 対象外、空欄は今回選択された項目なし、灰色(・)は表3・表4で印のないマスです。\n")
    out.append("| 品質副特性 | " + " | ".join(comps) + " |")
    out.append("| --- | " + " | ".join("---" for _ in comps) + " |")
    for label, vals in table:
        out.append(f"| {label} | " + " | ".join("・" if v is None else SYMBOL.get(v, "") for v in vals) + " |")

    out.append("\n## 優先して対応すべき項目\n")
    if not actions:
        out.append("改善が必要な項目はありません。")
    for i, r in enumerate(actions, 1):
        sev = f"影響度{r['severity']}・" if r.get("severity") else ""
        out.append(f"{i}. **{r['id']}【{sev}{r['level']}・{r['judgement']}】({r['section']})** {r['finding']}")
        out.append(f"    - 改善案: {r['recommendation']}")

    nf = [r for r in res if r["judgement"] == "証跡なし"]
    if nf:
        items = {i["id"]: i for i in yaml.safe_load(
            (SKILL_DIR / "checklist" / "checklist.yaml").read_text(encoding="utf-8"))["items"]}
        need = collections.defaultdict(list)
        for r in nf:
            for ev in items.get(r["id"], {}).get("evidence", []):
                need[ev].append(r["id"])
        out.append("\n## 追加で用意してほしい資料\n")
        out.append(f"「証跡なし」の {len(nf)} 項目は、次の資料があれば判定できます。関係する項目の多い順です。\n")
        out.append("| 資料 | 判定できる項目 |\n| --- | --- |")
        for ev, ids in sorted(need.items(), key=lambda x: (-len(x[1]), x[0]))[:15]:
            out.append(f"| {ev} | {len(ids)}件 ({', '.join(ids[:8])}{' ほか' if len(ids) > 8 else ''}) |")

    tp = [r for r in res if r["judgement"] == "テスト計画"]
    if tp:
        out.append("\n## テストで確認すべき項目\n")
        for r in tp:
            out.append(f"- **{r['id']} ({r['section']})** {r['recommendation'] or r['check']}")

    out.append("\n## 項目別の判定\n")
    out.append("| ID | 節 | レベル | 判定 | 根拠(引用) | 所見 | 確信度 |\n| --- | --- | --- | --- | --- | --- | --- |")
    for r in res:
        quote = r.get("evidence_quote") or "-"
        if r.get("source"):
            quote += f"({r['source']})"
        out.append(f"| {r['id']} | {esc(r['section'])} | {r['level']} | {r['judgement']} | {esc(quote)} | {esc(r['finding'])} | {r.get('confidence','')} |")
    return "\n".join(out) + "\n"


UNOFFICIAL_NOTE = "本レポートは、産総研「生成AI品質マネジメントガイドライン第1版」(CC BY 4.0)を要約・再構成した非公式ツールで作成したものです。産総研が作成・推奨・承認したものではありません。"


def render_xlsx(data, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "検査表"
    headers = ["ID", "節", "レベル", "方法", "確認事項", "判定", "影響度", "根拠(引用)", "出典", "所見", "改善案", "確信度", "担当者確認", "備考"]
    widths = [8, 14, 7, 10, 50, 10, 7, 40, 18, 40, 40, 7, 12, 20]
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
        c = ws.cell(1, i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="44546A")
    fills = {"不適合": "F8CBAD", "証跡なし": "FFE699", "一部適合": "FFF2CC", "適合": "C6E0B4", "テスト計画": "BDD7EE"}
    for r in data["results"]:
        ws.append([r["id"], r["section"], r["level"], r["method"], r["check"], r["judgement"], r.get("severity", ""),
                   r.get("evidence_quote", ""), r.get("source", ""), r.get("finding", ""),
                   r.get("recommendation", ""), r.get("confidence", ""), "", ""])
        row = ws.max_row
        if r["judgement"] in fills:
            ws.cell(row, 6).fill = PatternFill("solid", fgColor=fills[r["judgement"]])
        for col in range(1, len(headers) + 1):
            ws.cell(row, col).alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"' + ",".join(JUDGEMENTS) + '"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"F2:F{ws.max_row}")
    dv2 = DataValidation(type="list", formula1='"未確認,確認済,要修正"', allow_blank=True)
    ws.add_data_validation(dv2)
    dv2.add(f"M2:M{ws.max_row}")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions

    comps, table = matrix_view(data)
    mx = wb.create_sheet("マトリクス")
    mx.append(["品質副特性"] + comps)
    mx.column_dimensions["A"].width = 22
    for c in range(1, len(comps) + 2):
        mx.cell(1, c).font = Font(bold=True)
    gray = PatternFill("solid", fgColor="D9D9D9")
    for label, vals in table:
        mx.append([label] + ["" if v is None else SYMBOL.get(v, "") for v in vals])
        row = mx.max_row
        for i, v in enumerate(vals, start=2):
            cell = mx.cell(row, i)
            cell.alignment = Alignment(horizontal="center")
            if v is None:
                cell.fill = gray
            elif v in fills:
                cell.fill = PatternFill("solid", fgColor=fills[v])
    mx.append([])
    mx.append(["凡例: ✕不適合 ?証跡なし △一部適合 T テスト計画 ○適合 -対象外 / 灰色は表3・表4で対象外のマス"])

    s = wb.create_sheet("サマリー")
    s.append(["判定", "件数"])
    for j in JUDGEMENTS:
        s.append([j, f'=COUNTIF(検査表!F:F,"{j}")'])
    s.append(["合計", f"=SUM(B2:B{len(JUDGEMENTS)+1})"])
    s.append([])
    s.append(["必須項目の不適合・証跡なし",
              '=COUNTIFS(検査表!C:C,"必須",検査表!F:F,"不適合")+COUNTIFS(検査表!C:C,"必須",検査表!F:F,"証跡なし")'])
    s.append([])
    s.append([UNOFFICIAL_NOTE])
    s.column_dimensions["A"].width = 28
    wb.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--md")
    ap.add_argument("--xlsx")
    args = ap.parse_args()
    data = json.loads(pathlib.Path(args.results).read_text(encoding="utf-8"))
    errors = validate(data)
    if errors:
        print("判定JSONに不備があります:", *errors, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    if args.md:
        pathlib.Path(args.md).write_text(render_md(data), encoding="utf-8")
        print(f"Markdown -> {args.md}")
    if args.xlsx:
        render_xlsx(data, args.xlsx)
        print(f"Excel -> {args.xlsx}")


if __name__ == "__main__":
    main()
