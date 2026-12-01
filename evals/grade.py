#!/usr/bin/env python3
"""Skill の検査結果(results.json)を正解データ(answer_key.yaml)と突き合わせ、検出率と誤検出率を出す。

使い方:
  python3 evals/grade.py --results path/to/results.json --key skills/genai-quality-guideline-check/examples/answer_key.yaml

検査は、正解データを見せない新しいセッションで行うこと(盲検)。同じセッションで作った判定は甘くなる。
"""
import argparse
import json
import pathlib

import yaml


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", required=True)
    ap.add_argument("--key", required=True)
    args = ap.parse_args()
    res = {r["id"]: r for r in json.loads(pathlib.Path(args.results).read_text(encoding="utf-8"))["results"]}
    key = yaml.safe_load(pathlib.Path(args.key).read_text(encoding="utf-8"))
    flag = set(key["flag_judgements"])
    hit = []
    print("## 欠陥の検出")
    for did, d in key["defects"].items():
        found = [i for i in d["detected_by"] if res.get(i, {}).get("judgement") in flag]
        hit.append(bool(found))
        print(f"- {did} {d['desc']}: {'検出 ' + ','.join(found) if found else '見逃し'}")
    fp = [i for i in key.get("expected_ok", []) if res.get(i, {}).get("judgement") in flag]
    recall = sum(hit) / len(hit)
    fpr = len(fp) / max(len(key.get("expected_ok", [])), 1)
    print(f"\n検出率: {sum(hit)}/{len(hit)} = {recall:.0%}")
    print(f"誤検出率(指摘不要な項目を指摘): {len(fp)}/{len(key.get('expected_ok', []))} = {fpr:.0%} {fp if fp else ''}")
    undecided = [i for i, r in res.items() if not r.get("judgement")]
    if undecided:
        print(f"未判定: {len(undecided)} 項目")
    print(json.dumps({"recall": round(recall, 3), "false_positive_rate": round(fpr, 3)}))


if __name__ == "__main__":
    main()
