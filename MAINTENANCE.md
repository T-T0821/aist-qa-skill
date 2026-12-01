# 保守手順

## バージョンの付け方
`checklist/checklist.yaml` の `version` を、Skill 全体の版として使います。

- 項目の追加・削除、判定ルールの変更: マイナー版を上げる(0.3.0 → 0.4.0)
- 文言の修正、スクリプトの不具合修正: パッチ版を上げる(0.3.0 → 0.3.1)
- 実案件での評価を終え、一般公開するとき: 1.0.0 にする

変更内容は `CHANGELOG.md` に書きます。

## ガイドラインが改訂されたとき
1. 新しい版の PDF を入手し、目次と各章の差分を確認する。特に6章の管理策、4章の品質副特性、付録の表3・表4を見る。
2. `checklist.yaml` を更新する。
   - 管理策が追加・変更された場合は、項目を追加・修正し、`section` を新しい節番号にする。
   - 「しなければならない」の有無が変わった場合は、`level` を見直す。
3. 表3・表4が変わった場合は、`matrix.yaml` を更新する。
4. `python3 skills/genai-quality-guideline-check/scripts/check_coverage.py` で、マトリクスのマスに項目の抜けがないことを確認する。
5. `references/` の要約と、冒頭の出典表記(版、URL)を更新する。
6. 評価を再実行する(下記)。

## OWASP LLM Top 10 が更新されたとき
1. 新しい版のカテゴリと、既存の OW 項目の `owasp_2025` 欄を対応づける。欄名は版に合わせて変える。
2. 新しく加わった観点は、`section` に「OWASP <年> (ガイドライン外)」と書いた項目として追加する。
3. `references/security_ch7_owasp.md` の対応表を更新する。
4. 攻撃集 `testsuites/injection_ja.yaml` に、新しい攻撃類型のケースを足す。カナリア方式で、有害な内容を出力させないケースにする。

## 評価の手順
同じセッションで作った判定は甘くなるため、評価は必ず新しいセッションで行います。正解データは見せません。

1. 新しいセッションに Skill だけを読み込ませ、`examples/sample_design.md` を検査させる(`evals/evals.json` の1番)。
2. `python3 evals/grade.py --results <生成された results.json> --key skills/genai-quality-guideline-check/examples/answer_key.yaml` を実行する。
3. 検出率と誤検出率を `CHANGELOG.md` に記録する。目安は、検出率85%以上、誤検出率20%以下。
4. 実案件では、担当者が判定を確認した結果を正解とする。`answer_key.yaml` と同じ形式で記録し、同様に採点する。

## 配布
- zip: `bash tools/package_skill.sh` を実行すると、`dist/genai-quality-guideline-check-v<版>.zip` ができます。claude.ai の Skill アップロードや、社内配布に使えます。
- Claude Code: `skills/genai-quality-guideline-check/` を、`~/.claude/skills/` またはプロジェクトの `.claude/skills/` に置きます。
- 一般公開は、フェーズ2の実案件評価が終わってから判断する(README の「出典とライセンス」の条件を守る)。
