// node --test tests/js — the shared maps with several documents open: passages, statements and
// note boxes keyed with their document, a statement found in whichever document carries it, a
// note merged over the documents, and the cost summed over the page's requests.
import test from "node:test";
import assert from "node:assert/strict";

const A = "zot_0000000000009007";
const B = "zot_0000000000009009";
const C = "zot_0000000000009001";
globalThis.location = { pathname: `/viewer/${A}+${B}+${C}`, hash: "" };
const state = await import("../../src/beleg_viewer/static/state.mjs");
const { D, DOC_IDS, MULTI, PASS, S, ST, awPassages, focusPassages, noteBoxIds, stmtKeysOf, takeAussagewerk, takeNote } = state;

// /api/aussagewerk's shape: S-66 has a Beleg in A and one in C; S-69 only in C.
const passage = (key, start, statements, pi) => ({
  key, kind: "passage", start, end: start + 10, statements, matches: true, printed: ["1"], certain: true,
  pages: [{ page_index: pi, rects: [[0.1, 0.2, 0.9, 0.22]] }],
});
const statement = (id, passages, others = []) => ({ id, text: id, status: "attested", passages, others });

test("the address opens three documents, the first is the single view's paper", () => {
  assert.deepEqual(DOC_IDS, [A, B, C]);
  assert.equal(state.DOC_ID, A);
  assert.ok(MULTI);
});

test("statements and passages are keyed with their document; the same id twice is two entries", () => {
  // The door may answer the third document first: the maps keep the address order anyway.
  takeAussagewerk(2, { statements: [statement("S-66", ["a:5:15"], [{ doc_id: A }]), statement("S-69", ["a:5:15", "a:30:40"])],
                       passages: [passage("a:5:15", 5, ["S-66", "S-69"], 11), passage("a:30:40", 30, ["S-69"], 11)],
                       outside_scope: 0, source: { kind: "door" } });
  takeAussagewerk(0, { statements: [statement("S-66", ["a:5:15"], [{ doc_id: C }])],
                       passages: [passage("a:5:15", 5, ["S-66"], 5)], outside_scope: 0, source: { kind: "door" } });
  takeAussagewerk(1, { statements: [], passages: [], outside_scope: 0, source: { kind: "door" } });
  assert.deepEqual(D.awIds, [`${A}/S-66`, `${C}/S-66`, `${C}/S-69`]);
  assert.equal(PASS.size, 3);
  const inA = PASS.get(`${A}/a:5:15`);
  const inC = PASS.get(`${C}/a:5:15`);
  assert.equal(inA.doc, 0);
  assert.equal(inC.doc, 2); // the same server key in two documents: two passages
  assert.deepEqual(inC.statements, [`${C}/S-66`, `${C}/S-69`]);
  assert.deepEqual(ST[`${C}/S-69`].passages, [`${C}/a:5:15`, `${C}/a:30:40`]);
  assert.equal(ST[`${C}/S-69`].id, "S-69"); // the id shown stays the statement's
  assert.deepEqual(awPassages().map((p) => p.key), [`${A}/a:5:15`, `${C}/a:5:15`, `${C}/a:30:40`]);
});

test("#aussage= finds the statement in whichever opened document carries it", () => {
  assert.deepEqual(stmtKeysOf("S-66"), [`${A}/S-66`, `${C}/S-66`]);
  assert.deepEqual(stmtKeysOf("S-69"), [`${C}/S-69`]);
  S.stmt = "S-69";
  assert.deepEqual([...focusPassages()], [`${C}/a:5:15`, `${C}/a:30:40`]);
  S.stmt = "S-1"; // carried nowhere: nothing is filtered (the banner says it)
  assert.equal(focusPassages(), null);
  S.stmt = null;
  // A reload of one document replaces only its entries.
  takeAussagewerk(0, { statements: [], passages: [], outside_scope: 0, source: { kind: "door" } });
  assert.deepEqual(D.awIds, [`${C}/S-66`, `${C}/S-69`]);
  assert.equal(PASS.get(`${A}/a:5:15`), undefined);
});

test("a note is merged over the documents: one card per box, its parts where it has passages", () => {
  const box = (n, passages, others = []) => ({ id: `demo#${n}`, n, text: `Box ${n}`, passages, others });
  const counts = (here) => ({ belege: 4, here, elsewhere: 4 - here, mismatch: 1, unchecked: 0 });
  const answer = (boxes, passages, here) => ({ name: "demo", title: "Demo", file: "demo.json", raw: "{}", boxes, passages, counts: counts(here) });
  const nPassage = (key, start, statements) => ({ ...passage(key, start, statements, 0) });
  const elsewhere = { doc_id: "zot_000000000000900d", matches: true };
  takeNote([
    answer([box(1, ["n:1:9"], [{ doc_id: C }]), box(2, [], [{ doc_id: B }, elsewhere])], [nPassage("n:1:9", 1, ["demo#1"])], 1),
    answer([box(1, [], [{ doc_id: A }, { doc_id: C }]), box(2, ["n:3:7"], [elsewhere])], [nPassage("n:3:7", 3, ["demo#2"])], 1),
    answer([box(1, ["n:2:8"], [{ doc_id: A }]), box(2, [], [{ doc_id: B }, elsewhere])], [nPassage("n:2:8", 2, ["demo#1"])], 1),
  ]);
  const note = D.noteData;
  assert.deepEqual(note.boxes.map((b) => b.parts), [[`${A}/demo#1`, `${C}/demo#1`], [`${B}/demo#2`]]);
  assert.deepEqual(note.boxes[1].others, [elsewhere]); // Belege in opened documents are reached inside the view
  assert.deepEqual(note.counts, { belege: 4, here: 3, elsewhere: 1, mismatch: 1, unchecked: 0 });
  assert.deepEqual(noteBoxIds(), [`${A}/demo#1`, `${B}/demo#2`, `${C}/demo#1`]);
  assert.deepEqual(ST[`${C}/demo#1`].passages, [`${C}/n:2:8`]);
  takeNote(null);
  assert.equal(D.noteData, null);
  assert.equal([...PASS.values()].filter((p) => p.layer === "nt").length, 0);
});

test("the page's cost is the sum of its requests, over every document", async () => {
  const answers = [
    { cost: { door_ms: 200, place_ms: 20 } }, { cost: { door_ms: 300, place_ms: 30 } },
    { cost: { search_ms: 90, input_tokens: 0, spend_usd: 0 } },
  ];
  globalThis.fetch = async () => {
    const body = JSON.stringify(answers.shift());
    return { ok: true, status: 200, headers: { get: () => String(body.length) }, text: async () => body };
  };
  const before = { ...state.COST };
  for (let i = 0; i < 3; i++) await state.getJSON("/api/x");
  assert.equal(state.COST.requests - before.requests, 3);
  assert.equal(state.COST.door_ms - before.door_ms, 500);
  assert.equal(state.COST.place_ms - before.place_ms, 50);
  assert.match(state.costLine(), /^3 Anfragen · 0 kB · Aussagewerk 500 ms · Platzieren 50 ms · Suche 90 ms, 0 Tokens, \$0\.000000$/);
});
