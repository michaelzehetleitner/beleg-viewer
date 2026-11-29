// The page stack of one document: pdf.js 4.8.69 pages, painted lazily, each with a working
// text layer. Several documents in one scroll are several stacks, laid end to end by the
// shelf (shelf.mjs), which also scrolls, finds the current page and gives page boxes.
//
// Taken from belegwerk-annotator's viewer component (loading, lazy paint/unpaint with
// cancellation, the pdf.js TextLayer), with two changes: the text layer is rendered straight
// into the page's own container, so pdf.js can size it and turn it for /Rotate (the annotator
// moved the spans out of the container and lost both), and every page carries an overlay in
// which highlights sit in percent of the displayed page (the prototype's approach), so a zoom
// never redraws them.
import * as pdfjsLib from "./vendor/pdfjs/pdf.min.mjs";
import { pageLabel } from "./geometry.mjs";

pdfjsLib.GlobalWorkerOptions.workerSrc = "/static/vendor/pdfjs/pdf.worker.min.mjs";

const IO_MARGIN = "900px 0px";

// One pdf.js worker for all documents of a page (each getDocument would start its own).
export const sharedWorker = () => new pdfjsLib.PDFWorker();

export class PageStack {
  constructor({ stage, container, printed, onPaint, doc = 0, docId = null, worker = null }) {
    this.stage = stage;
    this.container = container;
    this.printed = printed;
    this.onPaint = onPaint; // (page) => void, after canvas and text layer are in place
    this.doc = doc; // the document's place in the address (0 for the first)
    this.docId = docId;
    this.worker = worker;
    this.pages = [];
    this.scale = 1;
    this.pdf = null;
    this.mismatches = [];
    this.observer = new IntersectionObserver((entries) => this.#intersect(entries), {
      root: stage,
      rootMargin: IO_MARGIN,
    });
  }

  // Build one slot per page. Sizes come from the server's page frames (the displayed crop box,
  // turned by /Rotate), so a 795-page book lays out at once; pdf.js confirms them per page.
  async load(url, frames) {
    this.pdf = await pdfjsLib.getDocument({ url, disableAutoFetch: true,
                                            ...(this.worker ? { worker: this.worker } : {}) }).promise;
    const byIndex = new Map((frames ?? []).map((f) => [f.page_index, f]));
    this.container.querySelector(".loading")?.remove();
    for (let i = 0; i < this.pdf.numPages; i++) {
      let frame = byIndex.get(i);
      if (!frame) {
        const vp = (await this.pdf.getPage(i + 1)).getViewport({ scale: 1 });
        frame = { page_index: i, width: vp.width, height: vp.height, rotate: vp.rotation, certain: false,
                  reason: "no page frame from the library" };
      }
      this.pages.push(this.#slot(i, frame));
    }
    return this.pdf;
  }

  #slot(pi, frame) {
    const el = document.createElement("div");
    el.className = "page";
    el.dataset.pi = pi;
    el.dataset.gi = pi; // the global index; the shelf renumbers once every stack has loaded
    if (this.docId) el.dataset.docId = this.docId;
    const textEl = document.createElement("div");
    textEl.className = "textLayer";
    const overlay = document.createElement("div");
    overlay.className = "overlay";
    const findLayer = document.createElement("div");
    findLayer.className = "find-layer";
    const pno = document.createElement("div");
    pno.className = "pno";
    pno.textContent = pageLabel(pi, this.printed);
    el.append(textEl, overlay, findLayer, pno);
    if (!frame.certain) {
      el.classList.add("uncertain");
      const badge = document.createElement("div");
      badge.className = "frame-badge";
      badge.textContent = "Markierungen geschätzt";
      badge.title = `Lage der Markierungen auf dieser Seite nicht gesichert: ${frame.reason}`;
      el.append(badge);
    }
    this.container.append(el);
    return { pi, gi: pi, doc: this.doc, stack: this, el, textEl, overlay, findLayer, w: frame.width,
             h: frame.height, frame, canvas: null, painted: 0, busy: null, task: null, text: null,
             textLayer: null, viewport: null };
  }

  observeAll() {
    for (const p of this.pages) {
      this.observer.unobserve(p.el);
      this.observer.observe(p.el);
    }
  }

  #intersect(entries) {
    for (const e of entries) {
      const p = this.pages[+e.target.dataset.pi];
      if (!p) continue;
      if (e.isIntersecting) this.paint(p);
      else this.unpaint(p);
    }
  }

  setScale(scale) {
    this.scale = Math.max(0.4, Math.min(4, scale));
    this.container.style.setProperty("--scale-factor", String(this.scale));
    for (const p of this.pages) {
      p.el.style.width = `${p.w * this.scale}px`;
      p.el.style.height = `${p.h * this.scale}px`;
    }
    this.observeAll();
    return this.scale;
  }

  // Paint a page at the current scale: canvas (sharp, device pixels) and, once, its text layer.
  paint(p) {
    if (p.painted === this.scale && p.canvas) return Promise.resolve(true);
    if (p.busy && p.busyScale === this.scale) return p.busy;
    const scale = this.scale;
    p.busyScale = scale;
    p.busy = this.#paint(p, scale).catch((error) => {
      if (!["RenderingCancelledException", "AbortException"].includes(error?.name)) console.warn("paint", p.pi, error);
      return false;
    }).finally(() => {
      if (p.busyScale === scale) p.busy = null;
    });
    return p.busy;
  }

  async #paint(p, scale) {
    const page = await this.pdf.getPage(p.pi + 1);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const vp = page.getViewport({ scale: scale * dpr });
    const check = page.getViewport({ scale: 1 });
    if (Math.abs(check.width - p.w) > 1 || Math.abs(check.height - p.h) > 1) {
      // The server's frame and pdf.js disagree about the displayed page: say so, trust pdf.js.
      this.mismatches.push({ pi: p.pi, server: [p.w, p.h], pdfjs: [check.width, check.height] });
      console.warn("page frame differs from pdf.js", this.mismatches.at(-1));
      p.w = check.width;
      p.h = check.height;
      p.el.style.width = `${p.w * this.scale}px`;
      p.el.style.height = `${p.h * this.scale}px`;
      p.el.classList.add("uncertain");
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.floor(vp.width));
    canvas.height = Math.max(1, Math.floor(vp.height));
    p.task?.cancel();
    p.task = page.render({ canvasContext: canvas.getContext("2d"), viewport: vp });
    await p.task.promise;
    p.task = null;
    if (scale !== this.scale) return false;
    p.canvas?.remove();
    p.el.prepend(canvas);
    p.canvas = canvas;
    p.painted = scale;
    p.viewport = page.getViewport({ scale });
    p.page = page;
    if (!p.text) p.text = this.#textLayer(p, page);
    const text = p.text;
    await text; // rejects with an AbortException when the page is unpainted meanwhile (unpaint)
    if (p.text !== text) return false;
    this.onPaint?.(p);
    return true;
  }

  // pdf.js sizes the layer from --scale-factor and turns it by data-main-rotation itself, so
  // one build serves every zoom. Kept selectable: marking text builds on it.
  async #textLayer(p, page) {
    const layer = new pdfjsLib.TextLayer({
      textContentSource: page.streamTextContent({ includeMarkedContent: true, disableNormalization: true }),
      container: p.textEl,
      viewport: page.getViewport({ scale: 1 }),
    });
    p.textLayer = layer;
    await layer.render();
    const end = document.createElement("div");
    end.className = "endOfContent";
    p.textEl.append(end);
    return layer;
  }

  unpaint(p) {
    p.task?.cancel();
    p.task = null;
    if (p.canvas) {
      p.canvas.width = 0;
      p.canvas.height = 0;
      p.canvas.remove();
    }
    p.canvas = null;
    p.painted = 0;
    if (p.text) {
      // A text layer still streaming stops first: pdf.js writes into the marked-content span it
      // is in and climbs out by parentNode, which in an emptied layer ends at null ("Cannot read
      // properties of null (reading 'append')"), and its render would never end.
      p.textLayer?.cancel();
      p.textLayer = null;
      p.textEl.replaceChildren();
      p.text = null;
    }
    p.findLayer.replaceChildren();
  }
}
