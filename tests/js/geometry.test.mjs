// node --test tests/js — the viewer's pure helpers: labels, positions, card layout.
import test from "node:test";
import assert from "node:assert/strict";
import {
  anchorPoint, firstPos, GAP, inRect, markerShifts, pageLabel, pagesLabel, placeCards, rectStyle,
  stackDown, termRegex,
} from "../../src/beleg_viewer/static/geometry.mjs";

test("printed pages first, PDF positions only where no printed number is known", () => {
  assert.equal(pagesLabel([10], ["399"]), "S. 399");
  assert.equal(pagesLabel([9, 10], ["398", "399"]), "S. 398–399");
  assert.equal(pagesLabel([4], [null]), "PDF 5");
  assert.equal(pagesLabel([4, 5], ["12", null]), "S. 12 · PDF 6");
  assert.equal(pageLabel(0, { 0: "389" }), "S. 389 · PDF 1");
  assert.equal(pageLabel(3, {}), "PDF 4"); // never "S. 4"
});

test("a passage starts at the top of its first bar on its first page with bars", () => {
  const pages = [{ page_index: 2, rects: [] }, { page_index: 3, rects: [[0.1, 0.5, 0.9, 0.52], [0.1, 0.3, 0.2, 0.32]] }];
  assert.deepEqual(firstPos(pages), { pi: 3, y: 0.3 });
  assert.equal(firstPos([]), null);
});

test("the leader line meets the passage's right edge, level with its first line", () => {
  const pages = [{ page_index: 0, rects: [[0.1, 0.2, 0.5, 0.22], [0.1, 0.23, 0.8, 0.25]] }];
  const a = anchorPoint(pages, { left: 100, top: 1000, width: 500, height: 800 });
  assert.equal(a.x, 100 + 0.8 * 500 + 3);
  assert.equal(Math.round(a.y * 100) / 100, 1000 + 0.21 * 800);
});

test("fractions become percentages, padded by points", () => {
  const s = rectStyle([0.1, 0.2, 0.3, 0.25], 600, 800, 0);
  assert.deepEqual(s, { left: "10.0000%", top: "20.0000%", width: "20.0000%", height: "5.0000%" });
  assert.ok(inRect(0.2, 0.22, [0.1, 0.2, 0.3, 0.25]));
  assert.ok(!inRect(0.5, 0.22, [0.1, 0.2, 0.3, 0.25]));
});

test("stacked cards never overlap and keep their order", () => {
  const cards = [{ want: 100, h: 50 }, { want: 110, h: 50 }, { want: 400, h: 50 }];
  stackDown(cards, 10);
  assert.ok(cards[1].top >= cards[0].top + cards[0].h + GAP);
  assert.ok(cards[2].top >= cards[1].top + cards[1].h + GAP);
  assert.equal(cards[2].top, 400);
});

test("a selection pins its cards level with the passage; the others give way", () => {
  const cards = [
    { id: "a", want: 100, h: 60 }, { id: "b", want: 300, h: 60 }, { id: "c", want: 310, h: 60 },
    { id: "d", want: 320, h: 60 },
  ];
  placeCards(cards, ["c"], 305);
  const by = Object.fromEntries(cards.map((c) => [c.id, c.top]));
  assert.equal(by.c, 305); // pinned at the selected passage
  assert.ok(by.b + 60 + GAP <= by.c); // gave way above
  assert.ok(by.d >= by.c + 60 + GAP); // gave way below
  assert.equal(by.a, 100); // untouched where there was room
  const sorted = [...cards].sort((x, y) => x.top - y.top);
  for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i].top >= sorted[i - 1].top + 60 + GAP);
});

test("margin counts of passages starting on the same line sit side by side", () => {
  const p = (key, y) => ({ key, pages: [{ page_index: 1, rects: [[0.1, y, 0.2, y + 0.01]] }] });
  const shifts = markerShifts([p("a", 0.3), p("b", 0.3001), p("c", 0.5)]);
  assert.deepEqual([...shifts.entries()], [["a", 0], ["b", 1], ["c", 0]]);
});

test("query words are marked at word starts", () => {
  const re = termRegex("Rangordnung Aufmerksamkeit");
  assert.deepEqual("die Rangordnung und Aufmerksamkeitsstruktur".match(re), ["Rangordnung", "Aufmerksamkeitsstruktur"]);
  assert.equal(termRegex("  "), null);
});
