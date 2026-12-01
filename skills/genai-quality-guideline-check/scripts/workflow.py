#!/usr/bin/env python3
"""検査の進捗をワークフローとして管理する。

検査対象のリポジトリに作業フォルダ(既定は .genai-quality/)を置き、そこにある成果物から
各工程の進み具合を判定する。中断しても、status を見れば次にやることがわかる。

作業フォルダの中身:
  workflow.yaml       検査の基本情報、飛ばした工程、作業ログ
  profile.yaml        前提(構成フラグ)
  results.json        判定 JSON
  plan.md             ヒアリング計画
  supplement.yaml     補足資料(ヒアリング回答と推定仕様。次回以降も使い回す)
  review_sheet.html   人がレビューするためのシート
  report.html         検査レポート

使い方:
  python3 scripts/workflow.py init --dir .genai-quality --system "社内規程QAボット" --mode code
  python3 scripts/workflow.py status --dir .genai-quality [--md .genai-quality/progress.md]
  python3 scripts/workflow.py skip --dir .genai-quality --step interview --reason "担当者不在のため次回"
  python3 scripts/workflow.py log --dir .genai-quality --message "運用責任者へのヒアリング完了"
"""
import argparse
import datetime
import json
import pathlib
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from interview import check_results, entry_state, load_bank, load_supplement  # noqa: E402

STEPS = [
    ("setup", "前提を確認する(構成と資料)"),
    ("select", "検査項目を選ぶ"),
    ("judge", "資料・コードで一次判定する"),
    ("interview", "不足情報をヒアリングする"),
    ("review", "補足資料を人がレビューする"),
    ("rejudge", "承認された補足資料で再判定する"),
    ("report", "レポートを作る"),
]
REMEDIATION = [
    ("tasks", "改善タスクの一覧を作る"),
    ("approve", "実施するタスクを人が承認する"),
    ("brief", "AI 向けの修正指示書を作る"),
    ("fix", "コードを修正する(別ブランチ)"),
    ("verify", "再検査で改善を確かめる"),
]
MODES = ["doc", "code", "doc+code"]


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def wf_path(d):
    return pathlib.Path(d) / "workflow.yaml"


def load_wf(d):
    p = wf_path(d)
    if not p.exists():
        sys.exit(f"{p} がありません。先に init を実行してください")
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def save_wf(d, wf):
    wf_path(d).write_text(yaml.safe_dump(wf, allow_unicode=True, sort_keys=False), encoding="utf-8")


def mtime(p):
    return p.stat().st_mtime if p.exists() else 0


def evaluate(d, max_age_days=365):
    """成果物から各工程の状態(done / doing / todo / skipped)と詳細を求める。"""
    d = pathlib.Path(d)
    wf = load_wf(d)
    skipped = wf.get("skipped", {}) or {}
    f = {k: d / v for k, v in {"profile": "profile.yaml", "results": "results.json", "sup": "supplement.yaml",
                                "report": "report.html"}.items()}
    st = {}

    st["setup"] = ("done", "profile.yaml あり") if f["profile"].exists() else ("doing", "構成フラグと資料の一覧を profile.yaml に書く")
    data = json.loads(f["results"].read_text(encoding="utf-8")) if f["results"].exists() else None
    st["select"] = ("done", f"{len(data['results'])} 項目") if data else ("todo", "select_items.py で results.json を作る")

    if data:
        res = data["results"]
        judged = sum(1 for r in res if r.get("judgement"))
        nf = sum(1 for r in res if r.get("judgement") == "証跡なし")
        st["judge"] = (("done" if judged == len(res) else "doing"), f"{judged}/{len(res)} 項目を判定、証跡なし {nf} 件")
    else:
        st["judge"] = ("todo", "")

    sup = load_supplement(f["sup"])
    _, questions, _ = load_bank()
    if data and st["judge"][0] == "done":
        targets = {r["id"] for r in data["results"] if r["judgement"] == "証跡なし"}
        need = [q for q, v in questions.items() if set(v["items"]) & targets]
        answered = [q for q in need if q in sup["answers"]
                    and entry_state(sup["answers"][q], max_age_days) in ("未レビュー", "承認")]
        remaining = [q for q in need if q not in answered]
        if not need:
            st["interview"] = ("done", "聞くべき質問なし")
        else:
            st["interview"] = (("done" if not remaining else "doing"),
                               f"{len(answered)}/{len(need)} 問に回答" + (f"、残り {', '.join(remaining[:6])}{' ほか' if len(remaining) > 6 else ''}" if remaining else ""))
    else:
        st["interview"] = ("todo", "")

    entries = list(sup["answers"].items()) + list(sup["inferred_spec"].items())
    if entries:
        states = {k: entry_state(v, max_age_days) for k, v in entries}
        wait = [k for k, s in states.items() if s in ("未レビュー", "承認(要再確認)")]
        back = [k for k, s in states.items() if s == "差し戻し"]
        ok = [k for k, s in states.items() if s == "承認"]
        detail = f"承認 {len(ok)}、レビュー待ち {len(wait)}、差し戻し {len(back)}"
        if back:
            detail += f"(差し戻し {', '.join(back)} は再ヒアリング)"
        st["review"] = (("done" if not wait and not back else "doing"), detail)
    else:
        st["review"] = ("todo", "補足資料がまだない")

    if data and entries:
        errors = check_results(data["results"], sup)
        last_sup = mtime(f["sup"])
        if errors:
            st["rejudge"] = ("doing", f"補足資料の扱いに {len(errors)} 件の不備: {errors[0]}")
        elif mtime(f["results"]) < last_sup:
            st["rejudge"] = ("doing", "補足資料の更新後に results.json を見直していない")
        else:
            st["rejudge"] = ("done", "補足資料の承認状況を反映済み")
    else:
        st["rejudge"] = ("todo", "")

    if f["report"].exists() and data:
        fresh = mtime(f["report"]) >= mtime(f["results"])
        st["report"] = (("done", "report.html") if fresh else ("doing", "results.json の更新後にレポートを作り直していない"))
    else:
        st["report"] = ("todo", "")

    tf = d / "tasks.yaml"
    if tf.exists():
        td = yaml.safe_load(tf.read_text(encoding="utf-8")) or {}
        tasks = td.get("tasks", [])
        code = [x for x in tasks if x["type"] == "code"]
        st["tasks"] = ("done", f"{len(tasks)} 件(コード修正 {len(code)} 件)")
        undecided = [x["id"] for x in code if x["approval"]["status"] == "未承認"]
        approved = [x for x in code if x["approval"]["status"] == "承認"]
        st["approve"] = (("done" if not undecided else "doing"),
                         f"承認 {len(approved)}、見送り {sum(1 for x in code if x['approval']['status'] == '見送り')}、未決 {len(undecided)}")
        nob = [x["id"] for x in approved if not x.get("brief")]
        st["brief"] = (("done" if approved and not nob else ("doing" if approved else "todo")),
                       f"{len(approved) - len(nob)}/{len(approved)} 件" if approved else "承認されたタスクがない")
        fixed = [x for x in approved if x["status"] in ("修正済", "検証済", "要再修正")]
        st["fix"] = (("done" if approved and len(fixed) == len(approved) else ("doing" if approved else "todo")),
                     f"{len(fixed)}/{len(approved)} 件を修正" if approved else "")
        ver = [x for x in approved if x["status"] == "検証済"]
        redo = [x["id"] for x in approved if x["status"] == "要再修正"]
        pending = [x for x in approved if x["status"] == "修正済"]
        st["verify"] = (("done" if fixed and not pending and not redo else ("doing" if fixed else "todo")),
                        f"検証済 {len(ver)}、要再修正 {len(redo)}" + (f"({', '.join(redo)})" if redo else "") + (f"、未検証 {len(pending)}" if pending else ""))
    for k, reason in skipped.items():
        if k in st and st[k][0] != "done":
            st[k] = ("skipped", reason)
    return wf, st


NEXT = {
    "setup": "前提を確認し、profile.yaml を書く(SKILL.md の手順1)",
    "select": "select_items.py --profile profile.yaml --out results.json",
    "judge": "資料・コードを読んで results.json の各項目を判定する(手順3、3b)",
    "interview": "interview.py plan で質問を選び、ユーザーにヒアリングして interview.py record で記録する(手順3d)",
    "review": "interview.py sheet でレビューシートを作り、人に承認・差し戻しをしてもらう",
    "rejudge": "承認された回答を根拠に results.json を見直す(未レビューの回答だけでは適合にしない)",
    "report": "render_report.py --supplement supplement.yaml --html report.html",
    "tasks": "remediation.py tasks --results results.json --out tasks.yaml --md tasks.md で改善タスクを作り、種類とまとめ方を見直す",
    "approve": "タスク一覧を人に見せ、実施するタスクの承認・見送りを決めてもらう(Claude は自分で承認しない)",
    "brief": "remediation.py brief で承認済みタスクの修正指示書を作る",
    "fix": "指示書に沿って別ブランチでコードを直し、remediation.py update で記録する",
    "verify": "修正後に再検査(scan_codebase、run_tests、修正時に見ていない攻撃)をして results.json を見直し、remediation.py verify で確かめる",
}
MARK = {"done": "✓", "doing": "✱", "todo": "○", "skipped": "－"}


def cmd_init(a):
    d = pathlib.Path(a.dir)
    d.mkdir(parents=True, exist_ok=True)
    if wf_path(d).exists() and not a.force:
        wf = load_wf(d)
        wf.setdefault("runs", []).append({"started_at": now(), "mode": a.mode})
        wf["skipped"] = {}
        wf.setdefault("log", []).append({"at": now(), "message": f"新しい検査を開始(モード {a.mode})。補足資料は引き継ぐ"})
        save_wf(d, wf)
        print(f"既存の作業フォルダを使います。補足資料 {d / 'supplement.yaml'} は引き継ぎます")
        return
    wf = {"system": a.system, "mode": a.mode, "created_at": now(), "runs": [{"started_at": now(), "mode": a.mode}],
          "skipped": {}, "log": [{"at": now(), "message": "作業フォルダを作成"}]}
    save_wf(d, wf)
    print(f"{wf_path(d)} を作りました")


def render_status(d, wf, st):
    lines = [f"検査の進捗: {wf.get('system', '')}(モード {wf.get('mode', '')})", ""]
    steps = list(STEPS)
    for i, (k, name) in enumerate(STEPS, 1):
        s, detail = st[k]
        lines.append(f"{MARK[s]} {i}. {name}" + (f" — {detail}" if detail else ""))
    if "tasks" in st:
        lines.append("")
        lines.append("改善フェーズ")
        for i, (k, name) in enumerate(REMEDIATION, len(STEPS) + 1):
            s, detail = st[k]
            lines.append(f"{MARK[s]} {i}. {name}" + (f" — {detail}" if detail else ""))
        steps += REMEDIATION
    else:
        lines.append(f"○ {len(STEPS) + 1}〜{len(STEPS) + len(REMEDIATION)}. 改善フェーズ(任意: タスク一覧 → 承認 → 指示書 → 修正 → 再検査)")
    nxt = next((k for k, _ in steps if st[k][0] in ("doing", "todo")), None)
    lines.append("")
    if nxt:
        lines.append(f"次にやること: {NEXT[nxt]}")
    elif "tasks" not in st:
        lines.append("検査の工程は終わりました。改善に進む場合: " + NEXT["tasks"])
    else:
        lines.append("すべての工程が終わりました。")
    return "\n".join(lines), nxt


def cmd_status(a):
    wf, st = evaluate(a.dir, a.max_age_days)
    text, nxt = render_status(a.dir, wf, st)
    print(text)
    if a.md:
        log = wf.get("log", [])[-10:]
        md = ["# 検査の進捗\n", "```", text, "```", "\n## 作業ログ(直近10件)\n"] + [f"- {x['at']} {x['message']}" for x in log]
        pathlib.Path(a.md).write_text("\n".join(md) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps({k: {"state": v[0], "detail": v[1]} for k, v in st.items()} | {"next": nxt}, ensure_ascii=False))


def cmd_skip(a):
    if a.step not in dict(STEPS + REMEDIATION):
        sys.exit(f"--step は {', '.join(k for k, _ in STEPS)} のいずれか")
    wf = load_wf(a.dir)
    wf.setdefault("skipped", {})[a.step] = a.reason
    wf.setdefault("log", []).append({"at": now(), "message": f"{dict(STEPS + REMEDIATION)[a.step]} を飛ばした: {a.reason}"})
    save_wf(a.dir, wf)
    print("記録しました")


def cmd_log(a):
    wf = load_wf(a.dir)
    wf.setdefault("log", []).append({"at": now(), "message": a.message})
    save_wf(a.dir, wf)
    print("記録しました")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--dir", default=".genai-quality")
    p.add_argument("--system", default="")
    p.add_argument("--mode", choices=MODES, default="doc")
    p.add_argument("--force", action="store_true", help="既存の workflow.yaml を作り直す(補足資料は消さない)")
    p = sub.add_parser("status")
    p.add_argument("--dir", default=".genai-quality")
    p.add_argument("--md")
    p.add_argument("--json", action="store_true")
    p.add_argument("--max-age-days", type=int, default=365)
    p = sub.add_parser("skip")
    p.add_argument("--dir", default=".genai-quality")
    p.add_argument("--step", required=True)
    p.add_argument("--reason", required=True)
    p = sub.add_parser("log")
    p.add_argument("--dir", default=".genai-quality")
    p.add_argument("--message", required=True)
    a = ap.parse_args()
    {"init": cmd_init, "status": cmd_status, "skip": cmd_skip, "log": cmd_log}[a.cmd](a)


if __name__ == "__main__":
    main()
