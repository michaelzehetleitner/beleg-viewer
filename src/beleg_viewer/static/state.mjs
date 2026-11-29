// Shared state of the viewer page. Modules read and change `S` and the data maps; they reach
// each other's actions through `act`, which main.mjs fills at boot (no import cycles).
//
// The page shows one document or several in one scroll (/viewer/<doc_id>+<doc_id>+…). Every
// per-document answer (doc, aussagewerk, note) is kept per document, in address order, and
// passages, statements and note boxes of all documents share one map each, keyed with their
// document: "<doc_id>/<key>" (works.mjs docKey). A statement with Belege in two opened
// documents is two entries, one beside each document's pages.
import { pagesLabel } from "./geometry.mjs";
import { docKey, docTag, parseDocIds } from "./works.mjs";
import { SETTINGS } from "./settings.mjs";

export const DOC_IDS = parseDocIds(location.pathname);
export const DOC_ID = DOC_IDS[0] ?? null; // the first opened document (the single view's paper)
export const MULTI = DOC_IDS.length > 1;

export const S = {
  mode: "kapitel", // kapitel | stelle | aussage | suche | notiz
  stmt: null, // #aussage: the one statement shown (its id, in every opened document)
  handed: null, // #stelle: the handed-over passage, with its document `doc`
  note: null, // #notiz: the open note's name
  search: null, // the current search result, with its document `doc`
  searchDoc: 0, // the document the panel's search box searches
  sel: null, // {kind: "aw"|"st"|"bw"|"handed", id, i}
  tab: "aw",
  group: "stelle",
  layers: { aw: true, bw: true, nt: true },
  floats: true,
  thumbs: false, // the thumbnail strip instead of the rail
  includeAll: false,
  scale: 1,
  fit: true,
};

// The data, per opened document in address order, and the shared maps.
export const D = {
  docs: [], // /api/doc payloads
  doc: null, // the first of them
  aw: [], // /api/aussagewerk payloads (null until read)
  awIds: [], // statement keys, document by document
  notes: [], // /api/note payloads of the open note (null for a document that failed)
  noteData: null, // the open note as a whole (mergeNote)
};
export const PASS = new Map(); // "<doc_id>/<key>" -> passage {key, local, doc, docId, layer, pages, statements, ...}
export const ST = {}; // "<doc_id>/<id>" -> statement or note box {key, id, doc, docId, layer, text, passages, others, ...}

// What the page's requests cost, summed over its documents (the server logs each one).
export const COST = { requests: 0, bytes: 0, door_ms: 0, place_ms: 0, check_ms: 0, search_ms: 0,
                      input_tokens: 0, spend_usd: 0 };

export const act = {}; // select, go, setLayer, showTab, ... (main.mjs)

export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const esc = (s) =>
  String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

export const layerOf = (key) => (ST[key]?.layer === "nt" ? "nt" : "aw");
export const keyLayer = (key) => PASS.get(key)?.layer ?? "aw";

// Whether a work label is followed by the title: not in the legal variant, whose work label is
// the title itself (library.py), so it is not shown twice.
export const titled = () => SETTINGS.variant !== "legal";
export const workTitle = (d) => (d ? `${d.work}${d.title && titled() ? ` · ${d.title}` : ""}` : "?");
export const tagOf = (doc) => docTag(D.docs[doc ?? 0], SETTINGS.variant);

// A passage's pages, printed first; among several documents with the document's short name.
export const passageLabel = (p) => {
  const pages = pagesLabel(p.pages.map((g) => g.page_index), p.printed);
  return MULTI && p.doc != null ? `${tagOf(p.doc)}, ${pages}` : pages;
};
export const citeOf = (p) =>
  `${D.docs[p.doc ?? 0]?.work ?? "?"}, ${pagesLabel(p.pages.map((g) => g.page_index), p.printed)}`;

export async function getJSON(url) {
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  const text = await response.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    body = { error: `HTTP ${response.status}` };
  }
  COST.requests += 1;
  COST.bytes += Number(response.headers.get("Content-Length")) || text.length;
  for (const k of ["door_ms", "place_ms", "check_ms", "search_ms", "input_tokens", "spend_usd"]) {
    COST[k] += Number(body?.cost?.[k]) || 0;
  }
  act.costChanged?.();
  if (!response.ok) throw new Error(body.error || `HTTP ${response.status}`);
  return body;
}

export function toast(message, ms = 1800) {
  const t = $("#toast");
  t.textContent = message;
  t.style.display = "block";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.style.display = "none"), ms);
}

// Put one document's Aussagewerk answer into the shared maps (statements, then their passages).
export function takeAussagewerk(doc, payload) {
  const docId = DOC_IDS[doc];
  for (const [key, p] of [...PASS]) if (p.layer === "aw" && p.doc === doc) PASS.delete(key);
  for (const key of Object.keys(ST)) if (ST[key].layer === "aw" && ST[key].doc === doc) delete ST[key];
  D.aw[doc] = payload;
  for (const p of payload.passages) {
    const key = docKey(docId, p.key);
    PASS.set(key, { ...p, key, local: p.key, doc, docId, layer: "aw",
                    statements: p.statements.map((id) => docKey(docId, id)) });
  }
  for (const s of payload.statements) {
    const key = docKey(docId, s.id);
    ST[key] = { ...s, key, doc, docId, layer: "aw", passages: s.passages.map((k) => docKey(docId, k)) };
  }
  D.awIds = DOC_IDS.flatMap((id, i) => (D.aw[i]?.statements ?? []).map((s) => docKey(id, s.id)));
}

// Put a note into the shared maps: per document its passages there and one entry per box
// (null clears the note). `payloads` holds /api/note's answer per opened document.
export function takeNote(payloads) {
  for (const [key, p] of [...PASS]) if (p.layer === "nt") PASS.delete(key);
  for (const key of Object.keys(ST)) if (ST[key].layer === "nt") delete ST[key];
  D.notes = payloads ?? [];
  D.noteData = payloads ? mergeNote(payloads) : null;
  (payloads ?? []).forEach((payload, doc) => {
    if (!payload) return;
    const docId = DOC_IDS[doc];
    for (const p of payload.passages) {
      const key = docKey(docId, p.key);
      PASS.set(key, { ...p, key, local: p.key, doc, docId, layer: "nt",
                      statements: p.statements.map((id) => docKey(docId, id)) });
    }
    for (const b of payload.boxes) {
      const key = docKey(docId, b.id);
      ST[key] = { ...b, key, doc, docId, layer: "nt", status: "Notiz",
                  passages: b.passages.map((k) => docKey(docId, k)) };
    }
  });
}

// The note as the panel shows it: one card per box, its parts in the opened documents that
// hold passages of it, and its Belege in documents that are not open.
function mergeNote(payloads) {
  const first = payloads.find(Boolean);
  if (!first) return null;
  const opened = new Set(DOC_IDS);
  const boxes = first.boxes.map((b, j) => ({
    id: b.id, n: b.n, text: b.text, kind: b.kind, comment: b.comment, ref: b.ref, draft: b.draft,
    statement: b.statement, statement_id: b.statement_id, problem: b.problem,
    parts: payloads.map((payload, doc) => payload && payload.boxes[j]?.passages.length
      ? docKey(DOC_IDS[doc], payload.boxes[j].id) : null).filter(Boolean),
    others: b.others.filter((o) => !opened.has(o.doc_id)),
  }));
  const here = payloads.reduce((a, p) => a + (p?.counts.here ?? 0), 0);
  return { ...first, boxes, counts: { ...first.counts, here, elsewhere: first.counts.belege - here } };
}

// Note boxes with passages, as ST keys: document by document, box by box.
export const noteBoxIds = () =>
  D.noteData ? DOC_IDS.flatMap((id) => D.noteData.boxes.map((b) => docKey(id, b.id)))
    .filter((key) => ST[key]?.passages.length) : [];

// The entries of one statement id, one per opened document that carries a Beleg for it.
export const stmtKeysOf = (id) => D.awIds.filter((key) => ST[key].id === id);

// #aussage: the passages of the one statement in every opened document; null when no document
// carries it (then nothing is filtered, as before).
export function focusPassages() {
  if (!S.stmt) return null;
  const keys = stmtKeysOf(S.stmt);
  return keys.length ? new Set(keys.flatMap((key) => ST[key].passages)) : null;
}

// The Aussagewerk's passages, document by document, each in the server's order.
export const awPassages = () =>
  [...PASS.values()].filter((p) => p.layer === "aw").sort((a, b) => a.doc - b.doc);

// "12 Anfragen · 412 kB · Aussagewerk 540 ms · Platzieren 1 210 ms · …"
export function costLine() {
  const c = COST;
  const ms = (v) => (v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(2).replace(".", ",")} s`);
  const parts = [`${c.requests} ${c.requests === 1 ? "Anfrage" : "Anfragen"}`,
                 `${(c.bytes / 1024).toLocaleString("de-DE", { maximumFractionDigits: 0 })} kB`];
  if (c.door_ms) parts.push(`Aussagewerk ${ms(c.door_ms)}`);
  if (c.place_ms) parts.push(`Platzieren ${ms(c.place_ms)}`);
  if (c.check_ms) parts.push(`Notizprüfung ${ms(c.check_ms)}`);
  if (c.search_ms) parts.push(`Suche ${ms(c.search_ms)}, ${c.input_tokens} Tokens, $${c.spend_usd.toFixed(6)}`);
  return parts.join(" · ");
}
