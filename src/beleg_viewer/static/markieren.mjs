// Mark PDF passages to compose a proposed statement for explicit saving in Werkbank.
import { anchorPoint, pagesLabel, placeCards, rectStyle } from "./geometry.mjs";
import {
  belegPlaces, belegStart, buildRecord, handOverLink, readiness, takeBeleg, trimQuote,
} from "./markieren-record.mjs";
import { $, $$, DOC_ID, DOC_IDS, MULTI, esc, getJSON, tagOf, toast } from "./state.mjs";
import { SETTINGS, word } from "./settings.mjs";

const draft = { open: false, text: "", lang: "de", belege: [], notice: "" };
let shelf = null; // every opened document's page stack, end to end (shelf.mjs)
let stage = null;
let pagesEl = null;
let layer = null;
let svg = null;
let card = null;
let pop = null;
let chosen = null; // the selection the floating button stands for
let frame = 0;

const idOf = (b) => `${b.doc_id}:${b.text_start}:${b.text_end}`;
const hasContent = () => draft.text.trim() !== "" || draft.belege.length > 0;
const record = () => buildRecord({ ...draft, name: SETTINGS.name });
const link = () => handOverLink(SETTINGS.werkbank, record());
// Why the draft cannot go to the Werkbank yet: the draft's own reasons, and an unknown address.
const blockers = () => [...readiness(draft),
  ...(SETTINGS.werkbank ? [] : [SETTINGS.error ?? "Die Adresse der Werkbank ist nicht bekannt."])];

// ---------- mount: one layer in the page stack, a row in the side panel, the listeners ----------
export function mount({ shelf: pageShelf, stage: stageEl, pages }) {
  shelf = pageShelf;
  stage = stageEl;
  pagesEl = pages;
  if (!$('link[href="/static/markieren.css"]')) {
    document.head.insertAdjacentHTML("beforeend", '<link rel="stylesheet" href="/static/markieren.css">');
  }
  pagesEl.insertAdjacentHTML("beforeend", '<svg class="mk-links" id="mk-links"></svg><div class="mk-layer" id="mk-layer" hidden></div>');
  svg = $("#mk-links");
  layer = $("#mk-layer");
  pop = $("#mark-pop");
  if (!pop) {
    document.body.insertAdjacentHTML("beforeend", '<div class="mark-pop" id="mark-pop" hidden></div>');
    pop = $("#mark-pop");
  }
  pop.innerHTML = `<button class="mk-take" title="Die markierte Stelle als Beleg in den Entwurf (Taste B). Mit ⇧ (Shift): als weitere Stelle zur selben Aussage."><span class="mk-one">Als Beleg aufnehmen</span><span class="mk-more">+ weitere Stelle zur selben Aussage</span></button><span class="mk-keys"></span>`;
  const take = $(".mk-take", pop);
  take.addEventListener("mousedown", (e) => e.preventDefault()); // keep the selection
  take.addEventListener("click", (e) => confirmSelection(e.shiftKey));
  const row = document.createElement("div");
  row.className = "mk-row";
  row.innerHTML = `<button id="mk-new" title="Eine neue Aussage aus Stellen im PDF zusammenstellen">+ Aussage</button><span><span class="sw mk"></span>Text im PDF markieren, dann „Als Beleg aufnehmen“ (B; ⇧B fügt hinzu)</span>`;
  const layers = $(".panel .layers");
  if (layers) layers.after(row);
  else $(".panel")?.prepend(row);
  $("#mk-new").addEventListener("click", () => openCard(true));
  document.addEventListener("selectionchange", schedulePop);
  document.addEventListener("keydown", onKey);
  document.addEventListener("keyup", (e) => { if (e.key === "Shift") pop.classList.remove("shift"); });
  stage.addEventListener("scroll", () => { schedulePop(); schedulePlace(); }, { passive: true });
  window.addEventListener("resize", schedulePlace);
  new ResizeObserver(schedulePlace).observe(pagesEl);
  window.addEventListener("beforeunload", (e) => {
    if (!hasContent()) return;
    e.preventDefault();
    e.returnValue = "";
  });
  window.__markieren = { draft, record, link }; // for the browser check
}

// ---------- the selection and the floating button ----------
const clamp01 = (v) => Math.max(0, Math.min(1, v));

// The current selection, when it lies in a page's text layer: its text, paper, PDF page and
// where it starts on that page (fractions of the displayed page).
function readSelection() {
  const sel = window.getSelection?.();
  if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
  const text = sel.toString();
  if (!text.trim()) return null;
  const range = sel.getRangeAt(0);
  const node = range.startContainer.nodeType === 1 ? range.startContainer : range.startContainer.parentElement;
  const pageEl = node?.closest?.(".page");
  if (!pageEl || !node.closest(".textLayer") || !stage.contains(pageEl)) return null;
  const rects = [...range.getClientRects()].filter((r) => r.width > 0.5 && r.height > 0.5);
  if (!rects.length) return null;
  const box = pageEl.getBoundingClientRect();
  return {
    text, docId: pageEl.dataset.docId || DOC_ID, pi: +pageEl.dataset.pi, // the paper's own page
    x: clamp01((rects[0].left - box.left) / box.width), y: clamp01((rects[0].top - box.top) / box.height),
    end: rects.at(-1),
  };
}

function schedulePop() {
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(showPop);
}

function showPop() {
  chosen = readSelection();
  if (!chosen) {
    pop.hidden = true;
    return;
  }
  pop.hidden = false;
  const r = chosen.end;
  const x = Math.min(Math.max(8, r.right - pop.offsetWidth / 2), window.innerWidth - pop.offsetWidth - 8);
  const below = r.bottom + 8 + pop.offsetHeight < window.innerHeight;
  pop.style.left = `${x}px`;
  pop.style.top = `${below ? r.bottom + 8 : r.top - pop.offsetHeight - 8}px`;
  $(".mk-keys", pop).textContent = draft.belege.length ? "B ersetzt den zuletzt aufgenommenen · ⇧ fügt hinzu" : "B · ⇧ fügt hinzu";
}

function onKey(e) {
  if (e.key === "Shift") pop.classList.add("shift");
  if (e.target.matches?.("input, textarea, select, [contenteditable]")) return;
  if (e.key === "Escape") pop.hidden = true;
  if ((e.key === "b" || e.key === "B") && !e.metaKey && !e.ctrlKey && !e.altKey && readSelection()) {
    e.preventDefault();
    confirmSelection(e.shiftKey);
  }
}

// ---------- a selection becomes a Beleg ----------
async function confirmSelection(add) {
  const sel = readSelection() ?? chosen;
  if (!sel) return;
  pop.hidden = true;
  const params = new URLSearchParams({ q: sel.text, page: String(sel.pi), x: sel.x.toFixed(4), y: sel.y.toFixed(4) });
  let got;
  try {
    got = await getJSON(`/api/find_quote/${sel.docId}?${params}`);
  } catch (error) {
    toast(`Die Stelle ließ sich nicht nachschlagen: ${error.message}`, 4000);
    return;
  }
  openCard(false);
  if (!got.found) {
    draft.notice = `${got.message ?? "Nicht gefunden."}${got.count ? ` (${got.count}× im ${word("paper")}, ${got.on_page}× auf dieser Seite)` : ""}`;
    renderCard();
    toast(`Nicht übernommen: die Auswahl steht so nicht auf dieser Seite im Text ${word("library")}`, 3500);
    return;
  }
  const beleg = {
    doc_id: got.doc_id, text_start: got.text_start, text_end: got.text_end, quote: got.quote,
    work: got.work, pages: got.pages, printed: got.printed, certain: got.certain, exact: got.exact,
    match: got.match, count: got.count, chosen_by: got.chosen_by, check: "pending",
  };
  const taken = takeBeleg(draft.belege, beleg, { add });
  if (taken.duplicate) {
    toast("Diese Stelle ist schon im Entwurf");
    return;
  }
  draft.belege = taken.belege;
  draft.notice = "";
  if (taken.replaced) unpaint(taken.replaced);
  paint(beleg);
  window.getSelection()?.removeAllRanges();
  renderCard();
  verify(beleg);
}

// Read the quote back as the library's text at its offsets: the check the ingestion makes.
async function verify(beleg) {
  try {
    const got = await getJSON(`/api/text/${beleg.doc_id}?start=${beleg.text_start}&end=${beleg.text_end}&chars=0`);
    beleg.check = got.text === beleg.quote ? "ok" : "bad";
  } catch (error) {
    beleg.check = "error";
    beleg.checkError = `nicht prüfbar: ${error.message}`;
  }
  if (draft.belege.includes(beleg)) renderCard();
}

// ---------- highlights: their own layer on the pages ----------
function paint(beleg) {
  for (const { g, page: p } of belegPlaces(beleg, DOC_IDS, shelf)) {
    for (const rect of g.rects) {
      const d = document.createElement("div");
      d.className = `hl mk${g.certain === false ? " guess" : ""}`;
      Object.assign(d.style, rectStyle(rect, p.w, p.h));
      d.dataset.mk = idOf(beleg);
      p.overlay.append(d);
    }
  }
}

function unpaint(beleg) {
  $$(".hl.mk").filter((d) => d.dataset.mk === idOf(beleg)).forEach((d) => d.remove());
}

// ---------- the composition card ----------
function openCard(focus) {
  if (!card) buildCard();
  draft.open = true;
  layer.hidden = false;
  pagesEl.classList.add("mk-open");
  stage.classList.add("marking");
  renderCard();
  if (focus) $(".mk-text", card).focus({ preventScroll: true });
}

function closeCard() {
  draft.belege.forEach(unpaint);
  Object.assign(draft, { open: false, text: "", lang: "de", belege: [], notice: "" });
  $(".mk-text", card).value = "";
  layer.hidden = true;
  svg.innerHTML = "";
  pagesEl.classList.remove("mk-open");
  stage.classList.remove("marking");
}

function buildCard() {
  card = document.createElement("div");
  card.className = "mk-card";
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", "Neue Aussage aus markierten Stellen");
  card.innerHTML = `<div class="mk-head"><b>Neue Aussage · Entwurf</b><span class="mk-sp"></span><button class="mk-close" title="Entwurf verwerfen">×</button></div>
    <textarea class="mk-text" rows="4" placeholder="Die Aussage: ein Satz, der wahr oder falsch sein kann"></textarea>
    <div class="mk-lang" role="group" aria-label="Sprache der Aussage"><button data-lang="de">de</button><button data-lang="en">en</button></div>
    <p class="mk-notice warn" hidden></p>
    <ol class="mk-belege"></ol>
    <p class="mk-hint">Text im PDF markieren, dann „Als Beleg aufnehmen“ (Taste B). Mit ⇧ (Shift) kommt eine weitere Stelle zur selben Aussage; ohne ⇧ ersetzt die neue Auswahl die zuletzt aufgenommene.</p>
    <details class="mk-json"><summary>Aufnahme-Datensatz (JSON)</summary><pre></pre></details>
    <div class="mk-actions"><button class="mk-go">Zur Werkbank ↗</button><button class="mk-copy">JSON kopieren</button></div>
    <p class="mk-why"></p>
    <p class="mk-foot">Nur in dieser Seite, im Speicher: Neu laden oder Verwerfen löscht den Entwurf. Der Viewer speichert nichts; die Werkbank schreibt erst auf deinen Klick.</p>`;
  layer.append(card);
  $(".mk-text", card).addEventListener("input", (e) => { draft.text = e.target.value; renderOutputs(); });
  $$(".mk-lang button", card).forEach((b) => b.addEventListener("click", () => { draft.lang = b.dataset.lang; renderCard(); }));
  $(".mk-go", card).addEventListener("click", () => {
    if (blockers().length) return;
    window.open(link(), "_blank", "noopener");
  });
  $(".mk-copy", card).addEventListener("click", async () => {
    if (await copyText(JSON.stringify(record()))) {
      toast("Datensatz kopiert: eine Zeile JSON im Aufnahmeformat");
      return;
    }
    // The clipboard refused (a browser setting): show the JSON selected for Cmd/Ctrl+C.
    const fold = $(".mk-json", card);
    fold.open = true;
    getSelection().selectAllChildren($("pre", fold));
    toast("Kopieren nicht erlaubt: der Datensatz ist markiert, mit Cmd/Strg+C kopieren", 4000);
  });
  const close = $(".mk-close", card);
  close.addEventListener("click", () => {
    if (!hasContent() || close.classList.contains("sure")) {
      close.classList.remove("sure");
      close.textContent = "×";
      closeCard();
      return;
    }
    close.classList.add("sure");
    close.textContent = "Verwerfen?";
    setTimeout(() => { close.classList.remove("sure"); close.textContent = "×"; }, 2500);
  });
  $(".mk-belege", card).addEventListener("click", (e) => {
    const li = e.target.closest("li[data-mk]");
    const beleg = li && draft.belege.find((b) => idOf(b) === li.dataset.mk);
    if (!beleg) return;
    if (e.target.closest(".mk-rm")) {
      draft.belege = draft.belege.filter((b) => b !== beleg);
      unpaint(beleg);
      renderCard();
    } else {
      shelf.scrollTo(belegStart(beleg, DOC_IDS));
    }
  });
  $(".mk-belege", card).addEventListener("mouseover", (e) => hot(e.target.closest("li[data-mk]")?.dataset.mk));
  $(".mk-belege", card).addEventListener("mouseleave", () => hot(null));
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    Object.assign(area.style, { position: "fixed", opacity: "0", left: "-9999px" });
    document.body.append(area);
    area.select();
    let done = false;
    try {
      done = document.execCommand("copy");
    } catch {
      done = false;
    }
    area.remove();
    return done;
  }
}

function hot(id) {
  $$(".mk-hot").forEach((e) => e.classList.remove("mk-hot"));
  if (!id) return;
  [...$$(".hl.mk"), ...$$(".mk-link, .mk-dot")].filter((e) => e.dataset.mk === id).forEach((e) => e.classList.add("mk-hot"));
}

// How the selection was found when it is not the library's text byte for byte (marking.py).
const MATCH = {
  normalised: "Auswahl angeglichen (Zeilenumbrüche, Trennstriche, Ligaturen, Akzente)",
  letters: "nach den Buchstaben gefunden (Leerraum und Trennstriche übergangen)",
};

const checkOf = (kind) => ({
  ok: ["✓", `Zitat = Text ${word("library")} an diesen Offsets (so prüft auch die Aufnahme)`],
  bad: ["⚠", `Zitat weicht vom Text ${word("library")} an diesen Offsets ab`],
  error: ["?", `Zitat ließ sich nicht gegen den Text ${word("library")} prüfen`],
  pending: ["…", "wird geprüft"],
})[kind];

// A Beleg's work; among several opened documents also which of them ("Beispielautor (2020), Kap. 19").
function workOf(b) {
  const work = b.work ?? b.doc_id;
  const doc = DOC_IDS.indexOf(b.doc_id);
  const tag = MULTI && doc >= 0 ? tagOf(doc) : null;
  return tag && tag !== work ? `${work}, ${tag}` : work;
}

function belegRow(b) {
  const [mark, title] = checkOf(b.check) ?? checkOf("pending");
  const where = pagesLabel((b.pages ?? []).map((g) => g.page_index), b.printed);
  const notes = [];
  if (!b.exact) notes.push(`${MATCH[b.match] ?? MATCH.normalised}; das Zitat ist der Text ${word("library")}`);
  if (b.count > 1) notes.push(`${b.count}× im ${word("paper")}; ${b.chosen_by === "position" ? "das an der markierten Stelle" : "das auf dieser Seite"} genommen`);
  if (b.certain === false) notes.push("Lage auf der Seite geschätzt");
  if (b.checkError) notes.push(b.checkError);
  return `<li data-mk="${esc(idOf(b))}"><div class="mk-meta"><b>${esc(workOf(b))}</b><span>${esc(where)}</span><span class="mk-check ${esc(b.check)}" title="${esc(title)}">${mark}</span><span class="mk-sp"></span><button class="mk-rm" title="Beleg aus dem Entwurf nehmen">×</button></div>
    <div class="mk-quote">„${esc(trimQuote(b.quote))}“</div>${notes.length ? `<div class="mk-note">${esc(notes.join(" · "))}</div>` : ""}</li>`;
}

function renderCard() {
  if (!card) return;
  $$(".mk-lang button", card).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === draft.lang)));
  const notice = $(".mk-notice", card);
  notice.hidden = !draft.notice;
  notice.textContent = draft.notice;
  $(".mk-belege", card).innerHTML = draft.belege.map(belegRow).join("");
  $(".mk-hint", card).hidden = draft.belege.length > 1;
  renderOutputs();
  place();
}

function renderOutputs() {
  const why = blockers();
  $(".mk-json pre", card).textContent = JSON.stringify(record(), null, 2);
  const go = $(".mk-go", card);
  go.disabled = why.length > 0;
  go.title = why.length ? why.join(" ") : `öffnet ${SETTINGS.werkbank}/neu in einem neuen Tab; die Werkbank schreibt erst auf deinen Klick`;
  const target = why.length ? "" : link();
  $(".mk-why", card).innerHTML = why.length ? esc(why.join(" "))
    : `Übergabe: <code>${esc(target.slice(0, target.indexOf("#record=") + 20))}…</code> (${target.length} Zeichen)`;
}

// ---------- placing the card: level with the last Beleg, kept in view ----------
function schedulePlace() {
  if (draft.open) requestAnimationFrame(place);
}

function anchorOf(beleg) {
  const at = belegPlaces(beleg, DOC_IDS, shelf).find(({ g }) => g.rects?.length);
  return at ? anchorPoint([at.g], shelf.box(at.page.gi)) : null;
}

function place() {
  if (!draft.open || !card || !shelf?.pages.length) return;
  const left = Math.max(...shelf.pages.map((p) => p.el.offsetLeft + p.el.offsetWidth)) + 46;
  card.style.left = `${left}px`;
  const h = card.offsetHeight;
  const banner = $("#banner")?.offsetHeight ?? 0;
  const viewTop = stage.scrollTop - pagesEl.offsetTop + banner + 8;
  const viewBottom = stage.scrollTop - pagesEl.offsetTop + stage.clientHeight - 8;
  const last = draft.belege.at(-1);
  const anchor = last ? anchorOf(last) : null;
  const want = anchor ? anchor.y - 16 : viewTop + 12;
  const [placed] = placeCards([{ id: "mk", want, h }], ["mk"], want);
  const top = h > viewBottom - viewTop ? viewTop : Math.min(Math.max(placed.top, viewTop), viewBottom - h);
  card.style.top = `${top}px`;
  drawLinks(left, top);
}

function drawLinks(left, top) {
  svg.innerHTML = "";
  svg.setAttribute("width", pagesEl.scrollWidth);
  svg.setAttribute("height", pagesEl.scrollHeight);
  const NS = "http://www.w3.org/2000/svg";
  for (const b of draft.belege) {
    const a = anchorOf(b);
    if (!a) continue;
    const x1 = left - 1;
    const y1 = top + 15;
    const dx = Math.max(36, (x1 - a.x) * 0.55);
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", `M${x1},${y1} C${x1 - dx},${y1} ${a.x + dx},${a.y} ${a.x},${a.y}`);
    path.setAttribute("class", "mk-link");
    path.dataset.mk = idOf(b);
    const dot = document.createElementNS(NS, "circle");
    Object.entries({ cx: a.x, cy: a.y, r: 3, class: "mk-dot" }).forEach(([k, v]) => dot.setAttribute(k, v));
    dot.dataset.mk = idOf(b);
    svg.append(path, dot);
  }
}
