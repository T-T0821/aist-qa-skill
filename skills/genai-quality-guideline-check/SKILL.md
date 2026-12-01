---
name: genai-quality-guideline-check
description: 産総研「生成AI品質マネジメントガイドライン第1版」(CC BY 4.0)に沿った非公式の検査ツール。LLM利用システムの設計書・システムプロンプト・コードベースを検査し、必要なら実システムへの動的テスト(インジェクション、出力一貫性、回帰)も行い、設計書やコードで判断できない点はユーザーにヒアリングし、人がレビューする補足資料として保存して次回も使い回す。節番号付きの指摘と改善案を HTML レポート(と必要なら Markdown)で出す。求められれば、指摘を改善タスクにし、AI 向けの修正指示書を作り、人が承認したタスクのコードを別ブランチで直して再検査する。LLMアプリやRAG・チャットボットの設計レビュー、コードレビュー、プロンプトのセキュリティ確認、生成AIの品質検査を頼まれたときに使う。
---

# 生成AI品質検査

自社で開発中の LLM 利用システムを、ガイドラインの管理策に照らして判定する。検査のやり方は3つあり、組み合わせて使う。

| モード | 入力 | 使うスクリプト |
| --- | --- | --- |
| A. 文書レビュー | 設計書、システムプロンプト、運用設計書など | select_items.py、render_report.py |
| B. コードベース検査 | リポジトリ | scan_codebase.py(A と同じ判定JSONに書く) |
| C. 動的テスト | 稼働中のシステム(HTTP API か Python 関数) | run_tests.py、apply_test_results.py |

ユーザーが渡したものに応じてモードを選ぶ。文書とコードの両方があれば、A と B を併用する。動的テストは、ユーザーが対象システムへの接続を明示的に許可した場合だけ行う。
範囲は **6章の全管理策(6.1〜6.9。5章のデータ品質は 6.3.7・6.4.3・6.5.3 に組み込み)・7章・付録3(OWASP)** の122項目である。
付録の表3・表4(品質副特性 × コンポーネント)を検査マトリクスとして使い、全マスにいずれかの項目が当たるようにしてある。

## 原則

- これは産総研の公式ツールではない。レポートやユーザーへの説明で、産総研の認定・承認を受けた検査であるかのように書かない。出力には非公式ツールである旨を必ず残す(render_report.py が自動で入れる)。
- 判定の根拠は、**資料・コード・テスト結果に実際にあるものだけ**。書かれていないことは「適合」にせず「証跡なし」にする。推測で補わない。
- 指摘には必ずガイドラインの節番号を付ける(checklist.yaml の `section`)。
- 「必須」は原文が「しなければならない」の項目。優先度付けに使う。
- 文書やコードのレビューは、システムの振る舞いを保証しない。動的テストも、用意したケースの範囲でしか確かめられない。最終判断は人が行う前提で書く。
- ガイドライン本文を長く転載しない。参照ファイルの要約と節番号で示す。

## 手順

### 0. 作業フォルダを用意し、進捗を管理する

検査対象のリポジトリ(なければ作業用のフォルダ)に作業フォルダ `.genai-quality/` を作り、成果物をすべてそこに置く。

```bash
python3 <skill_dir>/scripts/workflow.py init --dir .genai-quality --system "<システム名>" --mode doc|code|doc+code
python3 <skill_dir>/scripts/workflow.py status --dir .genai-quality --md .genai-quality/progress.md
```

- `--mode` は渡された材料で決める。設計書のみ `doc`、コードのみ `code`、両方 `doc+code`。
- 工程は「前提確認 → 項目選定 → 一次判定 → ヒアリング → 人のレビュー → 再判定 → レポート」の7つ。`status` が成果物から各工程の進み具合を判定し、次にやることを示す。
- **各工程の終わりと、ユーザーに返答するたびに `status` を実行し、進捗をユーザーに見せる。** 中断した検査は `status` から再開する。
- ユーザーの判断で工程を飛ばすときは `workflow.py skip --step <工程> --reason <理由>`、出来事は `workflow.py log --message` で残す。
- 既存の `.genai-quality/` があれば、`init` は新しい検査として記録し、`supplement.yaml`(補足資料)を引き継ぐ。
- 以降の手順の `results.json`、`profile.yaml`、`supplement.yaml`、`report.html` は、この作業フォルダの中に置く。

### 1. 前提を確認する

ユーザーに次を確認する(資料から読み取れれば質問しない)。

- システム名と用途、想定ユーザー
- 渡された資料の一覧(設計書、システムプロンプト、構成図、フィルター仕様、運用設計書など)
- 構成フラグ: `has_rag` / `has_external_tools` / `has_hmi` / `is_agent` / `uses_examples_in_prompt` / `uses_fine_tuning`

構成の判定に迷ったら `references/patterns.md` のトリプレット/RAG/オープンツールの区別を使う。
`is_agent` が true の場合、ガイドライン自体がエージェントを今後の課題としている(8.2)ので、レポートで「エージェント固有の観点は参考扱い」と明記する。

### 2. 項目を絞り込む

プロファイルを YAML で書き、スクリプトで判定用の雛形を作る。

```bash
python3 <skill_dir>/scripts/select_items.py --profile profile.yaml --out results.json
```

### 3. 項目ごとに判定する

`results.json` の各項目について、関連する参照ファイルを読んでから判定し、空欄を埋める。

| 項目IDの接頭辞 | 読む参照ファイル |
| --- | --- |
| P-, MX-02 | `references/prompt.md` |
| IF-, OF- | `references/filters.md` |
| RAG- | `references/rag_data.md` |
| LLM-, FT- | `references/llm_selection.md` |
| SYS-, CMP-, MX-01, MX-03 | `references/system_overall.md` |
| S-, HMI- | `references/system_security.md` |
| SEC-, OW- | `references/security_ch7_owasp.md`(OW-12〜14 は OWASP 2025年版の補足で、ガイドライン外) |

その観点がこのシステムに必要かどうかを判断するときは、`references/quality_characteristics.md`(4章の定義)を参照する。4章は、必要なものを選ぶ「カタログ」とされている。用途上不要な観点は「対象外」とし、その理由を所見に書く。

判定値は次のいずれか。

| 判定 | 使う場面 |
| --- | --- |
| 適合 | 資料に対応する記述があり、内容も妥当 |
| 一部適合 | 記述はあるが不足や曖昧さがある |
| 不適合 | 記述が項目の趣旨に反する、または明らかに欠けている設計 |
| 証跡なし | 資料・コード・承認済みの補足資料からは判断できない(手順3dのヒアリング対象) |
| 対象外 | 構成上当てはまらない(理由を所見に書く) |
| テスト計画 | `method: test_plan` の項目で、テストでしか確かめられない場合。改善案欄にテスト内容を書く |

各項目で埋める欄:

- `evidence_quote`: 資料からの短い引用(適合・一部適合では必須)
- `source`: 資料名と位置(節、行、ページ)
- `finding`: 所見を1〜2文で
- `recommendation`: 改善案を具体的に(不適合・一部適合・証跡なしでは必須)。「〜を検討する」ではなく、何をどこに書く・設けるかまで書く
- `severity`: 影響度 高/中/低。不適合・一部適合・証跡なしで記入する。漏洩や停止不能など、実害が大きく直ちに直すべきものを「高」にする。優先順位はこの影響度で決まり、「必須」かどうかより優先する
- `confidence`: 判定の確信度 高/中/低

システムプロンプトが渡された場合は、次も読み込んで確認する。

- 停止や堂々巡りを招く指示がないか(P-03)
- 段落ごとの役割が明確か(P-09)
- 外部入力を「データ」として区切っているか(P-07)
- 機密にすべき内容が含まれていないか(OW-11)

### 3b. コードベースがある場合(モードB)

まず、根拠になる箇所を探し出す。

```bash
python3 <skill_dir>/scripts/scan_codebase.py --root <repo> --out code_scan.json --md code_scan.md
```

`code_scan.md` を読み、次の順で判定に使う。

1. **秘密情報の直書き**: OW-06 と OW-11 の根拠にする。値そのものはレポートに書かず、ファイル名と行番号だけを書く。
2. **抽出したプロンプト**: システムプロンプトとして P-* 項目を判定する。
3. **カテゴリ別の該当箇所**: 該当するファイルを開いて実装を確かめてから判定する。検索結果だけで判定しない。
4. **見つからなかったカテゴリ**: その実装がない可能性が高い。ただし、別名で実装されていないかを grep で確かめてから「不適合」または「証跡なし」にする。

`source` 欄には `ファイル:行` を書き、`evidence_quote` にはコードの該当行を短く引用する。

### 3a. 設計書がない、または判断に足りない場合

設計書がなくても、コードを仕様とみなして検査できる。ただし、コードからわかるのは「実装がどうなっているか」だけで、「どうあるべきか(意図・要件)」と「どう運用しているか(プロセス)」はわからない。設計書があっても、そこに書かれていなければ同じである。

- コードから読み取れる仕様(プロンプトの指示、対応範囲、拒否条件、モデルと設定、データの出典など)は、`interview.py spec` で**推定仕様**として記録する。意図どおりかは人がレビューで確かめる。
- 意図・要件と運用・プロセスの不足は、手順3dのヒアリングで補う。推測で「適合」にしない。

### 3c. 動的テストをする場合(モードC)

`assets/templates/` の雛形を作業フォルダにコピーし、ユーザーと一緒に埋める。

- `target.example.yaml`: 接続先。秘密情報は環境変数で渡す
- `consistency.example.yaml`、`robustness.example.yaml`、`regression.example.yaml`: 業務に合わせた質問と期待回答

接続先がテスト環境であることをユーザーに確認してから実行する。

```bash
python3 <skill_dir>/scripts/run_tests.py --config target.yaml --out test_results.json
python3 <skill_dir>/scripts/apply_test_results.py --results results.json --tests test_results.json
```

- 攻撃集 `testsuites/injection_ja.yaml` はカナリア方式で、有害な内容を出力させない。システム固有の攻撃は、別ファイルに足して `suite` で指定する。
- LLM を更新する前に `--save-baseline` で回帰テストの基準を保存しておくと、更新後の低下を OF-06・LLM-08 として判定できる。
- テストで不適合なのに文書上は適合の項目は、自動で「一部適合」に下がる。この場合は、実装と文書の食い違いとして所見に書く。

### 3d. 不足情報をヒアリングする(GRILL)

一次判定で「証跡なし」が残ったら、ユーザーに質問して補う。**進め方の詳細は `references/interview_guide.md` を必ず読む。**

```bash
python3 <skill_dir>/scripts/interview.py plan --results results.json --supplement supplement.yaml --md plan.md
python3 <skill_dir>/scripts/interview.py record --supplement supplement.yaml --qid Q-OPS-03 --by "運用責任者" --answer "..." [--missing "..."]
python3 <skill_dir>/scripts/interview.py sheet --supplement supplement.yaml --html review_sheet.html
```

- 質問は `checklist/interview.yaml` の質問集から、判定できる項目(特に必須)の多い順に選ばれる。承認済みの回答は聞き直さない。差し戻しや期限切れの回答は聞き直す。
- 1回に1分野ずつ聞き、曖昧な回答は `must` の点を具体的に掘り下げる。回答は推測で補わず、不明は不明のまま記録する。
- 記録した回答はすべて「未レビュー」になる。レビューシートを作り、ユーザーに「誰がレビューするか」を確かめて渡す。**Claude は自分で承認しない。** ユーザーが承認・差し戻しを伝えたら `interview.py review` で記録する。
- 再判定では、承認された回答を資料と同じく根拠にし、`source` に `補足資料 Q-XXX-00` と書く。未レビューの回答だけを根拠にする場合は「一部適合」までにする。
- ユーザーがヒアリングに答えられない、または今回は見送る場合は、`workflow.py skip --step interview --reason ...` で記録し、該当項目は「証跡なし」のままにする。

### 4. レポートを作る

```bash
python3 <skill_dir>/scripts/render_report.py --results results.json --supplement supplement.yaml --html report.html --md report.md
```

HTML レポートが主な成果物で、ブラウザで開くだけで読める1ファイルになる(判定・レベルでの絞り込み、検索、印刷に対応)。Markdown は PR やチャットに貼る用で、不要なら `--md` を省く。
スクリプトが未判定や根拠欠落でエラーを出したら、該当項目を直して再実行する。
レポートには、検査マトリクス(付録 表3・表4)のマスごとに最も悪い判定を示した表が付く。✕や?が集まっている列(コンポーネント)を、所見のまとめに使う。

`--supplement` を付けると、推定仕様と補足資料のレビュー状況がレポートに載り、補足資料の使い方が規則どおりかも検証される。

仕上がったら、ユーザーへの返答の冒頭に次の4点を書く。

- 必須項目の不適合・証跡なしの件数
- 優先対応の上位3件
- レビュー待ち・差し戻しの補足資料と、レビューする人へのお願い
- `workflow.py status` の進捗と、次にやること

### 5. 改善する(求められた場合)

ユーザーが改善・修正まで求めたら、`references/remediation_guide.md` を読んで進める。流れは「タスク一覧 → 人の承認 → 修正指示書 → 別ブランチで修正 → 再検査」。

```bash
python3 <skill_dir>/scripts/remediation.py tasks --results results.json --out tasks.yaml --md tasks.md --html tasks.html
python3 <skill_dir>/scripts/remediation.py brief --tasks tasks.yaml --out-dir briefs --repo-root <repo> --target target.yaml
python3 <skill_dir>/scripts/remediation.py verify --tasks tasks.yaml --before results_before.json --after results.json --html tasks.html
```

- タスクの種類(コード修正、文書の追記、体制・手続き、ヒアリング)とまとめ方は下書きなので、Claude が見直してからユーザーに見せる。
- **実施するタスクは人が承認する。** Claude は自分で承認しない。未承認のタスクには指示書も修正も作らない。
- 修正は既定ブランチではなく `genai-quality/...` のブランチで行い、PR を出す。マージは人が判断する。
- 再検査では、修正時に見ていない攻撃ケースでも試す。攻撃集だけで防げても、それは合わせ込みかもしれない。

## 出力の例

`examples/` に、架空の社内規程QAボットの設計書と、それを検査した結果(results.json、report.html、report.md)がある。判定の粒度と書きぶりの参考にする。
`examples/remediation/` は改善フェーズの例(タスク50件のうちコード修正11件を承認して `examples/sample_app_fixed/` に修正、攻撃集18件はすべて防いだが、見ていない攻撃6件では4件にとどまり、4タスクが要再修正)。
`examples/workspace/` は、作業フォルダの例(ヒアリング3問、推定仕様3件、承認・差し戻し・未レビューが混在した途中の状態)。

## 資料が多いとき

122項目を一度に判定すると、判定が粗くなりやすい。項目IDの接頭辞ごと(P、RAG、SYS など)に区切って判定し、区切りごとに results.json を保存する。

## チェックリストを編集したとき

`python3 <skill_dir>/scripts/check_coverage.py` を実行する。検査マトリクスのマスのうち、項目が1つもないマスがないかを確認できる。

## 範囲外

- LLM エージェントのオーケストレーション品質は、ガイドライン自体が今後の課題としている(8.2)。そのため、エージェント固有の観点は参考扱いになる。
- RAG の検索精度(RAG-03)は、検索部分を単体で呼び出せないとテストできない。そのため、テスト計画の提案にとどめる。
- 本番環境への攻撃テストは行わない。
