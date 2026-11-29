// node --test tests/js — the domain variants (Contract F §F.5) on the pages: one table of words
// per variant, research word for word as before, legal for legal casework; the work label shown
// once in the legal variant, and no chapter guessed from a title. Invented data.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { WORDING, applyWording, wordOf } from "../../src/beleg_viewer/static/wording.mjs";
import { SETTINGS, applySettings, word } from "../../src/beleg_viewer/static/settings.mjs";
import { docTag } from "../../src/beleg_viewer/static/works.mjs";
import { describe } from "../../src/beleg_viewer/static/fassung.mjs";
import { readiness } from "../../src/beleg_viewer/static/markieren-record.mjs";
import { outsideHtml } from "../../src/beleg_viewer/static/kette-render.mjs";

const A = "zot_00000000000000a1";
const B = "zot_00000000000000b2";
globalThis.location = { pathname: `/viewer/${A}+${B}`, hash: "" };
const state = await import("../../src/beleg_viewer/static/state.mjs");

const page = (name) => readFileSync(new URL(`../../src/beleg_viewer/static/${name}`, import.meta.url), "utf8");
// Every static text a page lets the variant replace: [key, the words it holds as written].
const placed = (html) => [...html.matchAll(/data-t="([^"]+)"[^>]*>([^<]*)</g)].map((m) => [m[1], m[2]]);
const PLACED = ["home.html", "kette.html", "index.html"].flatMap((name) => placed(page(name)));

// Today's words, as the pages wrote them before the variants: research must stay exactly so.
const TODAY = {
  paper: "Paper", papers: "Papers", work: "Werk", works: "Werks", worksIn: "Werken",
  library: "der Bibliothek", thread: "Thread", agentNote: "Notiz eines Agenten",
  agentNotes: "Notizen von Agenten", agentComment: "Kommentar des Agenten", byAgent: "vom Agenten",
  chain: "Aussagenkette", agentChain: "Aussagenkette eines Agenten", inChain: "in der Forschungsbank",
  noEntry: "kein Werk-Eintrag",
  noNote: "Keine Notiz geöffnet. Ein Agent legt eine JSON-Datei in den Notizordner des Viewers: eigener Text in Boxen, jede Box mit ihren Belegen im Format der Aussagewerk-Ernte (Paper, Zeichenbereich und Zitat, oder Tabellenzelle), und übergibt <code>#notiz=&lt;Dateiname&gt;</code>. Der Viewer prüft jedes Zitat gegen das Paper.",
};

test("research is today's wording; legal has every research key, and its own keys are page texts", () => {
  assert.deepEqual(WORDING.research, TODAY);
  const legalOnly = Object.keys(WORDING.legal).filter((key) => !(key in WORDING.research));
  assert.deepEqual(Object.keys(WORDING.research).filter((key) => !(key in WORDING.legal)), []);
  assert.deepEqual(legalOnly.sort(), [...new Set(PLACED.map(([key]) => key))].filter((k) => !(k in TODAY)).sort());
  for (const [key, written] of PLACED) {
    assert.ok(key in WORDING.legal, `${key} has a legal word`);
    if (key in TODAY) assert.equal(written, TODAY[key], `${key} is written as research says it`);
  }
  for (const words of Object.values(WORDING.legal)) assert.doesNotMatch(words, /Paper|Agent|Thread|Werk\b|Werks|Werken|Forschungsbank/);
});

test("the pages speak research until /api/settings names another variant", () => {
  assert.equal(SETTINGS.variant, "research");
  assert.equal(word("paper"), "Paper");
  assert.equal(describe({ wording: 2, by: "agent", where: "forschungsbank" }), "Fassung 2 · vom Agenten · in der Forschungsbank");
  assert.match(readiness({ text: "Satz.", belege: [{ check: "bad" }] }).join(), /mit dem Text der Bibliothek überein/);
  assert.equal(outsideHtml([{ text: "x", items: [{ id: "S-1", available: false }] }]).includes("<em>(kein Werk-Eintrag)</em>"), true);
  assert.equal(wordOf("medizin", "paper"), "Paper"); // an unknown variant: research
  assert.equal(wordOf("legal", "unbekannt"), "unbekannt");
});

test("the legal variant: Dokument, Gespräch, Notiz, Argumentkette", () => {
  applySettings({ variant: "legal" });
  assert.equal(word("paper"), "Dokument");
  assert.equal(`im Text ${word("library")}`, "im Text des Dokuments");
  assert.equal(describe({ wording: 2, by: "agent", where: "forschungsbank" }), "Fassung 2 · vom Assistenten · in der Argumentkette");
  assert.equal(describe({ wording: 3, by: "x", where: "thread" }), "Fassung 3 · x · im Gespräch");
  assert.match(readiness({ text: "Satz.", belege: [{ check: "bad" }] }).join(), /mit dem Text des Dokuments überein/);
  assert.ok(outsideHtml([{ text: "x", items: [{ id: "S-1", available: false }] }]).includes("<em>(kein Eintrag im Aussagewerk)</em>"));
  applySettings({});
});

test("a page's static texts take the variant's words; research leaves them as written", () => {
  const els = PLACED.map(([key, written]) => ({ dataset: { t: key }, innerHTML: written }));
  const root = { querySelectorAll: () => els };
  applyWording(root, "research");
  assert.deepEqual(els.map((e) => e.innerHTML), PLACED.map(([, written]) => written));
  applyWording(root, "legal");
  assert.deepEqual(els.map((e) => e.innerHTML), PLACED.map(([key]) => WORDING.legal[key]));
});

test("no chapter guessed from a title in the legal variant; its work label is shown once", () => {
  const chapter = { doc_id: A, title: "Kapitel 3 Anlagen", work: "Kapitel 3 Anlagen" };
  assert.equal(docTag(chapter), "Kap. 3");
  assert.equal(docTag(chapter, "legal"), "Kapitel 3 Anlagen");
  assert.equal(docTag({ doc_id: B, work: B }, "legal"), B);
  state.D.docs = [{ doc_id: A, title: "Kapitel 3 Anlagen", work: "Beispielautor (2020)" },
                  { doc_id: B, title: "Satzung", work: "Satzung" }];
  assert.equal(state.workTitle(state.D.docs[0]), "Beispielautor (2020) · Kapitel 3 Anlagen");
  assert.equal(state.tagOf(0), "Kap. 3");
  applySettings({ variant: "legal" });
  assert.equal(state.workTitle(state.D.docs[1]), "Satzung");
  assert.equal(state.tagOf(0), "Beispielautor (2020)"); // the label itself: in a legal library, the title
  assert.equal(state.titled(), false);
  applySettings({});
});
