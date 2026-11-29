// Marking, the pure part: how taken passages accumulate in a draft, the record a draft becomes,
// the link that hands it to the Werkbank, and where a Beleg lies among several opened documents.
// No DOM: tests/js/markieren.test.mjs runs it.
//
// The record is exactly the Aussagewerk's ingestion format (aussagewerk `ingest --help`) and
// nothing else:
//   {"text": str, "text_lang": "de"|"en",
//    "belege": [{"doc_id", "text_start", "text_end", "quote"}, ...],
//    "origin": "Beleg-Viewer <ISO date>, marked by <person.name> in <doc_id>"}
// (without a name in the profile: "Beleg-Viewer <ISO date>, marked in <doc_id>").
// Every Beleg carries its own doc_id, so a draft may hold passages of several opened documents;
// the origin names the first Beleg's document, the one the draft was begun in.
// The hand-over link: <werkbank>/neu#record=<base64url of the record's UTF-8 JSON, no padding>.
import { firstPos } from "./geometry.mjs";
import { word } from "./settings.mjs";

export const LANGS = ["de", "en"];

// The local calendar date as YYYY-MM-DD.
export function isoDate(date = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

const sameRange = (a, b) => a.doc_id === b.doc_id && a.text_start === b.text_start && a.text_end === b.text_end;

// A confirmed selection enters the draft. With Shift (`add`) it joins the Belege already taken;
// without, it replaces the pending one — the last taken — so a passage can be marked again. The
// same range is kept once. Returns {belege, replaced, duplicate}; the input is not changed.
export function takeBeleg(belege, beleg, { add = false } = {}) {
  if (belege.some((b) => sameRange(b, beleg))) return { belege, replaced: null, duplicate: true };
  if (add || !belege.length) return { belege: [...belege, beleg], replaced: null, duplicate: false };
  return { belege: [...belege.slice(0, -1), beleg], replaced: belege.at(-1), duplicate: false };
}

// The ingestion record of a draft: its four keys and nothing else (a Beleg's page, check and
// display fields stay in the page). `name` is who marked it (the profile's person.name).
export function buildRecord({ text, lang, belege, date = new Date(), name = null }) {
  return {
    text: String(text ?? "").trim(),
    text_lang: LANGS.includes(lang) ? lang : "de",
    belege: belege.map(({ doc_id, text_start, text_end, quote }) => ({ doc_id, text_start, text_end, quote })),
    origin: `Beleg-Viewer ${isoDate(date)}, marked${name ? ` by ${name}` : ""} in ${belege[0]?.doc_id ?? "?"}`,
  };
}

// base64url (RFC 4648 §5) of a string's UTF-8 bytes, without padding.
export function base64url(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// The inverse, as the Werkbank reads it (for the round trip in the tests).
export function fromBase64url(code) {
  const b64 = code.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (code.length % 4)) % 4);
  return new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
}

// The Werkbank's address comes from /api/settings only; without it there is no link (null).
export function handOverLink(werkbank, record) {
  if (!werkbank) return null;
  return `${String(werkbank).replace(/\/+$/, "")}/neu#record=${base64url(JSON.stringify(record))}`;
}

// Why a draft cannot be handed over yet (empty: it can). A Beleg's `check` is "ok" once its
// quote was read back as the library's text at its offsets.
export function readiness({ text, belege }) {
  const why = [];
  if (!String(text ?? "").trim()) why.push("Der Satz der Aussage fehlt.");
  if (!belege.length) why.push("Noch kein Beleg aufgenommen.");
  const bad = belege.filter((b) => b.check === "bad").length;
  const failed = belege.filter((b) => b.check === "error").length;
  const open = belege.filter((b) => !["ok", "bad", "error"].includes(b.check)).length;
  if (bad) why.push(`${bad === 1 ? "Ein Zitat stimmt" : `${bad} Zitate stimmen`} nicht mit dem Text ${word("library")} überein.`);
  if (failed) why.push(`${failed === 1 ? "Ein Beleg ließ" : `${failed} Belege ließen`} sich nicht prüfen.`);
  if (open) why.push(`${open === 1 ? "Ein Beleg wird" : `${open} Belege werden`} noch geprüft.`);
  return why;
}

export function trimQuote(quote, max = 180) {
  const flat = String(quote ?? "").replace(/\s+/g, " ").trim();
  return flat.length <= max ? flat : `${flat.slice(0, max - 1).replace(/\s+\S*$/, "")} …`;
}

// Where a Beleg lies in the view: each of its pages as that page of the Beleg's own document in
// the shelf (`shelf.page(doc, pi)`, `doc` its place in the address `docIds`). A document that is
// not open, or a page its stack lacks, gives nothing — never a page of another document.
export function belegPlaces(beleg, docIds, shelf) {
  const doc = docIds.indexOf(beleg.doc_id);
  if (doc < 0 || !shelf) return [];
  return (beleg.pages ?? []).map((g) => ({ g, page: shelf.page(doc, g.page_index) })).filter((x) => x.page);
}

// Where the view scrolls to for a Beleg: its first bar, in its own document; null outside.
export function belegStart(beleg, docIds) {
  const pos = firstPos(beleg.pages);
  const doc = docIds.indexOf(beleg.doc_id);
  return pos && doc >= 0 ? { ...pos, doc } : null;
}
