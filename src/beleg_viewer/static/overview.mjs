// The page overview at the left edge, over every opened document. Either the rail — a slot per
// page, ticks where passages of the visible layers start, and, when several documents are
// open, a marker at each work boundary that jumps to the work — or, switched on in the header,
// a strip of page thumbnails: pdf.js renders each page small, lazily, and drops it again far
// out of view, as the page stack does; the highlighted regions of the visible layers are drawn
// on them in the same fractions of the displayed page the overlays use; work headings mark the
// boundaries. A click jumps. The strip is off by default; the choice is remembered per tab.
import { firstPos, pageLabel, rectStyle } from "./geometry.mjs";
import { shownPassages } from "./layers.mjs";
import { $, D, MULTI, S, act, esc, tagOf, titled, workTitle } from "./state.mjs";
import { railSlots, thumbAt, thumbLayout, workMarkers } from "./works.mjs";
import { word } from "./settings.mjs";

const STORE_KEY = "beleg-viewer.thumbs";
const IO_MARGIN = "600px 0px";
const PAD = 10;
let stack = null; // the shelf
let slots = []; // rail slots by global page index
let thumbs = []; // thumbnails by global page index: {el, marks, page, width, canvas, task, busy, want}
let layout = null;
let observer = null;
let current = -1;

export function useStack(shelf) {
  stack = shelf;
}

// Remembered per tab (sessionStorage), as a convenience only: storage may be missing or refuse.
export function storedThumbs() {
  try {
    return sessionStorage.getItem(STORE_KEY) === "1";
  } catch {
    return false;
  }
}

function storeThumbs(on) {
  try {
    sessionStorage.setItem(STORE_KEY, on ? "1" : "0");
  } catch {
    // a convenience only
  }
}

// Repaint what shows the layers: the rail's ticks or the thumbnails' regions.
export function paint() {
  if (!stack?.pages.length) return;
  if (S.thumbs) paintThumbMarks();
  else paintRail();
}

export function paintRail() {
  const rail = $("#rail");
  rail.innerHTML = "";
  rail.classList.toggle("dense", stack.pages.length > 60);
  slots = railSlots(stack.counts).map(({ gi, doc, pi }) => {
    const s = document.createElement("div");
    s.className = "slot";
    s.dataset.gi = gi;
    s.title = MULTI ? `${tagOf(doc)} · ${pageLabel(pi, D.docs[doc].printed)}` : pageLabel(pi, D.docs[doc].printed);
    rail.append(s);
    return s;
  });
  for (const m of workMarkers(stack.counts)) {
    const d = D.docs[m.doc];
    const w = document.createElement("button");
    w.className = "workmark";
    w.dataset.doc = m.doc;
    w.innerHTML = `<span>${m.doc + 1}</span>`;
    w.title = `${m.doc + 1}: ${workTitle(d)} — zum Anfang dieses ${word("works")}`;
    w.setAttribute("aria-label", `Zu ${word("work")} ${m.doc + 1}: ${d.work} ${(titled() && d.title) || ""}`);
    slots[m.gi]?.append(w);
  }
  for (const item of shownPassages()) {
    const pos = firstPos(item.pages);
    const p = pos && stack.page(item.doc, pos.pi);
    if (!p) continue;
    const t = document.createElement("div");
    t.className = `tick ${item.layer}`;
    t.style.top = `calc(${pos.y * 100}% - 1px)`;
    slots[p.gi].append(t);
  }
  current = -1;
  markCurrent(stack.current());
}

export function setThumbs(on) {
  S.thumbs = on;
  storeThumbs(on);
  $("#t-thumbs").setAttribute("aria-pressed", String(on));
  $("main").classList.toggle("thumbs-on", on);
  $("#rail").hidden = on;
  $("#thumbs").hidden = !on;
  if (on) buildThumbs();
  else dropThumbs();
  paint();
  act.refit?.(); // the stage changed its width
}

// Build the strip for the current width (again after a resize that changed it).
export function resize() {
  if (S.thumbs && layout && Math.abs(stripWidth() - layout.width) > 1) {
    buildThumbs();
    paintThumbMarks();
  }
}

const stripWidth = () => Math.max(40, $("#thumbs").clientWidth - 2 * PAD);

function buildThumbs() {
  dropThumbs();
  const box = $("#thumbs");
  layout = thumbLayout(stack.pages.map((p) => ({ doc: p.doc, w: p.w, h: p.h })),
                       { width: stripWidth(), gap: 10, head: MULTI ? 34 : 0, pad: PAD });
  const strip = document.createElement("div");
  strip.className = "tstrip";
  strip.style.height = `${layout.total}px`;
  for (const h of layout.heads) {
    const d = D.docs[h.doc];
    const el = document.createElement("div");
    el.className = "thead";
    el.dataset.doc = h.doc;
    Object.assign(el.style, { top: `${h.top}px`, height: `${h.height}px` });
    el.innerHTML = `<b>${h.doc + 1}</b> ${esc(d.title ?? d.work)}`;
    el.title = `${d.work}${d.title ? ` · ${d.title}` : ""}`;
    strip.append(el);
  }
  observer = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const t = thumbs[+e.target.dataset.gi];
      if (e.isIntersecting) render(t);
      else drop(t);
    }
  }, { root: box, rootMargin: IO_MARGIN });
  thumbs = [];
  for (const t of layout.thumbs) {
    const p = stack.pages[t.gi];
    const el = document.createElement("div");
    el.className = "thumb";
    el.dataset.gi = t.gi;
    Object.assign(el.style, { top: `${t.top}px`, left: `${PAD}px`, width: `${layout.width}px`, height: `${t.height}px` });
    el.title = MULTI ? `${tagOf(p.doc)} · ${pageLabel(p.pi, D.docs[p.doc].printed)}` : pageLabel(p.pi, D.docs[p.doc].printed);
    const marks = document.createElement("div");
    marks.className = "tmarks";
    const no = document.createElement("span");
    no.className = "tno";
    no.textContent = D.docs[p.doc].printed[String(p.pi)] ?? `PDF ${p.pi + 1}`; // printed first
    el.append(marks, no);
    strip.append(el);
    thumbs[t.gi] = { el, marks, page: p, width: layout.width, canvas: null, task: null, busy: false,
                    want: false };
    observer.observe(el);
  }
  box.replaceChildren(strip);
  current = -1;
  markCurrent(stack.current());
}

function dropThumbs() {
  observer?.disconnect();
  observer = null;
  thumbs.forEach(drop);
  thumbs = [];
  layout = null;
  $("#thumbs").replaceChildren();
}

// Render one thumbnail small (device pixels, at most 2x), once it comes near the view.
async function render(t) {
  if (!t) return;
  t.want = true;
  if (t.canvas || t.busy) return;
  t.busy = true;
  const p = t.page;
  let cancelled = false;
  try {
    const page = await p.stack.pdf.getPage(p.pi + 1);
    if (!t.want) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const vp = page.getViewport({ scale: (t.width * dpr) / page.getViewport({ scale: 1 }).width });
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.floor(vp.width));
    canvas.height = Math.max(1, Math.floor(vp.height));
    t.task = page.render({ canvasContext: canvas.getContext("2d"), viewport: vp });
    await t.task.promise;
    if (!t.want || !t.el.isConnected) return;
    t.canvas = canvas;
    t.el.prepend(canvas);
  } catch (error) {
    cancelled = error?.name === "RenderingCancelledException";
    if (!cancelled) console.warn("thumbnail", p.gi, error);
  } finally {
    t.task = null;
    t.busy = false;
  }
  if (cancelled && t.want && t.el.isConnected) render(t); // back in view while being dropped
}

function drop(t) {
  if (!t) return;
  t.want = false;
  t.task?.cancel();
  t.task = null;
  if (t.canvas) {
    t.canvas.width = 0;
    t.canvas.height = 0;
    t.canvas.remove();
    t.canvas = null;
  }
}

function paintThumbMarks() {
  if (!layout) return;
  for (const t of thumbs) t?.marks.replaceChildren();
  for (const item of shownPassages()) {
    for (const g of item.pages ?? []) {
      const p = stack.page(item.doc, g.page_index);
      const t = p && thumbs[p.gi];
      if (!t) continue;
      for (const rect of g.rects) {
        const m = document.createElement("i");
        m.className = `tm ${item.layer}`;
        Object.assign(m.style, rectStyle(rect, p.w, p.h, 0));
        t.marks.append(m);
      }
    }
  }
}

// The page in view: marked on the rail and in the strip, which keeps it in sight.
export function markCurrent(gi) {
  if (gi === current) return;
  slots[current]?.classList.remove("current");
  thumbs[current]?.el.classList.remove("current");
  current = gi;
  slots[gi]?.classList.add("current");
  const t = thumbs[gi];
  if (!t) return;
  t.el.classList.add("current");
  const box = $("#thumbs");
  const top = t.el.offsetTop;
  const h = t.el.offsetHeight;
  if (top < box.scrollTop || top + h > box.scrollTop + box.clientHeight) {
    box.scrollTop = top - (box.clientHeight - h) / 2;
  }
}

export function wire() {
  $("#rail").addEventListener("click", (e) => {
    const work = e.target.closest(".workmark");
    if (work) {
      stack.scrollToWork(+work.dataset.doc);
      return;
    }
    const slot = e.target.closest(".slot");
    if (slot) stack.scrollTo({ gi: +slot.dataset.gi, y: 0 }, 20);
  });
  $("#thumbs").addEventListener("click", (e) => {
    const head = e.target.closest(".thead");
    if (head) {
      stack.scrollToWork(+head.dataset.doc);
      return;
    }
    const strip = e.target.closest(".tstrip");
    if (!strip || !layout) return;
    const gi = thumbAt(layout, e.clientY - strip.getBoundingClientRect().top);
    if (gi >= 0) stack.scrollTo({ gi, y: 0 }, 20);
  });
  $("#t-thumbs").onclick = () => setThumbs(!S.thumbs);
}
