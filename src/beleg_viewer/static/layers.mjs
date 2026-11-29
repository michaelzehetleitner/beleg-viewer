// The three highlight layers on the pages — Aussagewerk (amber), Belegwerk (blue: a handed
// passage and search hits), Notiz (violet) — their margin counts, what the overview at the left
// shows of them (overview.mjs), and hit testing.
//
// Highlights never take the pointer (pointer-events: none), so the pdf.js text layer under
// them stays selectable for marking text; hovering and clicking find their passage through `hitAt`,
// which looks the point up in the rectangles painted on that page.
//
// Every passage belongs to one opened document (`doc`, its place in the address); its
// rectangles name that document's page_index, and the shelf finds the page.
import { firstPos, inRect, markerShifts, rectStyle } from "./geometry.mjs";
import { $$, D, PASS, S, focusPassages } from "./state.mjs";

let stack = null; // the shelf: every opened document's pages
const hits = new Map(); // global page index -> [{rect, data, layer, order}]

export function useStack(shelf) {
  stack = shelf;
}

function register(gi, rect, data, layer, order) {
  if (!hits.has(gi)) hits.set(gi, []);
  hits.get(gi).push({ rect, data, layer, order });
}

function unregister(test) {
  for (const [gi, list] of hits) hits.set(gi, list.filter((h) => !test(h)));
}

// Paint one passage's bars on document `doc`; `data` goes onto every element (data-key, ...).
export function paint(doc, pages, cls, data, { layer, order = 0, hittable = true } = {}) {
  const made = [];
  for (const g of pages ?? []) {
    const p = stack.page(doc, g.page_index);
    if (!p) continue;
    for (const rect of g.rects) {
      const d = document.createElement("div");
      d.className = `hl ${cls}${g.certain === false ? " guess" : ""}`;
      Object.assign(d.style, rectStyle(rect, p.w, p.h));
      Object.assign(d.dataset, data);
      p.overlay.append(d);
      made.push(d);
      if (hittable) register(p.gi, rect, data, layer, order);
    }
  }
  return made;
}

export function marker(doc, pages, cls, label, data, shift = 0) {
  const pos = firstPos(pages);
  if (!pos) return null;
  const p = stack.page(doc, pos.pi);
  if (!p) return null; // a page the stack lacks gets no count, as paint() gives it no bar
  const m = document.createElement("div");
  m.className = `marker ${cls}`;
  m.textContent = label;
  m.style.top = `${pos.y * 100}%`;
  if (shift) m.style[cls.includes("aw") ? "left" : "right"] = `${-32 - shift * 26}px`;
  Object.assign(m.dataset, data);
  p.overlay.append(m);
  return m;
}

// The Aussagewerk layer: every passage, and a count of its statements in the left margin.
export function paintAussagewerk() {
  $$(".hl.aw, .marker.aw").forEach((e) => e.remove());
  unregister((h) => h.layer === "aw");
  const passages = D.awIds.length ? [...PASS.values()].filter((p) => p.layer === "aw") : [];
  const shifts = markerShifts(passages);
  for (const p of passages) {
    paint(p.doc, p.pages, `aw${p.matches === false && p.kind === "passage" ? " stale" : ""}`,
          { key: p.key }, { layer: "aw", order: 2 });
    marker(p.doc, p.pages, "aw", p.statements.length, { key: p.key }, shifts.get(p.key) ?? 0);
  }
  applyStatementFilter();
}

// #aussage: only the passages of the one statement stay visible, in every opened document.
export function applyStatementFilter() {
  const keep = focusPassages();
  $$(".hl.aw, .marker.aw").forEach((el) => el.classList.toggle("out", !!keep && !keep.has(el.dataset.key)));
}

export function paintSearch() {
  $$(".hl.bw, .marker.bw").forEach((e) => e.remove());
  unregister((h) => h.data.hit !== undefined);
  const s = S.search;
  if (!s) return;
  s.hits.forEach((h, i) => {
    paint(s.doc, h.pages, "bw", { hit: String(i) }, { layer: "bw", order: 1 });
    for (const t of h.terms) paint(s.doc, [t], "bw term", { hit: String(i) }, { layer: "bw", hittable: false });
    marker(s.doc, h.pages, "bw", i + 1, { hit: String(i) });
  });
}

export function paintHanded() {
  $$(".handed").forEach((e) => e.remove());
  unregister((h) => h.data.handed !== undefined);
  if (!S.handed) return;
  paint(S.handed.doc, S.handed.pages, "handed", { handed: S.handed.key }, { layer: "bw", order: 1 });
  marker(S.handed.doc, S.handed.pages, "handed", "↳", { handed: S.handed.key });
}

export function paintNotes() {
  $$(".hl.nt").forEach((e) => e.remove());
  unregister((h) => h.layer === "nt");
  if (!D.noteData) return;
  for (const p of PASS.values()) {
    if (p.layer !== "nt") continue;
    paint(p.doc, p.pages, `nt${p.matches ? "" : " bad"}`, { key: p.key }, { layer: "nt", order: 3 });
  }
}

// What lies under a point (fractions of the page with global index `gi`): the topmost visible
// layer's passage.
export function hitAt(gi, fx, fy) {
  const found = (hits.get(gi) ?? []).filter((h) => S.layers[h.layer] && inRect(fx, fy, h.rect));
  if (!found.length) return null;
  const keep = focusPassages();
  const visible = found.filter((h) => !(h.layer === "aw" && keep && !keep.has(h.data.key)));
  if (!visible.length) return null;
  visible.sort((a, b) => b.order - a.order);
  return visible[0].data;
}

// What the visible layers show, for the page overview at the left (overview.mjs):
// [{doc, pages, layer}], layer "aw", "bw" or "nt".
export function shownPassages() {
  const out = [];
  const keep = focusPassages();
  if (S.layers.aw && D.awIds.length) {
    for (const p of PASS.values()) {
      if (p.layer === "aw" && (!keep || keep.has(p.key))) out.push({ doc: p.doc, pages: p.pages, layer: "aw" });
    }
  }
  if (S.layers.bw) {
    S.search?.hits.forEach((h) => out.push({ doc: S.search.doc, pages: h.pages, layer: "bw" }));
    if (S.handed) out.push({ doc: S.handed.doc, pages: S.handed.pages, layer: "bw" });
  }
  if (S.layers.nt) {
    for (const p of PASS.values()) if (p.layer === "nt") out.push({ doc: p.doc, pages: p.pages, layer: "nt" });
  }
  return out;
}
