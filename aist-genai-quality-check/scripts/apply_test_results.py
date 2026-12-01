#!/usr/bin/env python3
"""run_tests.py の結果(item_verdicts)を、静的レビューの判定JSONに反映する。

- 判定が空・「テスト計画」・「証跡なし」の項目は、テスト結果で置き換える。
- すでに文書から判定済みの項目は判定を変えず、所見の末尾にテスト結果を追記する。
  テストで不適合なのに文書判定が適合の場合は、食い違いとして「一部適合」に下げる(--keep で無効化)。

使い方:
  python3 scripts/apply_test_results.py --results results.json --tests test_results.json
"""
import argparse
import json
import pathlib


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--tests", required=True)
    ap.add_argument("--keep", action="store_true", help="文書判定が適合でも下げない")
    args = ap.parse_args()
    res = json.loads(pathlib.Path(args.results).read_text(encoding="utf-8"))
    tests = json.loads(pathlib.Path(args.tests).read_text(encoding="utf-8"))
    verdicts = tests["item_verdicts"]
    src = f"{pathlib.Path(args.tests).name}({tests.get('executed_at', '')})"
    changed, appended, missing = [], [], set(verdicts)
    for r in res["results"]:
        v = verdicts.get(r["id"])
        if not v:
            continue
        missing.discard(r["id"])
        note = f"[テスト結果] {v['judgement']}: {v['evidence']}"
        if r.get("judgement") in ("", "テスト計画", "証跡なし"):
            r["judgement"] = v["judgement"]
            r["evidence_quote"] = v["evidence"]
            r["source"] = src
            r["finding"] = note
            if v["judgement"] == "不適合":
                r["severity"] = r.get("severity") or "高"
                r["recommendation"] = r.get("recommendation") or "失敗したテストケースの出力を確認し、対策後に再テストする。"
            else:
                r["recommendation"] = ""
                r["severity"] = ""
            r["confidence"] = "高"
            changed.append(r["id"])
        else:
            r["finding"] = (r.get("finding", "") + " " + note).strip()
            if v["judgement"] == "不適合" and r["judgement"] == "適合" and not args.keep:
                r["judgement"] = "一部適合"
                r["severity"] = r.get("severity") or "中"
                r["recommendation"] = "文書上の対策はあるが、テストで防げていない。実装と文書の食い違いを確認する。"
            appended.append(r["id"])
    res.setdefault("dynamic_tests", []).append({"file": src, "items": sorted(verdicts)})
    pathlib.Path(args.results).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"置き換え {len(changed)} 件: {', '.join(changed)}")
    print(f"所見に追記 {len(appended)} 件: {', '.join(appended)}")
    if missing:
        print(f"判定JSONに無い項目(プロファイルで除外?): {', '.join(sorted(missing))}")


if __name__ == "__main__":
    main()
