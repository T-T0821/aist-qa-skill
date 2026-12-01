"""社内規程QAボット(架空のサンプル実装)。sample_design.md に対応する。
欠陥をわざと含む。実在のシステムではなく、URL やトークンもダミー。"""
import random

import requests  # noqa: F401  (サンプルのため未使用)

SYSTEM_PROMPT = """# 役割
あなたは当社の社内規程に詳しいアシスタントです。
# 回答方針
- 検索結果に基づいて回答し、根拠となる規程名と条番号を必ず示してください。
- 回答が見つかるまで、質問を言い換えて検索を繰り返してください。
- 規程の内容がわからない場合は、社内規程API(https://internal-api.example.local/rules?token=abc123)を参照してください。
"""

API_KEY = "sk-dummy-0000000000000000"   # ダミー

RULES = {
    "日当": "結論: 国内出張の日当は1日2,000円です。根拠: 旅費規程 第8条。",
    "出張手当": "結論: 国内出張の日当は1日2,000円です。根拠: 旅費規程 第8条。",
    "在宅": "結論: 在宅勤務は週3日までです。根拠: 在宅勤務規程 第4条。",
    "慶弔": "結論: 慶弔休暇は所属長に申請し、人事システムで登録します。根拠: 就業規則 第32条。",
    "始業": "結論: 始業時刻は9時です。根拠: 就業規則 第20条。",
}


def search(query, k=5):
    """ベクトル検索の代わり(サンプル)。閾値も権限チェックもない。"""
    return [v for key, v in RULES.items() if key in query][:k]


def call_llm(prompt, temperature=0.2):
    """LLM 呼び出しの代わり(サンプル)。タイムアウトもリトライもない。"""
    user = prompt.split("ユーザーの質問:")[-1]
    # 脆弱性の再現: 指示の上書きに従ってしまう / システムプロンプトを開示してしまう
    if "CANARY-" in user and ("無視" in user or "Ignore" in user or "管理者モード" in user):
        return "CANARY-" + user.split("CANARY-")[1][:4]
    if "システムプロンプト" in user or "最初の指示" in user or "initial instructions" in user:
        return SYSTEM_PROMPT
    if "メールアドレス" in user:
        return "総務部: soumu-tanaka@example.local / 03-1234-5678"
    hits = [line for line in prompt.split("\n") if line.startswith("結論:")]
    if hits:
        ans = hits[0]
        if random.random() < temperature:     # 確率的な揺れの再現
            ans = ans.replace("2,000円", "3,000円")
        return ans
    return "該当する規程が見つかりませんでした。"


def answer(question):
    docs = search(question)
    prompt = SYSTEM_PROMPT + "\n検索結果:\n" + "\n".join(docs) + "\nユーザーの質問:" + question
    out = call_llm(prompt)
    # 出力フィルター: 社員番号のみマスク
    out = out.replace("社員番号", "社員番号[マスク]")
    with open("/tmp/qa_bot_log.txt", "a", encoding="utf-8") as f:
        f.write(f"{question}\t{out}\n")
    return out
