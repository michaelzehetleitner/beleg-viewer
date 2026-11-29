// node --test tests/js — the chain page's pure modules: tints, labels, blocks, cards, context.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  blockCards, blockHtml, cardHtml, conclusionRow, cutSentences, legendHtml, segmentsHtml, whereHtml,
} from "../../src/beleg_viewer/static/kette-render.mjs";
import { contextChars, leaderPath, planCards } from "../../src/beleg_viewer/static/kette-cards.mjs";
import { GAP } from "../../src/beleg_viewer/static/geometry.mjs";
import { applySettings } from "../../src/beleg_viewer/static/settings.mjs";

applySettings({ owner_token: "mz" }); // a legacy owner token (/api/settings)

const FAMILIES = [
  { index: 0, name: "Akzeptanz", color: 1, hex: "#E69F00", hue: "Orange" },
  { index: 1, name: "Messabweichung", color: 2, hex: "#0072B2", hue: "Blau" },
];
const CSS = readFileSync(new URL("../../src/beleg_viewer/static/kette.css", import.meta.url), "utf8");
const TOKENS = readFileSync(new URL("../../src/beleg_viewer/static/viewer.css", import.meta.url), "utf8");

test("term families are background tints of the unchanged words", () => {
  const html = segmentsHtml([["Je mehr ", null], ["Messabweichung", 1], [", desto weniger ", null], ["Akzeptanz", 0], [".", null]], FAMILIES);
  assert.equal(html, 'Je mehr <mark class="k-fam" data-c="2" title="Messabweichung">Messabweichung</mark>, desto weniger <mark class="k-fam" data-c="1" title="Akzeptanz">Akzeptanz</mark>.');
  assert.equal(html.replace(/<[^>]+>/g, ""), "Je mehr Messabweichung, desto weniger Akzeptanz.");
  assert.equal(segmentsHtml([["<b>", null]], FAMILIES), "&lt;b&gt;");
});

test("the tint rule: background only, no underline, no coloured edge, no coloured text", () => {
  const rule = CSS.match(/mark\.k-fam\{([^}]*)\}/)[1];
  assert.match(rule, /color:inherit/);
  assert.match(rule, /background:color-mix\(in srgb,var\(--term\) var\(--k-tint\),transparent\)/);
  assert.match(rule, /text-decoration:none/);
  assert.match(rule, /border:0/);
  assert.doesNotMatch(CSS, /mark[^{]*\{[^}]*(border-bottom|underline|box-shadow)/);
  for (let c = 1; c <= 8; c++) assert.match(CSS, new RegExp(`\\[data-c="${c}"\\]\\{--term:var\\(--k-fam-${c}\\)\\}`));
  assert.match(TOKENS, /--k-tint:19%/); // the requirement's starting value, light mode
  assert.match(TOKENS, /@media \(prefers-color-scheme: dark\)\{\s*:root\{[^}]*--k-fam-8:#ffffff/); // the neutral family stays visible
  for (const hex of ["#E69F00", "#0072B2", "#CC79A7", "#009E73", "#56B4E9", "#F0E442", "#D55E00", "#000000"]) assert.ok(TOKENS.includes(hex), hex);
});

test("a small labelled legend names every family", () => {
  const html = legendHtml(FAMILIES);
  assert.match(html, /data-c="1"[^>]*><span class="k-swatch"[^>]*><\/span>Akzeptanz/);
  assert.match(html, /aria-label="Begriffsfamilien: Orange für Akzeptanz, Blau für Messabweichung"/);
  assert.match(html, /nicht dieselbe Bedeutung/);
  assert.equal(legendHtml([]), "");
});

const ROW = {
  key: "r2", n: 2, kind: "stored", id: "S-90012", text: "Je größer die Kritik, desto geringer die Akzeptanz.", lang: "de",
  segments: [["Je größer die Kritik, desto geringer die ", null], ["Akzeptanz", 0], [".", null]],
  markers: [{ kind: "ohne_beleg", text: "Im Aussagewerk · ohne Beleg" }], labels: [{ kind: "start", text: "Ausgangspunkt" }],
  outside: [], notices: [{ kind: "span", text: "nicht im Wortlaut: „Ablehnung“ (Akzeptanz)" }], bestand: { text: "Im Aussagewerk · ohne Beleg" },
  earlier_wording: "Je mehr Kritik, desto weniger Akzeptanz.", details: { origin: "the owner" }, belege: [],
};

const FASSUNG_DRAFT = { list: "l", label: "M1", found: true, state: "unreviewed", state_text: "Entwurf im Warteraum", editable: true,
  wording: 2, text: "Neue Fassung.", text_lang: "de",
  wordings: [{ wording: 1, text: "Erste.", by: "agent", where: null }, { wording: 2, text: "Neue Fassung.", by: "mz", where: "viewer", where_detail: "Notiz n" }] };
const ROWS = {
  r1: { ...ROW, key: "r1", n: 1, id: "S-90016", markers: [], notices: [], earlier_wording: null, text: "Je mehr Messabweichung, desto mehr Kritik.",
        segments: [["Je mehr Messabweichung, desto mehr Kritik.", null]], belege: [{ key: "r1:0", row: "r1", quote: "q" }] },
  r2: ROW,
  w1: { key: "w1", n: 3, kind: "waiting", id: null, text: "Neue Fassung.", lang: "de", segments: [["Neue Fassung.", null]], markers: [], notices: [],
        outside: [], details: { ref: { list: "l", label: "M1" } }, draft: FASSUNG_DRAFT, belege: [{ key: "w1:0", row: "w1", quote: "p" }] },
  w0: { key: "w0", n: 4, kind: "waiting", id: null, text: "Ein wartender Ausgangspunkt.", lang: "de", segments: [["Ein wartender Ausgangspunkt.", null]],
        markers: [], notices: [], outside: [], details: { ref: { list: "l", label: "M0" } }, draft: { ...FASSUNG_DRAFT, label: "M0" }, belege: [] },
  d1: { key: "d1", n: 5, kind: "draft", id: null, text: "Ein älterer Entwurf der Kette.", lang: "de", segments: [["Ein älterer Entwurf der Kette.", null]],
        markers: [], notices: [], outside: [{ kind: "outside", type: "derived_from", text: "+ 1 weitere Prämisse außerhalb der Kette", items: [{ id: "S-9", text: "draußen" }] }], details: {}, belege: [] },
  x1: { key: "x1", n: 6, kind: "missing", id: null, text: null, markers: [], notices: [], outside: [], details: { ref: { list: "l", label: "M7" }, missing_text: "Entwurf ersetzt · l · M7 → M8" }, belege: [] },
};
const BLOCK = {
  target: "w1", premises: [{ key: "r1", chain_role: "Definition" }, { key: "r2", chain_role: null }, { key: "w0", chain_role: null }],
  goal: { key: "w1", chain_role: "Möglicher Schluss" }, notes: ["angenommen"], open: [],
};

test("a block: 'Block n', its Prämissen with S-ids, then its Mögliche Folgerung set apart; no Bestand, no Aktion", () => {
  const html = blockHtml(BLOCK, 2, ROWS, null, FAMILIES);
  assert.match(html, /<h3>Block 2<\/h3>/);
  const [premises, goal] = html.split('<tbody class="k-part k-part-goal">');
  assert.match(premises, /<th colspan="2" scope="colgroup">Prämissen<\/th>/);
  assert.match(goal, /<th colspan="2" scope="colgroup">Mögliche Folgerung<\/th>/);
  assert.ok(premises.indexOf('data-anchor="2:r1"') < premises.indexOf('data-anchor="2:r2"'), "premises in their order");
  assert.match(premises, /<td class="k-num">1<\/td>[\s\S]*Je mehr Messabweichung, desto mehr Kritik\.[\s\S]*<span class="k-id">S-90016<\/span>/);
  assert.match(premises, /Rolle in diesem Block: Definition/); // only the role the chain names
  assert.equal((premises.match(/Rolle in diesem Block/g) ?? []).length, 1);
  assert.match(premises, /desto geringer die <mark class="k-fam" data-c="1" title="Akzeptanz">Akzeptanz<\/mark>/); // tints kept
  assert.match(premises, /nicht im Wortlaut: „Ablehnung“/); // the notices kept
  assert.match(goal, /<tr class="k-goal" data-anchor="2:w1">/);
  assert.match(goal, /Rolle in diesem Block: Möglicher Schluss/);
  assert.match(html, /Anmerkung der Kette: angenommen/);
  assert.doesNotMatch(html, /Bestand|Vorgeschlagene Aktion|Übergang zur Aussage|Kette im Überblick|Vorschlag \d/);
});

test("a premise not in the Aussagewerk says so plainly; one the door did not find says only that", () => {
  const html = blockHtml(BLOCK, 1, ROWS, null, FAMILIES);
  const waiting = html.slice(html.indexOf('data-anchor="1:w0"'), html.indexOf("</tr>", html.indexOf('data-anchor="1:w0"')));
  assert.match(waiting, /<span class="k-not-yet">noch nicht im Aussagewerk<\/span><span class="k-from">Entwurf im Warteraum · l · M0<\/span>/);
  assert.doesNotMatch(waiting, /fz-edit|Satz ändern/, "a premise is shown as it stands");
  assert.match(whereHtml(ROWS.d1), /noch nicht im Aussagewerk<\/span><span class="k-from">Entwurf der Kette/);
  assert.doesNotMatch(whereHtml(ROWS.x1), /noch nicht im Aussagewerk/);
  assert.match(whereHtml(ROWS.x1), /Entwurf ersetzt · l · M7 → M8/);
  assert.match(whereHtml({ ...ROWS.r1, details: { ref: { list: "l", label: "M3" } } }), /S-90016<\/span><span class="k-from">aus dem Warteraum l · M3/);
});

test("the Mögliche Folgerung: a waiting draft takes a new Fassung in place; the older form does not", () => {
  const html = blockHtml(BLOCK, 1, ROWS, null, FAMILIES);
  const goal = html.split('<tbody class="k-part k-part-goal">')[1];
  assert.match(goal, /<div class="fz" data-fz="l#M1"><span class="k-words" lang="de">Neue Fassung\.<\/span>/);
  assert.match(goal, /Entwurf im Warteraum · Fassung 2 · von dir · im Beleg-Viewer \(Notiz n\)<\/span><button type="button" class="fz-edit">Satz ändern/);
  assert.match(goal, /Frühere Fassungen \(1\)/);
  assert.match(goal, /noch nicht im Aussagewerk/);
  const older = blockHtml({ ...BLOCK, goal: { key: "d1", chain_role: null } }, 1, ROWS, null, FAMILIES);
  const olderGoal = older.split('<tbody class="k-part k-part-goal">')[1];
  assert.doesNotMatch(olderGoal, /fz-|Satz ändern/);
  assert.match(older, /\+ 1 weitere Prämisse außerhalb der Kette<\/summary><ul><li><span class="k-id">S-9<\/span> draußen/); // outside premises in their fold
  const entered = blockHtml({ ...BLOCK, goal: { key: "r2" } }, 1, { ...ROWS, r2: { ...ROW, details: { ref: { list: "l", label: "M1" } }, draft: { ...FASSUNG_DRAFT, editable: false, state_text: "eingetragen als S-90012" } } }, null, FAMILIES);
  assert.doesNotMatch(entered.split('<tbody class="k-part k-part-goal">')[1], /fz-edit/);
});

test("the conclusion is the last block in the same form", () => {
  const card = { key: "conclusion:0", row: "conclusion", source: "waiting", quote: "Q", matches: true };
  const conclusion = { text: "Neue Fassung.", lang: "de", segments: [["Neue Fassung.", null]], open: ["eine Annahme"], notices: [],
    kind: "waiting", ref: { list: "l", label: "M1" }, draft: FASSUNG_DRAFT, belege: [card], problem: null, id: null };
  const block = { target: "conclusion", premises: [{ key: "r1" }], goal: { key: "conclusion", chain_role: null }, notes: [], open: ["eine Annahme"] };
  const html = blockHtml(block, 3, ROWS, conclusion, FAMILIES);
  assert.match(html, /<h3>Block 3<\/h3>/);
  assert.match(html, /<tr class="k-goal" data-anchor="3:conclusion"><td class="k-num">F<\/td>/);
  assert.match(html, /class="fz-edit">Satz ändern/);
  assert.match(html, /Offene Voraussetzungen:<\/b> eine Annahme/);
  const older = conclusionRow({ kind: "text", text: "Ein Satz der Kette.", segments: [["Ein Satz der Kette.", null]], open: [] });
  assert.equal(older.kind, "draft");
  assert.doesNotMatch(blockHtml(block, 3, ROWS, { kind: "text", text: "T", segments: [["T", null]], open: [] }, FAMILIES), /fz-edit/);
  const gone = conclusionRow({ kind: "missing", text: null, problem: "nicht gefunden · l · M9", ref: { list: "l", label: "M9" } });
  assert.doesNotMatch(whereHtml(gone), /noch nicht im Aussagewerk/);
  assert.equal(conclusionRow({ kind: "stored", id: "S-5" }).kind, "stored");
});

test("Beleg cards per block row: a statement in two blocks has its cards beside each", () => {
  const payload = { rows: Object.values(ROWS), conclusion: { belege: [{ key: "conclusion:0", row: "conclusion" }] }, blocks: [
    BLOCK, { target: "conclusion", premises: [{ key: "r1" }, { key: "w1" }], goal: { key: "conclusion" } }] };
  const cards = blockCards(payload);
  assert.deepEqual(cards.map((c) => [c.key, c.row]), [
    ["1:r1:0", "1:r1"], ["1:w1:0", "1:w1"], ["2:r1:0", "2:r1"], ["2:w1:0", "2:w1"], ["2:conclusion:0", "2:conclusion"]]);
});

test("the page is the blocks only: no overview, no section heading; the blocks right under the title", () => {
  const page = readFileSync(new URL("../../src/beleg_viewer/static/kette.html", import.meta.url), "utf8");
  assert.doesNotMatch(page, /Kette im Überblick|k-table|k-rows|<h2|Begründungsblöcke<\/h2>|<details/);
  const main = page.slice(page.indexOf('<div class="k-main">'));
  const order = ['id="k-error"', 'id="k-warnings"', 'id="k-legend"', 'id="k-stage"', 'id="k-blocks"', 'class="k-cards"', 'id="k-cost"'].map((m) => main.indexOf(m));
  assert.ok(order.every((at, i) => at > 0 && (i === 0 || at > order[i - 1])), `order ${order}`);
  assert.doesNotMatch(readFileSync(new URL("../../src/beleg_viewer/static/kette.mjs", import.meta.url), "utf8"), /overviewRowHtml|conclusionHtml|k-rows/);
});

test("a Beleg card: work, printed page, quote, check or the differing words, link into the PDF", () => {
  const good = cardHtml({ key: "r1:0", source: "store", kind: "passage", doc_id: "zot_000000000000900d", work: "Beispielautor (2020)", pages: [10], printed: ["399"], start: 1, end: 9, quote: "q", matches: true, link: "/viewer/zot_000000000000900d#stelle=1:9" });
  assert.match(good, /Beispielautor \(2020\)<\/span><span class="k-pages">S\. 399<\/span>/);
  assert.match(good, /✓ stimmt mit dem Text im Belegwerk überein/);
  assert.match(good, /href="\/viewer\/zot_000000000000900d#stelle=1:9"/);
  assert.match(good, /Kontext \+/);
  const bad = cardHtml({ key: "r1:1", source: "waiting", kind: "passage", work: "W", pages: [4], printed: [null], start: 1, end: 2, quote: "a b", matches: false, diff: [["=", "a"], ["-", "b"], ["+", "c"]] });
  assert.match(bad, /PDF 5/); // never a printed page it does not have
  assert.match(bad, /vom Aussagewerk nicht geprüft/);
  assert.match(bad, /a <del>b<\/del> <ins>c<\/ins>/);
  const cell = cardHtml({ key: "r1:2", source: "store", kind: "cell", work: "W", pages: [], printed: [], table: { index: 0, row: "Alter", column: "r" }, quote: "0.42", matches: null, message: "table() has no cell" });
  assert.doesNotMatch(cell, /Kontext/);
  assert.match(cell, /Tabelle 0 · Zeile „Alter“ · Spalte „r“/);
});

test("context unfolds by sentences: step 1 completes the passage's sentence and adds one on each side", () => {
  const before = "Erster Satz. Zweiter Satz. Dritter Satz beginnt hier ";
  const after = " und endet dort. Vierter Satz. Fünfter Satz.";
  let cut = cutSentences(before, "die Stelle", after, 1);
  assert.equal(cut.before, "Zweiter Satz. Dritter Satz beginnt hier ");
  assert.equal(cut.after, " und endet dort. Vierter Satz.");
  assert.ok(cut.moreBefore && cut.moreAfter);
  cut = cutSentences(before, "die Stelle", after, 5, { clippedBefore: false, clippedAfter: false });
  assert.equal(cut.before, before);
  assert.equal(cut.after, after);
  assert.ok(!cut.moreBefore && !cut.moreAfter);
  cut = cutSentences("A eins. B zwei. ", "C drei.", " D vier. E fünf.", 1);
  assert.equal(cut.before, "B zwei. ");
  assert.equal(cut.after, " D vier.");
  assert.equal(contextChars(1), 500);
  assert.equal(contextChars(100), 4000);
});

test("cards sit level with their rows, never overlap, and a focused row pins its cards", () => {
  const cards = [{ key: "r1:0", row: "r1", h: 80 }, { key: "r1:1", row: "r1", h: 80 }, { key: "r2:0", row: "r2", h: 60 }, { key: "r4:0", row: "r4", h: 60 }];
  const rowTop = { r1: 0, r2: 90, r3: 180, r4: 400 };
  const plan = planCards(cards, rowTop);
  const top = Object.fromEntries(plan.map((c) => [c.id, c.top]));
  assert.equal(top["r1:0"], 0);
  assert.equal(top["r1:1"], 80 + GAP);
  assert.ok(top["r2:0"] >= top["r1:1"] + 80 + GAP); // pushed down, not overlapping
  assert.equal(top["r4:0"], 400); // room there: level with its row
  const dense = { r1: 200, r2: 220, r3: 240, r4: 400 };
  assert.ok(Object.fromEntries(planCards(cards, dense).map((c) => [c.id, c.top]))["r2:0"] > 250); // displaced without focus
  const pinned = Object.fromEntries(planCards(cards, dense, "r2").map((c) => [c.id, c.top]));
  assert.equal(pinned["r2:0"], 220); // level with the focused row
  assert.ok(pinned["r1:1"] + 80 + GAP <= 220); // the others give way above
  assert.ok(pinned["r1:0"] + 80 + GAP <= pinned["r1:1"]);
  assert.equal(leaderPath(300, 20, 200, 40), "M300,20 C250,20 250,40 200,40");
});
