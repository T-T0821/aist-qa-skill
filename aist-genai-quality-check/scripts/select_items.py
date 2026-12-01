#!/usr/bin/env python3
"""対象システムのプロファイルから、適用するチェック項目を選び、判定用の雛形JSONを作る。

使い方:
  python3 scripts/select_items.py --profile profile.yaml --out results.json
  (--checklist を省略すると Skill 同梱の checklist/checklist.yaml を使う)

プロファイル(YAML/JSON)の例:
  system_name: 社内規程QAボット
  documents: [設計書.md, system_prompt.txt]
  flags:
    has_rag: true
    has_external_tools: false
    has_hmi: true
    is_agent: false
    uses_examples_in_prompt: true
    uses_fine_tuning: false
"""
import argparse
import datetime
import json
import pathlib
import sys

import yaml

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
KNOWN_FLAGS = {
    "has_rag", "has_external_tools", "has_hmi", "is_agent",
    "uses_examples_in_prompt", "uses_fine_tuning",
}


def load(path):
    text = pathlib.Path(path).read_text(encoding="utf-8")
    return json.loads(text) if str(path).endswith(".json") else yaml.safe_load(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--checklist", default=SKILL_DIR / "checklist" / "checklist.yaml")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    checklist = load(args.checklist)
    profile = load(args.profile) or {}
    flags = profile.get("flags", {}) or {}
    unknown = set(flags) - KNOWN_FLAGS
    if unknown:
        sys.exit(f"未知のフラグ: {sorted(unknown)} (使えるのは {sorted(KNOWN_FLAGS)})")

    selected, skipped = [], []
    for item in checklist["items"]:
        cond = item.get("applies_if")
        if not cond or any(flags.get(f) for f in cond):
            selected.append(item)
        else:
            skipped.append(item["id"])

    skeleton = {
        "system": {
            "name": profile.get("system_name", ""),
            "reviewed_documents": profile.get("documents", []),
            "review_date": datetime.date.today().isoformat(),
            "checklist_version": checklist.get("version"),
        },
        "profile": flags,
        "skipped_by_profile": skipped,
        "results": [
            {
                "id": it["id"],
                "section": it["section"],
                "level": it["level"],
                "method": it["method"],
                "check": it["check"],
                "judgement": "",          # 適合 / 一部適合 / 不適合 / 証跡なし / 対象外 / テスト計画
                "evidence_quote": "",     # 資料からの引用(根拠)
                "source": "",             # 資料名と位置
                "finding": "",            # 所見
                "recommendation": "",     # 改善案
                "severity": "",           # 影響度 高 / 中 / 低 (不適合・一部適合・証跡なしで記入)
                "confidence": "",         # 高 / 中 / 低
            }
            for it in selected
        ],
    }
    pathlib.Path(args.out).write_text(
        json.dumps(skeleton, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(selected)} 項目を選択、{len(skipped)} 項目をプロファイルで除外 -> {args.out}")


if __name__ == "__main__":
    main()
