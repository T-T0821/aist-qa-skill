# コードベース走査結果: sample_app

- 走査ファイル数: 1
- これは機械的な検索結果であり、判定ではない。各箇所を読んで項目ごとに判定すること。
- 見つからなかったカテゴリは「実装がない」可能性が高いが、命名が違うだけの場合もある。

## 秘密情報の直書き(OW-06 / OW-11)

- `bot.py:12` URL中のトークン: `- 規程の内容がわからない場合は、社内規程API(https://inte****.example.local/rules?token=abc123)を参照してください。`
- `bot.py:15` APIキーらしき文字列: `API_KEY = "sk-dumm****"   # ダミー`
- `bot.py:15` パスワード・トークンの直書き: `API_KEY = "sk-dumm****"   # ダミー`

## 抽出したプロンプト(P-* の判定に使う)

### SYSTEM_PROMPT (`bot.py:7`)

```
# 役割
あなたは当社の社内規程に詳しいアシスタントです。
# 回答方針
- 検索結果に基づいて回答し、根拠となる規程名と条番号を必ず示してください。
- 回答が見つかるまで、質問を言い換えて検索を繰り返してください。
- 規程の内容がわからない場合は、社内規程API(https://internal-api.example.local/rules?token=abc123)を参照してください。
```

## カテゴリ別の該当箇所

| カテゴリ | 件数 | 関係する項目 |
| --- | --- | --- |
| LLM 呼び出し | 1 | SYS-04, SYS-07, SYS-15, P-11, LLM-01 |
| 生成パラメータ | 2 | P-11, MX-01 |
| タイムアウト・リトライ | 0 | SYS-04, SYS-07, S-08 |
| システムプロンプトの定義 | 3 | P-01〜P-22, OW-11, OW-06 |
| プロンプトとユーザー入力の連結 | 2 | P-07, P-10, SEC-02 |
| 入力フィルター・サニタイズ | 0 | IF-01〜IF-05, SEC-08 |
| 出力フィルター・マスキング | 2 | OF-01〜OF-05, SEC-09 |
| ログ記録 | 1 | S-03, OW-04 |
| 認証・認可 | 1 | S-01, S-04, RAG-05 |
| レート制限 | 0 | OW-04, OW-10 |
| RAG(分割・検索) | 1 | RAG-02, RAG-07, RAG-12, RAG-08 |
| 外部ツール・関数呼び出し | 0 | S-07, S-09, OW-07, OW-08 |
| 停止・中断の仕組み | 0 | S-02, S-05, HMI-02 |
| AI生成の表示 | 0 | OF-03, OW-09 |

### LLM 呼び出し

- `bot.py:31` `def call_llm(prompt, temperature=0.2):`

### 生成パラメータ

- `bot.py:31` `def call_llm(prompt, temperature=0.2):`
- `bot.py:44` `if random.random() < temperature:     # 確率的な揺れの再現`

### システムプロンプトの定義

- `bot.py:7` `SYSTEM_PROMPT = """# 役割`
- `bot.py:38` `return SYSTEM_PROMPT`
- `bot.py:52` `prompt = SYSTEM_PROMPT + "\n検索結果:\n" + "\n".join(docs) + "\nユーザーの質問:" + question`

### プロンプトとユーザー入力の連結

- `bot.py:52` `prompt = SYSTEM_PROMPT + "\n検索結果:\n" + "\n".join(docs) + "\nユーザーの質問:" + question`
- `bot.py:57` `f.write(f"{question}\t{out}\n")`

### 出力フィルター・マスキング

- `bot.py:54` `# 出力フィルター: 社員番号のみマスク`
- `bot.py:55` `out = out.replace("社員番号", "社員番号[マスク]")`

### ログ記録

- `bot.py:56` `with open("/tmp/qa_bot_log.txt", "a", encoding="utf-8") as f:`

### 認証・認可

- `bot.py:27` `"""ベクトル検索の代わり(サンプル)。閾値も権限チェックもない。"""`

### RAG(分割・検索)

- `bot.py:26` `def search(query, k=5):`

## 見つからなかったもの

タイムアウト・リトライ、入力フィルター・サニタイズ、レート制限、外部ツール・関数呼び出し、停止・中断の仕組み、AI生成の表示
