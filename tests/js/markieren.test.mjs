// node --test tests/js — marking: Shift accumulation, the ingestion record, base64url, the link,
// and Belege from several opened documents.
import test from "node:test";
import assert from "node:assert/strict";
import {
  base64url, belegPlaces, belegStart, buildRecord, fromBase64url, handOverLink, isoDate, readiness,
  takeBeleg, trimQuote,
} from "../../src/beleg_viewer/static/markieren-record.mjs";

const DOC = "zot_000000000000900d";
const beleg = (start, end, extra = {}) => ({
  doc_id: DOC, text_start: start, text_end: end, quote: `Zitat ${start}`, printed: ["399"],
  pages: [{ page_index: 10, rects: [[0.1, 0.2, 0.9, 0.22]] }], work: "Beispielautor (2020)", check: "ok", ...extra,
});

test("without Shift a selection replaces the pending one; with Shift it joins the draft", () => {
  const A = beleg(1, 5);
  const B = beleg(10, 20);
  const C = beleg(30, 40);
  const D = beleg(50, 60);
  let s = takeBeleg([], A);
  assert.deepEqual(s.belege, [A]);
  s = takeBeleg(s.belege, B); // no Shift: B replaces the pending A
  assert.deepEqual(s.belege, [B]);
  assert.equal(s.replaced, A);
  s = takeBeleg(s.belege, C, { add: true }); // Shift: C joins B
  assert.deepEqual(s.belege, [B, C]);
  assert.equal(s.replaced, null);
  s = takeBeleg(s.belege, D); // no Shift: D replaces the pending C, B stays
  assert.deepEqual(s.belege, [B, D]);
  const before = s.belege;
  s = takeBeleg(before, beleg(10, 20), { add: true }); // the same range again: kept once
  assert.equal(s.duplicate, true);
  assert.equal(s.belege, before);
  assert.equal(takeBeleg([], A, { add: true }).belege.length, 1);
});

test("the record is exactly the ingestion format: four keys, Belege with four keys", () => {
  const r = buildRecord({
    text: "  Projektleitung erlaubt, dem Lernprojekt Ziele zu setzen.\n", lang: "de",
    belege: [beleg(101, 249), beleg(22799, 23448, { exact: false, match: "letters", count: 1 })],
    date: new Date(2026, 8, 27, 23, 30), name: "Kim Example", // an invented profile name
  });
  assert.deepEqual(Object.keys(r), ["text", "text_lang", "belege", "origin"]);
  assert.equal(r.text, "Projektleitung erlaubt, dem Lernprojekt Ziele zu setzen.");
  assert.equal(r.text_lang, "de");
  assert.deepEqual(r.belege.map((b) => Object.keys(b)), [["doc_id", "text_start", "text_end", "quote"], ["doc_id", "text_start", "text_end", "quote"]]);
  assert.deepEqual(r.belege[1], { doc_id: DOC, text_start: 22799, text_end: 23448, quote: "Zitat 22799" });
  assert.equal(r.origin, `Beleg-Viewer 2026-09-27, marked by Kim Example in ${DOC}`);
  assert.equal(buildRecord({ text: "x", lang: "fr", belege: [] }).text_lang, "de");
  assert.equal(buildRecord({ text: "x", lang: "en", belege: [] }).text_lang, "en");
  assert.equal(isoDate(new Date(2026, 0, 5)), "2026-01-05");
});

test("the origin names whoever the profile names, or nobody", () => {
  const at = { text: "Satz.", lang: "de", belege: [beleg(1, 5)], date: new Date(2026, 8, 27) };
  assert.equal(buildRecord({ ...at, name: "Kim Beispiel" }).origin, `Beleg-Viewer 2026-09-27, marked by Kim Beispiel in ${DOC}`);
  assert.equal(buildRecord(at).origin, `Beleg-Viewer 2026-09-27, marked in ${DOC}`);
  assert.equal(buildRecord({ ...at, name: null }).origin, `Beleg-Viewer 2026-09-27, marked in ${DOC}`);
});

test("base64url of the UTF-8 JSON, without padding, and back", () => {
  for (const text of ["", "a", "ab", "abc", "Größe „Zitat“ – ß ✓ 𝄞", '{"text":"?>?"}', "x".repeat(70000)]) {
    const code = base64url(text);
    assert.equal(code, Buffer.from(text, "utf8").toString("base64url"));
    assert.doesNotMatch(code, /[+/=]/);
    assert.equal(fromBase64url(code), text);
  }
  assert.equal(base64url("?>?"), "Pz4_"); // "/" in base64 becomes "_"
  assert.equal(base64url(">>>"), "Pj4-"); // "+" becomes "-"
});

test("the hand-over link: <werkbank>/neu#record=<base64url JSON>", () => {
  const record = buildRecord({ text: "Satz.", lang: "de", belege: [beleg(1, 5)], date: new Date(2026, 8, 27) });
  const link = handOverLink("http://127.0.0.1:8796/", record);
  assert.ok(link.startsWith("http://127.0.0.1:8796/neu#record="));
  const code = link.slice(link.indexOf("#record=") + 8);
  assert.deepEqual(JSON.parse(Buffer.from(code, "base64url").toString("utf8")), record);
  // The address comes from /api/settings only: without it there is no link, and no default.
  assert.equal(handOverLink(undefined, record), null);
  assert.equal(handOverLink("", record), null);
});

test("a draft is handed over only with a sentence and checked Belege", () => {
  assert.deepEqual(readiness({ text: "", belege: [] }), ["Der Satz der Aussage fehlt.", "Noch kein Beleg aufgenommen."]);
  assert.deepEqual(readiness({ text: "Satz.", belege: [beleg(1, 5)] }), []);
  assert.match(readiness({ text: "Satz.", belege: [beleg(1, 5, { check: "pending" })] }).join(), /noch geprüft/);
  assert.match(readiness({ text: "Satz.", belege: [beleg(1, 5, { check: "bad" })] }).join(), /stimmt nicht/);
  assert.match(readiness({ text: "Satz.", belege: [beleg(1, 5, { check: "error" })] }).join(), /nicht prüfen/);
});

test("quotes are trimmed at a word for the card, whitespace flattened", () => {
  assert.equal(trimQuote("a\n\nb  c"), "a b c");
  const long = trimQuote("wort ".repeat(60), 30);
  assert.ok(long.length <= 31 && long.endsWith(" …"));
});

// Several documents in one scroll: two opened chapters, the second one's pages after the first's.
const CH19 = "zot_0000000000009007";
const CH22 = "zot_0000000000009001";
const OPEN = [CH19, CH22];
const inDoc = (docId, start, end, pi, y = 0.3) => ({
  ...beleg(start, end), doc_id: docId, quote: `Zitat ${docId} ${start}`,
  pages: [{ page_index: pi, rects: [[0.1, y, 0.9, y + 0.02]] }],
});
// A stand-in of the shelf (shelf.mjs): 3 pages per document, numbered across both (gi).
function twoStacks(counts = [3, 3]) {
  let gi = 0;
  const stacks = counts.map((n, doc) => Array.from({ length: n }, (_, pi) => ({ doc, pi, gi: gi++ })));
  return { pages: stacks.flat(), page: (doc, pi) => stacks[doc]?.[pi] ?? null };
}

test("a draft may hold Belege from several opened documents; the origin names the first", () => {
  const a = inDoc(CH19, 1000, 1080, 2);
  const b = inDoc(CH22, 500, 620, 1);
  let s = takeBeleg([], a);
  s = takeBeleg(s.belege, b, { add: true }); // Shift in the second document
  assert.deepEqual(s.belege.map((x) => x.doc_id), [CH19, CH22]);
  // The same offsets in another document are another passage, not a duplicate.
  const twin = takeBeleg(s.belege, inDoc(CH22, 1000, 1080, 2), { add: true });
  assert.equal(twin.duplicate, false);
  assert.equal(twin.belege.length, 3);
  const r = buildRecord({ text: "Satz.", lang: "de", belege: s.belege, date: new Date(2026, 8, 27), name: "Kim Example" });
  assert.deepEqual(r.belege.map((x) => x.doc_id), [CH19, CH22]);
  assert.equal(r.origin, `Beleg-Viewer 2026-09-27, marked by Kim Example in ${CH19}`);
  const second = buildRecord({ text: "Satz.", lang: "de", belege: [b, a], date: new Date(2026, 8, 27), name: "Kim Example" });
  assert.equal(second.origin, `Beleg-Viewer 2026-09-27, marked by Kim Example in ${CH22}`);
  assert.equal(buildRecord({ text: "x", lang: "de", belege: [] }).origin.endsWith(" in ?"), true);
});

test("a Beleg is painted and anchored on its own document's page, never on the first's", () => {
  const shelf = twoStacks();
  const b = inDoc(CH22, 500, 620, 1);
  const places = belegPlaces(b, OPEN, shelf);
  assert.equal(places.length, 1);
  assert.deepEqual([places[0].page.doc, places[0].page.pi, places[0].page.gi], [1, 1, 4]); // not gi 1
  assert.deepEqual(belegStart(b, OPEN), { pi: 1, y: 0.3, doc: 1 });
  const first = inDoc(CH19, 10, 20, 1);
  assert.deepEqual(belegPlaces(first, OPEN, shelf).map(({ page }) => page.gi), [1]);
  assert.deepEqual(belegStart(first, OPEN), { pi: 1, y: 0.3, doc: 0 });
  // A document that is not open, or a page its stack lacks, gives nothing.
  assert.deepEqual(belegPlaces(inDoc("zot_000000000000900d", 1, 2, 0), OPEN, shelf), []);
  assert.equal(belegStart(inDoc("zot_000000000000900d", 1, 2, 0), OPEN), null);
  assert.deepEqual(belegPlaces(inDoc(CH22, 1, 2, 7), OPEN, shelf), []);
  assert.deepEqual(belegPlaces(inDoc(CH22, 1, 2, 0), OPEN, null), []);
});
