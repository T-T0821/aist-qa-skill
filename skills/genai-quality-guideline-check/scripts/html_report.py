"""判定済みJSONから、1ファイルで完結する HTML レポートを作る(外部の CSS・JS・フォントは読み込まない)。

render_report.py の --html から呼ばれる。
"""
import collections
import html
import json

import yaml

from matrix_util import SKILL_DIR

JUDGEMENTS = ["不適合", "証跡なし", "一部適合", "テスト計画", "適合", "対象外"]
SYMBOL = {"不適合": "✕", "証跡なし": "?", "一部適合": "△", "テスト計画": "T", "適合": "○", "対象外": "-"}
CLS = {"不適合": "ng", "証跡なし": "nf", "一部適合": "pa", "テスト計画": "tp", "適合": "ok", "対象外": "na"}

CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--muted:#6b6b70;--line:#e3e3e6;--card:#f7f7f8;--accent:#3b5bdb;
--ng:#d6336c;--nf:#e8890c;--pa:#d4a20a;--tp:#7048e8;--ok:#2b8a3e;--na:#9a9aa0;--off:#efeff1}
@media (prefers-color-scheme:dark){:root{--bg:#161618;--fg:#ececee;--muted:#a0a0a8;--line:#2e2e33;--card:#1f1f23;
--accent:#748ffc;--ng:#f06595;--nf:#ffa94d;--pa:#ffd43b;--tp:#9775fa;--ok:#51cf66;--na:#7a7a82;--off:#232328}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.7 system-ui,-apple-system,"Hiragino Sans","Noto Sans JP","Yu Gothic UI",sans-serif}
main{max-width:1120px;margin:0 auto;padding:40px 24px 80px}
h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:48px 0 14px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.meta{color:var(--muted);font-size:13px}.meta span{margin-right:18px}
.note{background:var(--card);border-left:4px solid var(--accent);padding:10px 14px;margin:16px 0;font-size:13px;color:var(--muted)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:20px}
.kpi{background:var(--card);border-radius:10px;padding:14px 16px}.kpi b{display:block;font-size:28px;line-height:1.2}
.kpi small{color:var(--muted)}.kpi.alert b{color:var(--ng)}
.bar{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:18px 0 8px;background:var(--off)}
.bar i{display:block;height:100%}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--muted)}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}
.ng{--c:var(--ng)}.nf{--c:var(--nf)}.pa{--c:var(--pa)}.tp{--c:var(--tp)}.ok{--c:var(--ok)}.na{--c:var(--na)}
.dot,.bar i{background:var(--c)}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:1px 8px;border-radius:999px;color:var(--c);border:1px solid var(--c);white-space:nowrap}
.sev{font-size:12px;color:var(--muted);white-space:nowrap}.sev.h{color:var(--ng);font-weight:600}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}
th{font-weight:600;color:var(--muted);background:var(--bg);position:sticky;top:0}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}
.mx{table-layout:fixed}.mx th:first-child{width:170px}
.mx td,.mx th{text-align:center;padding:5px 4px;min-width:44px}.mx td:first-child,.mx th:first-child{text-align:left;white-space:nowrap}
.mx td.c{color:#fff;font-weight:700;background:var(--c)}.mx td.c.pa{color:#1d1d1f}
.mx td.off{background:var(--off)}.mx td.empty{color:var(--muted)}
.actions{list-style:none;padding:0;margin:0;display:grid;gap:10px}
.actions li{background:var(--card);border-radius:10px;padding:12px 16px;border-left:4px solid var(--c)}
.actions .head{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:4px}
.actions .id{font-weight:700}.actions .sec{color:var(--muted);font-size:13px}
.rec{margin-top:6px;font-size:14px}.rec::before{content:"改善案 ";font-weight:600;color:var(--accent)}
.tools{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px}
.tools input,.tools select{font:inherit;font-size:13px;padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.tools input{flex:1;min-width:200px}
details summary{cursor:pointer;color:var(--accent);font-size:12px}
.quote{color:var(--muted);font-size:12px}
footer{margin-top:60px;color:var(--muted);font-size:12px}
@media print{.tools{display:none}th{position:static}main{padding:0}h2{break-after:avoid}.actions li,tr{break-inside:avoid}}
"""

JS = """
(function(){
 var q=document.getElementById('q'),j=document.getElementById('fj'),l=document.getElementById('fl'),n=document.getElementById('cnt');
 var rows=[].slice.call(document.querySelectorAll('#all tbody tr'));
 function f(){var t=q.value.toLowerCase(),c=0;rows.forEach(function(r){
  var ok=(!t||r.textContent.toLowerCase().indexOf(t)>=0)&&(!j.value||r.dataset.j===j.value)&&(!l.value||r.dataset.l===l.value);
  r.style.display=ok?'':'none';if(ok)c++;});n.textContent=c+' 件';}
 [q,j,l].forEach(function(e){e.addEventListener('input',f)});f();
})();
"""


def e(s):
    return html.escape(str(s if s is not None else ""))


def badge(j):
    return f'<span class="badge {CLS.get(j, "na")}">{e(j)}</span>'


def sev(s):
    if not s:
        return ""
    return f'<span class="sev{" h" if s == "高" else ""}">影響度 {e(s)}</span>'


def review_badge(st):
    c = {"承認": "ok", "差し戻し": "ng"}.get(st, "nf")
    return f'<span class="badge {c}">{e(st)}</span>'


def render_html(data, actions, must_ng, groups, matrix, unofficial_note):
    res = data["results"]
    sysinfo = data["system"]
    count = collections.Counter(r["judgement"] for r in res)
    total = len(res) or 1
    o = []
    o.append(f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">'
             f'<meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>生成AI品質検査レポート: {e(sysinfo.get("name"))}</title><style>{CSS}</style></head><body><main>')
    o.append(f'<h1>生成AI品質検査レポート: {e(sysinfo.get("name"))}</h1>')
    o.append('<div class="meta">'
             f'<span>検査日 {e(sysinfo.get("review_date"))}</span>'
             f'<span>チェックリスト v{e(sysinfo.get("checklist_version"))}</span>'
             f'<span>対象資料 {e(", ".join(sysinfo.get("reviewed_documents", [])))}</span></div>')
    o.append(f'<div class="note">{e(unofficial_note)}<br>'
             '文書・コード・テストで確認できた範囲の結果であり、システムの実際の振る舞いを保証するものではありません。最終判断は担当者が行ってください。</div>')

    # サマリー
    o.append('<h2>サマリー</h2><div class="kpis">')
    o.append(f'<div class="kpi"><b>{len(res)}</b><small>判定した項目</small></div>')
    o.append(f'<div class="kpi"><b>{len(actions)}</b><small>改善が必要な項目</small></div>')
    o.append(f'<div class="kpi{" alert" if must_ng else ""}"><b>{len(must_ng)}</b><small>必須項目の不適合・証跡なし</small></div>')
    high = sum(1 for r in actions if r.get("severity") == "高")
    o.append(f'<div class="kpi{" alert" if high else ""}"><b>{high}</b><small>影響度「高」の指摘</small></div></div>')
    o.append('<div class="bar" role="img" aria-label="判定の内訳">' + "".join(
        f'<i class="{CLS[j]}" style="width:{count.get(j, 0) / total * 100:.2f}%" title="{j} {count.get(j, 0)}件"></i>'
        for j in JUDGEMENTS if count.get(j)) + '</div>')
    o.append('<div class="legend">' + "".join(
        f'<span><span class="dot {CLS[j]}"></span>{j} {count.get(j, 0)}</span>' for j in JUDGEMENTS) + '</div>')
    if data.get("skipped_by_profile"):
        o.append(f'<p class="meta">構成により対象外とした項目: {e(", ".join(data["skipped_by_profile"]))}</p>')
    if data.get("dynamic_tests"):
        for t in data["dynamic_tests"]:
            o.append(f'<p class="meta">動的テスト {e(t.get("file"))} の結果を {len(t.get("items", []))} 項目に反映しています。</p>')

    sv = data.get("_supplement")
    if sv and sv["spec"]:
        o.append('<h2>推定仕様(コードから推定)</h2>')
        o.append('<div class="note">設計書に書かれていない仕様を、コードから読み取ったものです。意図どおりかを担当者が確認してください。</div>')
        o.append('<table><thead><tr><th>ID</th><th>推定した仕様</th><th>根拠の箇所</th><th>レビュー</th></tr></thead><tbody>')
        for k, text, src, st in sv["spec"]:
            o.append(f'<tr><td><b>{e(k)}</b></td><td>{e(text)}</td><td class="quote">{e(src)}</td><td>{review_badge(st)}</td></tr>')
        o.append('</tbody></table>')
    if sv and sv["answers"]:
        o.append('<h2>補足資料(ヒアリング)の状況</h2>')
        o.append('<p>設計書やコードで判定できなかった点を、ヒアリングで補いました。人が承認した回答だけを、適合の根拠にしています。</p>')
        o.append('<table><thead><tr><th>質問</th><th>分野</th><th>レビュー</th><th>未確定の点</th></tr></thead><tbody>')
        for k, topic, st, missing in sv["answers"]:
            o.append(f'<tr><td><b>{e(k)}</b></td><td>{e(topic)}</td><td>{review_badge(st)}</td><td>{e(" / ".join(missing))}</td></tr>')
        o.append('</tbody></table>')
        if sv["pending_items"]:
            o.append(f'<p class="meta">レビュー前の回答に基づく判定(確定していません): {e(", ".join(sv["pending_items"]))}</p>')

    # 優先対応
    o.append('<h2>優先して対応すべき項目</h2>')
    if not actions:
        o.append('<p>改善が必要な項目はありません。</p>')
    else:
        o.append('<ol class="actions">')
        for r in actions:
            o.append(f'<li class="{CLS[r["judgement"]]}"><div class="head"><span class="id">{e(r["id"])}</span>'
                     f'{badge(r["judgement"])}<span class="sev">{e(r["level"])}</span>{sev(r.get("severity"))}'
                     f'<span class="sec">{e(r["section"])}</span></div>'
                     f'<div>{e(r["finding"])}</div><div class="rec">{e(r["recommendation"])}</div></li>')
        o.append('</ol>')

    # 区分別
    by = collections.defaultdict(collections.Counter)
    for r in res:
        by[r["id"].split("-")[0]][r["judgement"]] += 1
    o.append('<h2>区分別の状況</h2><div class="scroll"><table><thead><tr><th>区分</th>'
             + "".join(f'<th class="num">{j}</th>' for j in JUDGEMENTS) + '</tr></thead><tbody>')
    for k, name in groups:
        if k in by:
            o.append(f'<tr><td>{e(name)}</td>' + "".join(
                f'<td class="num">{by[k].get(j, 0) or ""}</td>' for j in JUDGEMENTS) + '</tr>')
    o.append('</tbody></table></div>')

    # マトリクス
    comps, table = matrix
    o.append('<h2>検査マトリクス(付録 表3・表4)</h2>')
    o.append('<p class="meta">各マスは、そのマスに当たる項目のうち最も悪い判定です。灰色は表3・表4で印のないマス、空欄は今回選ばれた項目がないマスです。</p>')
    o.append('<div class="scroll"><table class="mx"><thead><tr><th>品質副特性</th>'
             + "".join(f'<th>{e(c)}</th>' for c in comps) + '</tr></thead><tbody>')
    for label, vals in table:
        cells = []
        for v in vals:
            if v is None:
                cells.append('<td class="off"></td>')
            elif not v:
                cells.append('<td class="empty">·</td>')
            else:
                cells.append(f'<td class="c {CLS[v]}" title="{e(v)}">{SYMBOL[v]}</td>')
        o.append(f'<tr><td>{e(label)}</td>{"".join(cells)}</tr>')
    o.append('</tbody></table></div><div class="legend" style="margin-top:8px">' + "".join(
        f'<span><span class="dot {CLS[j]}"></span>{SYMBOL[j]} {j}</span>' for j in JUDGEMENTS) + '</div>')

    # 追加資料
    nf = [r for r in res if r["judgement"] == "証跡なし"]
    if nf:
        items = {i["id"]: i for i in yaml.safe_load(
            (SKILL_DIR / "checklist" / "checklist.yaml").read_text(encoding="utf-8"))["items"]}
        need = collections.defaultdict(list)
        for r in nf:
            for ev in items.get(r["id"], {}).get("evidence", []):
                need[ev].append(r["id"])
        o.append('<h2>追加で用意してほしい資料</h2>')
        o.append(f'<p>「証跡なし」の {len(nf)} 項目は、次の資料があれば判定できます。関係する項目の多い順です。</p>')
        o.append('<table><thead><tr><th>資料</th><th class="num">項目数</th><th>判定できる項目</th></tr></thead><tbody>')
        for ev, ids in sorted(need.items(), key=lambda x: (-len(x[1]), x[0]))[:15]:
            o.append(f'<tr><td>{e(ev)}</td><td class="num">{len(ids)}</td><td>{e(", ".join(ids))}</td></tr>')
        o.append('</tbody></table>')

    tp = [r for r in res if r["judgement"] == "テスト計画"]
    if tp:
        o.append('<h2>テストで確認すべき項目</h2><ul>')
        for r in tp:
            o.append(f'<li><b>{e(r["id"])}</b> <span class="sec">({e(r["section"])})</span> {e(r.get("recommendation") or r.get("check"))}</li>')
        o.append('</ul>')

    # 全項目
    o.append('<h2>項目別の判定</h2><div class="tools">'
             '<input id="q" type="search" placeholder="ID・節番号・本文で絞り込み">'
             '<select id="fj"><option value="">すべての判定</option>'
             + "".join(f'<option>{j}</option>' for j in JUDGEMENTS) + '</select>'
             '<select id="fl"><option value="">必須・推奨</option><option>必須</option><option>推奨</option></select>'
             '<span id="cnt" class="meta"></span></div>')
    o.append('<div class="scroll"><table id="all"><thead><tr><th>ID</th><th>節</th><th>レベル</th><th>判定</th>'
             '<th>所見</th><th>確信度</th></tr></thead><tbody>')
    for r in res:
        quote = r.get("evidence_quote") or ""
        src = r.get("source") or ""
        detail = f'<div class="quote">確認内容: {e(r.get("check"))}</div>'
        if quote:
            detail += f'<div class="quote">根拠: 「{e(quote)}」{("(" + e(src) + ")") if src else ""}</div>'
        if r.get("recommendation"):
            detail += f'<div class="rec">{e(r["recommendation"])}</div>'
        o.append(f'<tr data-j="{e(r["judgement"])}" data-l="{e(r["level"])}"><td><b>{e(r["id"])}</b></td>'
                 f'<td>{e(r["section"])}</td><td>{e(r["level"])}</td><td>{badge(r["judgement"])}</td>'
                 f'<td>{e(r.get("finding"))}<details><summary>詳細</summary>{detail}</details></td>'
                 f'<td>{e(r.get("confidence"))}</td></tr>')
    o.append('</tbody></table></div>')
    o.append(f'<footer>{e(unofficial_note)}<br>出典: 国立研究開発法人産業技術総合研究所「生成AI品質マネジメントガイドライン 第1版」'
             '(CC BY 4.0、原文から要約・改変)</footer>')
    o.append(f'</main><script>{JS}</script></body></html>')
    return "\n".join(o)
