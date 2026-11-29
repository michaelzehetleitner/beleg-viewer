// Several documents in one scroll: one page stack per document (pdfpages.mjs), laid end to end
// in the page container, each with its own page frames, printed pages and overlays, and — when
// several are open — a work heading before each, which is also where a work marker jumps to.
//
// Pages are numbered across the stacks by their global index `gi` (works.mjs); a page object
// carries `gi`, `doc` (its document's place in the address) and `pi` (its page_index there).
// Painting stays lazy, stack by stack. With one document the shelf behaves as the single page
// stack did: `pages[i]` is PDF page i, `scrollTo({pi, y})`, `box(i)`, `current()`.
import { PageStack, sharedWorker } from "./pdfpages.mjs";
import { offsetsOf, toLocal } from "./works.mjs";

export class Shelf {
  constructor({ stage, container, docs, onPaint, heading }) {
    this.stage = stage;
    this.container = container;
    this.docs = docs;
    this.heads = [];
    this.pages = [];
    this.counts = docs.map(() => 0);
    this.offsets = docs.map(() => 0);
    this.scale = 1;
    const worker = docs.length > 1 ? sharedWorker() : null;
    this.stacks = docs.map((doc, i) => {
      if (docs.length > 1) {
        const h = document.createElement("div");
        h.className = "workhead";
        h.dataset.doc = i;
        h.innerHTML = heading(doc, i);
        container.append(h);
        this.heads.push(h);
      }
      const box = document.createElement("div");
      box.className = "work";
      box.dataset.doc = i;
      container.append(box);
      return new PageStack({ stage, container: box, printed: doc.printed, onPaint, doc: i,
                             docId: doc.doc_id, worker });
    });
  }

  get multi() {
    return this.docs.length > 1;
  }

  get pdf() {
    return this.stacks[0]?.pdf ?? null;
  }

  get mismatches() {
    return this.stacks.flatMap((s) => s.mismatches);
  }

  // Load every document's PDF at once; a document whose PDF does not load says so in its place
  // and takes no pages. Afterwards every page gets its global index.
  async load(urlOf) {
    await Promise.all(this.stacks.map((s, i) =>
      s.load(urlOf(this.docs[i].doc_id), this.docs[i].frames).catch((error) => {
        s.failed = error?.message ?? String(error);
        s.pages = [];
        const note = document.createElement("div");
        note.className = "loading";
        note.textContent = `PDF von ${this.docs[i].doc_id} nicht lesbar: ${s.failed}`;
        s.container.replaceChildren(note);
      })));
    this.container.querySelector(":scope > .loading")?.remove();
    this.counts = this.stacks.map((s) => s.pages.length);
    this.offsets = offsetsOf(this.counts);
    this.pages = this.stacks.flatMap((s) => s.pages);
    this.pages.forEach((p, gi) => {
      p.gi = gi;
      p.el.dataset.gi = gi;
    });
    return this;
  }

  page(doc, pi) {
    return this.stacks[doc ?? 0]?.pages[pi] ?? null;
  }

  where(gi) {
    return toLocal(this.counts, gi);
  }

  setScale(scale) {
    this.scale = Math.max(0.4, Math.min(4, scale));
    this.container.style.setProperty("--scale-factor", String(this.scale));
    for (const s of this.stacks) s.setScale(this.scale);
    this.heads.forEach((h, i) => {
      const first = this.stacks[i].pages[0];
      h.style.width = first ? `${first.w * this.scale}px` : "";
    });
    return this.scale;
  }

  paint(p) {
    return p.stack.paint(p);
  }

  // A page's box in pixels inside the page container (for cards and lines), by global index.
  box(gi) {
    const p = this.pages[gi];
    if (!p) return null;
    return { left: p.el.offsetLeft, top: p.el.offsetTop, width: p.el.offsetWidth, height: p.el.offsetHeight };
  }

  // Scroll so that fraction `y` of a page sits below the banner; far jumps are instant. The
  // page is {gi} or {doc, pi} (doc defaults to the first document).
  scrollTo(pos, offset = 90) {
    if (!pos) return;
    const p = pos.gi != null ? this.pages[pos.gi] : this.page(pos.doc ?? 0, pos.pi);
    if (!p) return;
    this.paint(p);
    this.#scroll(p.el.offsetTop + (pos.y ?? 0) * p.el.offsetHeight - offset);
  }

  // Jump to a work: its heading just under the banner (its first page, without headings).
  scrollToWork(doc) {
    const first = this.stacks[doc]?.pages[0];
    const head = this.heads[doc];
    if (first) this.paint(first);
    if (head) this.#scroll(head.offsetTop - 8);
    else if (first) this.#scroll(first.el.offsetTop - 20);
  }

  #scroll(top) {
    const far = Math.abs(top - this.stage.scrollTop) > 2 * this.stage.clientHeight;
    this.stage.scrollTo({ top: Math.max(0, top), behavior: far ? "instant" : "smooth" });
  }

  // The global index of the page at 40 % of the stage's height.
  current() {
    const mid = this.stage.getBoundingClientRect().top + this.stage.clientHeight * 0.4;
    let lo = 0;
    let hi = this.pages.length - 1;
    while (lo < hi) {
      const m = Math.ceil((lo + hi) / 2);
      if (this.pages[m].el.getBoundingClientRect().top <= mid) lo = m;
      else hi = m - 1;
    }
    return lo;
  }
}
