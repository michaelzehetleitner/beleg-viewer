// The side panel: Aussagewerk (by passage / by statement), Belegwerk (search inside the paper,
// the handed-over passage), Notiz (an agent's note). Rendering only; actions come from `act`.
// With several documents open, the Aussagewerk lists are grouped by work, and a Beleg in another
// opened document is reached inside the view instead of in a new one.
import { termRegex } from "./geometry.mjs";
import { checksOf, mismatchedIds, pairMatches } from "./checks.mjs";
import {
  $, $$, D, DOC_IDS, MULTI, PASS, S, ST, act, awPassages, citeOf, esc, passageLabel, stmtKeysOf,
  tagOf, toast, workTitle,
} from "./state.mjs";
import { docKey } from "./works.mjs";
import { EDITS, draftKey, sentenceHtml, wireFassungen } from "./fassung.mjs";
import { SETTINGS, showsCosts, word } from "./settings.mjs";

const MODE_NAMES = { lexical: "Wortlaut", semantic: "Bedeutung", hybrid: "beides" };
const inOpened = () => (MULTI ? "in den geöffneten Dokumenten" : `in diesem ${word("paper")}`);

export function showTab(t) {
  S.tab = t;
  $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === t)));
  for (const name of ["aw", "bw", "nt"]) $(`#body-${name}`).hidden = t !== name;
}

const statusChip = (s) => `<span class="status s-${esc(s)}">${esc(s)}</span>`;
const stmtRow = (key, off = false) =>
  `<li class="stmt" data-stmt="${esc(key)}"><span class="sid">${esc(ST[key].id)}</span><span>${esc(ST[key].text)} ${statusChip(ST[key].status)}${off ? ` <span class="warn" title="Das Zitat dieser Aussage weicht vom heutigen Text an dieser Stelle ab">⚠ Zitat weicht ab</span>` : ""}</span></li>`;

// A Beleg of statement `id` in another document: inside this view when that document is open,
// otherwise a link that opens it.
function otherLink(o, hash, id) {
  const where = `${esc(o.work || o.doc_id || "?")}${o.printed_pages?.length ? `, S. ${esc(o.printed_pages.join("–"))}` : ""}`;
  if (!o.doc_id || o.missing) return `<button disabled title="${o.doc_id ? "nicht in der Bibliothek" : `nennt eine Datei, kein ${word("paper")}`}">${where}</button>`;
  if (id && DOC_IDS.includes(o.doc_id)) {
    return `<button class="inview" data-goto="${esc(docKey(o.doc_id, id))}" data-printed="${esc(o.printed_pages?.[0] ?? "")}" title="liegt in dieser Ansicht: springt zum Beleg im geöffneten Dokument">${where} ↓</button>`;
  }
  return `<a class="btn" href="/viewer/${esc(o.doc_id)}#${esc(hash)}" title="öffnet das andere ${word("paper")}">${where} ↗</a>`;
}

// The door names a Beleg elsewhere by its printed pages only: the passage there on that page.
function goto(key, printed) {
  const s = ST[key];
  if (!s?.passages.length) {
    toast("Diese Aussage ist im geöffneten Dokument nicht geladen", 3000);
    return;
  }
  const i = printed ? s.passages.findIndex((k) => PASS.get(k)?.printed.includes(printed)) : -1;
  act.select({ kind: "st", id: key, i: Math.max(0, i) });
}

function scopeNote() {
  if (!D.aw.some(Boolean)) return `<p class="note">Aussagewerk wird gelesen …</p>`;
  let html = "";
  D.aw.forEach((aw, doc) => {
    const src = aw?.source || {};
    const which = MULTI ? ` (${esc(tagOf(doc))})` : "";
    if (src.kind === "unavailable") html += `<p class="note warn">Aussagewerk nicht erreichbar${which}: ${esc(src.message)}</p>`;
    if (src.kind === "fixture") html += `<p class="note warn">Vorläufige Daten aus einer Fixture${which} (${esc(src.message)}).</p>`;
  });
  const outside = D.aw.reduce((a, aw) => a + (aw?.outside_scope ?? 0), 0);
  if (outside > 0 && !S.includeAll) {
    html += `<p class="note">${outside} weitere ${outside === 1 ? "Aussage" : "Aussagen"} (geparkt oder verworfen) ${outside === 1 ? "hat" : "haben"} hier Belege. <button id="aw-all">auch zeigen</button></p>`;
  } else if (S.includeAll) {
    html += `<p class="note">Mit geparkten und verworfenen Aussagen. <button id="aw-all">nur diskutierbare</button></p>`;
  }
  return html;
}

// #aussage: the one statement, its Belege in every opened document, the rest elsewhere.
function focusBlock() {
  const keys = stmtKeysOf(S.stmt);
  if (!keys.length) {
    return `<div class="focus"><h4>Geöffnet aus dem Aussagewerk</h4><p><span class="sid">${esc(S.stmt)}</span> hat ${inOpened()} keinen Beleg${S.includeAll ? "" : " unter den diskutierbaren Aussagen"}.</p>
      <div class="row"><button id="unfilter">Alle Aussagen zu ${MULTI ? "diesen Dokumenten" : `diesem ${word("paper")}`} zeigen</button></div></div>`;
  }
  const s = ST[keys[0]];
  const here = keys.flatMap((key) => ST[key].passages.map((k, i) => ({ key, i, p: PASS.get(k) })));
  const others = s.others.filter((o) => !DOC_IDS.includes(o.doc_id));
  return `<div class="focus"><h4>Geöffnet aus dem Aussagewerk</h4>
    <p><span class="sid">${esc(s.id)}</span> ${statusChip(s.status)}</p><p><b>${esc(s.text)}</b></p>
    <p class="note">${here.length + others.length} Belege: ${here.length} ${inOpened()}, ${others.length} in anderen ${word("worksIn")}</p>
    <div class="jump">${here.map(({ key, i, p }) => `<button class="here" data-part="${esc(key)}" data-i="${i}">${esc(passageLabel(p))} hier</button>`).join("")}
    ${others.map((o) => otherLink(o, `aussage=${s.id}`)).join("")}</div>
    <div class="row"><button id="unfilter">Alle Aussagen zu ${MULTI ? "diesen Dokumenten" : `diesem ${word("paper")}`} zeigen</button></div></div>`;
}

function passageCard(p) {
  // Each statement's quote is checked on its own; the place is shared, the check is not. The
  // checks name statements by their id; the list below by their key in this document.
  const stale = p.kind === "passage" ? mismatchedIds(p) : [];
  const diffs = stale.flatMap((id) => checksOf(p, id).filter((c) => c.diff));
  return `<div class="card" data-key="${esc(p.key)}"><div class="meta"><span class="pg">${esc(passageLabel(p))}</span><span>${p.statements.length} ${p.statements.length === 1 ? "Aussage" : "Aussagen"}</span>${p.kind === "cell" ? `<span>Tabellenzelle</span>` : ""}${p.certain ? "" : `<span class="warn" title="Lage auf der Seite geschätzt">≈</span>`}</div>
    <div class="quote">${esc(p.text ?? p.quote ?? p.message ?? "")}</div>${stale.length ? `<p class="note warn">Das Zitat ${stale.length === 1 ? `von ${esc(stale[0])} weicht` : `von ${stale.length} Aussagen weicht`} vom heutigen Text an dieser Stelle ab.</p>` : ""}${
    diffs.map((c) => `<div class="diff"><b>${esc(c.statement)}</b>: Zitat <del>rot</del>, PDF <ins>grün</ins><br>${diffHtml(c.diff)}</div>`).join("")}${p.message ? `<p class="note warn">${esc(p.message)}</p>` : ""}<ul class="stmts">${p.statements.map((key) => stmtRow(key, stale.includes(ST[key]?.id))).join("")}</ul></div>`;
}

function stmtCard(key) {
  const s = ST[key];
  return `<div class="card" data-stmt="${esc(key)}"><div class="meta"><span class="sid">${esc(s.id)}</span>${statusChip(s.status)}<span>${s.passages.length} ${s.passages.length === 1 ? "Beleg" : "Belege"} hier${s.others.length ? ` · ${s.others.length} anderswo` : ""}</span></div>
    <div>${esc(s.text)}</div><div class="jump">${s.passages.map((k, i) => `<button class="here" data-i="${i}">${esc(passageLabel(PASS.get(k)))}</button>`).join("")}${s.others.map((o) => otherLink(o, `aussage=${s.id}`, s.id)).join("")}</div></div>`;
}

export function renderAw() {
  const body = $("#body-aw");
  const ids = D.awIds;
  const passages = awPassages();
  const nStatements = new Set(ids.map((key) => ST[key].id)).size;
  const nBelege = ids.reduce((a, key) => a + ST[key].passages.length, 0);
  let html = S.stmt ? focusBlock() : "";
  html += `<p class="summary">${nStatements} ${nStatements === 1 ? "Aussage stützt" : "Aussagen stützen"} sich mit ${nBelege} Belegen auf ${passages.length} Stellen ${MULTI ? `der ${DOC_IDS.length} geöffneten Dokumente` : `dieses ${word("papers")}`}.</p>${scopeNote()}
    <div class="seg"><button data-group="stelle" aria-pressed="${S.group === "stelle"}">nach Stelle</button><button data-group="aussage" aria-pressed="${S.group === "aussage"}">nach Aussage</button></div>`;
  const only = S.stmt ? new Set(stmtKeysOf(S.stmt)) : null;
  DOC_IDS.forEach((_, doc) => {
    let part = "";
    if (S.group === "stelle") {
      for (const p of passages) {
        if (p.doc === doc && (!only || p.statements.some((k) => only.has(k)))) part += passageCard(p);
      }
    } else {
      for (const key of ids) if (ST[key].doc === doc && (!only || only.has(key))) part += stmtCard(key);
    }
    if (MULTI) {
      html += `<h5 class="workgroup" data-doc="${doc}" title="zu diesem ${word("work")} springen">${esc(workTitle(D.docs[doc]))}</h5>${part || `<p class="note">Nichts in diesem Dokument.</p>`}`;
    } else html += part;
  });
  body.innerHTML = html;
  $("#unfilter", body)?.addEventListener("click", () => act.go("kapitel"));
  $("#aw-all", body)?.addEventListener("click", () => act.reloadAussagewerk(!S.includeAll));
  $$("[data-group]", body).forEach((b) => (b.onclick = () => { S.group = b.dataset.group; renderAw(); }));
  $$(".workgroup", body).forEach((h) => (h.onclick = () => act.scrollToWork(+h.dataset.doc)));
  $$("[data-goto]", body).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); goto(b.dataset.goto, b.dataset.printed); }));
  $$(".card[data-key]", body).forEach((c) => (c.onclick = (e) => {
    const st = e.target.closest(".stmt");
    if (st) act.select({ kind: "st", id: st.dataset.stmt, i: ST[st.dataset.stmt].passages.indexOf(c.dataset.key) });
    else act.select({ kind: "aw", id: c.dataset.key });
  }));
  $$(".card[data-stmt]", body).forEach((c) => (c.onclick = (e) => {
    if (e.target.closest("a")) return;
    const j = e.target.closest("[data-i]");
    act.select({ kind: "st", id: c.dataset.stmt, i: j ? +j.dataset.i : 0 });
  }));
  $$(".focus .here", body).forEach((b) => (b.onclick = () => act.select({ kind: "st", id: b.dataset.part, i: +b.dataset.i })));
}

function snippet(text, query) {
  const re = termRegex(query);
  const m = re?.exec(text);
  const at = m ? m.index : 0;
  const from = Math.max(0, at - 90);
  const to = Math.min(text.length, at + 240);
  const cut = (from ? "… " : "") + text.slice(from, to) + (to < text.length ? " …" : "");
  return re ? esc(cut).replace(termRegex(query), "<mark>$&</mark>") : esc(cut);
}

// The mode switch: one button per mode the profile offers (/api/settings `modes`); none when it
// offers lexical search only (features.embeddings = off).
export function modesHtml(modes, mode) {
  if (modes.length < 2) return "";
  const meaningTitle = SETTINGS.embeddings === "ollama" ? "Lokale Suche: keine API-Kosten" : "Einbettung der Anfrage: kostet (Betrag steht nach der Suche da)";
  return `<div class="seg" id="modes">${modes.map((m) => `<button data-mode="${m}" aria-pressed="${m === mode}" title="${m === "lexical" ? "kostenlos" : meaningTitle}">${MODE_NAMES[m]}</button>`).join("")}</div>`;
}

export function renderBw() {
  const body = $("#body-bw");
  const s = S.search;
  let html = "";
  if (S.handed) {
    const h = S.handed;
    const n = h.statements?.length ?? 0;
    html += `<div class="focus bwf"><h4>Aus einem ${word("thread")} übergeben</h4><p class="quote" style="-webkit-line-clamp:8">${esc(h.text)}</p>
      <p><b>${esc(citeOf(h))}</b>${MULTI ? ` <span class="note">(${esc(tagOf(h.doc))})</span>` : ""}</p><div class="row"><button id="copy-cite">Zitat kopieren</button>
      ${n ? `<button id="show-aw">Im Aussagewerk: ${n} ${n === 1 ? "Aussage stützt" : "Aussagen stützen"} sich auf diese Stelle</button>` : `<span class="note">Keine Aussage des Aussagewerks stützt sich auf diese Stelle.</span>`}</div></div>`;
  }
  // The modes the profile offers (/api/settings): with embeddings off, lexical only and no switch.
  const modes = SETTINGS.modes.filter((m) => m in MODE_NAMES);
  const mode = [s?.mode, S.searchMode].find((m) => modes.includes(m)) ?? "lexical";
  const doc = s?.doc ?? S.searchDoc;
  const docs = MULTI ? `<select id="q-doc" aria-label="Dokument, in dem gesucht wird">${DOC_IDS.map((_, i) => `<option value="${i}"${i === doc ? " selected" : ""}>${esc(tagOf(i))}</option>`).join("")}</select>` : "";
  html += `<div class="search">${docs}<input id="q" placeholder="${MULTI ? "Im Dokument suchen …" : `Im ${word("paper")} suchen …`}" value="${esc(s?.query ?? "")}"><button id="qgo">Suchen</button></div>
    <div class="search also-row" ${mode === "lexical" ? "hidden" : ""}><input id="q-also" placeholder="auch als (andere Sprache, für die Bedeutung)" value="${esc((s?.also ?? []).join(" | "))}"></div>
    ${modesHtml(modes, mode)}
    <div id="bw-msg"></div><div id="bw-nav"></div><div id="hits"></div>`;
  body.innerHTML = html;
  $("#copy-cite", body)?.addEventListener("click", () => {
    navigator.clipboard?.writeText(`„${S.handed.text}“ (${citeOf(S.handed)})`);
    toast("Zitat mit Seite kopiert");
  });
  $("#show-aw", body)?.addEventListener("click", () => act.showHandedStatements());
  $(".focus.bwf", body)?.addEventListener("click", (e) => { if (!e.target.closest("button")) act.select({ kind: "handed" }); });
  $$("#modes button", body).forEach((b) => (b.onclick = () => {
    S.searchMode = b.dataset.mode;
    $$("#modes button", body).forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    $(".also-row", body).hidden = b.dataset.mode === "lexical";
  }));
  $("#q-doc", body)?.addEventListener("change", (e) => (S.searchDoc = +e.target.value));
  const run = () => {
    const q = $("#q", body).value.trim();
    if (!q) return;
    const also = ($("#q-also", body)?.value || "").split("|").map((x) => x.trim()).filter(Boolean);
    act.runSearch(q, modes.includes(S.searchMode) ? S.searchMode : mode, also, MULTI ? +$("#q-doc", body).value : 0);
  };
  $("#qgo", body).onclick = run;
  for (const input of $$("#q, #q-also", body)) input.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") run(); };
  if (S.searchError) $("#bw-msg", body).innerHTML = `<p class="note warn">${esc(S.searchError)}</p>`;
  if (s) {
    $("#hits", body).innerHTML = s.hits.map((h, i) => `<div class="card bwc" data-hit="${i}"><div class="meta"><span class="rank">${i + 1}</span><span class="pg">${esc(passageLabel({ ...h, doc: s.doc }))}</span><span>${esc(h.heading.at(-1) ?? "")}</span>${h.certain ? "" : `<span class="warn" title="Lage auf der Seite geschätzt">≈</span>`}</div>
      <div class="quote">${snippet(h.text, s.query)}</div></div>`).join("") || `<p class="note">Kein Treffer ${MULTI ? `in ${esc(tagOf(s.doc))}` : `in diesem ${word("paper")}`} (${esc(MODE_NAMES[s.mode])}).</p>`;
    $$("#hits .card", body).forEach((c) => (c.onclick = () => act.select({ kind: "bw", id: +c.dataset.hit })));
    renderBwNav();
  }
}

export function renderBwNav() {
  const s = S.search;
  const nav = $("#bw-nav");
  if (!s || !nav) return;
  const i = S.sel?.kind === "bw" ? S.sel.id : -1;
  const c = s.cost;
  const spend = s.mode === "lexical" || !showsCosts() ? "" : ` · ${c.input_tokens} Tokens, $${c.spend_usd.toFixed(5)}`;
  nav.innerHTML = `<div class="nav"><span>${s.hits.length} Treffer · ${MODE_NAMES[s.mode]} · ${c.search_ms} ms${spend}</span><span class="sp"></span><button id="hp" aria-label="voriger Treffer">‹</button><span>${i >= 0 ? i + 1 : "–"} / ${s.hits.length}</span><button id="hn" aria-label="nächster Treffer">›</button></div>`;
  $("#hp").onclick = () => act.step(-1);
  $("#hn").onclick = () => act.step(1);
}

function diffHtml(runs) {
  const keep = (text, where) => {
    const w = text.split(" ");
    if (w.length <= 8) return esc(text);
    return where === "head" ? `… ${esc(w.slice(-4).join(" "))}` : where === "tail" ? `${esc(w.slice(0, 4).join(" "))} …`
      : `${esc(w.slice(0, 3).join(" "))} … ${esc(w.slice(-3).join(" "))}`;
  };
  return runs.map(([op, text], i) => op === "=" ? keep(text, i === 0 ? "head" : i === runs.length - 1 ? "tail" : "mid")
    : op === "-" ? `<del>${esc(text)}</del>` : op === "+" ? `<ins>${esc(text)}</ins>` : `<i>${esc(text)}</i>`).join(" ");
}

// A note box's sentence: a draft in its current Fassung (editable while it waits, the earlier
// ones in a fold), a statement of the store, the agent's commentary, or the older form.
function boxSentenceHtml(b) {
  const lang = b.draft?.text_lang ?? b.statement?.text_lang;
  const words = b.text
    ? `<div class="nt-words"${lang ? ` lang="${esc(lang)}"` : ""}>${esc(b.text)}</div>`
    : `<div class="nt-words none">${esc(b.problem ?? "kein Wortlaut")}</div>`;
  const comment = b.comment ? `<div class="nt-comment"><b>${word("agentComment")}:</b> ${esc(b.comment)}</div>` : "";
  if (b.kind === "ref" && b.draft?.found) return sentenceHtml(b.draft, words) + comment;
  if (b.kind === "ref") return `${words}<div class="fz-bar">${esc(b.ref.list)} · ${esc(b.ref.label)}</div>${comment}`;
  if (b.kind === "statement") {
    return `${words}<div class="fz-bar">Aussage ${esc(b.statement_id)}${b.statement?.status ? ` · ${esc(b.statement.status)}` : ""} · im Aussagewerk, hier nicht bearbeitbar</div>${comment}`;
  }
  if (b.kind === "legacy") return `${words}<div class="nt-legacy">Satz in der Notiz selbst (ältere Form): nicht im Warteraum, nicht bearbeitbar</div>`;
  return words;
}

const boxKind = (b) => (b.kind === "ref" ? `Entwurf ${b.ref.list} · ${b.ref.label}`
  : { statement: "Aussage des Aussagewerks", comment: word("agentComment"), legacy: "ältere Form" }[b.kind] ?? "");

// "Satz ändern" on a margin card: the box's card in the side panel, its sentence open.
export function editBox(boxId) {
  const b = D.noteData?.boxes.find((x) => x.id === boxId);
  if (!b?.draft?.editable) return;
  const key = draftKey(b.draft);
  if (!EDITS.get(key)?.open) {
    EDITS.set(key, { open: true, text: b.draft.text ?? "", base: { wording: b.draft.wording, text: b.draft.text ?? "" },
                     conflict: null, message: "", bad: false });
  }
  if ($("main").classList.contains("nopanel")) $("#t-panel").click();
  showTab("nt");
  renderNote();
  const field = $(`#body-nt [data-fz="${CSS.escape(key)}"] .fz-text`);
  field?.scrollIntoView({ block: "center" });
  field?.focus();
}

export function renderNote() {
  const body = $("#body-nt");
  const note = D.noteData;
  wireFassungen(body, {
    page: { where: "viewer", get name() { return D.noteData?.name; } },
    draftOf: (key) => D.noteData?.boxes.find((b) => b.draft && draftKey(b.draft) === key)?.draft,
    rerender: () => renderNote(),
    reload: () => act.reloadNote(),
  });
  if (!note) {
    body.innerHTML = `<p class="summary">${S.noteError ? `<span class="warn">${esc(S.noteError)}</span><br>` : ""}${word("noNote")}</p><div id="note-list"></div>`;
    act.listNotes?.();
    return;
  }
  const c = note.counts;
  let html = `<div class="focus ntf"><h4>${word("agentNote")}</h4><p><b>${esc(note.title)}</b></p><p class="note">${esc(note.origin)}</p>
    <p class="note">${note.boxes.length} Boxen · ${c.belege} Belege, ${c.here} ${inOpened()}, ${c.elsewhere} in anderen${c.mismatch ? ` · <span class="warn">${c.mismatch} ${c.mismatch === 1 ? "Zitat stimmt" : "Zitate stimmen"} nicht</span>` : " · alle geprüften Zitate stimmen"}${c.unchecked ? ` · <span class="warn">${c.unchecked} nicht prüfbar</span>` : ""}</p>
    <div class="row"><button id="show-json">JSON-Datei zeigen</button><span class="note">${esc(note.file)}</span></div><pre class="json" id="json" hidden>${esc(note.raw)}</pre></div>`;
  for (const b of note.boxes) {
    // The box's passages in every opened document that holds some (one ST entry per document),
    // each with this box's own check there (another box may cite the same range differently).
    const here = b.parts.flatMap((key) => ST[key].passages.map((k, i) => ({ key, i, p: PASS.get(k) })));
    const ok = here.map(({ p }) => pairMatches(p, b.id));
    const diffs = here.flatMap(({ p }) => checksOf(p, b.id).filter((c) => c.diff).map((c) => ({ p, c })));
    const notes = here.flatMap(({ p }) => checksOf(p, b.id).filter((c) => c.message && !c.diff));
    html += `<div class="card ntc" data-stmt="${esc(b.parts[0] ?? b.id)}" data-parts="${esc(b.parts.join(" "))}"><div class="meta"><span class="sid nt">Box ${b.n}</span><span>${esc(boxKind(b))}</span><span>${here.length} hier${b.others.length ? ` · ${b.others.length} in anderen ${word("worksIn")}` : ""}</span></div>
      ${boxSentenceHtml(b)}
      <div class="jump">${here.map(({ key, i, p }, j) => `<button class="here nt${ok[j] ? "" : " bad"}" data-part="${esc(key)}" data-i="${i}" title="${ok[j] ? "Zitat stimmt mit dem Text an dieser Stelle überein" : esc(checksOf(p, b.id).find((c) => c.message)?.message || "Zitat weicht vom Text an dieser Stelle ab")}">${esc(passageLabel(p))} ${ok[j] ? "✓" : "⚠"}</button>`).join("")}
      ${b.others.map((o) => o.doc_id && !(o.message || "").includes("not in the library")
        ? `<a class="btn${o.matches ? "" : " bad"}" href="/viewer/${esc(o.doc_id)}#notiz=${esc(note.name)}" title="öffnet das andere ${word("paper")} mit derselben Notiz">${esc(o.work || o.doc_id)}${o.printed_pages?.length ? `, S. ${esc(o.printed_pages.join("–"))}` : ""} ${o.matches ? "✓" : "⚠"} ↗</a>`
        : `<button disabled class="bad" title="${esc(o.message || "")}">${esc(o.doc_id || "?")} ⚠</button>`).join("")}</div>
      ${diffs.map(({ p, c }) => `<div class="diff"><b>Zitat stimmt nicht</b> (${esc(passageLabel(p))}): Notiz <del>rot</del>, PDF <ins>grün</ins><br>${diffHtml(c.diff)}</div>`).join("")}
      ${notes.map((c) => `<div class="diff">${esc(c.message)}</div>`).join("")}
      ${b.others.filter((o) => o.message).map((o) => `<div class="diff">${esc(o.doc_id || "?")}: ${esc(o.message)}</div>`).join("")}</div>`;
  }
  body.innerHTML = html;
  $("#show-json", body).onclick = () => { const j = $("#json"); j.hidden = !j.hidden; };
  $$(".card.ntc", body).forEach((c) => (c.onclick = (e) => {
    if (e.target.closest("a, button:disabled, .fz, .nt-comment")) return;
    const j = e.target.closest("[data-i]");
    const key = j?.dataset.part ?? c.dataset.parts.split(" ")[0];
    if (ST[key]?.passages.length) act.select({ kind: "st", id: key, i: j ? +j.dataset.i : 0 });
  }));
}
