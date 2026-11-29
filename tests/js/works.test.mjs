// node --test tests/js — several documents in one scroll: the combined page index, the rail's
// slots and work markers, the thumbnail strip and what a click on it lands on, the addresses.
import test from "node:test";
import assert from "node:assert/strict";
import {
  docKey, docPrefix, docTag, localKey, offsetsOf, parseDocIds, railSlots, splitDocPrefix, thumbAt,
  thumbLayout, toGlobal, toLocal, workMarkers,
} from "../../src/beleg_viewer/static/works.mjs";

const A = "zot_0000000000009007"; // Beispielautor (2020), Kapitel 19: 43 pages
const B = "zot_0000000000009009"; // Kapitel 20: 32 pages
const C = "zot_0000000000009001"; // Kapitel 22: 35 pages
const COUNTS = [43, 32, 35];

test("the address names the documents in its order; one id stays the single view", () => {
  assert.deepEqual(parseDocIds(`/viewer/${A}`), [A]);
  assert.deepEqual(parseDocIds(`/viewer/${A}/`), [A]);
  assert.deepEqual(parseDocIds(`/viewer/${C}+${A}+${B}`), [C, A, B]); // order kept
  assert.deepEqual(parseDocIds(`/viewer/${A}%2B${B}`), [A, B]); // an encoded "+" is a "+"
  assert.deepEqual(parseDocIds(`/viewer/${A}+zot_nothex00000000`), []); // one bad id: no paper
  assert.deepEqual(parseDocIds(`/viewer/${A}+`), []);
  assert.deepEqual(parseDocIds(`/viewer/${A}+${A}`), []); // named twice
  assert.deepEqual(parseDocIds("/kette/demo"), []);
});

test("global page index <-> document and local page", () => {
  assert.deepEqual(offsetsOf(COUNTS), [0, 43, 75]);
  assert.equal(toGlobal(COUNTS, 0, 0), 0);
  assert.equal(toGlobal(COUNTS, 0, 42), 42);
  assert.equal(toGlobal(COUNTS, 1, 0), 43);
  assert.equal(toGlobal(COUNTS, 2, 34), 109);
  assert.equal(toGlobal(COUNTS, 1, 32), null); // Kapitel 20 has 32 pages: 0 … 31
  assert.equal(toGlobal(COUNTS, 3, 0), null);
  assert.deepEqual(toLocal(COUNTS, 0), { doc: 0, pi: 0 });
  assert.deepEqual(toLocal(COUNTS, 42), { doc: 0, pi: 42 });
  assert.deepEqual(toLocal(COUNTS, 43), { doc: 1, pi: 0 });
  assert.deepEqual(toLocal(COUNTS, 75), { doc: 2, pi: 0 });
  assert.deepEqual(toLocal(COUNTS, 109), { doc: 2, pi: 34 });
  assert.equal(toLocal(COUNTS, 110), null);
  assert.equal(toLocal(COUNTS, -1), null);
  for (let gi = 0; gi < 110; gi++) {
    const { doc, pi } = toLocal(COUNTS, gi);
    assert.equal(toGlobal(COUNTS, doc, pi), gi);
  }
  // A document whose PDF did not load takes no index; its neighbours close up.
  assert.deepEqual(toLocal([3, 0, 2], 3), { doc: 2, pi: 0 });
});

test("the rail: a slot per page in scroll order, a work marker at each boundary", () => {
  const slots = railSlots(COUNTS);
  assert.equal(slots.length, 110);
  assert.deepEqual(slots[43], { gi: 43, doc: 1, pi: 0, first: true });
  assert.deepEqual(slots[44], { gi: 44, doc: 1, pi: 1, first: false });
  assert.deepEqual(slots.filter((s) => s.first).map((s) => s.gi), [0, 43, 75]);
  assert.deepEqual(workMarkers(COUNTS), [
    { doc: 0, gi: 0, pages: 43 }, { doc: 1, gi: 43, pages: 32 }, { doc: 2, gi: 75, pages: 35 },
  ]);
  assert.deepEqual(workMarkers([24]), []); // one document: the rail stays as it was
  assert.deepEqual(workMarkers([3, 0, 2]).map((m) => m.gi), [0, 3]); // no marker for no pages
});

test("thumbnails: one width, heights by aspect, a heading before each work", () => {
  const sizes = [{ doc: 0, w: 400, h: 600 }, { doc: 0, w: 400, h: 600 }, { doc: 1, w: 600, h: 400 }];
  const L = thumbLayout(sizes, { width: 100, gap: 10, head: 30, pad: 8 });
  assert.deepEqual(L.heads, [{ doc: 0, gi: 0, top: 8, height: 30 }, { doc: 1, gi: 2, top: 368, height: 30 }]);
  assert.deepEqual(L.thumbs.map((t) => [t.gi, t.top, t.height]), [[0, 48, 150], [1, 208, 150], [2, 408, 67]]);
  assert.equal(L.total, 408 + 67 + 8);
  const single = thumbLayout(sizes.slice(0, 2), { width: 100, gap: 10, pad: 8 });
  assert.deepEqual(single.heads, []); // one document: no headings
  assert.equal(single.thumbs[0].top, 8);
  assert.deepEqual(thumbLayout([], { width: 100 }).thumbs, []);
});

test("a click on the strip lands on the page under it, a heading on its work's first page", () => {
  const sizes = [{ doc: 0, w: 400, h: 600 }, { doc: 0, w: 400, h: 600 }, { doc: 1, w: 600, h: 400 }];
  const L = thumbLayout(sizes, { width: 100, gap: 10, head: 30, pad: 8 });
  assert.equal(thumbAt(L, 0), 0); // the top padding: the first page
  assert.equal(thumbAt(L, 20), 0); // the first heading: its work's first page
  assert.equal(thumbAt(L, 100), 0); // on the first page
  assert.equal(thumbAt(L, 200), 0); // the gap under it belongs to it
  assert.equal(thumbAt(L, 208), 1);
  assert.equal(thumbAt(L, 367), 1); // still the gap under the second page
  assert.equal(thumbAt(L, 370), 2); // the second work's heading: its first page
  assert.equal(thumbAt(L, 400), 2); // the gap under the heading
  assert.equal(thumbAt(L, 420), 2);
  assert.equal(thumbAt(L, 9999), 2); // below the strip: the last page
  assert.equal(thumbAt(thumbLayout([], { width: 100 }), 10), -1);
});

test("#stelle= and #suche= name their document by a prefix, else the first", () => {
  const ids = [A, B, C];
  assert.deepEqual(splitDocPrefix("25210:25415", ids), { doc: 0, docId: A, rest: "25210:25415" });
  assert.deepEqual(splitDocPrefix(`${C}:25210:25415`, ids), { doc: 2, docId: C, rest: "25210:25415" });
  assert.deepEqual(splitDocPrefix(`${B}:Stereotyp`, ids), { doc: 1, docId: B, rest: "Stereotyp" });
  assert.deepEqual(splitDocPrefix("Moral: Natur", ids), { doc: 0, docId: A, rest: "Moral: Natur" });
  const elsewhere = splitDocPrefix("zot_000000000000900d:1:2", ids);
  assert.equal(elsewhere.doc, -1); // a document that is not open is said so, never guessed
  assert.equal(docPrefix(ids, 0), "");
  assert.equal(docPrefix(ids, 2), `${C}:`);
});

test("keys carry their document; short names for documents among others", () => {
  assert.equal(docKey(A, "a:11235:11637"), `${A}/a:11235:11637`);
  assert.equal(localKey(`${A}/t:0:Zeile / Spalte:x`), "t:0:Zeile / Spalte:x");
  assert.equal(docTag({ title: "Kapitel 19: Ein erfundener Lernversuch", work: "Beispielautor (2020)" }), "Kap. 19");
  assert.equal(docTag({ title: "Die zweite Lernaufgabe", work: "Beispielautor (2020)" }), "Beispielautor (2020)");
  assert.equal(docTag({ doc_id: A }), A);
});
