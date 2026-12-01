#!/usr/bin/env python3
"""不足情報のヒアリングと、その回答を「補足資料」として保存・レビューするためのスクリプト。

補足資料(supplement.yaml)は検査対象のリポジトリに置き、次回以降の検査で使い回す。
回答は人がレビューして「承認」するまで、適合の根拠にはできない。

サブコマンド:
  plan    判定 JSON の「証跡なし」から、聞くべき質問を選ぶ
  record  ユーザーの回答を記録する(レビュー状態は「未レビュー」になる)
  spec    コードから推定した仕様を記録する(レビュー状態は「未レビュー」になる)
  review  レビュー結果を記録する(承認 / 差し戻し)
  sheet   人がレビューするためのレビューシート(HTML / Markdown)を作る
  status  補足資料のレビュー状況を表示する

例:
  python3 scripts/interview.py plan --results results.json --supplement .genai-quality/supplement.yaml --md plan.md
  python3 scripts/interview.py record --supplement s.yaml --qid Q-OPS-03 --by "運用責任者" \\
      --answer "管理画面の停止スイッチで止める。判断は運用責任者。" --missing "止めている間の利用者への案内"
  python3 scripts/interview.py review --supplement s.yaml --qid Q-OPS-03 --status 承認 --reviewer "品質保証 山田"
  python3 scripts/interview.py sheet --supplement s.yaml --html review_sheet.html
"""
import argparse
import datetime
import html
import json
import pathlib
import re
import sys

import yaml

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
STATUSES = ["未レビュー", "承認", "差し戻し"]
REF_RE = re.compile(r"\b(Q-[A-Z]{3}-\d{2}|SPEC-\d{2,3})\b")


def today():
    return datetime.date.today().isoformat()


def load_yaml(path):
    return yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8"))


def load_bank():
    bank = load_yaml(SKILL_DIR / "checklist" / "interview.yaml")
    items = load_yaml(SKILL_DIR / "checklist" / "checklist.yaml")["items"]
    questions = {}
    for t in bank["topics"]:
        for q in t["questions"]:
            q = dict(q, topic=t["name"])
            q["items"] = [i["id"] for i in items if set(i.get("evidence", [])) & set(q["evidence"])]
            questions[q["id"]] = q
    return bank, questions, {i["id"]: i for i in items}


def load_supplement(path):
    p = pathlib.Path(path)
    if p.exists():
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    else:
        data = {}
    data.setdefault("version", 1)
    data.setdefault("system", "")
    data.setdefault("answers", {})
    data.setdefault("inferred_spec", {})
    return data


def save_supplement(path, data):
    data["updated_at"] = today()
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    header = ("# 補足資料: 設計書やコードからは判定できない情報を、ヒアリングで補ったもの。\n"
              "# 生成AI品質検査 Skill(非公式)が作成。review.status が「承認」の回答だけが、判定の根拠になる。\n"
              "# 人が内容を確かめ、review を書き換えるか、interview.py review で記録する。\n")
    p.write_text(header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")


def entry_state(entry, max_age_days):
    """回答の状態: 承認 / 承認(要再確認) / 未レビュー / 差し戻し"""
    st = (entry.get("review") or {}).get("status", "未レビュー")
    if st == "承認" and max_age_days:
        d = (entry.get("review") or {}).get("reviewed_at") or entry.get("answered_at")
        try:
            age = (datetime.date.today() - datetime.date.fromisoformat(str(d))).days
        except ValueError:
            age = 0
        if age > max_age_days:
            return "承認(要再確認)"
    return st


def review_index(sup, max_age_days=0):
    """参照 ID(Q-xxx / SPEC-xx) → 状態"""
    idx = {k: entry_state(v, max_age_days) for k, v in sup["answers"].items()}
    idx.update({k: entry_state(v, max_age_days) for k, v in sup["inferred_spec"].items()})
    return idx


def refs_in(text):
    return REF_RE.findall(text or "")


def check_results(results, sup):
    """判定 JSON が補足資料を正しく根拠にしているかを確かめ、エラーの一覧を返す。"""
    idx = review_index(sup)
    errors = []
    for r in results:
        refs = refs_in(r.get("source", "")) + refs_in(r.get("evidence_quote", ""))
        if not refs:
            continue
        missing = [x for x in refs if x not in idx]
        if missing:
            errors.append(f"{r['id']}: 補足資料にない回答を参照している {missing}")
            continue
        states = [idx[x] for x in refs]
        if any(s == "差し戻し" for s in states):
            errors.append(f"{r['id']}: 差し戻しの回答 {refs} を根拠にしている。再ヒアリングするか、根拠から外す")
        elif r.get("judgement") == "適合" and not any(s.startswith("承認") for s in states):
            errors.append(f"{r['id']}: 未レビューの回答 {refs} だけを根拠に「適合」にはできない(「一部適合」までにする)")
    return errors


def cmd_plan(a):
    bank, questions, items = load_bank()
    data = json.loads(pathlib.Path(a.results).read_text(encoding="utf-8"))
    sup = load_supplement(a.supplement) if a.supplement else load_supplement("/nonexistent")
    targets = {r["id"]: r for r in data["results"] if r.get("judgement") in ("証跡なし", "")}
    if a.include_partial:
        targets.update({r["id"]: r for r in data["results"] if r.get("judgement") == "一部適合"})
    plan, waiting, done = [], [], []
    for qid, q in questions.items():
        hit = [i for i in q["items"] if i in targets]
        if not hit:
            continue
        entry = sup["answers"].get(qid)
        state = entry_state(entry, a.max_age_days) if entry else "未回答"
        row = {"qid": qid, "topic": q["topic"], "ask": q["ask"], "must": q["must"], "probes": q.get("probes", []),
               "items": hit, "must_items": [i for i in hit if items[i]["level"] == "必須"], "state": state}
        if entry and state == "差し戻し":
            row["review_comment"] = (entry.get("review") or {}).get("comment", "")
            row["previous_answer"] = entry.get("answer", "")
        if state in ("未回答", "差し戻し", "承認(要再確認)"):
            plan.append(row)
        elif state == "未レビュー":
            waiting.append(row)
        else:
            done.append(row)
    plan.sort(key=lambda r: (-len(r["must_items"]), -len(r["items"]), r["qid"]))
    covered = {i for r in plan + waiting + done for i in r["items"]}
    uncovered = sorted(set(targets) - covered)
    out = {"generated_at": today(), "targets": len(targets), "ask": plan, "waiting_review": waiting,
           "approved": done, "not_covered_by_questions": uncovered}
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# ヒアリング計画({today()})\n",
          f"判定できなかった項目 {len(targets)} 件に対し、聞く質問 {len(plan)} 件、レビュー待ち {len(waiting)} 件、"
          f"承認済みで再利用 {len(done)} 件。\n"]
    for r in plan:
        md.append(f"## {r['qid']} [{r['topic']}]({r['state']})\n\n{r['ask']}\n")
        md.append("- 必ず確かめる点: " + " / ".join(r["must"]))
        md.append(f"- 判定できるようになる項目: {', '.join(r['items'])}(うち必須 {len(r['must_items'])} 件)")
        if r.get("review_comment"):
            md.append(f"- 差し戻しの理由: {r['review_comment']}")
        for p in r["probes"]:
            md.append(f"- 掘り下げ: {p}")
        md.append("")
    if waiting:
        md.append("## レビュー待ち(聞き直さない)\n")
        md += [f"- {r['qid']}: {', '.join(r['items'])}" for r in waiting]
    if uncovered:
        md.append("\n## 質問集でカバーしていない項目\n")
        md.append("コードや資料の追加で判定するか、個別に質問する: " + ", ".join(uncovered))
    text = "\n".join(md) + "\n"
    if a.md:
        pathlib.Path(a.md).write_text(text, encoding="utf-8")
    if not a.out and not a.md:
        print(text)
    else:
        print(f"質問 {len(plan)} 件 / レビュー待ち {len(waiting)} 件 / 承認済み {len(done)} 件")


def cmd_record(a):
    _, questions, _ = load_bank()
    if a.qid not in questions:
        sys.exit(f"質問集にない ID です: {a.qid}")
    sup = load_supplement(a.supplement)
    if a.system:
        sup["system"] = a.system
    q = questions[a.qid]
    answer = pathlib.Path(a.answer_file).read_text(encoding="utf-8") if a.answer_file else a.answer
    if not answer:
        sys.exit("--answer か --answer-file が必要です")
    sup["answers"][a.qid] = {
        "topic": q["topic"],
        "question": q["ask"],
        "answer": answer.strip(),
        "missing": a.missing or [],
        "related_items": q["items"],
        "answered_by": a.by,
        "answered_at": today(),
        "recorded_by": "Claude(ヒアリング)",
        "review": {"status": "未レビュー", "reviewer": "", "reviewed_at": "", "comment": ""},
    }
    save_supplement(a.supplement, sup)
    print(f"{a.qid} を記録しました(未レビュー)")


def cmd_spec(a):
    sup = load_supplement(a.supplement)
    sid = a.id or f"SPEC-{len(sup['inferred_spec']) + 1:02d}"
    sup["inferred_spec"][sid] = {
        "text": a.text,
        "source": a.source,
        "inferred_at": today(),
        "review": {"status": "未レビュー", "reviewer": "", "reviewed_at": "", "comment": ""},
    }
    save_supplement(a.supplement, sup)
    print(f"{sid} を記録しました(未レビュー)")


def cmd_review(a):
    sup = load_supplement(a.supplement)
    key = a.qid or a.spec
    pool = sup["answers"] if a.qid else sup["inferred_spec"]
    if key not in pool:
        sys.exit(f"補足資料にありません: {key}")
    if a.status not in STATUSES[1:]:
        sys.exit("--status は 承認 か 差し戻し")
    if a.status == "差し戻し" and not a.comment:
        sys.exit("差し戻しには --comment で理由を書いてください")
    if not a.reviewer:
        sys.exit("--reviewer にレビューした人を書いてください")
    pool[key]["review"] = {"status": a.status, "reviewer": a.reviewer, "reviewed_at": today(), "comment": a.comment or ""}
    save_supplement(a.supplement, sup)
    print(f"{key}: {a.status}({a.reviewer})")


def summary(sup, max_age_days=0):
    out = {}
    for kind in ("answers", "inferred_spec"):
        c = {}
        for v in sup[kind].values():
            s = entry_state(v, max_age_days)
            c[s] = c.get(s, 0) + 1
        out[kind] = c
    return out


def cmd_status(a):
    sup = load_supplement(a.supplement)
    s = summary(sup, a.max_age_days)
    print(f"補足資料: {a.supplement}(更新 {sup.get('updated_at', '-')})")
    for kind, name in (("answers", "ヒアリング回答"), ("inferred_spec", "推定仕様")):
        total = sum(s[kind].values())
        print(f"  {name}: {total} 件 " + " ".join(f"{k} {v}" for k, v in s[kind].items()))


def cmd_sheet(a):
    _, questions, _ = load_bank()
    sup = load_supplement(a.supplement)
    e = lambda x: html.escape(str(x or ""))  # noqa: E731
    rows_md = [f"# 補足資料レビューシート: {sup.get('system', '')}\n",
               f"作成日 {today()}。各回答の内容が事実どおりかを確かめ、承認か差し戻しを記録してください。"
               "承認された回答だけが、検査の根拠になります。\n"]
    blocks = []
    for kind, title in (("inferred_spec", "コードから推定した仕様"), ("answers", "ヒアリングの回答")):
        if not sup[kind]:
            continue
        rows_md.append(f"## {title}\n")
        blocks.append(f"<h2>{title}</h2>")
        for k, v in sup[kind].items():
            st = entry_state(v, a.max_age_days)
            rv = v.get("review") or {}
            if kind == "answers":
                q = questions.get(k, {})
                must = q.get("must", [])
                rows_md += [f"### {k}({st})\n", f"**質問** {v.get('question')}\n", f"**回答**({v.get('answered_by')}、{v.get('answered_at')})\n",
                            f"> {v.get('answer')}\n"]
                if must:
                    rows_md.append("- 確かめる点: " + " / ".join(must))
                if v.get("missing"):
                    rows_md.append("- **未確定の点**: " + " / ".join(v["missing"]))
                rows_md.append(f"- 関係する検査項目: {', '.join(v.get('related_items', []))}")
                body = (f"<p class='q'>{e(v.get('question'))}</p><blockquote>{e(v.get('answer'))}</blockquote>"
                        f"<p class='meta'>回答 {e(v.get('answered_by'))}、{e(v.get('answered_at'))}</p>")
                if must:
                    body += "<p class='meta'>確かめる点: " + e(" / ".join(must)) + "</p>"
                if v.get("missing"):
                    body += "<p class='miss'>未確定の点: " + e(" / ".join(v["missing"])) + "</p>"
                body += f"<p class='meta'>関係する検査項目: {e(', '.join(v.get('related_items', [])))}</p>"
            else:
                rows_md += [f"### {k}({st})\n", f"> {v.get('text')}\n", f"- 根拠の箇所: {v.get('source')}"]
                body = f"<blockquote>{e(v.get('text'))}</blockquote><p class='meta'>根拠の箇所: {e(v.get('source'))}</p>"
            rows_md.append(f"- レビュー: {st} / レビュー者 {rv.get('reviewer') or '____'} / 日付 {rv.get('reviewed_at') or '____'} / "
                           f"コメント {rv.get('comment') or '____'}\n")
            cls = {"承認": "ok", "差し戻し": "ng"}.get(st, "wait")
            blocks.append(f"<section class='{cls}'><h3>{e(k)} <span class='st'>{e(st)}</span></h3>{body}"
                          f"<table><tr><th>レビュー者</th><td>{e(rv.get('reviewer'))}</td><th>日付</th><td>{e(rv.get('reviewed_at'))}</td></tr>"
                          f"<tr><th>コメント</th><td colspan='3'>{e(rv.get('comment'))}</td></tr></table></section>")
    rows_md.append("\n記録のしかた: `interview.py review --supplement <path> --qid <ID> --status 承認|差し戻し --reviewer <名前> [--comment <理由>]`、"
                   "または supplement.yaml の review 欄を直接書き換え、変更を PR でレビューする。")
    if a.md:
        pathlib.Path(a.md).write_text("\n".join(rows_md) + "\n", encoding="utf-8")
        print(f"Markdown -> {a.md}")
    if a.html:
        css = ("body{font:15px/1.7 system-ui,'Hiragino Sans','Noto Sans JP',sans-serif;max-width:900px;margin:0 auto;padding:32px 20px;color:#1d1d1f}"
               "h1{font-size:24px}h2{margin-top:36px;border-bottom:1px solid #ddd}section{border:1px solid #e3e3e6;border-left:5px solid #e8890c;"
               "border-radius:8px;padding:10px 16px;margin:14px 0}section.ok{border-left-color:#2b8a3e}section.ng{border-left-color:#d6336c}section .st{color:#e8890c}section.ok .st{color:#2b8a3e}section.ng .st{color:#d6336c}"
               ".st{font-size:12px;border:1px solid currentColor;border-radius:99px;padding:1px 8px;margin-left:6px}"
               "blockquote{margin:8px 0;padding:8px 12px;background:#f7f7f8;border-radius:6px;white-space:pre-wrap}"
               ".meta{color:#6b6b70;font-size:13px;margin:4px 0}.miss{color:#d6336c;font-size:13px;font-weight:600}"
               "table{border-collapse:collapse;width:100%;font-size:13px;margin-top:8px}th,td{border:1px solid #e3e3e6;padding:6px;text-align:left}"
               "th{width:90px;background:#f7f7f8}td{height:28px}.q{font-weight:600}@media print{section{break-inside:avoid}}")
        doc = (f"<!DOCTYPE html><html lang='ja'><head><meta charset='utf-8'><title>補足資料レビューシート</title><style>{css}</style></head><body>"
               f"<h1>補足資料レビューシート: {e(sup.get('system'))}</h1>"
               f"<p class='meta'>作成日 {today()}。各回答が事実どおりかを確かめ、承認か差し戻しを記録してください。承認された回答だけが検査の根拠になります。"
               "生成AI品質検査 Skill(非公式ツール)が作成。</p>" + "".join(blocks) + "</body></html>")
        pathlib.Path(a.html).write_text(doc, encoding="utf-8")
        print(f"HTML -> {a.html}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--results", required=True)
    p.add_argument("--supplement")
    p.add_argument("--out", help="計画 JSON")
    p.add_argument("--md", help="計画 Markdown")
    p.add_argument("--include-partial", action="store_true", help="一部適合の項目も質問の対象にする")
    p.add_argument("--max-age-days", type=int, default=365, help="承認からこの日数を過ぎた回答は再確認する(0 で無期限)")
    p = sub.add_parser("record")
    p.add_argument("--supplement", required=True)
    p.add_argument("--qid", required=True)
    p.add_argument("--answer")
    p.add_argument("--answer-file")
    p.add_argument("--by", required=True, help="回答した人(役割でもよい)")
    p.add_argument("--missing", action="append", help="詰め切れなかった点(複数可)")
    p.add_argument("--system")
    p = sub.add_parser("spec")
    p.add_argument("--supplement", required=True)
    p.add_argument("--id")
    p.add_argument("--text", required=True)
    p.add_argument("--source", required=True, help="根拠のファイル:行")
    p = sub.add_parser("review")
    p.add_argument("--supplement", required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--qid")
    g.add_argument("--spec")
    p.add_argument("--status", required=True)
    p.add_argument("--reviewer")
    p.add_argument("--comment")
    p = sub.add_parser("sheet")
    p.add_argument("--supplement", required=True)
    p.add_argument("--html")
    p.add_argument("--md")
    p.add_argument("--max-age-days", type=int, default=365)
    p = sub.add_parser("status")
    p.add_argument("--supplement", required=True)
    p.add_argument("--max-age-days", type=int, default=365)
    a = ap.parse_args()
    {"plan": cmd_plan, "record": cmd_record, "spec": cmd_spec, "review": cmd_review,
     "sheet": cmd_sheet, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
