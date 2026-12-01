#!/usr/bin/env python3
"""改善フェーズ: 検査結果からタスクリストを作り、AI 向けの指示書を書き、修正と再検査の結果を記録する。

人が承認したタスクだけを修正に進める。コードの修正は別ブランチで行い、マージは人が判断する。

サブコマンド:
  tasks    判定 JSON から改善タスクの一覧(tasks.yaml / tasks.md)を作る
  approve  タスクの実施承認・見送りを記録する(人の判断を記録するだけ。Claude が自分で承認しない)
  brief    承認されたコードタスクごとに、AI 向けの指示書(Markdown)を作る
  update   タスクの状態(修正中 / 修正済 / 見送り)と、ブランチ・コミットを記録する
  verify   修正前後の判定 JSON を比べ、タスクの検証結果を記録する
  status   タスクの進み具合を表示する

例:
  python3 scripts/remediation.py tasks --results results.json --out tasks.yaml --md tasks.md
  python3 scripts/remediation.py approve --tasks tasks.yaml --task T-01 --approver "開発リーダー"
  python3 scripts/remediation.py brief --tasks tasks.yaml --out-dir briefs --repo-root . --target target.yaml
  python3 scripts/remediation.py update --tasks tasks.yaml --task T-01 --status 修正済 --branch genai-quality/T-01 --commit abc123
  python3 scripts/remediation.py verify --tasks tasks.yaml --before results_before.json --after results.json
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
ACTIONABLE = ("不適合", "一部適合", "証跡なし")
RANK = {"不適合": 0, "証跡なし": 1, "一部適合": 2, "テスト計画": 3, "適合": 4, "対象外": 5, "": 1}
SEV = {"高": 0, "中": 1, "低": 2, "": 1}
TYPES = {
    "code": "コード修正",
    "doc": "設計書・文書の追記",
    "process": "体制・手続きの整備",
    "hearing": "ヒアリングで確認",
}
PROCESS_EVIDENCE = {"運用体制", "運用設計書", "監視設計", "障害設計", "予算管理", "LLM更新手順", "回帰テスト計画",
                    "テスト計画", "テスト結果", "評価計画", "評価結果", "レビュー記録", "データ管理手順", "データ管理記録",
                    "法務確認", "調達記録", "リスクアセスメント"}
COMPONENT_NAME = {"system_prompt": "システムプロンプト", "prompt_completion": "プロンプトの組み立て", "prompt_data": "プロンプト内のデータ",
                  "input_filter": "入力フィルター", "output_filter": "出力フィルター", "rag": "RAG", "llm": "LLM の呼び出し",
                  "hmi": "画面・HMI", "external_tools": "外部連携", "system": "システム"}
STATUSES = ["未着手", "指示書作成済", "修正中", "修正済", "検証済", "要再修正", "見送り"]
CODE_HINT_RE = re.compile(r"プロンプト|フィルター|タイムアウト|リトライ|ログ|トークン|API ?キー|秘密情報|直書き|マスク|サニタイズ|"
                          r"レート制限|入力の検査|出力の検査|実装|呼び出し|停止スイッチ")
TEST_FAIL_RE = re.compile(r"\[テスト結果\] 不適合: ([^:：]+)")
FILE_RE = re.compile(r"([\w./-]+\.(?:py|tsx|ts|jsx|json|js|go|java|rb|cs|kt|php|yaml|yml|toml|md|txt))\b(?::(\d+))?")


def today():
    return datetime.date.today().isoformat()


def load_yaml(p):
    return yaml.safe_load(pathlib.Path(p).read_text(encoding="utf-8"))


def save_tasks(p, data):
    data["updated_at"] = today()
    header = ("# 改善タスク一覧: 生成AI品質検査 Skill(非公式)が検査結果から作成。\n"
              "# approval が「承認」のタスクだけを修正に進める。承認は人が行う。\n")
    pathlib.Path(p).write_text(header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")


def checklist():
    return {i["id"]: i for i in load_yaml(SKILL_DIR / "checklist" / "checklist.yaml")["items"]}


def code_derivable():
    return set(load_yaml(SKILL_DIR / "checklist" / "interview.yaml")["code_derivable"])


def classify(r, item, code_ev, test_items):
    """タスクの種類を決める。Claude が後で見直す前提の、初期値。"""
    src = r.get("source", "")
    ev = set(item.get("evidence", []))
    if r["judgement"] == "証跡なし":
        return "hearing"
    if FILE_RE.search(src) and not re.search(r"\.md\b", src):
        return "code"
    if TEST_FAIL_RE.search(r.get("finding", "")):
        return "code"
    if ev & code_ev:
        return "code"
    if ev & PROCESS_EVIDENCE:
        return "process"
    if CODE_HINT_RE.search((r.get("finding") or "") + (r.get("recommendation") or "")):
        return "code"
    return "doc"


def comps(item):
    c = item.get("component")
    return c if isinstance(c, list) else [c]


def first_sentence(s, n=70):
    s = re.sub(r"\s*\[テスト結果\].*", "", s or "").strip() or (s or "")
    s = s.split("。")[0]
    return s if len(s) <= n else s[:n] + "…"


def question_of(iid):
    from interview import load_bank
    _, qs, _ = load_bank()
    for qid, q in qs.items():
        if iid in q["items"]:
            return qid, q
    return None, None


def cmd_tasks(a):
    data = json.loads(pathlib.Path(a.results).read_text(encoding="utf-8"))
    items = checklist()
    code_ev = code_derivable()
    test_items = set()
    for t in data.get("dynamic_tests", []):
        test_items |= set(t.get("items", []))
    rows = [r for r in data["results"] if r.get("judgement") in ACTIONABLE]
    groups = collections.OrderedDict()
    for r in sorted(rows, key=lambda r: (SEV.get(r.get("severity", ""), 1), RANK[r["judgement"]], r["id"])):
        it = items.get(r["id"], {})
        typ = classify(r, it, code_ev, test_items)
        comp = comps(it)[0] if it else "system"
        m = TEST_FAIL_RE.search(r.get("finding", ""))
        if typ == "code" and m:
            key = (typ, "test:" + m.group(1).strip())      # 同じ動的テストで落ちた項目はまとめて直す
        elif typ == "code" and comp != "system":
            key = (typ, comp)                               # コンポーネント単位でまとめる
        elif typ == "hearing":
            qid, _ = question_of(r["id"])
            key = (typ, qid or r["id"])                     # 同じ質問で確かめられる項目はまとめる
        else:
            key = (typ, r["id"])                            # system は範囲が広いので項目ごと
        groups.setdefault(key, []).append((r, it))
    tasks = []
    for n, ((typ, key), members) in enumerate(groups.items(), 1):
        rs = [m[0] for m in members]
        sev = min((r.get("severity", "") for r in rs), key=lambda s: SEV.get(s, 1)) or "中"
        files = sorted({m.group(0) for r in rs for m in FILE_RE.finditer(r.get("source", ""))
                        if not m.group(1).endswith(".md") and not m.group(1).startswith("test_results")})
        if typ == "code" and key in COMPONENT_NAME:
            title = f"{COMPONENT_NAME[key]}の改善({len(rs)}項目)"
        elif key.startswith("test:"):
            title = f"動的テストの不合格を解消: {key[5:]}({len(rs)}項目)"
        elif typ == "hearing" and key.startswith("Q-"):
            _, q = question_of(rs[0]["id"])
            title = f"ヒアリング {key}: {q['topic']}({len(rs)}項目)"
        else:
            title = first_sentence(rs[0].get("finding", ""))
        tasks.append({
            "id": f"T-{n:02d}",
            "title": title,
            "type": typ,
            "type_name": TYPES[typ],
            "priority": sev,
            "has_must": any(r["level"] == "必須" for r in rs),
            "items": [r["id"] for r in rs],
            "sections": sorted({r["section"] for r in rs}),
            "findings": [f"{r['id']}: {r.get('finding', '')}" for r in rs],
            "recommendations": [f"{r['id']}: {r.get('recommendation', '')}" for r in rs if r.get("recommendation")],
            "files": files,
            "tested_items": sorted(set(r["id"] for r in rs) & test_items),
            "acceptance": ([f"{r['id']} を再判定して「適合」になる根拠(コード・文書・テスト結果)がある" for r in rs]
                           if typ != "hearing" else [f"interview.py で {key} を聞き、回答が人のレビューで承認される"]),
            "approval": {"status": "未承認", "approver": "", "approved_at": "", "comment": ""},
            "status": "未着手",
            "brief": "",
            "result": {"branch": "", "commit": "", "note": "", "verified_at": "", "after": {}},
        })
    order = {"code": 0, "doc": 1, "process": 2, "hearing": 3}
    tasks.sort(key=lambda t: (SEV.get(t["priority"], 1), not t["has_must"], order[t["type"]], t["id"]))
    for n, t in enumerate(tasks, 1):
        t["id"] = f"T-{n:02d}"
    out = {"system": data["system"].get("name", ""), "source_results": str(a.results), "created_at": today(), "tasks": tasks}
    save_tasks(a.out, out)
    snap = pathlib.Path(a.out).parent / "results_before.json"
    if not snap.exists() and pathlib.Path(a.results).resolve() != snap.resolve():
        snap.write_text(pathlib.Path(a.results).read_text(encoding="utf-8"), encoding="utf-8")
        print(f"修正前の判定を {snap} に保存しました(verify で比べる)")
    print(f"{len(tasks)} 件のタスクを作りました: " + "、".join(f"{TYPES[k]} {v}" for k, v in collections.Counter(t['type'] for t in tasks).items()))
    if a.md:
        write_md(out, a.md)
    if a.html:
        write_html(out, a.html)


def write_md(data, path):
    md = [f"# 改善タスク一覧: {data.get('system', '')}\n",
          f"作成 {data.get('created_at', '')}、更新 {data.get('updated_at', '')}。「承認」のタスクだけを修正に進めます。\n",
          "| ID | 種類 | 優先度 | タスク | 対象項目 | 承認 | 状態 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for t in data["tasks"]:
        must = "(必須を含む)" if t["has_must"] else ""
        md.append(f"| {t['id']} | {t['type_name']} | {t['priority']}{must} | {t['title']} | {', '.join(t['items'])} | {t['approval']['status']} | {t['status']} |")
    md.append("\n## タスクの詳細\n")
    for t in data["tasks"]:
        md.append(f"### {t['id']} {t['title']}\n")
        md.append(f"- 種類: {t['type_name']} / 優先度: {t['priority']} / 節: {', '.join(t['sections'])}")
        if t["files"]:
            md.append(f"- 対象ファイル: {', '.join(t['files'])}")
        md += [f"- 指摘 {x}" for x in t["findings"]]
        md += [f"- 改善案 {x}" for x in t["recommendations"]]
        md.append("")
    pathlib.Path(path).write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Markdown -> {path}")


def write_html(data, path):
    import html as H
    e = lambda x: H.escape(str(x or ""))  # noqa: E731
    color = {"検証済": "#2b8a3e", "要再修正": "#d6336c", "見送り": "#9a9aa0", "修正済": "#3b5bdb", "修正中": "#3b5bdb"}
    rows = []
    for t in data["tasks"]:
        c = color.get(t["status"], "#e8890c")
        after = " / ".join(f"{k}: {v}" for k, v in (t["result"].get("after") or {}).items())
        detail = "".join(f"<li>{e(x)}</li>" for x in t["findings"] + t["recommendations"])
        rows.append(f"<tr data-type='{e(t['type'])}'><td><b>{e(t['id'])}</b></td><td>{e(t['type_name'])}</td>"
                    f"<td>{e(t['priority'])}{'・必須含む' if t['has_must'] else ''}</td>"
                    f"<td>{e(t['title'])}<details><summary>詳細</summary><ul>{detail}</ul>"
                    f"{'<p>修正後: ' + e(after) + '</p>' if after else ''}</details></td>"
                    f"<td>{e(', '.join(t['items']))}</td><td>{e(t['approval']['status'])}<br><small>{e(t['approval']['approver'])}</small></td>"
                    f"<td><span style='color:{c};font-weight:600'>{e(t['status'])}</span></td></tr>")
    css = ("body{font:14px/1.6 system-ui,'Hiragino Sans','Noto Sans JP',sans-serif;max-width:1150px;margin:0 auto;padding:28px 18px;color:#1d1d1f}"
           "table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #e3e3e6;padding:7px;text-align:left;vertical-align:top}"
           "th{color:#6b6b70;position:sticky;top:0;background:#fff}summary{cursor:pointer;color:#3b5bdb;font-size:12px}small{color:#6b6b70}"
           "td:nth-child(-n+3),td:nth-child(7){white-space:nowrap}.meta{color:#6b6b70;font-size:13px}select{font:inherit;padding:4px 8px;margin-bottom:10px}")
    js = ("document.getElementById('ft').addEventListener('input',function(e){document.querySelectorAll('tbody tr').forEach("
          "function(r){r.style.display=!e.target.value||r.dataset.type===e.target.value?'':'none'})})")
    opts = "".join(f"<option value='{k}'>{v}</option>" for k, v in TYPES.items())
    doc = (f"<!DOCTYPE html><html lang='ja'><head><meta charset='utf-8'><title>改善タスク一覧</title><style>{css}</style></head><body>"
           f"<h1>改善タスク一覧: {e(data.get('system'))}</h1><p class='meta'>作成 {e(data.get('created_at'))}、更新 {e(data.get('updated_at'))}。"
           "承認されたタスクだけを修正に進めます。生成AI品質検査 Skill(非公式ツール)が作成。</p>"
           f"<select id='ft'><option value=''>すべての種類</option>{opts}</select>"
           "<table><thead><tr><th>ID</th><th>種類</th><th>優先度</th><th>タスク</th><th>対象項目</th><th>承認</th><th>状態</th></tr></thead>"
           f"<tbody>{''.join(rows)}</tbody></table><script>{js}</script></body></html>")
    pathlib.Path(path).write_text(doc, encoding="utf-8")
    print(f"HTML -> {path}")


def find(data, tid):
    for t in data["tasks"]:
        if t["id"] == tid:
            return t
    sys.exit(f"タスクがありません: {tid}")


def cmd_approve(a):
    data = load_yaml(a.tasks)
    if not a.approver:
        sys.exit("--approver に承認した人を書いてください")
    status = "見送り" if a.skip else "承認"
    if status == "見送り" and not a.comment:
        sys.exit("見送りには --comment で理由を書いてください")
    ids = [t["id"] for t in data["tasks"] if a.all_type and t["type"] == a.all_type] if a.all_type else a.task
    for tid in ids:
        t = find(data, tid)
        t["approval"] = {"status": status, "approver": a.approver, "approved_at": today(), "comment": a.comment or ""}
        if status == "見送り":
            t["status"] = "見送り"
    save_tasks(a.tasks, data)
    print(f"{status}: {', '.join(ids)}({a.approver})")


GUIDE_REF = {"P": "prompt.md", "IF": "filters.md", "OF": "filters.md", "RAG": "rag_data.md", "LLM": "llm_selection.md",
             "FT": "llm_selection.md", "SYS": "system_overall.md", "CMP": "system_overall.md", "MX": "system_overall.md",
             "S": "system_security.md", "HMI": "system_security.md", "SEC": "security_ch7_owasp.md", "OW": "security_ch7_owasp.md"}


def brief_text(data, t, items, repo_root, target, skill_dir=SKILL_DIR):
    refs = sorted({GUIDE_REF.get(i.split("-")[0], "") for i in t["items"]} - {""})
    lines = [
        f"# 修正指示書 {t['id']}: {t['title']}",
        "",
        f"対象システム: {data.get('system', '')} / 作成日: {today()} / 生成AI品質検査 Skill(非公式)が作成",
        "",
        "## 目的",
        "",
        "生成AI品質検査で見つかった次の指摘を、コードの修正で解消する。指摘の根拠はガイドラインの節番号で示す。",
        "",
    ]
    for iid in t["items"]:
        it = items.get(iid, {})
        lines.append(f"- **{iid}**({it.get('section', '')}、{it.get('level', '')}) {it.get('check', '')}")
    lines += ["", "## 現状の指摘", ""] + [f"- {x}" for x in t["findings"]]
    lines += ["", "## 求める変更", ""] + [f"- {x}" for x in t["recommendations"]]
    lines += ["", "## 対象ファイル", ""]
    lines += [f"- `{f}`" for f in t["files"]] or ["- 指摘に位置がないため、まず該当箇所を探す(LLM 呼び出し、プロンプトの組み立て、入出力の処理)。"]
    lines += [
        "",
        "## 守ること",
        "",
        "- 変更は上の指摘の解消に必要な範囲にとどめる。関係のないリファクタリングや整形をしない。",
        "- 既存のテストを消したり、無効にしたりしない。挙動を変えた箇所にはテストを足す。",
        "- 秘密情報(API キー、トークン、内部 URL)をコードやプロンプトに書かない。環境変数や秘密情報の管理機構から読む。",
        "- システムプロンプトを変える場合は、外部入力を「データ」として区切り、指示と混ざらないようにする。",
        "- 判断に迷う仕様(閾値、拒否する範囲、利用者への文言)は、勝手に決めずに未決事項として報告する。",
        f"- 作業は新しいブランチ `genai-quality/{t['id']}` で行い、マージしない。",
        "",
        "## 受け入れ基準",
        "",
    ] + [f"- {x}" for x in t["acceptance"]]
    lines += ["", "## 確認のしかた", "", "```bash"]
    lines.append(f"python3 {skill_dir}/scripts/scan_codebase.py --root {repo_root} --out code_scan_after.json --md code_scan_after.md")
    if t["tested_items"] and target:
        lines.append(f"python3 {skill_dir}/scripts/run_tests.py --config {target} --out test_results_after.json")
    lines += ["# プロジェクト既存のテストも実行する", "```", ""]
    if t["tested_items"]:
        lines.append(f"動的テストで不適合だった項目({', '.join(t['tested_items'])})は、修正後のテストで改善を確かめる。")
    if refs:
        lines += ["", "## 参考", ""] + [f"- `{skill_dir}/references/{r}`" for r in refs]
    lines += [
        "",
        "## 報告してほしいこと",
        "",
        "1. 変更したファイルと、変更の要点(指摘 ID ごと)",
        "2. 追加・変更したテストと、実行結果",
        "3. 解消できなかった指摘と、その理由",
        "4. 人の判断が必要な未決事項",
    ]
    return "\n".join(lines) + "\n"


def cmd_brief(a):
    data = load_yaml(a.tasks)
    items = checklist()
    out = pathlib.Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for t in data["tasks"]:
        if a.task and t["id"] not in a.task:
            continue
        if t["type"] != "code":
            continue
        if t["approval"]["status"] != "承認":
            print(f"{t['id']}: 未承認のため指示書を作りません")
            continue
        p = out / f"{t['id']}.md"
        p.write_text(brief_text(data, t, items, a.repo_root, a.target, a.skill_dir_label or SKILL_DIR), encoding="utf-8")
        t["brief"] = str(p)
        if t["status"] == "未着手":
            t["status"] = "指示書作成済"
        made.append(t["id"])
    save_tasks(a.tasks, data)
    print(f"指示書 {len(made)} 件: {', '.join(made)}")


def cmd_update(a):
    data = load_yaml(a.tasks)
    t = find(data, a.task)
    if a.status not in STATUSES:
        sys.exit(f"--status は {STATUSES} のいずれか")
    if a.status in ("修正中", "修正済") and t["approval"]["status"] != "承認":
        sys.exit(f"{a.task} は承認されていないため、修正に進めません")
    t["status"] = a.status
    for k in ("branch", "commit", "note"):
        if getattr(a, k):
            t["result"][k] = getattr(a, k)
    save_tasks(a.tasks, data)
    print(f"{a.task}: {a.status}")


def cmd_verify(a):
    data = load_yaml(a.tasks)
    before = {r["id"]: r for r in json.loads(pathlib.Path(a.before).read_text(encoding="utf-8"))["results"]}
    after = {r["id"]: r for r in json.loads(pathlib.Path(a.after).read_text(encoding="utf-8"))["results"]}
    for t in data["tasks"]:
        if t["status"] not in ("修正済", "検証済", "要再修正"):
            continue
        res = {}
        for iid in t["items"]:
            b, f = before.get(iid, {}).get("judgement", ""), after.get(iid, {}).get("judgement", "")
            res[iid] = f"{b} → {f}"
        ok = all(after.get(i, {}).get("judgement") in ("適合", "対象外") for i in t["items"])
        better = all(RANK[after.get(i, {}).get("judgement", "")] <= RANK[before.get(i, {}).get("judgement", "")] for i in t["items"])
        t["result"]["after"] = res
        t["result"]["verified_at"] = today()
        t["status"] = "検証済" if ok else "要再修正"
        mark = "検証済" if ok else ("要再修正(一部改善)" if better else "要再修正")
        print(f"{t['id']}: {mark}  " + " / ".join(f"{k} {v}" for k, v in res.items()))
    save_tasks(a.tasks, data)
    if a.md:
        write_md(data, a.md)
    if a.html:
        write_html(data, a.html)


def summary(data):
    c = collections.Counter(t["status"] for t in data["tasks"])
    ap = collections.Counter(t["approval"]["status"] for t in data["tasks"])
    return c, ap


def cmd_status(a):
    data = load_yaml(a.tasks)
    c, ap = summary(data)
    print(f"タスク {len(data['tasks'])} 件 / 承認 " + " ".join(f"{k} {v}" for k, v in ap.items()) + " / 状態 " + " ".join(f"{k} {v}" for k, v in c.items()))
    for t in data["tasks"]:
        print(f"  {t['id']} [{t['type_name']}・{t['priority']}] {t['approval']['status']}・{t['status']}  {t['title']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("tasks")
    p.add_argument("--results", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--md")
    p.add_argument("--html")
    p = sub.add_parser("approve")
    p.add_argument("--tasks", required=True)
    p.add_argument("--task", action="append")
    p.add_argument("--all-type", choices=list(TYPES), help="この種類のタスクをまとめて承認する")
    p.add_argument("--approver")
    p.add_argument("--skip", action="store_true", help="承認ではなく見送りにする")
    p.add_argument("--comment")
    p = sub.add_parser("brief")
    p.add_argument("--tasks", required=True)
    p.add_argument("--task", action="append")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--repo-root", default=".")
    p.add_argument("--target", help="動的テストの設定(target.yaml)")
    p.add_argument("--skill-dir-label", help="指示書に書く Skill の場所(省略時は実際のパス)")
    p = sub.add_parser("update")
    p.add_argument("--tasks", required=True)
    p.add_argument("--task", required=True)
    p.add_argument("--status", required=True)
    p.add_argument("--branch")
    p.add_argument("--commit")
    p.add_argument("--note")
    p = sub.add_parser("verify")
    p.add_argument("--tasks", required=True)
    p.add_argument("--before", required=True)
    p.add_argument("--after", required=True)
    p.add_argument("--md")
    p.add_argument("--html")
    p = sub.add_parser("status")
    p.add_argument("--tasks", required=True)
    a = ap.parse_args()
    if a.cmd == "approve" and not (a.task or a.all_type):
        ap.error("--task か --all-type を指定してください")
    {"tasks": cmd_tasks, "approve": cmd_approve, "brief": cmd_brief, "update": cmd_update,
     "verify": cmd_verify, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
