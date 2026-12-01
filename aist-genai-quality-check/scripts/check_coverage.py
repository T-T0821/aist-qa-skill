#!/usr/bin/env python3
"""検査マトリクス(付録 表3・表4)のマスのうち、チェック項目が1つもないマスを一覧する。
チェックリストを編集したときの抜け漏れ確認に使う。

使い方: python3 scripts/check_coverage.py
"""
import collections
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from matrix_util import SKILL_DIR, item_cells, load_matrix  # noqa: E402


def main():
    m, cells = load_matrix()
    chars = {c for c, _ in cells}
    items = yaml.safe_load((SKILL_DIR / "checklist" / "checklist.yaml").read_text(encoding="utf-8"))["items"]
    hit = collections.defaultdict(list)
    for it in items:
        for cell in item_cells(it, chars):
            hit[cell].append(it["id"])
    covered = [c for c in cells if hit.get(c)]
    missing = [c for c in cells if not hit.get(c)]
    print(f"マトリクスのマス {len(cells)} 個中 {len(covered)} 個にチェック項目あり、{len(missing)} 個なし")
    for (char, comp) in sorted(missing, key=lambda x: (cells[x], x[1], x[0])):
        print(f"  未対応: {comp} × {char} ({'表3' if cells[(char, comp)] == 'component_quality' else '表4'})")


if __name__ == "__main__":
    main()
