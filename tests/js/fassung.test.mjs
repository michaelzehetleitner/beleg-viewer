// node --test tests/js — a draft's Fassungen on a page: the fold, the editor, the request, the answers.
import test from "node:test";
import assert from "node:assert/strict";
import { describe, draftKey, foldHtml, outcome, requestBody, sentenceHtml } from "../../src/beleg_viewer/static/fassung.mjs";
import { applySettings } from "../../src/beleg_viewer/static/settings.mjs";

// A legacy owner token (/api/settings): the page reads exactly as before the profile.
applySettings({ owner_token: "mz" });

const W = [
  { wording: 1, text: "Erste Fassung.", text_lang: "de", by: "agent", where: null, where_detail: null, at: null },
  { wording: 2, text: "Zweite <Fassung>.", text_lang: "de", by: "mz", where: "werkbank", where_detail: null, at: "2026-09-30T12:18:42Z" },
  { wording: 3, text: "Dritte Fassung.", text_lang: "de", by: "mz", where: "viewer", where_detail: "Notiz n", at: "2026-09-30T12:27:28Z" },
];
const DRAFT = { list: "pilot-fassungen", label: "P1", found: true, state: "marked", state_text: "Entwurf im Warteraum · vorgemerkt",
  editable: true, wording: 3, wordings: W, text: "Dritte Fassung.", text_lang: "de" };

test("von dir is whoever the profile names as owner; another token is shown as it is", () => {
  applySettings({ owner_token: "kim" });
  assert.equal(describe({ wording: 2, by: "kim", where: "viewer" }), "Fassung 2 · von dir · im Beleg-Viewer");
  assert.equal(describe({ wording: 3, by: "mz", where: "viewer" }), "Fassung 3 · mz · im Beleg-Viewer");
  assert.equal(describe({ wording: 4, by: "agent" }), "Fassung 4 · vom Agenten · aus der Liste");
  applySettings({}); // no answer from /api/settings: nobody is "dir"
  assert.equal(describe({ wording: 2, by: "kim", where: "viewer" }), "Fassung 2 · kim · im Beleg-Viewer");
  applySettings({ owner_token: "mz" });
});

test("who, where and when, in the Werkbank's words", () => {
  assert.equal(describe(W[0]), "Fassung 1 · vom Agenten · aus der Liste");
  assert.equal(describe(W[1]), "Fassung 2 · von dir · an der Werkbank · 2026-09-30 12:18:42 UTC");
  assert.equal(describe(W[2]), "Fassung 3 · von dir · im Beleg-Viewer (Notiz n) · 2026-09-30 12:27:28 UTC");
  assert.equal(describe({ wording: 4, by: "agent", where: "forschungsbank", where_detail: "Kette k" }),
    "Fassung 4 · vom Agenten · in der Forschungsbank (Kette k)");
});

test("the fold holds every earlier Fassung, oldest first, escaped; none when there is one", () => {
  const html = foldHtml(W);
  assert.match(html, /<summary>Frühere Fassungen \(2\)<\/summary>/);
  assert.ok(html.indexOf("Erste Fassung.") < html.indexOf("Zweite"));
  assert.ok(html.includes("Zweite &lt;Fassung&gt;."));
  assert.ok(!html.includes("Dritte Fassung."), "the current Fassung is not in the fold");
  assert.equal(foldHtml(W.slice(0, 1)), "");
});

test("a waiting draft: its sentence, state and Fassung, a button to change it", () => {
  const html = sentenceHtml(DRAFT, "<p>Dritte Fassung.</p>", new Map());
  assert.match(html, /data-fz="pilot-fassungen#P1"/);
  assert.match(html, /Entwurf im Warteraum · vorgemerkt · Fassung 3/);
  assert.match(html, /class="fz-edit">Satz ändern</);
  assert.doesNotMatch(html, /textarea/);
});

test("entered, replaced or closed drafts are read-only: no button, the fold stays", () => {
  const entered = { ...DRAFT, state: "entered", state_text: "eingetragen als S-9", editable: false };
  const open = new Map([[draftKey(DRAFT), { open: true, text: "x", base: { wording: 3, text: "Dritte Fassung." } }]]);
  const html = sentenceHtml(entered, "<p>w</p>", open);
  assert.doesNotMatch(html, /fz-edit|textarea|fz-save/);
  assert.match(html, /eingetragen als S-9 · Fassung 3/);
  assert.match(html, /Frühere Fassungen \(2\)/);
});

test("the open editor: the owner's text kept, save enabled only when it differs", () => {
  const same = new Map([[draftKey(DRAFT), { open: true, text: "Dritte Fassung.", base: { wording: 3, text: "Dritte Fassung." } }]]);
  assert.match(sentenceHtml(DRAFT, "", same), /class="fz-save" disabled>/);
  const changed = new Map([[draftKey(DRAFT), { open: true, text: "Mein <Satz>", base: { wording: 3, text: "Dritte Fassung." } }]]);
  const html = sentenceHtml(DRAFT, "", changed);
  assert.match(html, /<textarea class="fz-text"[^>]*lang="de">Mein &lt;Satz&gt;<\/textarea>/);
  assert.match(html, /class="fz-save">Fassung speichern/);
  assert.match(html, /auf Grundlage von Fassung 3/);
});

test("a refusal shows the newer Fassung and keeps the owner's text, with a way to build on it", () => {
  const newer = { wording: 4, text: "Neuere Fassung.", by: "mz", where: "forschungsbank", where_detail: "Kette k", at: "2026-09-30T13:00:00Z" };
  const edits = new Map([[draftKey(DRAFT), { open: true, text: "Mein Satz", base: { wording: 3, text: "Dritte Fassung." }, conflict: newer }]]);
  const html = sentenceHtml(DRAFT, "", edits);
  assert.match(html, /Inzwischen gibt es eine neuere Fassung, Fassung 4 · von dir · in der Forschungsbank \(Kette k\)/);
  assert.match(html, /<div class="fz-newer">Neuere Fassung.<\/div>/);
  assert.match(html, />Mein Satz<\/textarea>/);
  assert.match(html, /class="fz-take">Auf Fassung 4 aufbauen/);
  assert.match(html, /class="fz-save" disabled>/, "no second save on the old Fassung");
});

test("the request names the draft, the Fassung it builds on and the page; never who", () => {
  const edit = { text: "  Mein Satz.  ", base: { wording: 3 } };
  assert.deepEqual(requestBody(DRAFT, edit, { where: "viewer", name: "n" }),
    { list: "pilot-fassungen", label: "P1", based_on: 3, text: "Mein Satz.", where: "viewer", text_lang: "de", note: "n" });
  const chain = requestBody({ ...DRAFT, text_lang: null }, edit, { where: "forschungsbank", name: "k" });
  assert.equal(chain.chain, "k");
  assert.ok(!("note" in chain) && !("text_lang" in chain) && !("by" in chain));
});

test("the door's answers as the page takes them", () => {
  const current = W[2];
  assert.equal(outcome(200, { state: "written", current }).kind, "written");
  assert.equal(outcome(200, { state: "written", current }).message, "Gespeichert als Fassung 3; die frühere steht im Verlauf.");
  assert.equal(outcome(200, { state: "unchanged", current }).kind, "unchanged");
  assert.deepEqual(outcome(409, { state: "conflict", current }), { kind: "conflict", current, message: "" });
  const closed = outcome(409, { state: "refused", problems: ["P1 is closed: doppelt"] });
  assert.equal(closed.kind, "failed");
  assert.equal(closed.message, "Nicht gespeichert: P1 is closed: doppelt");
  assert.equal(closed.reload, true);
  assert.equal(outcome(403, { error: "a Fassung needs the header X-Beleg-Viewer: 1" }).reload, false);
  assert.match(outcome(503, { state: "unavailable", problems: ["no door"] }).message, /no door/);
});
