// Floating cards beside the page: one per statement (amber) or note box (violet), with a
// leader line to each of its passages. Taken from the prototype: hovering a card lights its
// lines and passages and the other way round; a selection pins its cards level with the
// selected passage and the others give way above and below. A click on a card selects its
// passage like a click on the passage does: the whole group of cards of that passage is pinned
// in the order it had and only the clicked card is lit (geometry.mjs focusOf). Dense places
// keep the stacked cards (one card per statement, even for shared passages).
// Among several documents a card stands beside the pages of its document: a statement with
// Belege in two opened documents has a card beside each.
import { anchorPoint, focusOf, pagesLabel, placeCards, sortCards } from "./geometry.mjs";
import { pairMatches } from "./checks.mjs";
import { $, $$, D, PASS, S, ST, esc, layerOf, noteBoxIds, stmtKeysOf } from "./state.mjs";
import { word } from "./settings.mjs";

let stack = null; // the shelf
let cards = [];
let floatLeft = 0;

export function useStack(pageStack) {
  stack = pageStack;
}

// Which cards stand beside the page in the current entry.
function shownIds() {
  if (!S.floats) return [];
  let aw = [];
  if (S.layers.aw && D.awIds.length) {
    if (S.stmt) aw = stmtKeysOf(S.stmt);
    else if (S.mode === "stelle" && S.handed) aw = S.handed.statements ?? [];
    else aw = D.awIds.filter((id) => ST[id].passages.some((k) => PASS.get(k)?.pages.length));
  }
  const nt = S.layers.nt ? noteBoxIds() : [];
  return [...aw, ...nt];
}

// The box of the page a passage of document `doc` starts on.
function startBox(doc, pages) {
  const g = pages?.find((x) => x.rects.length);
  const page = g && stack.page(doc, g.page_index);
  return page ? stack.box(page.gi) : null;
}

function anchorOf(key) {
  const p = PASS.get(key);
  if (!p) return null;
  const a = anchorPoint(p.pages, startBox(p.doc, p.pages));
  return a && { key, x: a.x, y: a.y };
}

// Build the cards for the statements in view; placing them is separate (a selection moves them).
export function layoutCards() {
  const layer = $("#floats");
  if (!layer) return;
  layer.innerHTML = "";
  cards = [];
  const ids = shownIds();
  $("#pages").classList.toggle("floating", S.floats);
  if (!ids.length || !stack.pages.length) {
    drawLinks();
    return;
  }
  const b0 = stack.box(0);
  floatLeft = Math.max(...stack.pages.map((p) => p.el.offsetLeft + p.el.offsetWidth)) + 46;
  if (!Number.isFinite(floatLeft)) floatLeft = b0.left + b0.width + 46;
  cards = ids.map((id) => {
    const s = ST[id];
    const nt = s.layer === "nt";
    const el = document.createElement("div");
    el.className = `fcard${nt ? " nt" : ""}`;
    el.dataset.stmt = id;
    el.style.left = `${floatLeft}px`;
    const here = s.passages.map((k) => PASS.get(k)).filter(Boolean)
      .map((p) => pagesLabel(p.pages.map((g) => g.page_index), p.printed));
    const bad = s.passages.filter((k) => pairMatches(PASS.get(k), s.id) === false).length;
    const head = nt
      ? `<span class="sid nt">Box ${s.n}</span><span class="status">${esc(boxStatus(s))}</span>`
      : `<span class="sid">${esc(s.id)}</span><span class="status">${esc(s.status)}</span>`;
    const change = nt && s.draft?.editable
      ? `<div class="ff"><button type="button" class="fz-open" data-box="${esc(s.id)}" title="öffnet die Karte der Box in der Seitenleiste: den Satz als neue Fassung ändern">Satz ändern</button></div>` : "";
    el.innerHTML = `<div class="fh">${head}</div><div class="ft">${esc(s.text ?? s.problem ?? "")}</div>${change}
      <div class="ff">${s.passages.length === 1 ? "Beleg" : `${s.passages.length} Belege`}: ${esc([...new Set(here)].join(" · "))}${
        s.others.length ? ` · ${s.others.length} in anderen ${word("worksIn")}` : ""}</div>
      ${bad ? `<div class="ff warn">${nt ? (bad === 1 ? "Ein Zitat stimmt" : `${bad} Zitate stimmen`) + " nicht mit dem Text überein"
                                         : (bad === 1 ? "Ein Beleg weicht" : `${bad} Belege weichen`) + " vom heutigen Text ab"}</div>` : ""}`;
    layer.append(el);
    return { id, el };
  }).map(({ id, el }) => {
    // Measured after every card is in: one layout for all of them, not one per card.
    const anchors = ST[id].passages.map(anchorOf).filter(Boolean);
    return { id, el, anchors, want: (anchors[0]?.y ?? 0) - 16, first: anchors[0]?.key, h: el.offsetHeight };
  }).filter((c) => c.anchors.length);
  sortCards(cards);
  placeFloats();
}

// What a note box is, in the margin card's head: a draft with its Fassung, a statement, commentary.
function boxStatus(s) {
  if (s.kind === "ref") return s.draft?.found ? `${s.draft.state_text} · Fassung ${s.draft.wording}` : "Entwurf nicht gefunden";
  if (s.kind === "statement") return `Aussage ${s.statement_id}${s.statement?.status ? ` · ${s.statement.status}` : ""}`;
  return s.kind === "legacy" ? `${word("agentNote")} · ältere Form` : word("agentNote");
}

export function placeFloats() {
  const f = focusOf(S.sel, { passages: PASS, statements: ST, handed: S.handed });
  let y0 = null;
  if (f) {
    const a = f.key ? anchorOf(f.key) : null;
    const handedPos = f.pages ? anchorPoint(f.pages, startBox(S.handed?.doc, f.pages)) : null;
    y0 = (a ?? handedPos)?.y;
  }
  placeCards(cards, f && y0 != null ? f.ids : null, (y0 ?? 0) - 16);
  for (const c of cards) c.el.style.top = `${c.top}px`;
  drawLinks();
}

export function drawLinks() {
  const svg = $("#links");
  if (!svg) return;
  svg.innerHTML = "";
  if (!cards.length) return;
  const pages = $("#pages");
  svg.setAttribute("width", pages.scrollWidth);
  svg.setAttribute("height", Math.max(pages.scrollHeight, ...cards.map((c) => c.top + c.h + 20)));
  const NS = "http://www.w3.org/2000/svg";
  for (const c of cards) {
    for (const a of c.anchors) {
      const x1 = floatLeft - 1;
      const y1 = c.top + 15;
      const dx = Math.max(36, (x1 - a.x) * 0.55);
      const look = (layerOf(c.id) === "nt" ? " nt" : "") + (pairMatches(PASS.get(a.key), ST[c.id].id) === false ? " bad" : "");
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", `M${x1},${y1} C${x1 - dx},${y1} ${a.x + dx},${a.y} ${a.x},${a.y}`);
      path.setAttribute("class", `link${look}`);
      path.dataset.stmt = c.id;
      path.dataset.key = a.key;
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", a.x);
      dot.setAttribute("cy", a.y);
      dot.setAttribute("r", 3);
      dot.setAttribute("class", `link-dot${look}`);
      dot.dataset.stmt = c.id;
      dot.dataset.key = a.key;
      svg.append(path, dot);
    }
  }
}

// Hover: a card lights its lines and passages; a passage lights its lines and cards.
let heated = null;
export function heat(target) {
  const key = target?.stmt ? `s:${target.stmt}` : target?.key ? `k:${target.key}` : null;
  if (key === heated) return;
  $$(".hot").forEach((e) => e.classList.remove("hot"));
  heated = key;
  const stage = $("#stage");
  stage.classList.toggle("heating", !!key && S.floats && cards.length > 0);
  if (!key) return;
  const id = key.slice(2);
  const sel = [];
  if (key[0] === "s" && ST[id]) {
    sel.push(`.link[data-stmt="${id}"]`, `.link-dot[data-stmt="${id}"]`, `.fcard[data-stmt="${id}"]`);
    for (const k of ST[id].passages) sel.push(`.hl[data-key="${k}"]`);
  } else if (key[0] === "k" && PASS.get(id)) {
    sel.push(`.link[data-key="${id}"]`, `.link-dot[data-key="${id}"]`, `.hl[data-key="${id}"]`);
    for (const s of PASS.get(id).statements) sel.push(`.fcard[data-stmt="${s}"]`);
  }
  if (sel.length) $$(sel.map((s) => s.replace(/"([^"]*)"/g, (_, v) => `"${CSS.escape(v)}"`)).join(",")).forEach((e) => e.classList.add("hot"));
}

export const hasCards = () => cards.length > 0;
