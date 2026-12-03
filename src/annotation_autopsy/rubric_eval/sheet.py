"""The offline Answer_Sheet (Requirement 5).

``build_sheet`` returns one self-contained HTML document: inline style and script, the Guideline
text and the Items rendered by ``items.render_item``. It makes no network request, records no key,
paste or focus event, and holds no Design_Key content, model name or hint of which Items are
repeats. The labeller is named only as ``Annotator A``.
"""

from __future__ import annotations

import html
import json

from annotation_autopsy.rubric_eval.items import DIMENSION_NAMES, DIMENSIONS, ItemsFile, render_item

SHEET_VERSION = "answer-sheet-r1-v1"
ANSWER_FORMAT = "rubric-answers-v1"
LABELLER = "Annotator A"
LABELS: tuple[str, ...] = ("No issue", "Minor", "Major", "Not applicable")
PREFERENCES: tuple[str, ...] = (
    "A much better", "A better", "A slightly better", "About the same", "B slightly better", "B better", "B much better",
)
ATTESTATION = (
    "I completed every item myself, using only this sheet and the guideline, without any AI assistance."
)
EXPORT_NAME = "answers_r1_v1.json"

_STYLE = """
body{font-family:system-ui,sans-serif;max-width:60rem;margin:1.5rem auto;padding:0 1rem;line-height:1.45;color:#1d1d1f}
pre{white-space:pre-wrap;background:#f5f5f7;padding:.8rem;border-radius:6px;font-size:.92rem}
table{border-collapse:collapse;margin:.6rem 0}td,th{border:1px solid #ccc;padding:.25rem .5rem;text-align:left}
textarea{width:100%;min-height:6rem}button{padding:.45rem 1rem;margin:.3rem .3rem .3rem 0}
.note{color:#555;font-size:.9rem}.hidden{display:none}.err{color:#a00}
"""

_SCRIPT = r"""
const DATA = JSON.parse(document.getElementById('sheet-data').textContent);
const answers = {}; const elapsed = {}; let current = 0; let shownAt = null; let exported = false;
const $ = id => document.getElementById(id);
function opt(values){ return '<option value="">choose</option>' + values.map(v => '<option>' + v + '</option>').join(''); }
function sentences(text){ return (text.trim().match(/[^.!?]+[.!?]+/g) || []).length; }
function show(i){
  current = i; const item = DATA.items[i];
  $('progress').textContent = 'Item ' + (i + 1) + ' of ' + DATA.items.length;
  $('item-text').textContent = item.text;
  let rows = '';
  for (const d of DATA.dimensions){ rows += '<tr><td>' + d.name + '</td><td><select id="A-' + d.key + '">' + opt(DATA.labels) +
    '</select></td><td><select id="B-' + d.key + '">' + opt(DATA.labels) + '</select></td></tr>'; }
  $('dims').innerHTML = '<tr><th>Dimension</th><th>Response A</th><th>Response B</th></tr>' + rows;
  $('rating-A').innerHTML = opt(['1','2','3','4']); $('rating-B').innerHTML = opt(['1','2','3','4']);
  $('preference').innerHTML = opt(DATA.preferences); $('justification').value = '';
  const saved = answers[item.item_id];
  if (saved){
    for (const d of DATA.dimensions){ $('A-' + d.key).value = saved.labels.A[d.key]; $('B-' + d.key).value = saved.labels.B[d.key]; }
    $('rating-A').value = String(saved.ratings.A); $('rating-B').value = String(saved.ratings.B);
    $('preference').value = saved.preference; $('justification').value = saved.justification;
  }
  $('error').textContent = ''; $('item-view').classList.remove('hidden'); $('review-view').classList.add('hidden');
  shownAt = {mono: performance.now(), wall: new Date().toISOString().slice(0, 19) + 'Z'};
}
function collect(){
  const labels = {A: {}, B: {}}; const missing = [];
  for (const d of DATA.dimensions){ for (const s of ['A','B']){ const v = $(s + '-' + d.key).value; if (!v) missing.push(d.name + ' (' + s + ')'); labels[s][d.key] = v; } }
  const ra = $('rating-A').value, rb = $('rating-B').value, pref = $('preference').value, just = $('justification').value.trim();
  if (!ra) missing.push('rating A'); if (!rb) missing.push('rating B'); if (!pref) missing.push('preference');
  const n = sentences(just); if (n < 2 || n > 4) missing.push('a justification of 2 to 4 sentences (now ' + n + ')');
  return {missing, answer: {labels, ratings: {A: Number(ra), B: Number(rb)}, preference: pref, justification: just}};
}
function submitItem(){
  const {missing, answer} = collect();
  if (missing.length){ $('error').textContent = 'Still needed: ' + missing.join(', ') + '.'; return; }
  const item = DATA.items[current]; const prev = elapsed[item.item_id];
  const ms = Math.round(performance.now() - shownAt.mono);
  elapsed[item.item_id] = {elapsed_submission_ms: (prev ? prev.elapsed_submission_ms : 0) + ms,
    shown_at: prev ? prev.shown_at : shownAt.wall, submitted_at: new Date().toISOString().slice(0, 19) + 'Z',
    visits: (prev ? prev.visits : 0) + 1};
  answers[item.item_id] = answer;
  const next = DATA.items.findIndex(it => !answers[it.item_id]);
  if (next === -1) review(); else show(next);
}
function review(){
  $('item-view').classList.add('hidden'); $('review-view').classList.remove('hidden');
  let out = '';
  DATA.items.forEach((it, i) => { const a = answers[it.item_id];
    out += '<p><b>' + it.item_id + '</b>: A ' + a.ratings.A + ', B ' + a.ratings.B + ', ' + a.preference +
      ' <button onclick="show(' + i + ')">Change</button></p>'; });
  $('review-list').innerHTML = out;
}
function exportAnswers(){
  if (!$('attest').checked){ $('export-error').textContent = 'Please confirm the statement first.'; return; }
  if (exported && !confirm('A completed answer file was already saved. Save it again and replace it?')) return;
  const doc = {format: DATA.answer_format, sheet_version: DATA.sheet_version, labeller: DATA.labeller,
    items: DATA.items.map(it => Object.assign({item_id: it.item_id}, answers[it.item_id], elapsed[it.item_id])),
    attestation: {text: DATA.attestation, confirmed: true}, completed_at: new Date().toISOString().slice(0, 19) + 'Z'};
  const blob = new Blob([JSON.stringify(doc, null, 2) + '\n'], {type: 'application/json'});
  const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = DATA.export_name; link.click();
  exported = true; $('done').classList.remove('hidden');
}
show(0);
"""


def sheet_data(items: ItemsFile) -> dict[str, object]:
    return {
        "sheet_version": SHEET_VERSION,
        "answer_format": ANSWER_FORMAT,
        "labeller": LABELLER,
        "labels": list(LABELS),
        "preferences": list(PREFERENCES),
        "dimensions": [{"key": d, "name": DIMENSION_NAMES[d]} for d in DIMENSIONS],
        "attestation": ATTESTATION,
        "export_name": EXPORT_NAME,
        "items": [{"item_id": item.item_id, "text": render_item(item)} for item in items.items],
    }


def build_sheet(guideline_text: str, items: ItemsFile) -> str:
    """The complete Answer_Sheet HTML. Deterministic: the same inputs give the same bytes."""
    data = json.dumps(sheet_data(items), ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'none'; connect-src 'none'">
<title>Response evaluation answer sheet</title>
<style>{_STYLE}</style>
</head>
<body>
<h1>Response evaluation answer sheet</h1>
<p>Labeller: {LABELLER}. Please work through the items in order, using only this sheet and the guideline below. Do not use any AI assistance. Your answers stay in this browser until you save the answer file at the end.</p>
<details><summary>Guideline (open at any time)</summary><pre>{html.escape(guideline_text)}</pre></details>
<section id="item-view">
<h2 id="progress"></h2>
<pre id="item-text"></pre>
<table id="dims"></table>
<p>Overall rating, Response A <select id="rating-A"></select> Response B <select id="rating-B"></select></p>
<p>Preference <select id="preference"></select></p>
<p>Justification (2 to 4 sentences)</p>
<textarea id="justification"></textarea>
<p class="err" id="error"></p>
<button onclick="submitItem()">Submit this item</button>
</section>
<section id="review-view" class="hidden">
<h2>Review your answers</h2>
<p class="note">Every item is answered. Change any answer before saving.</p>
<div id="review-list"></div>
<p><label><input type="checkbox" id="attest"> {html.escape(ATTESTATION)}</label></p>
<p class="err" id="export-error"></p>
<button onclick="exportAnswers()">Save the answer file</button>
<p id="done" class="hidden"><b>The session is complete.</b> The answer file {EXPORT_NAME} is saved in your downloads folder.</p>
</section>
<script type="application/json" id="sheet-data">{data}</script>
<script>{_SCRIPT}</script>
</body>
</html>
"""
