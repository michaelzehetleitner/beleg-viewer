// Render argument justification blocks, premises and possible conclusions.
import { pagesLabel } from "./geometry.mjs";
import { sentenceHtml } from "./fassung.mjs";
import { word } from "./settings.mjs";

export const esc = (s) =>
  String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

const langAttr = (lang) => (lang ? ` lang="${esc(lang)}"` : "");

// The wording with its term families as background tints; the words themselves unchanged.
export function segmentsHtml(segments, families) {
  return (segments ?? [])
    .map(([text, fam]) => {
      if (fam === null || fam === undefined || !families?.[fam]) return esc(text);
      const f = families[fam];
      return `<mark class="k-fam" data-c="${f.color}" title="${esc(f.name)}">${esc(text)}</mark>`;
    })
    .join("");
}

export function legendHtml(families) {
  if (!families?.length) return "";
  const items = families
    .map((f) => `<span class="k-legend-item" data-c="${f.color}"><span class="k-swatch" aria-hidden="true"></span>${esc(f.name)}</span>`)
    .join("");
  const names = families.map((f) => `${f.hue} für ${f.name}`).join(", ");
  return `<div class="k-legend" aria-label="Begriffsfamilien: ${esc(names)}">${items}
    <span class="k-legend-note">Gleiche Farbe heißt verwandte Begriffe, nicht dieselbe Bedeutung.</span></div>`;
}


export function outsideHtml(outside) {
  return (outside ?? [])
    .map((o) => `<details class="k-outside"><summary>${esc(o.text)}</summary><ul>${o.items
      .map((i) => `<li><span class="k-id">${esc(i.id)}</span>${i.status_word ? ` <span class="k-marker">${esc(i.status_word)}</span>` : ""} ${
        i.available === false ? `<em>(${word("noEntry")})</em>` : esc(i.text)}</li>`)
      .join("")}</ul></details>`)
    .join("");
}

export const markersHtml = (markers) =>
  (markers ?? []).map((m) => `<span class="k-marker k-m-${esc(m.kind)}">${esc(m.text)}</span>`).join("");

export const noticesHtml = (notices) =>
  (notices ?? []).map((n) => `<div class="k-notice k-n-${esc(n.kind)}">${esc(n.text)}</div>`).join("");


// Where a statement stands, in plain words: its S-id when it is in the Aussagewerk; otherwise
// "noch nicht im Aussagewerk" and what it is instead (a draft of the waiting room, the chain's
// own older draft). A row the door could not find says only that — never "noch nicht im
// Aussagewerk" (a replaced, closed or unknown draft, an unknown id).
export function whereHtml(row) {
  const ref = row.details?.ref;
  const refWords = ref ? `${ref.list} · ${ref.label}` : "";
  const not = `<span class="k-not-yet">noch nicht im Aussagewerk</span>`;
  if (row.kind === "stored") {
    return `<span class="k-id">${esc(row.id)}</span>${ref ? `<span class="k-from">aus dem Warteraum ${esc(refWords)}</span>` : ""}${markersHtml(row.markers)}`;
  }
  if (row.kind === "waiting") return `${not}<span class="k-from">Entwurf im Warteraum · ${esc(refWords)}</span>`;
  if (row.kind === "draft") return `${not}<span class="k-from">Entwurf der Kette</span>`;
  return `<span class="k-marker k-m-missing">${esc(row.details?.missing_text ?? "nicht gefunden")}</span>`;
}

function wordingHtml(row, families) {
  if (!row.text) return `<em class="k-none">${esc(row.details?.missing_text ?? "kein Wortlaut")}</em>`;
  return `<span class="k-words"${langAttr(row.lang)}>${segmentsHtml(row.segments, families)}</span>`;
}

// A Beleg as the card beside the row shows it (also listed in the row's details).
export function cardHtml(card, { inline = false } = {}) {
  const pages = card.pages?.length ? pagesLabel(card.pages, card.printed) : "";
  const cell = card.kind === "cell" && card.table
    ? `<div class="k-cell">Tabelle ${esc(card.table.index)} · Zeile „${esc(card.table.row)}“ · Spalte „${esc(card.table.column)}“</div>` : "";
  let check;
  if (card.matches === true) check = `<div class="k-check k-ok">✓ stimmt mit dem Text im Belegwerk überein</div>`;
  else if (card.diff) {
    const words = card.diff.map(([op, w]) => (op === "=" ? esc(w) : op === "-" ? `<del>${esc(w)}</del>` : op === "+" ? `<ins>${esc(w)}</ins>` : `<i>${esc(w)}</i>`)).join(" ");
    check = `<div class="k-check k-bad">Zitat weicht vom Text im Belegwerk ab</div><div class="k-diff" title="durchgestrichen: nur im Zitat; fett: nur im Text">${words}</div>`;
  } else check = `<div class="k-check k-bad">${esc(card.message ?? "nicht geprüft")}</div>`;
  const source = card.source === "waiting"
    ? `<div class="k-source">Beleg eines Entwurfs im Warteraum · vom Aussagewerk nicht geprüft</div>`
    : card.source === "draft" ? `<div class="k-source">Beleg des Entwurfs der Kette</div>` : "";
  const link = card.link ? `<a class="k-open" href="${esc(card.link)}" target="_blank" rel="noopener">im PDF</a>` : "";
  const more = !inline && card.start !== null && card.start !== undefined && card.kind === "passage"
    ? `<button type="button" class="k-more" data-card="${esc(card.key)}">Kontext +</button><button type="button" class="k-less" data-card="${esc(card.key)}" hidden>Kontext −</button>` : "";
  return `<div class="k-card-head"><span class="k-work">${esc(card.work ?? card.doc_id ?? "?")}</span><span class="k-pages">${esc(pages)}</span></div>
    ${source}${cell}<blockquote class="k-quote">${esc(card.quote ?? "")}</blockquote>${check}
    <div class="k-context" hidden></div><div class="k-card-foot">${link}${more}</div>`;
}

function detailsHtml(row) {
  const d = row.details ?? {};
  const facts = [];
  if (row.id) facts.push(["Kennung", row.id]);
  if (d.statement_kind) facts.push(["Art", d.statement_kind]);
  if (d.author) facts.push(["Satz von", d.author]);
  if (d.ref) facts.push(["Warteraum", `${d.ref.list} · ${d.ref.label}${d.ref.state ? ` · ${d.ref.state}` : ""}`]);
  if (d.origin) facts.push(["Herkunft", d.origin]);
  const belege = row.belege?.length
    ? `<div class="k-det-belege"><b>Belege (${row.belege.length})</b>${row.belege.map((c) => `<div class="k-card k-inline">${cardHtml(c, { inline: true })}</div>`).join("")}</div>`
    : `<div class="k-det-belege"><b>Belege</b> keine</div>`;
  return `<details class="k-details"><summary>Einzelheiten</summary><dl>${facts
    .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>${belege}</details>`;
}


// The chain's conclusion as the row of its block: a draft of the waiting room (waiting, entered,
// gone) or, in the older form, the chain's own sentence.
export function conclusionRow(conclusion) {
  const kind = { waiting: "waiting", stored: "stored", text: "draft" }[conclusion?.kind ?? "text"] ?? "missing";
  return { key: "conclusion", n: "F", kind, id: conclusion?.id ?? null, text: conclusion?.text, lang: conclusion?.lang,
           segments: conclusion?.segments, notices: conclusion?.notices ?? [], markers: [], draft: conclusion?.draft,
           belege: conclusion?.belege ?? [], details: { ref: conclusion?.ref ?? undefined, missing_text: conclusion?.problem ?? undefined } };
}

// One statement in a block. The anchor ("<block>:<row key>") ties its Beleg cards to it. Only
// the Mögliche Folgerung, when it is a waiting draft, carries the editor; a premise is shown as
// it stands. The role appears only where the chain names one.
function rowHtml(row, n, part, entry, families) {
  if (!row) return "";
  const wording = wordingHtml(row, families);
  const sentence = part === "goal" && row.draft?.found ? sentenceHtml(row.draft, wording) : wording;
  const role = entry?.chain_role ? `<div class="k-role">Rolle in diesem Block: ${esc(entry.chain_role)}</div>` : "";
  const earlier = row.earlier_wording
    ? `<details class="k-earlier"><summary>früherer Wortlaut</summary><span${langAttr(row.lang)}>${esc(row.earlier_wording)}</span></details>` : "";
  return `<tr class="k-${part}" data-anchor="${esc(`${n}:${row.key}`)}"><td class="k-num">${esc(row.n)}</td>
    <td class="k-statement">${sentence}<div class="k-meta">${whereHtml(row)}</div>${role}${noticesHtml(row.notices)}${earlier}${detailsHtml(row)}</td></tr>`;
}

// One block: "Block n", its Prämissen (with the premises outside the chain in their fold), then
// its Mögliche Folgerung, set apart; the chain's notes and open assumptions below it.
export function blockHtml(block, n, rowsByKey, conclusion, families) {
  const target = block.goal.key === "conclusion" ? conclusionRow(conclusion) : rowsByKey[block.goal.key];
  const premises = block.premises.map((p) => rowHtml(rowsByKey[p.key], n, "premise", p, families)).join("");
  const outside = target?.outside?.length
    ? `<tr class="k-outside-row"><td></td><td>${outsideHtml(target.outside)}</td></tr>` : "";
  const notes = (block.notes ?? []).map((note) => `<div class="k-block-note">Anmerkung der Kette: ${esc(note)}</div>`).join("");
  const open = block.open?.length
    ? `<div class="k-block-note"><b>Offene Voraussetzungen:</b> ${block.open.map(esc).join(" · ")}</div>` : "";
  return `<section class="k-block" data-block="${n}" aria-label="Block ${n}"><h3>Block ${n}</h3>
    <table class="k-btable"><colgroup><col class="c-num"><col></colgroup>
      <tbody class="k-part"><tr class="k-part-head"><th colspan="2" scope="colgroup">Prämissen</th></tr>${premises}${outside}</tbody>
      <tbody class="k-part k-part-goal"><tr class="k-part-head"><th colspan="2" scope="colgroup">Mögliche Folgerung</th></tr>${rowHtml(target, n, "goal", block.goal, families)}</tbody>
    </table>${notes}${open}</section>`;
}

// The Beleg cards of the page: one per Beleg of every statement in every block, anchored to
// that block's row (a statement in two blocks has its cards beside each).
export function blockCards(payload) {
  const rows = Object.fromEntries((payload.rows ?? []).map((r) => [r.key, r]));
  const out = [];
  (payload.blocks ?? []).forEach((block, i) => {
    const n = i + 1;
    for (const key of [...block.premises.map((p) => p.key), block.goal.key]) {
      const belege = key === "conclusion" ? payload.conclusion?.belege : rows[key]?.belege;
      for (const card of belege ?? []) out.push({ ...card, key: `${n}:${card.key}`, row: `${n}:${key}` });
    }
  });
  return out;
}

// Context around a passage, cut at sentence ends: step k completes the passage's own sentence
// and adds k whole sentences on each side (as far as the characters fetched reach).
const END = /[.!?…]["»«“”')\]]*(?:\s+|$)/g;
export function cutSentences(before, passage, after, k, { clippedBefore = false, clippedAfter = false } = {}) {
  const starts = [0, ...[...before.matchAll(END)].map((m) => m.index + m[0].length).filter((e) => e < before.length)];
  const partialBefore = before.length > 0 && !/[.!?…]["»«“”')\]]*\s+$/.test(before);
  const keepB = k + (partialBefore ? 1 : 0);
  const cutB = starts.length - keepB >= 0 ? starts[starts.length - keepB] : 0;
  const ends = [...after.matchAll(END)].map((m) => m.index + m[0].length).filter((e) => e > 0);
  const partialAfter = !(/[.!?…]["»«“”')\]]*$/.test(passage) && (after === "" || /^\s/.test(after)));
  const keepA = k + (partialAfter ? 1 : 0);
  const cutA = ends.length >= keepA ? ends[keepA - 1] : after.length;
  return {
    before: before.slice(cutB),
    after: after.slice(0, cutA).trimEnd(),
    moreBefore: cutB > 0 || clippedBefore,
    moreAfter: cutA < after.length || clippedAfter,
  };
}
