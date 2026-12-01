#!/usr/bin/env bash
# Skill フォルダを配布用 zip にまとめる(claude.ai へのアップロードや社内配布用)。
# 使い方: bash tools/package_skill.sh [出力先ディレクトリ]
set -euo pipefail
cd "$(dirname "$0")/.."
OUT_DIR="${1:-dist}"
VERSION=$(python3 -c "import yaml;print(yaml.safe_load(open('aist-genai-quality-check/checklist/checklist.yaml',encoding='utf-8'))['version'])")
mkdir -p "$OUT_DIR"
ZIP="$OUT_DIR/aist-genai-quality-check-v${VERSION}.zip"
rm -f "$ZIP"
zip -qr "$ZIP" aist-genai-quality-check -x '*/__pycache__/*' '*.pyc'
echo "$ZIP"
