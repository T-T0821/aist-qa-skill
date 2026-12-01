"""チェック項目を検査マトリクス(付録 表3・表4)のマスに対応づける共通処理。"""
import pathlib

import yaml

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
COMPONENT_MAP = {
    "llm": "言語モデル",
    "system_prompt": "プロンプト", "prompt_completion": "プロンプト", "prompt_data": "プロンプト",
    "rag": "RAG",
    "external_tools": "外部連携",
    "input_filter": "フィルター", "output_filter": "フィルター",
    "hmi": "HMI",
    "system": "システム",
}
# 表記の揺れ・上位概念を副特性名に寄せる
ALIASES = {
    "保守性": ["モジュール性", "修正性"],
    "安全性": ["フェイルセーフ性"],
    "著作権": ["プライバシー"],
}


def load_matrix(path=None):
    path = path or SKILL_DIR / "checklist" / "matrix.yaml"
    m = yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))
    cells = {}
    for table in ("component_quality", "data_quality"):
        for char, comps in m[table].items():
            for c in comps:
                cells.setdefault((char, c), table)
    return m, cells


def item_cells(item, matrix_chars):
    """項目が当たるマス (副特性, コンポーネント) の集合を返す。"""
    override = item.get("matrix_components")
    if override == "all":
        comps = set(COMPONENT_MAP.values())
    elif override:
        comps = set(override)
    else:
        comps = {COMPONENT_MAP[item["component"]]} if item.get("component") in COMPONENT_MAP else set()
    text = str(item.get("characteristic", ""))
    chars = set()
    # 長い名前から照合し、照合済みの部分は消す(「出力一貫性」が「一貫性」に二重に当たらないように)
    for c in sorted(matrix_chars, key=len, reverse=True):
        if c in text:
            chars.add(c)
            text = text.replace(c, "")
    for alias, targets in ALIASES.items():
        if alias in text:
            chars.update(targets)
    return {(c, comp) for c in chars for comp in comps}
