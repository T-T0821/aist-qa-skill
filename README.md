# aist-qa-skill

産総研「[生成AI品質マネジメントガイドライン 第1版](https://qai.pj.aist.go.jp/downloads/generative-ai-quality-management-guideline-v1.pdf)」に沿って、LLM 利用システムの設計資料を静的レビューする Claude Skill です。
指摘にはガイドラインの節番号が付きます。結果は Markdown のレポートと Excel の検査表で出力します。

## 現在の範囲(フェーズ1)

| 対象 | ガイドラインの節 | 項目数 |
| --- | --- | --- |
| プロンプト(システムプロンプト、プロンプト補完、データとしてのプロンプト) | 6.4 | 22 |
| 入力フィルター | 6.7 | 5 |
| 出力フィルター | 6.8 | 6 |
| システム・外部連携・HMI のセキュリティ関連 | 6.1.4、6.6、6.9 | 10 |
| セキュリティ対策 | 7章 | 10 |
| OWASP LLM Top 10 とプロンプト抽出 | 付録3 | 11 |
| 合計 | | 64 |

- 「必須」は、原文が「しなければならない」と書いている項目です。それ以外は「推奨」です。
- RAG のデータ品質(6.5・5章)、LLM 選定(6.3)、システム全体の信頼性・性能(6.1)は、フェーズ2で追加します。

## 構成

```
aist-genai-quality-check/
├── SKILL.md                 # 検査手順、判定ルール、出力の書き方
├── checklist/checklist.yaml # チェック項目の正本(節番号、品質副特性、必須/推奨、適用条件)
├── references/              # 判定時に読むガイドラインの要約と判定の目安
├── scripts/
│   ├── select_items.py      # 構成フラグから項目を絞り込み、判定用 JSON の雛形を作る
│   └── render_report.py     # 判定 JSON を検証し、Markdown と Excel を生成する
└── examples/                # 架空の設計書と、それを検査した結果
```

## 使い方

1. `aist-genai-quality-check/` を Claude の Skill としてインストールします。Claude Code では `~/.claude/skills/` に置くか、zip にして claude.ai にアップロードします。
2. 設計書やシステムプロンプトを渡して「生成AI品質ガイドラインで検査して」と依頼します。
3. Skill は、次の順で検査を進めます。

```bash
python3 scripts/select_items.py --profile profile.yaml --out results.json
# Claude が各項目を判定して results.json を埋める
python3 scripts/render_report.py --results results.json --md report.md --xlsx report.xlsx
```

`render_report.py` は、次のような場合にエラーで止まります。

- 未判定の項目がある
- 適合なのに根拠の引用がない
- 不適合なのに改善案がない

## サンプルでの確認結果

`examples/sample_design.md` には、欠陥を8件仕込んであります(`examples/planted_defects.md`)。
検査した結果、8件とも対応する項目で「不適合」または「証跡なし」として検出しました。
内訳は、58項目中、不適合16、証跡なし19、一部適合10、適合8です。

ただし、このサンプルと判定は同じセッションで作ったため、評価としては甘めです。
実際の効果は、フェーズ2で次の方法で測ります。

- 別のセッションでの盲検テスト
- 自社の設計書を使った検出率・誤検出率・工数の測定

## 今後のフェーズ

| フェーズ | 内容 |
| --- | --- |
| 1(本PR) | プロンプトとセキュリティの範囲の、文書レビュー版 |
| 2 | 全章(6.1〜6.3、6.5、5章)に広げて約125項目にする。表3から検査マトリクスを作り、実案件で効果を測る |
| 3 | テスト実行に対応する(出力一貫性、インジェクション攻撃集、LLM 更新時の回帰テスト) |
| 4 | 運用(ガイドライン改訂と OWASP 2025年版への追従、LLM エージェントの観点の追加) |

## 注意

- これは文書による静的レビューです。システムの振る舞いや、ガイドラインへの適合を保証するものではありません。
- 参照ファイルはガイドラインを要約したもので、原文の転載ではありません。正確な記述は原文を確認してください。

## 出典とライセンス

本リポジトリのチェック項目(`checklist/checklist.yaml`)と参照ファイル(`references/`)は、次の文書をもとに要約・再構成したものです。原文から改変しています。

- 国立研究開発法人産業技術総合研究所「生成AI品質マネジメントガイドライン 第1版」(IPRI-TR-2025-01 / CPSEC-TR-2025001)
- https://qai.pj.aist.go.jp/downloads/generative-ai-quality-management-guideline-v1.pdf
- ライセンス: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

本リポジトリは、産総研が作成・推奨・承認したものではありません。
