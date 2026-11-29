// node --test tests/js — the profile's values on the page (/api/settings): read once, nothing
// assumed without them; with embeddings off no meaning or hybrid buttons and no costs.
// Every value here is invented.
import test from "node:test";
import assert from "node:assert/strict";

globalThis.location = { pathname: "/viewer/zot_0123456789abcdef", hash: "" }; // state.mjs, via panel.mjs
const { SETTINGS, applySettings, loadSettings, showsCosts } = await import("../../src/beleg_viewer/static/settings.mjs");
const { modesHtml } = await import("../../src/beleg_viewer/static/panel.mjs");

const ANSWER = {
  werkbank: "http://127.0.0.1:9202", hand_over: "http://127.0.0.1:9202/neu#record=",
  owner_token: "kim", name: "Kim Beispiel", embeddings: "openai",
  modes: ["lexical", "semantic", "hybrid"], variant: "legal",
};

const answering = (status, body) => async (url) => {
  assert.equal(url, "/api/settings");
  return { ok: status === 200, status, json: async () => body };
};

test("before an answer: no Werkbank, no owner, no name, lexical only, no costs", () => {
  assert.equal(SETTINGS.werkbank, null);
  assert.equal(SETTINGS.owner_token, null);
  assert.equal(SETTINGS.name, null);
  assert.deepEqual(SETTINGS.modes, ["lexical"]);
  assert.equal(showsCosts(), false);
});

test("the answer is taken key by key; an unknown key is ignored", async () => {
  await loadSettings(answering(200, { ...ANSWER, later: "a newer server's key" }));
  assert.equal(SETTINGS.error, null);
  assert.equal(SETTINGS.werkbank, "http://127.0.0.1:9202");
  assert.equal(SETTINGS.owner_token, "kim");
  assert.equal(SETTINGS.name, "Kim Beispiel");
  assert.equal(SETTINGS.variant, "legal");
  assert.equal("later" in SETTINGS, false);
  assert.equal(showsCosts(), true);
});

test("a failed read keeps nothing assumed and says why", async () => {
  applySettings({});
  await loadSettings(answering(500, { error: "x" }));
  assert.match(SETTINGS.error, /Einstellungen des Viewers nicht gelesen: HTTP 500/);
  assert.equal(SETTINGS.werkbank, null);
  await loadSettings(async () => { throw new Error("offline"); });
  assert.match(SETTINGS.error, /offline/);
});

test("embeddings off: no mode switch, no costs; on: the three buttons", () => {
  applySettings({ ...ANSWER, embeddings: "off", modes: ["lexical"] });
  assert.equal(showsCosts(), false);
  assert.equal(modesHtml(SETTINGS.modes, "lexical"), "");
  applySettings(ANSWER);
  const html = modesHtml(SETTINGS.modes, "semantic");
  assert.deepEqual([...html.matchAll(/data-mode="(\w+)"/g)].map((m) => m[1]), ["lexical", "semantic", "hybrid"]);
  assert.match(html, /data-mode="semantic" aria-pressed="true"[^>]*>Bedeutung</);
});

test("local meaning search offers three modes without a paid-API warning", () => {
  applySettings({ ...ANSWER, embeddings: "ollama" });
  assert.equal(showsCosts(), false);
  const html = modesHtml(SETTINGS.modes, "semantic");
  assert.match(html, /Lokale Suche: keine API-Kosten/);
  assert.doesNotMatch(html, /Anfrage: kostet/);
  assert.match(html, /data-mode="semantic" aria-pressed="true"/);
});
