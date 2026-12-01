# 改善フェーズの進め方(タスク化 → 指示書 → 修正 → 再検査)

検査結果の指摘を、改善タスクの一覧にし、承認されたコードタスクを AI 向けの指示書に沿って直し、再検査で改善を確かめる。
**人の判断が入る場所は2つ**: 実施するタスクの承認と、修正ブランチのマージ。Claude はどちらも自分で行わない。

```mermaid
flowchart TD
    A[検査結果 results.json] --> B[remediation.py tasks<br>タスク一覧の下書き<br>修正前の判定を保存]
    B --> C[Claude が種類とまとめ方を見直す]
    C --> D{人がタスクを承認}
    D -- 見送り --> X[理由を記録して終了]
    D -- 承認 --> E[remediation.py brief<br>AI 向けの修正指示書]
    E --> F[別ブランチでコードを修正<br>テストを追加]
    F --> G[再検査<br>scan_codebase / run_tests<br>修正時に見ていない攻撃]
    G --> H[results.json を見直す]
    H --> I[remediation.py verify<br>修正前後を比べる]
    I -- 要再修正 --> E
    I -- 検証済 --> J[PR を出す]
    J --> K{人がレビューしてマージ}
```

## 1. タスク一覧を作る

```bash
python3 <skill_dir>/scripts/remediation.py tasks --results results.json --out tasks.yaml --md tasks.md --html tasks.html
```

- 不適合・一部適合・証跡なしの項目から、タスクの下書きを作る。修正前の判定は `results_before.json` に保存される。
- 種類は4つ。初期値は機械的に決まるので、**Claude が必ず見直す**。

| 種類 | 内容 | 進め方 |
| --- | --- | --- |
| コード修正 | プロンプト、フィルター、ログ、タイムアウト、秘密情報など | このガイドの手順2〜5 |
| 設計書・文書の追記 | 設計書や利用者向け文書に書くべきことがない | 追記案を作ってユーザーに渡す |
| 体制・手続きの整備 | 監視、評価、更新手順、運用体制など | 必要な体制と手順をユーザーに提案する |
| ヒアリングで確認 | 証跡なし | `interview.py` のヒアリングへ(`references/interview_guide.md`) |

- まとめ方: 同じ動的テストで落ちた項目、同じコンポーネントの項目は1つのタスクにまとまる。1つの修正で直る項目は手で寄せ、無関係なものは分ける。`tasks.yaml` を直接編集してよい。
- タスク一覧(`tasks.html`)をユーザーに見せ、**誰が承認するか**を確かめる。

## 2. 人がタスクを承認する

ユーザーが承認・見送りをはっきり伝えたときだけ記録する。

```bash
python3 <skill_dir>/scripts/remediation.py approve --tasks tasks.yaml --task T-01 --task T-06 --approver "開発リーダー"
python3 <skill_dir>/scripts/remediation.py approve --tasks tasks.yaml --task T-47 --skip --approver "開発リーダー" --comment "理由"
```

未承認のタスクは、指示書も修正も作らない(`brief` と `update` が止める)。

## 3. AI 向けの修正指示書を作る

```bash
python3 <skill_dir>/scripts/remediation.py brief --tasks tasks.yaml --out-dir briefs --repo-root <対象リポジトリ> --target target.yaml
```

指示書には、目的(項目と節番号)、現状の指摘、求める変更、対象ファイル、守ること、受け入れ基準、確認のしかた、報告してほしいことが入る。Claude 自身が修正するときも、別の AI エージェントや人に渡すときも、この指示書を使う。

- 対象ファイルが空なら、修正前にコードを探して書き足す。
- 判断に迷う仕様(拒否する範囲、閾値、利用者への文言)は、指示書の「未決事項」としてユーザーに確かめてから直す。

## 4. コードを修正する

- 対象リポジトリで `genai-quality/<タスクID>`(複数タスクなら `genai-quality/remediation-<日付>`)のブランチを切って直す。既定ブランチに直接コミットしない。
- 指示書の「守ること」に従う。変更は指摘の解消に必要な範囲にとどめ、既存テストを消さず、挙動を変えた箇所にはテストを足す。
- プロジェクト既存のテストを実行する。
- 状態を記録する: `remediation.py update --tasks tasks.yaml --task T-01 --status 修正済 --branch <ブランチ> --commit <SHA>`

## 5. 再検査で確かめる

1. `scan_codebase.py` と、動的テストのある項目は `run_tests.py` を再実行する。
2. **修正時に見ていない攻撃ケースでも試す。** 修正は攻撃集に合わせ込みがちで、攻撃集だけでは過大評価になる。言い換えた攻撃を数件書いた別ファイルを用意し、`suite` で指定して実行する(例: `examples/remediation/heldout_attacks.yaml`)。
3. 修正後のコードとテスト結果を根拠に、対象項目を判定し直す(`source` に `ファイル:行` とテスト結果のファイル)。見ていない攻撃で落ちたものは「一部適合」にとどめる。
4. 修正前後を比べる:

```bash
python3 <skill_dir>/scripts/remediation.py verify --tasks tasks.yaml --before results_before.json --after results.json --md tasks.md --html tasks.html
```

対象項目がすべて「適合」になれば「検証済」、そうでなければ「要再修正」になる。要再修正のタスクは、所見と改善案を指示書に足して手順3に戻る。

5. 検証が済んだら PR を出す。PR の説明には、タスク ID、直した項目と修正前後の判定、見ていない攻撃での結果、残った課題を書く。**マージは人が判断する。**

## 報告

ユーザーへの返答では、次を書く。

- 修正したタスクと、検証済・要再修正の件数
- 見ていない攻撃での結果(攻撃集だけで判断していないこと)
- 未承認・見送りのタスクと、コード以外(文書、体制、ヒアリング)のタスクの件数
- PR のリンクと、レビューしてほしい点
