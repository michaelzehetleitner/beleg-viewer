// node --test tests/js — margin cards: what a click pins, and that the order of a passage's
// cards stays put. The layout is the one cards.mjs runs (focusOf + placeCards); only the DOM is
// left out, so the cards are plain objects {id, want, h} as layoutCards builds them.
import test from "node:test";
import assert from "node:assert/strict";
import { focusOf, GAP, placeCards, sortCards } from "../../src/beleg_viewer/static/geometry.mjs";

// A page's worth of margin: passages with their heights (px of the page stack) and the cards
// citing them. Card ids and passage keys carry their document ("A/…", "B/…") as state.mjs does.
function world(spec) {
  const passages = new Map();
  const statements = {};
  for (const [key, y] of Object.entries(spec.passages)) passages.set(key, { key, y, statements: [] });
  for (const [id, keys] of Object.entries(spec.cards)) {
    statements[id] = { id, passages: keys };
    for (const key of keys) passages.get(key).statements.push(id);
  }
  // As layoutCards: one card per statement, wanting the level of its first passage, sorted by it.
  const list = sortCards(Object.entries(spec.cards)
    .map(([id, keys]) => ({ id, want: passages.get(keys[0]).y - 16, first: keys[0], h: spec.h?.[id] ?? 86 })));
  return { passages, statements, list, handed: spec.handed ?? null };
}

// What placeFloats does for a selection: fresh copies of the cards, placed; returns them by top.
function place(w, sel) {
  const cards = w.list.map((c) => ({ ...c }));
  const f = focusOf(sel, w);
  const y0 = f?.key ? w.passages.get(f.key).y : null; // a passage handed over is placed by its pages
  placeCards(cards, f && y0 != null ? f.ids : null, (y0 ?? 0) - 16);
  return cards.sort((a, b) => a.top - b.top);
}

const ids = (cards) => cards.map((c) => c.id);
const tops = (cards) => Object.fromEntries(cards.map((c) => [c.id, c.top]));

// Nine cards at one passage (a figure in Beispielautor 2020 carries that many), some before and after.
const dense = () => world({
  passages: { "A/before": 400, "A/fig": 1000, "A/after": 1900 },
  cards: {
    "A/b1": ["A/before"], "A/b2": ["A/before"],
    ...Object.fromEntries(Array.from({ length: 9 }, (_, i) => [`A/f${i + 1}`, ["A/fig"]])),
    "A/a1": ["A/after"],
  },
});

test("a click on a card pins its passage's whole group; the order of the cards stays", () => {
  const w = dense();
  const group = Array.from({ length: 9 }, (_, i) => `A/f${i + 1}`);
  const rest = ids(place(w, null));
  assert.deepEqual(rest, ["A/b1", "A/b2", ...group, "A/a1"]);
  const viaPassage = place(w, { kind: "aw", id: "A/fig" }); // a click on the passage in the PDF
  for (const id of group) {
    const clicked = place(w, { kind: "st", id, i: 0 });
    assert.deepEqual(ids(clicked), rest, `clicking ${id} keeps the order`);
    assert.deepEqual(tops(clicked), tops(viaPassage), `clicking ${id} lays out as the passage does`);
  }
});

test("the group is pinned level with its passage, the cards around give way and keep their order", () => {
  const w = dense();
  const cards = place(w, { kind: "st", id: "A/f5", i: 0 });
  const by = tops(cards);
  assert.equal(by["A/f1"], 984); // the first of the group is level with the passage
  for (let i = 2; i <= 9; i++) assert.equal(by[`A/f${i}`], by[`A/f${i - 1}`] + 86 + GAP);
  assert.ok(by["A/b2"] + 86 + GAP <= by["A/f1"]);
  assert.ok(by["A/a1"] >= by["A/f9"] + 86 + GAP);
  for (let i = 1; i < cards.length; i++) assert.ok(cards[i].top >= cards[i - 1].top + cards[i - 1].h + GAP);
});

test("only the cards of the clicked passage are pinned: the passage of the Beleg the click stands on", () => {
  const w = world({
    passages: { "A/p": 300, "A/q": 900 },
    cards: { "A/x": ["A/p", "A/q"], "A/y": ["A/p"], "A/z": ["A/q"], "A/w": ["A/q"] },
  });
  assert.deepEqual(focusOf({ kind: "st", id: "A/x", i: 0 }, w), { ids: ["A/x", "A/y"], key: "A/p" });
  // The second click on a card steps to its next Beleg: that passage's group is pinned.
  assert.deepEqual(focusOf({ kind: "st", id: "A/x", i: 1 }, w), { ids: ["A/x", "A/z", "A/w"], key: "A/q" });
  assert.deepEqual(focusOf({ kind: "aw", id: "A/q" }, w), { ids: ["A/x", "A/z", "A/w"], key: "A/q" });
  // Within the group the cards keep the order they had, whichever card was clicked.
  const a = place(w, { kind: "st", id: "A/w", i: 0 });
  const b = place(w, { kind: "st", id: "A/z", i: 0 });
  assert.deepEqual(ids(a), ids(b));
  assert.ok(ids(a).indexOf("A/z") < ids(a).indexOf("A/w"));
});

test("a card of a note (violet) or of the Aussagewerk (amber) pins alike; a hit, a passage handed over, and no selection", () => {
  const w = world({
    passages: { "A/p": 500, "A/q": 1500 },
    cards: { "A/s1": ["A/p"], "A/s2": ["A/p"], "A/s3": ["A/q"] },
    handed: { statements: ["A/s3"], pages: [{ page_index: 3, rects: [[0, 0.1, 1, 0.2]] }] },
  });
  assert.equal(focusOf(null, w), null);
  assert.equal(focusOf({ kind: "bw", id: 2 }, w), null); // a Belegwerk hit has no card: nothing pinned
  assert.deepEqual(focusOf({ kind: "handed" }, w), { ids: ["A/s3"], key: null, pages: w.handed.pages });
  assert.equal(focusOf({ kind: "st", id: "A/unknown" }, w), null);
  for (const id of ["A/s1", "A/s2"]) assert.deepEqual(ids(place(w, { kind: "st", id, i: 0 })), ["A/s1", "A/s2", "A/s3"]);
  assert.deepEqual(ids(place(w, { kind: "bw", id: 0 })), ["A/s1", "A/s2", "A/s3"]);
});

test("among several documents the group stays in its document, and all cards keep their order", () => {
  const w = world({
    passages: { "A/fig": 1000, "B/fig": 20000, "B/end": 20800 }, // the same local key in both documents
    cards: {
      "A/1": ["A/fig"], "A/2": ["A/fig"], "A/3": ["A/fig"],
      "B/1": ["B/fig"], "B/2": ["B/fig"], "B/3": ["B/fig"], "B/4": ["B/end"],
    },
  });
  const rest = ids(place(w, null));
  for (const id of ["A/1", "A/2", "A/3", "B/1", "B/2", "B/3"]) {
    const sel = { kind: "st", id, i: 0 };
    assert.deepEqual(focusOf(sel, w).ids, id.startsWith("A") ? ["A/1", "A/2", "A/3"] : ["B/1", "B/2", "B/3"]);
    assert.deepEqual(ids(place(w, sel)), rest, `clicking ${id}`);
  }
});

test("cards of passages that start at the very same place: each passage's cards stand together", () => {
  // Two passages begin at one place (same start, different ends); the cards come in the store's
  // order, interleaved: g1, n1, g2. Stacked, the cards of a passage are never parted.
  const w = world({
    passages: { "A/n": 700, "A/g": 700, "A/z": 2000 },
    cards: { "A/g1": ["A/g"], "A/n1": ["A/n"], "A/g2": ["A/g"], "A/z1": ["A/z"] },
  });
  const rest = ids(place(w, null));
  assert.deepEqual(rest, ["A/g1", "A/g2", "A/n1", "A/z1"]);
  for (const id of ["A/g1", "A/g2", "A/n1"]) assert.deepEqual(ids(place(w, { kind: "st", id, i: 0 })), rest, `clicking ${id}`);
  // Levels that are not the very same sort by level, whatever the passages.
  const v = sortCards([{ id: "a", want: 200, first: "q" }, { id: "b", want: 100, first: "r" }, { id: "c", want: 200, first: "r" },
                       { id: "d", want: 200, first: "q" }]);
  assert.deepEqual(ids(v), ["b", "a", "d", "c"]);
});

test("a card that wishes exactly the place of the group stays on its side of it", () => {
  // The list is given as is (as if sorted): `n1` stood before the group, `n2` after it.
  const cards = [{ id: "n1", want: 684, h: 86 }, { id: "g1", want: 684, h: 86 }, { id: "g2", want: 684, h: 86 },
                 { id: "n2", want: 684, h: 86 }];
  const a = placeCards(cards.map((c) => ({ ...c })), ["g2", "g1"], 684).sort((x, y) => x.top - y.top);
  assert.deepEqual(ids(a), ["n1", "g1", "g2", "n2"]);
  assert.equal(a[1].top, 684); // the group is level with its passage
  // A card of the group that cites the passage as its second Beleg (`far`, wishing elsewhere) is
  // gathered to it and does not part the group's own cards from the cards beside them.
  const b = [{ id: "far", want: 100, h: 86 }, { id: "n1", want: 684, h: 86 }, { id: "g1", want: 684, h: 86 },
             { id: "g2", want: 684, h: 86 }, { id: "n2", want: 684, h: 86 }];
  const order = ids(placeCards(b.map((c) => ({ ...c })), ["far", "g1", "g2"], 684).sort((x, y) => x.top - y.top));
  assert.ok(order.indexOf("n1") < order.indexOf("g1") && order.indexOf("g2") < order.indexOf("n2"), order.join(" "));
  assert.equal(order.indexOf("g2") - order.indexOf("g1"), 1);
});
