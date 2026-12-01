#!/usr/bin/env bash
# Skill フォルダを配布用 zip にまとめる(claude.ai へのアップロードや社内配布用)。
# 使い方: bash tools/package_skill.sh [出力先ディレクトリ]
set -euo pipefail
cd "$(dirname "$0")/.."
OUT_DIR="${1:-dist}"
VERSION=$(python3 -c "import yaml;print(yaml.safe_load(open('skills/genai-quality-guideline-check/checklist/checklist.yaml',encoding='utf-8'))['version'])")
mkdir -p "$OUT_DIR"
OUT_DIR=$(cd "$OUT_DIR" && pwd)
ZIP="$OUT_DIR/genai-quality-guideline-check-v${VERSION}.zip"
rm -f "$ZIP"
(cd skills && zip -qr "$ZIP" genai-quality-guideline-check -x '*/__pycache__/*' '*.pyc')
echo "$ZIP"
