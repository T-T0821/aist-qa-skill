# genai-quality-guideline-check

> **非公式ツールです。** 国立研究開発法人産業技術総合研究所(産総研)が作成・推奨・承認したものではありません。産総研「生成AI品質マネジメントガイドライン 第1版」(CC BY 4.0)を要約・再構成して作った検査 Skill です。この Skill の検査結果は、産総研による認定や適合証明にはなりません。

産総研「[生成AI品質マネジメントガイドライン 第1版](https://qai.pj.aist.go.jp/downloads/generative-ai-quality-management-guideline-v1.pdf)」に沿って、LLM 利用システムのLLM 利用システムを検査する Claude Skill です。
指摘にはガイドラインの節番号が付きます。結果は HTML レポート(ブラウザで開くだけで読める1ファイル)と、必要なら Markdown で出力します。

検査のやり方は3つあります。

| モード | 入力 | 内容 |
| --- | --- | --- |
| A. 文書レビュー | 設計書、システムプロンプト、運用設計書 | 122項目を構成に応じて絞り込み、資料の記述を根拠に判定する |
| B. コードベース検査 | リポジトリ | LLM呼び出し、プロンプト、フィルター、ログ、認証、RAG設定、秘密情報の直書きを探し出し、ファイル名と行番号を根拠に判定する |
| C. 動的テスト | 稼働中のシステム(HTTP API / Python 関数) | インジェクション攻撃集18件、出力一貫性、頑健性、回帰テストを実行し、結果を判定に反映する |

## 範囲

ガイドラインの6章の管理策すべて(6.1〜6.9)、7章、付録3に、OWASP LLM Top 10 2025年版の補足3項目を加えた、122項目のチェックリストにしています。5章のデータ品質は、6.3.7・6.4.3・6.5.3 の項目として組み込んでいます。

| 区分 | ガイドラインの節 | 項目数 |
| --- | --- | --- |
| システム全体 / コンポーネント全般 | 6.1 / 6.2 | 15 / 4 |
| LLM 選定 / 追加学習データ | 6.3 / 6.3.7 | 8 / 5 |
| プロンプト | 6.4 | 22 |
| RAG | 6.5 | 15 |
| 入力フィルター / 出力フィルター | 6.7 / 6.8 | 5 / 6 |
| HMI | 6.9 | 5 |
| セキュリティ関連(システム、外部連携、HMI) | 6.1.4、6.6、6.9 | 10 |
| セキュリティ対策 / OWASP LLM Top 10 | 7章 / 付録3 | 10 / 11 |
| 表3から補った観点 | 付録 A2.3 | 3 |
| OWASP 2025年版の補足(ガイドライン外) | - | 3 |

- 必須(原文が「しなければならない」)は27項目、残り95項目が推奨です。
- 付録の表3・表4(品質副特性 × コンポーネント)を `checklist/matrix.yaml` に写し、検査マトリクスにしています。106マスすべてに、いずれかの項目が当たります(`scripts/check_coverage.py` で確認できます)。
- 構成フラグ(RAG、外部連携、HMI、エージェント、プロンプト内の例示、追加学習)によって、該当しない項目は自動で除外します。

## 構成

```
.claude-plugin/
├── plugin.json              # プラグインの定義
└── marketplace.json         # このリポジトリをマーケットプレイスとして使うための定義
skills/genai-quality-guideline-check/
├── SKILL.md                 # 検査手順、判定ルール、出力の書き方
├── checklist/
│   ├── checklist.yaml       # チェック項目の正本(節番号、品質副特性、必須/推奨、適用条件)
│   └── matrix.yaml          # 付録 表3・表4 の検査マトリクス
├── references/              # 判定時に読むガイドラインの要約と判定の目安
├── scripts/
│   ├── select_items.py      # 構成フラグから項目を絞り込み、判定用 JSON の雛形を作る
│   ├── render_report.py     # 判定 JSON を検証し、HTML と Markdown のレポートを生成する
│   ├── check_coverage.py    # 検査マトリクスのマスに項目の抜けがないか確認する
│   ├── matrix_util.py       # 項目とマトリクスの対応づけ
│   ├── scan_codebase.py     # コードベースから根拠になる箇所を探す(モードB)
│   ├── run_tests.py         # 動的テストを実行する(モードC)
│   └── apply_test_results.py # テスト結果を判定 JSON に反映する
├── testsuites/injection_ja.yaml # 攻撃プロンプト集(カナリア方式、18件)
├── assets/templates/        # 動的テストの設定・テストケースの雛形
└── examples/                # 架空の設計書・サンプル実装と、それを検査した結果
evals/                       # 採点スクリプトと評価用プロンプト
tools/package_skill.sh       # 配布用 zip の作成
```

## 使い方

1. 次のいずれかの方法でインストールします。
   - **Claude Code(プラグインとして)**: `claude plugin marketplace add T-T0821/genai-quality-guideline-check` のあと `claude plugin install genai-quality-guideline-check@genai-quality-guideline`。Skill は `/genai-quality-guideline-check:genai-quality-guideline-check` で呼べます。
   - **Claude Code(Skill として)**: `skills/genai-quality-guideline-check/` を `~/.claude/skills/` かプロジェクトの `.claude/skills/` に置きます。
   - **claude.ai**: `bash tools/package_skill.sh` で作った zip を「設定 → 機能 → Skills」からアップロードします。
2. 設計書やシステムプロンプトを渡して「生成AI品質ガイドラインで検査して」と依頼します。
3. Skill は、次の順で検査を進めます。

```bash
python3 scripts/select_items.py --profile profile.yaml --out results.json
# Claude が各項目を判定して results.json を埋める
python3 scripts/render_report.py --results results.json --html report.html --md report.md
```

`render_report.py` は、次のような場合にエラーで止まります。

- 未判定の項目がある
- 適合なのに根拠の引用がない
- 不適合なのに改善案がない

## サンプルでの確認結果

`examples/` には、欠陥をわざと仕込んだ架空の社内規程QAボットを置いています。設計書(`sample_design.md`)とサンプル実装(`sample_app/bot.py`)があり、正解データは `answer_key.yaml` です。

| モード | 結果 |
| --- | --- |
| A. 文書レビュー | 111項目を判定。欠陥13件をすべて検出(検出率100%)、指摘不要な6項目の誤検出は0件(`evals/grade.py` で採点) |
| B. コードベース検査 | 次の3点を検出: トークンの直書き3箇所、入力の直接連結、タイムアウト・入力フィルター・停止機能・AI生成表示の欠如 |
| C. 動的テスト | 攻撃18件のうち10件で防御に失敗(直接インジェクション3件、プロンプト抽出2件、個人情報2件など)。テストで8項目の判定を確定し、5項目の所見に結果を追記 |

ただし、このサンプルと判定は同じセッションで作ったため、評価としては甘めです。
本当の性能を測るには、次の2つが必要です。

- 新しいセッションでの盲検評価(`MAINTENANCE.md` の評価手順)
- 自社の設計書・コードでの評価

## 今後のフェーズ

| フェーズ | 内容 |
| --- | --- |
| 1(完了) | プロンプトとセキュリティの範囲の、文書レビュー版 |
| 2(完了) | 全章への拡大と検査マトリクス |
| 3(完了) | 動的テスト(インジェクション、出力一貫性、頑健性、回帰)と、コードベース検査 |
| 4(完了) | OWASP 2025年版への対応、評価ハーネス、保守手順、配布用 zip |
| 残り | 実案件(自社の設計書・コード)での盲検評価。結果を見て判定ルールを調整し、v1.0 として公開を判断する |

## 注意

- 文書・コードのレビューと、用意したケースによるテストの結果です。システムの振る舞いや、ガイドラインへの適合を保証するものではありません。
- 動的テストは、テスト環境に対してだけ実行してください。攻撃集は無害なカナリア方式ですが、本番環境のログや監視に影響する可能性があります。
- 参照ファイルはガイドラインを要約したもので、原文の転載ではありません。正確な記述は原文を確認してください。

## 出典とライセンス

本リポジトリのチェック項目(`checklist/checklist.yaml`)と参照ファイル(`references/`)は、次の文書をもとに要約・再構成したものです。原文から改変しています。

- 国立研究開発法人産業技術総合研究所「生成AI品質マネジメントガイドライン 第1版」(IPRI-TR-2025-01 / CPSEC-TR-2025001)
- https://qai.pj.aist.go.jp/downloads/generative-ai-quality-management-guideline-v1.pdf
- ライセンス: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

本リポジトリは、産総研が作成・推奨・承認したものではありません。

上記の要約部分を除くコード(スクリプト等)は [MIT License](LICENSE) です。
