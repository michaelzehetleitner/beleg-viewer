// Find in the PDF (Cmd/Ctrl+F): the annotator's find bar, over pdf.js's own text of each page.
// It searches the characters on the page, not the Belegwerk — for the Belegwerk's search the
// panel's "Belegwerk" tab is the place. Hits are drawn from pdf.js text items through the
// page's viewport, so they follow the page's /Rotate like the text layer does. With several
// documents open it sweeps them all, in scroll order (pages by their global index).
import { findAll } from "./find/locate.mjs";
import { highlightRectsForSegments } from "./find/highlight.mjs";
import { getPageItems } from "./find/pageText.mjs";
import { $ } from "./state.mjs";

let stack = null; // the shelf
let state = { query: "", hits: [], index: -1, token: 0 };
const items = new Map();
let debounce = 0;

export function useStack(pageStack) {
  stack = pageStack;
  $("#find-input").addEventListener("input", () => {
    clearTimeout(debounce);
    debounce = setTimeout(() => run($("#find-input").value), 250);
  });
  $("#find-input").addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") go(state.index + (e.shiftKey ? -1 : 1));
    if (e.key === "Escape") close();
  });
  $("#find-prev").onclick = () => go(state.index - 1);
  $("#find-next").onclick = () => go(state.index + 1);
  $("#find-close").onclick = close;
}

export function open() {
  $("#find-bar").hidden = false;
  $("#find-input").focus();
  $("#find-input").select();
}

export function close() {
  state = { query: "", hits: [], index: -1, token: state.token + 1 };
  $("#find-bar").hidden = true;
  for (const p of stack.pages) p.findLayer.replaceChildren();
  count();
}

function count() {
  const el = $("#find-count");
  if (!state.query.trim()) el.textContent = "";
  else if (!state.hits.length) el.textContent = "0 Treffer";
  else el.textContent = `${state.index + 1} / ${state.hits.length}`;
}

async function pageItems(p) {
  if (!items.has(p.gi)) items.set(p.gi, getPageItems(await p.stack.pdf.getPage(p.pi + 1)));
  return items.get(p.gi);
}

// Sweep the whole document page by page (latest-wins by token), then show the first hit.
async function run(query) {
  const token = ++state.token;
  state = { query, hits: [], index: -1, token };
  for (const p of stack.pages) p.findLayer.replaceChildren();
  if (!query.trim()) return count();
  $("#find-count").textContent = "sucht …";
  for (const p of stack.pages) {
    let pageHits;
    try {
      pageHits = findAll({ items: await pageItems(p), needle: query });
    } catch {
      continue;
    }
    if (token !== state.token) return;
    for (const hit of pageHits) state.hits.push({ gi: p.gi, segments: hit.segments });
  }
  if (token !== state.token) return;
  if (state.hits.length) await go(0);
  else count();
}

// Redraw the current hit on a page that has just been painted (after a zoom or a scroll).
export function redraw(p) {
  p.findLayer.replaceChildren();
  const hit = state.hits[state.index];
  if (!hit || hit.gi !== p.gi || !p.viewport) return;
  const itemsNow = items.get(p.gi);
  if (!itemsNow) return;
  itemsNow.then((list) => {
    for (const r of highlightRectsForSegments({ segments: hit.segments, items: list, viewport: p.viewport })) {
      const d = document.createElement("div");
      d.className = "find-hit";
      Object.assign(d.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
      p.findLayer.append(d);
    }
  });
}

async function go(index) {
  if (!state.hits.length) return;
  const n = state.hits.length;
  state.index = ((index % n) + n) % n;
  count();
  const hit = state.hits[state.index];
  for (const p of stack.pages) p.findLayer.replaceChildren();
  const p = stack.pages[hit.gi];
  stack.scrollTo({ gi: hit.gi, y: 0 }, 60);
  await stack.paint(p);
  redraw(p);
  const first = p.findLayer.firstElementChild;
  await new Promise((r) => setTimeout(r, 0));
  (p.findLayer.firstElementChild || first)?.scrollIntoView({ block: "center", behavior: "instant" });
}
