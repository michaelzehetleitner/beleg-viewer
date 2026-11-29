// The viewer page: loads the opened documents — one, or several in one scroll
// (/viewer/<doc_id>+<doc_id>+…) — and ties the layers, the margin cards, the side panel, the
// page overview and the find bar together. Step 1 only shows. The entries and the data behind
// them are in entries.mjs.
import { Shelf } from "./shelf.mjs";
import * as layers from "./layers.mjs";
import * as cards from "./cards.mjs";
import * as panel from "./panel.mjs";
import * as find from "./find.mjs";
import * as overview from "./overview.mjs";
import * as entries from "./entries.mjs";
import * as markieren from "./markieren.mjs";
import { firstPos } from "./geometry.mjs";
import { loadSettings, word } from "./settings.mjs";
import {
  $, $$, D, DOC_IDS, MULTI, PASS, S, ST, act, citeOf, esc, focusPassages, getJSON, keyLayer,
  layerOf, noteBoxIds, passageLabel, titled, toast, workTitle,
} from "./state.mjs";

const stage = $("#stage");
const pagesEl = $("#pages");
const tip = $("#tip");
let stack = null; // the shelf: every opened document's page stack, end to end (shelf.mjs)

// ---------- selection ----------
function sel$(selector) {
  return $$(selector.replace(/"([^"]*)"/g, (_, v) => `"${CSS.escape(v)}"`));
}

// Mark everything that belongs to a selection: highlights, margin counts, cards, lines, list.
function markActive(sel) {
  $$(".active").forEach((e) => e.classList.remove("active"));
  let pdfEls = [];
  let panelEls = [];
  if (!sel) return { pdfEls, panelEls };
  if (sel.kind === "aw" && PASS.get(sel.id)) {
    pdfEls = sel$(`.hl[data-key="${sel.id}"], .marker[data-key="${sel.id}"], .link[data-key="${sel.id}"]`);
    for (const s of PASS.get(sel.id).statements) pdfEls.push(...sel$(`.fcard[data-stmt="${s}"]`));
    panelEls = sel$(`.card[data-key="${sel.id}"]`);
  } else if (sel.kind === "st" && ST[sel.id]) {
    const keys = ST[sel.id].passages;
    pdfEls = keys.flatMap((k) => sel$(`.hl[data-key="${k}"]`));
    pdfEls.push(...sel$(`.marker[data-key="${keys[sel.i ?? 0]}"], .fcard[data-stmt="${sel.id}"], .link[data-stmt="${sel.id}"]`));
    panelEls = [...sel$(`.panel [data-stmt="${sel.id}"]`), ...$$(".panel [data-parts]").filter((e) =>
      e.dataset.parts.split(" ").includes(sel.id))];
  } else if (sel.kind === "bw") {
    pdfEls = sel$(`.pages [data-hit="${sel.id}"]`);
    panelEls = sel$(`.card[data-hit="${sel.id}"]`);
  } else if (sel.kind === "handed") {
    pdfEls = $$(".handed");
    panelEls = $$(".focus.bwf");
  }
  [...pdfEls, ...panelEls].forEach((e) => e.classList.add("active"));
  return { pdfEls, panelEls };
}

// Where a selection starts: its document, page and height on the page.
const docPos = (doc, pages) => {
  const pos = firstPos(pages);
  return pos && { ...pos, doc: doc ?? 0 };
};

function posOf(sel) {
  if (sel.kind === "st") {
    const p = PASS.get(ST[sel.id]?.passages[sel.i ?? 0]);
    return docPos(p?.doc, p?.pages);
  }
  if (sel.kind === "bw") return docPos(S.search?.doc, S.search?.hits[sel.id]?.pages);
  if (sel.kind === "handed") return docPos(S.handed?.doc, S.handed?.pages);
  const p = PASS.get(sel.id);
  return docPos(p?.doc, p?.pages);
}

function select(sel, { scroll = true } = {}) {
  S.sel = sel;
  if (sel && (sel.kind === "aw" || sel.kind === "st")) {
    const L = sel.kind === "st" ? layerOf(sel.id) : keyLayer(sel.id);
    if (!S.layers[L]) setLayer(L, true);
  }
  if (sel?.kind === "bw" && !S.layers.bw) setLayer("bw", true);
  cards.placeFloats();
  const { pdfEls, panelEls } = markActive(sel);
  if (sel?.kind === "bw") panel.renderBwNav();
  if (!sel) return;
  revealInPanel(panelEls.find((e) => e.closest(".body")));
  if (scroll) {
    stack.scrollTo(posOf(sel));
    for (const e of pdfEls.filter((x) => x.classList.contains("marker"))) {
      e.classList.remove("flash");
      void e.offsetWidth;
      e.classList.add("flash");
    }
  }
}

// Scroll the side panel by hand: a second smooth scrollIntoView would cancel the stage's.
function revealInPanel(el) {
  const box = el?.closest(".body");
  if (!box) return;
  const r = el.getBoundingClientRect();
  const b = box.getBoundingClientRect();
  if (r.top < b.top + 8) box.scrollTop += r.top - b.top - 8;
  else if (r.bottom > b.bottom - 8) box.scrollTop += Math.min(r.bottom - b.bottom + 8, r.top - b.top - 8);
}

function step(dir) {
  const s = S.sel;
  if (S.tab === "bw" && S.search?.hits.length) {
    const n = S.search.hits.length;
    select({ kind: "bw", id: s?.kind === "bw" ? (s.id + dir + n) % n : 0 });
    return;
  }
  if (S.tab === "nt" && noteBoxIds().length) {
    const ids = noteBoxIds();
    const cur = s?.kind === "st" ? ids.indexOf(s.id) : -1;
    select({ kind: "st", id: ids[(cur + dir + ids.length) % ids.length], i: 0 });
    return;
  }
  if (s?.kind === "st" && ST[s.id]?.passages.length > 1) {
    const n = ST[s.id].passages.length;
    select({ kind: "st", id: s.id, i: ((s.i ?? 0) + dir + n) % n });
    return;
  }
  const keep = focusPassages();
  const keys = [...PASS.values()].filter((p) => p.layer === "aw" && p.pages.length && (!keep || keep.has(p.key)))
    .sort((a, b) => a.doc - b.doc).map((p) => p.key);
  if (!keys.length) return;
  const cur = s?.kind === "aw" ? keys.indexOf(s.id) : -1;
  select({ kind: "aw", id: keys[(cur + dir + keys.length) % keys.length] });
}

// ---------- layers and zoom ----------
function setLayer(which, on) {
  S.layers[which] = on;
  $(`#lay-${which}`).checked = on;
  stage.classList.toggle(`hide-${which}`, !on);
  overview.paint();
  updatePageInfo();
  if (which !== "bw") cards.layoutCards();
}

const maxPageWidth = () => Math.max(1, ...stack.pages.map((p) => p.w));
const fitScale = () => (stage.clientWidth - 2 * 58 - (S.floats ? 340 : 0) - 4) / maxPageWidth();

// A zoom keeps the page in view where it was: the same page, at the same fraction of it (a
// fraction of the whole scroll drifts by pages when several documents are open).
function setScale(scale, keepFit = false) {
  const gi = stack.pages.length ? stack.current() : -1;
  const p = stack.pages[gi];
  const at = p ? (stage.scrollTop - p.el.offsetTop) / Math.max(1, p.el.offsetHeight) : 0;
  S.scale = stack.setScale(scale);
  if (!keepFit) S.fit = false;
  $("#zlvl").textContent = `${Math.round(S.scale * 100)} %`;
  pagesEl.classList.toggle("floating", S.floats);
  cards.layoutCards();
  if (p) stage.scrollTop = p.el.offsetTop + at * p.el.offsetHeight;
}

function refit() {
  if (S.fit && stack?.pages.length) setScale(Math.min(fitScale(), 1.6), true);
  else cards.layoutCards();
  if (stack?.pages.length) overview.resize();
}

// The header names the page in view: printed page first; among several documents its work.
function updatePageInfo() {
  if (!stack?.pages.length) return;
  const gi = stack.current();
  const p = stack.pages[gi];
  const doc = D.docs[p.doc];
  const n = stack.counts[p.doc];
  const printed = doc.printed[String(p.pi)];
  const where = printed
    ? `<b>S. ${esc(printed)}</b> · PDF-Seite ${p.pi + 1} von ${n}`
    : `<b>PDF-Seite ${p.pi + 1}</b> von ${n}`;
  $("#pageinfo").innerHTML = MULTI
    ? `<span class="pw" title="${esc(workTitle(doc))}">${esc(workTitle(doc))}</span> · ${where}` : where;
  overview.markCurrent(gi);
}

function go(hash) {
  location.hash = hash;
}

// ---------- pointer: cards, margin counts, and passages found by hit testing ----------
function targetAt(e) {
  const card = e.target.closest(".fcard");
  if (card) return { card: true, stmt: card.dataset.stmt };
  const m = e.target.closest(".marker");
  if (m) return { ...m.dataset, marker: true };
  const pageEl = e.target.closest(".page");
  if (!pageEl) return null;
  const r = pageEl.getBoundingClientRect();
  return layers.hitAt(+pageEl.dataset.gi, (e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height);
}

function tipFor(t) {
  if (t.key && PASS.get(t.key)) {
    const p = PASS.get(t.key);
    const nt = p.layer === "nt";
    const ids = p.statements.filter((key) => nt || !S.stmt || ST[key]?.id === S.stmt);
    return `<div class="th">${nt ? "Notiz" : "Aussagewerk"} · ${esc(passageLabel(p))} · ${ids.length} ${nt ? (ids.length === 1 ? "Box" : "Boxen") : (ids.length === 1 ? "Aussage" : "Aussagen")}</div><ul>${
      ids.slice(0, 6).map((key) => `<li><b>${nt ? `Box ${ST[key].n}` : esc(ST[key].id)}</b> ${esc(ST[key].text)}</li>`).join("")}${ids.length > 6 ? `<li>… und ${ids.length - 6} weitere</li>` : ""}</ul>`;
  }
  if (t.hit !== undefined && S.search) {
    const h = S.search.hits[+t.hit];
    return `<div class="th">Belegwerk · Treffer ${+t.hit + 1} · ${esc(passageLabel({ ...h, doc: S.search.doc }))}</div>${esc(h.heading.at(-1) ?? "")}`;
  }
  if (t.handed && S.handed) return `<div class="th">Belegwerk · aus dem ${word("thread")} übergeben</div>${esc(citeOf(S.handed))}`;
  return "";
}

stage.addEventListener("mousemove", (e) => {
  const t = targetAt(e);
  const carded = t && !t.card && t.key && cards.hasCards() && S.floats;
  cards.heat(t?.card ? t : t?.key ? t : null);
  stage.classList.toggle("hl-hover", !!t && !t.card);
  if (!t || t.card || carded) {
    tip.style.display = "none";
    return;
  }
  tip.innerHTML = tipFor(t);
  tip.style.display = tip.innerHTML ? "block" : "none";
  const x = Math.min(e.clientX + 16, window.innerWidth - tip.offsetWidth - 10);
  const y = e.clientY + 18 + tip.offsetHeight > window.innerHeight ? e.clientY - tip.offsetHeight - 12 : e.clientY + 18;
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
});
stage.addEventListener("mouseleave", () => {
  tip.style.display = "none";
  cards.heat(null);
});
stage.addEventListener("click", (e) => {
  const edit = e.target.closest(".fz-open"); // a margin card's "Satz ändern": its card in the panel
  if (edit) {
    panel.editBox(edit.dataset.box);
    return;
  }
  if (String(window.getSelection?.() ?? "").trim()) return; // a text selection is the reader's
  const head = e.target.closest(".workhead");
  if (head) {
    stack.scrollToWork(+head.dataset.doc);
    return;
  }
  const t = targetAt(e);
  if (!t) return;
  if (t.card) {
    // A second click on the same card steps to its next Beleg.
    const id = t.stmt;
    const n = ST[id].passages.length;
    const s = S.sel;
    panel.showTab(layerOf(id));
    select({ kind: "st", id, i: s?.kind === "st" && s.id === id ? ((s.i ?? 0) + 1) % n : 0 });
    return;
  }
  const scroll = { scroll: false };
  if (t.key && keyLayer(t.key) === "nt") {
    panel.showTab("nt");
    select({ kind: "aw", id: t.key }, scroll);
  } else if (t.key) {
    panel.showTab("aw");
    // #aussage: the statement's entry in this passage's document.
    const own = S.stmt ? PASS.get(t.key)?.statements.find((key) => ST[key]?.id === S.stmt) : null;
    if (own) select({ kind: "st", id: own, i: ST[own].passages.indexOf(t.key) }, scroll);
    else select({ kind: "aw", id: t.key }, scroll);
  } else if (t.hit !== undefined) {
    panel.showTab("bw");
    select({ kind: "bw", id: +t.hit }, scroll);
  } else if (t.handed) {
    panel.showTab("bw");
    select({ kind: "handed" }, scroll);
  }
});

// ---------- boot ----------
Object.assign(act, {
  select, go, setLayer, step, updatePageInfo, showTab: panel.showTab,
  runSearch: entries.runSearch, reloadAussagewerk: entries.reloadAussagewerk,
  showHandedStatements: entries.showHandedStatements, listNotes: entries.listNotes,
  reloadNote: entries.reloadNote,
  costChanged: entries.costChanged, scrollToWork: (doc) => stack?.scrollToWork(doc), refit,
});

// A work heading between documents: work (with its year), chapter title (none in the legal
// variant: its work label is the title), pages.
function heading(d, i) {
  const first = d.printed["0"];
  const last = d.printed[String(d.page_count - 1)];
  return `<span class="wn">${i + 1} / ${DOC_IDS.length}</span><b>${esc(d.work)}</b>${titled() ? `<span class="wt">${esc(d.title ?? d.doc_id)}</span>` : ""}
    <small>${d.page_count} Seiten${first && last ? ` · S. ${esc(first)}–${esc(last)}` : ""}${d.venue ? ` · ${esc(d.venue)}` : ""}</small>`;
}

function header() {
  const docs = D.docs;
  const range = (d) => {
    const first = d.printed["0"];
    const last = d.printed[String(d.page_count - 1)];
    return first && last ? `S. ${first}–${last}` : `${d.page_count} Seiten`;
  };
  const kind = (d) => (d.route === "ocr" ? "OCR" : "Text-PDF");
  if (!MULTI) {
    const d = docs[0];
    document.title = titled() ? `${d.work} · ${d.title ?? d.doc_id}` : d.work;
    $("#doc-title").textContent = titled() ? `${d.work} · ${d.title ?? ""}` : d.work;
    const first = d.printed["0"];
    const last = d.printed[String(d.page_count - 1)];
    $("#doc-sub").textContent = `${d.page_count} Seiten${first && last ? ` · S. ${first}–${last}` : ""} · ${kind(d)}`;
    return;
  }
  const works = [...new Set(docs.map((d) => d.work))].join(" · ");
  document.title = `${works} · ${docs.length} Dokumente`;
  $("#doc-title").textContent = titled() ? `${works} · ${docs.map((d) => d.title ?? d.doc_id).join(" · ")}` : works;
  $("#doc-title").title = docs.map(workTitle).join("\n");
  const pages = docs.reduce((a, d) => a + d.page_count, 0);
  const kinds = [...new Set(docs.map(kind))].join(", ");
  $("#doc-sub").textContent = `${docs.length} Dokumente, ${pages} Seiten · ${docs.map(range).join(", ")} · ${kinds}`;
}

async function boot() {
  if (!DOC_IDS.length) {
    await loadSettings();
    $("#pages").innerHTML = `<div class="loading">Kein ${word("paper")} in der Adresse: /viewer/&lt;doc_id&gt; oder /viewer/&lt;doc_id&gt;+&lt;doc_id&gt;+…</div>`;
    return;
  }
  const settings = loadSettings(); // the profile's values (settings.mjs); never fails
  try {
    D.docs = await Promise.all(DOC_IDS.map((id) => getJSON(`/api/doc/${id}`)));
  } catch (error) {
    $("#pages").innerHTML = `<div class="loading">${esc(error.message)}</div>`;
    return;
  }
  await settings;
  D.doc = D.docs[0];
  header();
  stack = new Shelf({ stage, container: pagesEl, docs: D.docs, onPaint: find.redraw, heading });
  for (const m of [layers, cards, find, overview]) m.useStack(stack);
  // The door is asked alongside the PDFs and may answer first; its layer sits on the pages,
  // so it is painted only below, once the stacks have them.
  const answer = entries.fetchAussagewerk(false);
  await stack.load((id) => `/pdf/${id}`);
  pagesEl.insertAdjacentHTML("beforeend", `<svg class="links" id="links"></svg><div class="floats" id="floats"></div>`);
  markieren.mount({ shelf: stack, stage, pages: pagesEl }); // marking passages (markieren.mjs)
  setScale(Math.min(fitScale(), 1.6), true);
  entries.banner();
  if (overview.storedThumbs()) overview.setThumbs(true);
  await answer;
  layers.paintAussagewerk();
  await entries.applyHash();
  const failed = stack.stacks.filter((s) => s.failed).length;
  if (failed) toast(`${failed} ${failed === 1 ? "PDF ließ" : "PDFs ließen"} sich nicht laden`, 4000);
  window.__viewer = { S, D, PASS, ST, stack }; // for the browser check
}

$$(".tabs button").forEach((b) => (b.onclick = () => panel.showTab(b.dataset.tab)));
for (const L of ["aw", "bw", "nt"]) $(`#lay-${L}`).onchange = (e) => setLayer(L, e.target.checked);
$("#zin").onclick = () => setScale(S.scale * 1.15);
$("#zout").onclick = () => setScale(S.scale / 1.15);
$("#zfit").onclick = () => { S.fit = true; setScale(fitScale(), true); };
$("#t-floats").onclick = (e) => {
  S.floats = !S.floats;
  e.currentTarget.setAttribute("aria-pressed", String(S.floats));
  S.fit = true;
  refit();
};
$("#t-panel").onclick = (e) => {
  const off = $("main").classList.toggle("nopanel");
  e.currentTarget.setAttribute("aria-pressed", String(!off));
  S.fit = true;
  refit();
};
$("#t-find").onclick = () => find.open();
overview.wire();
stage.addEventListener("scroll", () => requestAnimationFrame(updatePageInfo), { passive: true });
window.addEventListener("resize", refit);
window.addEventListener("hashchange", entries.applyHash);
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "f") {
    e.preventDefault();
    find.open();
    return;
  }
  if (e.target.matches?.("input, textarea, select")) return;
  if (e.key === "n" || (e.key === "ArrowDown" && e.altKey)) step(1);
  if (e.key === "p" || (e.key === "ArrowUp" && e.altKey)) step(-1);
  if (e.key === "Escape") select(null);
});
boot();
