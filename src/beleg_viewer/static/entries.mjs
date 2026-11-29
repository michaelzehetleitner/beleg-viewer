// The entries (the hand-over links; README.md) and the data behind them: what the URL hash asks
// for, the requests per opened document, the banner, and repainting after a change.
//
// /viewer/<doc_id>#kapitel | #stelle=<start>:<end> | #aussage=<statement id> | #suche=<query> |
// #notiz=<note file stem>. With several documents (/viewer/<doc_id>+<doc_id>+…) #kapitel shows
// everything of every document; #stelle= and #suche= mean the first document unless their value
// starts with "<doc_id>:"; #aussage= finds the statement in whichever opened document carries a
// Beleg for it; #notiz= shows the note's boxes in every opened document that has passages of it.
import * as cards from "./cards.mjs";
import * as layers from "./layers.mjs";
import * as overview from "./overview.mjs";
import * as panel from "./panel.mjs";
import {
  $, D, DOC_IDS, MULTI, PASS, S, ST, act, citeOf, costLine, esc, getJSON, noteBoxIds, stmtKeysOf,
  tagOf, takeAussagewerk, takeNote, toast,
} from "./state.mjs";
import { docPrefix, splitDocPrefix } from "./works.mjs";
import { showsCosts, word } from "./settings.mjs";

const opened = () => (MULTI ? `diesen ${DOC_IDS.length} Dokumenten` : `diesem ${word("paper")}`);

// Ask the door about every opened document and take the answers; a document whose door call
// fails answers "unavailable". Never rejects, never paints (the pages may not be there yet).
export async function fetchAussagewerk(includeAll) {
  S.includeAll = includeAll;
  await Promise.all(DOC_IDS.map(async (id, doc) => {
    try {
      takeAussagewerk(doc, await getJSON(`/api/aussagewerk/${id}${includeAll ? "?all=1" : ""}`));
    } catch (error) {
      takeAussagewerk(doc, { statements: [], passages: [], outside_scope: 0,
                             source: { kind: "unavailable", message: error.message } });
    }
  }));
}

export async function loadAussagewerk(includeAll) {
  await fetchAussagewerk(includeAll);
  if (S.handed) S.handed.statements = statementsOn(S.handed);
  layers.paintAussagewerk();
}

export async function reloadAussagewerk(includeAll) {
  await loadAussagewerk(includeAll);
  refresh();
}

// The Aussagewerk statements (keys) whose Belege overlap a handed-over range in its document.
function statementsOn(range) {
  const keys = new Set();
  for (const p of PASS.values()) {
    if (p.layer === "aw" && p.doc === range.doc && p.start != null && p.start < range.end && p.end > range.start) {
      p.statements.forEach((key) => keys.add(key));
    }
  }
  return [...keys];
}

export async function runSearch(query, mode = "lexical", also = [], doc = 0) {
  S.searchError = null;
  S.searchDoc = doc;
  const params = new URLSearchParams({ q: query, mode, limit: "10" });
  for (const a of also) params.append("also", a);
  $("#bw-msg") && ($("#bw-msg").innerHTML = `<p class="note">sucht …</p>`);
  try {
    S.search = { ...(await getJSON(`/api/search/${DOC_IDS[doc]}?${params}`)), doc };
  } catch (error) {
    S.search = null;
    S.searchError = `Die Suche ging nicht: ${error.message}`;
    panel.renderBw();
    return;
  }
  const prefix = docPrefix(DOC_IDS, doc);
  if (decodeURIComponent(location.hash.slice(1)) !== `suche=${prefix}${query}`) {
    history.pushState(null, "", `#suche=${prefix}${encodeURIComponent(query)}`);
  }
  await applyHash();
}

async function runSearchQuiet(query, doc) {
  S.searchDoc = doc;
  try {
    const params = new URLSearchParams({ q: query, mode: "lexical", limit: "10" });
    S.search = { ...(await getJSON(`/api/search/${DOC_IDS[doc]}?${params}`)), doc };
  } catch (error) {
    S.search = null;
    S.searchError = `Die Suche ging nicht: ${error.message}`;
  }
}

// The note, read once per opened document (each answer checks every Beleg of the note).
async function loadNote(name) {
  const got = await Promise.all(DOC_IDS.map((id) =>
    getJSON(`/api/note/${encodeURIComponent(name)}?doc=${id}`).catch((error) => error)));
  const failed = got.filter((g) => g instanceof Error);
  if (failed.length === got.length) {
    takeNote(null);
    S.noteError = `Notiz „${name}“: ${failed[0].message}`;
    return;
  }
  if (failed.length) toast(`Notiz in ${failed.length} Dokument(en) nicht lesbar: ${failed[0].message}`, 4000);
  takeNote(got.map((g) => (g instanceof Error ? null : g)));
}

// After the owner's new Fassung was written: the note read again, as on its next load (the door's
// current Fassung, the earlier ones, the Belege checked anew), and drawn again.
export async function reloadNote() {
  const name = D.noteData?.name;
  if (!name) return;
  await loadNote(name);
  refresh();
  if (S.sel) act.select(S.sel, { scroll: false });
}

export async function listNotes() {
  const box = $("#note-list");
  if (!box) return;
  try {
    const { notes } = await getJSON("/api/notes");
    box.innerHTML = notes.length ? `<p class="note">Notizen im Ordner:</p><div class="jump">${notes.map((n) =>
      `<a class="btn" href="#notiz=${esc(n)}">${esc(n)}</a>`).join("")}</div>` : `<p class="note">Der Notizordner ist leer.</p>`;
  } catch {
    box.innerHTML = "";
  }
}

export function banner() {
  const url = `/viewer/${DOC_IDS.join("+")}#${decodeURIComponent(location.hash.slice(1)) || "kapitel"}`;
  let from = "";
  let what = "";
  const n = new Set(D.awIds.map((key) => ST[key].id)).size;
  if (S.mode === "stelle" && S.handed) {
    const k = S.handed.statements?.length ?? 0;
    from = `Aus einem ${word("thread")}`;
    what = `Eine Stelle, <b>${esc(citeOf(S.handed))}</b>${MULTI ? ` (${esc(tagOf(S.handed.doc))})` : ""}, blau markiert.${k ? ` Das Aussagewerk kennt ${k} ${k === 1 ? "Aussage, die sich" : "Aussagen, die sich"} auf diese Stelle ${k === 1 ? "stützt" : "stützen"}. <button id="b-aw">zeigen</button>` : ""}`;
  } else if (S.mode === "aussage") {
    const keys = stmtKeysOf(S.stmt);
    const s = keys.length ? ST[keys[0]] : null;
    const here = keys.reduce((a, key) => a + ST[key].passages.length, 0);
    const other = s ? s.others.filter((o) => !DOC_IDS.includes(o.doc_id)).length : 0;
    const where = MULTI && keys.length ? ` (${keys.map((key) => esc(tagOf(ST[key].doc))).join(", ")})` : "";
    from = "Aus dem Aussagewerk";
    what = s ? `<span class="sid">${esc(s.id)}</span> <b>${esc(s.text)}</b> · ${here} von ${here + other} Belegen liegen in ${opened()}${where}`
      : `<span class="sid">${esc(S.stmt)}</span> hat in ${opened()} keinen Beleg.`;
  } else if (S.mode === "suche" && S.search) {
    from = "Belegwerk-Suche";
    what = `„${esc(S.search.query)}“ in ${MULTI ? esc(tagOf(S.search.doc)) : `diesem ${word("paper")}`} · ${S.search.hits.length} Treffer, blau markiert`;
  } else if (S.mode === "notiz") {
    from = word("agentNote");
    const note = D.noteData;
    const bad = note ? note.counts.mismatch : 0;
    what = note ? `<b>${esc(note.title)}</b> · ${note.boxes.length} Boxen, violett; Linien führen zu ihren Belegen${bad ? ` · <span class="warn">${bad} ${bad === 1 ? "Zitat stimmt" : "Zitate stimmen"} nicht mit dem PDF überein (rot gestrichelt)</span>` : ""}`
      : `<span class="warn">${esc(S.noteError || "Notiz nicht gefunden")}</span>`;
  } else {
    from = "Lesen";
    what = D.aw.some(Boolean) ? `${n} ${n === 1 ? "Aussage" : "Aussagen"} aus dem Aussagewerk ${n === 1 ? "stützt" : "stützen"} sich auf Stellen ${MULTI ? `dieser ${DOC_IDS.length} Dokumente` : `dieses ${word("papers")}`} (gelb). Die Zahl am linken Rand sagt, wie viele Aussagen an einer Stelle hängen; rechts stehen die Aussagen als Karten, Linien führen zu ihren Belegen.`
      : "Aussagen werden aus dem Aussagewerk gelesen …";
  }
  const uncertain = D.docs.reduce((a, d) => a + d.uncertain_pages.length, 0);
  if (uncertain) {
    const reason = D.docs.flatMap((d) => d.frames).find((f) => !f.certain)?.reason ?? "";
    what += ` <span class="note" title="${esc(reason)}">· ${uncertain} ${uncertain === 1 ? "Seite" : "Seiten"} mit geschätzter Lage der Markierungen</span>`;
  }
  $("#banner").innerHTML = `<span class="from">${from}</span><span class="what">${what}</span><span class="url">Übergabe-Link: <code>${esc(url)}</code>${showsCosts() ? `<span class="cost" id="cost" title="Anfragen dieser Seite an den Viewer${MULTI ? `, summiert über ${DOC_IDS.length} Dokumente` : ""}; der Server protokolliert jede einzeln">${esc(costLine())}</span>` : ""}</span>`;
  $("#b-aw")?.addEventListener("click", showHandedStatements);
}

export function costChanged() {
  const el = $("#cost");
  if (el) el.textContent = costLine();
}

export function showHandedStatements() {
  act.setLayer("aw", true);
  panel.showTab("aw");
  const h = S.handed;
  const key = [...PASS.values()].find((p) => p.layer === "aw" && p.doc === h.doc && p.start != null &&
    p.start < h.end && p.end > h.start)?.key;
  if (key) act.select({ kind: "aw", id: key });
}

function parseHash() {
  const raw = decodeURIComponent(location.hash.slice(1) || "kapitel");
  const at = raw.indexOf("=");
  return at < 0 ? [raw, null] : [raw.slice(0, at), raw.slice(at + 1)];
}

function notOpen(docId) {
  toast(`${docId} ist in dieser Ansicht nicht geöffnet`, 4000);
}

async function takeStelle(v) {
  const t = splitDocPrefix(v ?? "", DOC_IDS);
  const m = /^(\d+):(\d+)$/.exec(t.rest);
  if (t.doc < 0) notOpen(t.docId);
  const range = m && t.doc >= 0 ? { doc: t.doc, start: +m[1], end: +m[2] } : null;
  const h = S.handed;
  if (range && !(h && h.doc === range.doc && h.start === range.start && h.end === range.end)) {
    try {
      const got = await getJSON(`/api/locate/${DOC_IDS[range.doc]}?start=${range.start}&end=${range.end}`);
      S.handed = { ...got, doc: range.doc, key: `h:${range.doc}:${got.start}:${got.end}` };
      S.handed.statements = statementsOn(S.handed);
    } catch (error) {
      toast(`Stelle nicht lesbar: ${error.message}`, 4000);
      S.handed = null;
    }
  }
  if (!range || !S.handed) S.mode = "kapitel";
}

export async function applyHash() {
  const [k, v] = parseHash();
  S.mode = ["stelle", "aussage", "suche", "notiz"].includes(k) ? k : "kapitel";
  S.stmt = S.mode === "aussage" ? v : null;
  S.noteError = null;
  if (S.mode === "stelle") await takeStelle(v);
  else S.handed = null;
  if (S.mode === "aussage" && !stmtKeysOf(S.stmt).length && !S.includeAll &&
      D.aw.some((aw) => aw?.outside_scope > 0)) {
    await loadAussagewerk(true);
  }
  if (S.mode === "suche") {
    const t = splitDocPrefix(v ?? "", DOC_IDS);
    if (t.doc < 0) {
      notOpen(t.docId);
      S.search = null;
    } else if (!S.search || S.search.query !== t.rest || S.search.doc !== t.doc) {
      await runSearchQuiet(t.rest, t.doc);
    }
  } else S.search = null;
  if (S.mode === "notiz") {
    if (!D.noteData || D.noteData.name !== v) await loadNote(v);
  } else takeNote(null);
  act.setLayer("aw", S.mode === "kapitel" || S.mode === "aussage");
  act.setLayer("bw", true);
  act.setLayer("nt", true);
  refresh();
  panel.showTab(S.mode === "stelle" || S.mode === "suche" ? "bw" : S.mode === "notiz" ? "nt" : "aw");
  act.select(null);
  setTimeout(() => {
    const stmt = S.mode === "aussage" ? stmtKeysOf(S.stmt).find((key) => ST[key].passages.length) : null;
    if (S.mode === "stelle") act.select({ kind: "handed" });
    else if (stmt) act.select({ kind: "st", id: stmt, i: 0 });
    else if (S.mode === "suche" && S.search?.hits.length) act.select({ kind: "bw", id: 0 });
    else if (S.mode === "notiz" && noteBoxIds().length) act.select({ kind: "st", id: noteBoxIds()[0], i: 0 });
    else if (S.mode === "kapitel") $("#stage").scrollTo({ top: 0 });
  }, 60);
}

export function refresh() {
  layers.applyStatementFilter();
  layers.paintSearch();
  layers.paintHanded();
  layers.paintNotes();
  overview.paint();
  panel.renderAw();
  panel.renderBw();
  panel.renderNote();
  banner();
  cards.layoutCards();
  act.updatePageInfo();
}
