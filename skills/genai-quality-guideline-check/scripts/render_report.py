#!/usr/bin/env python3
"""判定済みJSONから HTML レポートと Markdown レポートを作る。未判定の項目があればエラーで止める。

使い方:
  python3 scripts/render_report.py --results results.json --html report.html [--md report.md] [--supplement supplement.yaml]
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


def supplement_view(data, sup):
    """補足資料の状況をレポート用にまとめる。"""
    from interview import entry_state, refs_in
    states = {k: entry_state(v, 365) for k, v in sup["answers"].items()}
    states.update({k: entry_state(v, 365) for k, v in sup["inferred_spec"].items()})
    pending = []
    for r in data["results"]:
        refs = refs_in(r.get("source", "")) + refs_in(r.get("evidence_quote", ""))
        if refs and not any(states.get(x, "").startswith("承認") for x in refs):
            pending.append(r["id"])
    return {
        "spec": [(k, v.get("text", ""), v.get("source", ""), states[k]) for k, v in sup["inferred_spec"].items()],
        "answers": [(k, v.get("topic", ""), states[k], v.get("missing") or []) for k, v in sup["answers"].items()],
        "pending_items": pending,
    }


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

    sv = data.get("_supplement")
    if sv:
        if sv["spec"]:
            out.append("\n## 推定仕様(コードから推定)\n")
            out.append("設計書に書かれていない仕様を、コードから読み取ったものです。意図どおりかを担当者が確認してください。\n")
            out.append("| ID | 推定した仕様 | 根拠の箇所 | レビュー |\n| --- | --- | --- | --- |")
            for k, text, src, st in sv["spec"]:
                out.append(f"| {k} | {esc(text)} | {esc(src)} | {st} |")
        if sv["answers"]:
            c = collections.Counter(st for _, _, st, _ in sv["answers"])
            out.append("\n## 補足資料(ヒアリング)の状況\n")
            out.append("ヒアリングの回答 " + "、".join(f"{k} {v} 件" for k, v in c.items()) + "。承認された回答だけを適合の根拠にしています。")
            if sv["pending_items"]:
                out.append(f"\nレビュー前の回答に基づく判定(確定していません): {', '.join(sv['pending_items'])}")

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--html", help="HTML レポート(1ファイルで完結。ブラウザで開く)")
    ap.add_argument("--md")
    ap.add_argument("--supplement", help="補足資料(supplement.yaml)。レビュー状況をレポートに載せ、根拠の扱いを検証する")
    args = ap.parse_args()
    data = json.loads(pathlib.Path(args.results).read_text(encoding="utf-8"))
    errors = validate(data)
    if errors:
        print("判定JSONに不備があります:", *errors, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    if not (args.html or args.md):
        ap.error("--html か --md を指定してください")
    if args.supplement:
        from interview import check_results, load_supplement
        sup = load_supplement(args.supplement)
        sup_errors = check_results(data["results"], sup)
        if sup_errors:
            print("補足資料の扱いに不備があります:", *sup_errors, sep="\n  ", file=sys.stderr)
            sys.exit(1)
        data["_supplement"] = supplement_view(data, sup)
    if args.html:
        from html_report import render_html
        res = data["results"]
        must_ng = [r for r in res if r["level"] == "必須" and r["judgement"] in ("不適合", "証跡なし")]
        actions = sorted(
            [r for r in res if r["judgement"] in ("不適合", "証跡なし", "一部適合")],
            key=lambda r: (SEVERITY_ORDER.get(r.get("severity", ""), 1), PRIORITY[r["judgement"]], LEVEL_ORDER[r["level"]], r["id"]))
        pathlib.Path(args.html).write_text(
            render_html(data, actions, must_ng, GROUPS, matrix_view(data), UNOFFICIAL_NOTE), encoding="utf-8")
        print(f"HTML -> {args.html}")
    if args.md:
        pathlib.Path(args.md).write_text(render_md(data), encoding="utf-8")
        print(f"Markdown -> {args.md}")


if __name__ == "__main__":
    main()
