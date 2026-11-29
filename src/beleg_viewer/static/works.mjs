// Several documents in one scroll: the combined page index and the layouts built on it.
// Pure helpers — no DOM, no pdf.js; tests/js/works.test.mjs runs them under `node --test`.
//
// A document keeps its own page numbering (page_index 0 … n-1: the server hands out rectangles
// and printed pages that way); the scroll numbers every page of every opened document in the
// order of the address, `/viewer/<doc_id>+<doc_id>+…`: the global index `gi`. `counts[doc]`
// is the number of pages of the doc-th opened document.

export const DOC_ID = /^zot_[0-9a-f]{16}$/;

// "/viewer/zot_…+zot_…" -> the document ids in address order. A bad id or one named twice
// gives [], so the page says it has no paper rather than guessing one (the server refuses
// such an address before the page is served).
export function parseDocIds(pathname) {
  const m = /^\/viewer\/([^/]+)\/?$/.exec(pathname ?? "");
  if (!m) return [];
  let segment;
  try {
    segment = decodeURIComponent(m[1]);
  } catch {
    return [];
  }
  const ids = segment.split("+");
  return ids.every((id) => DOC_ID.test(id)) && new Set(ids).size === ids.length ? ids : [];
}

// Passages, statements and note boxes of all documents share one map each; their keys carry
// the document: "<doc_id>/<key as the server gives it>".
export const docKey = (docId, key) => `${docId}/${key}`;
export const localKey = (key) => String(key).slice(String(key).indexOf("/") + 1);

// Where each document's pages start in the combined index.
export function offsetsOf(counts) {
  const offsets = [];
  let total = 0;
  for (const n of counts) {
    offsets.push(total);
    total += n;
  }
  return offsets;
}

// Document and local page -> global index; null for a page the document does not have.
export function toGlobal(counts, doc, pi) {
  if (!(doc >= 0 && doc < counts.length) || !(pi >= 0 && pi < counts[doc])) return null;
  return offsetsOf(counts)[doc] + pi;
}

// Global index -> {doc, pi}; null outside the scroll. A document without pages (its PDF did
// not load) takes no index.
export function toLocal(counts, gi) {
  if (!(gi >= 0)) return null;
  let left = gi;
  for (let doc = 0; doc < counts.length; doc++) {
    if (left < counts[doc]) return { doc, pi: left };
    left -= counts[doc];
  }
  return null;
}

// The rail: one slot per page, in scroll order; `first` marks the first page of a document.
export function railSlots(counts) {
  const slots = [];
  counts.forEach((n, doc) => {
    for (let pi = 0; pi < n; pi++) slots.push({ gi: slots.length, doc, pi, first: pi === 0 });
  });
  return slots;
}

// The work boundaries: one marker per document at its first page — none when a single document
// is open, so the single view stays as it was.
export function workMarkers(counts) {
  if (counts.length < 2) return [];
  const offsets = offsetsOf(counts);
  return counts.map((n, doc) => ({ doc, gi: offsets[doc], pages: n })).filter((m) => m.pages > 0);
}

// A short name for a document among others: "Kap. 19" when its title names a chapter, else its
// work label ("Beispielautor (2020)"), else its id. The legal variant guesses no chapter from a title:
// its work label is the title itself (library.py).
export function docTag(doc, variant = "research") {
  const m = variant !== "legal" && /^(?:Kapitel|Kap\.|Chapter|Ch\.)\s*(\d+[a-z]?)\b/i.exec(doc?.title ?? "");
  return m ? `Kap. ${m[1]}` : doc?.work || doc?.doc_id || "?";
}

// The thumbnail strip laid out top to bottom: when `head` > 0 a work heading before each
// document, then its pages at one width, each as tall as its displayed page is in proportion.
// `sizes` are the pages in scroll order, {doc, w, h} in points of the displayed page.
export function thumbLayout(sizes, { width, gap = 8, head = 0, pad = 8 } = {}) {
  const thumbs = [];
  const heads = [];
  let y = pad;
  let lastDoc = null;
  sizes.forEach((s, gi) => {
    if (head > 0 && s.doc !== lastDoc) {
      heads.push({ doc: s.doc, gi, top: y, height: head });
      y += head + gap;
    }
    lastDoc = s.doc;
    const height = Math.max(1, Math.round(width * (s.h / Math.max(1, s.w))));
    thumbs.push({ gi, doc: s.doc, top: y, height });
    y += height + gap;
  });
  return { width, gap, thumbs, heads, total: thumbs.length ? y - gap + pad : 2 * pad };
}

// The page a point `y` of the strip lands on: a work heading (and the gap under it) means the
// work's first page; otherwise the thumbnail under the point, a gap belonging to the page above
// it. -1 for an empty strip.
export function thumbAt(layout, y) {
  const { thumbs, heads, gap } = layout;
  if (!thumbs.length) return -1;
  for (const h of heads) if (y >= h.top && y < h.top + h.height + gap) return h.gi;
  let lo = 0;
  let hi = thumbs.length - 1;
  while (lo < hi) {
    const m = Math.ceil((lo + hi) / 2);
    if (thumbs[m].top <= y) lo = m;
    else hi = m - 1;
  }
  return thumbs[lo].gi;
}

// "#stelle=" and "#suche=" name their document by a prefix "<doc_id>:"; without one they mean
// the first opened document. doc is -1 when the prefix names a document that is not open.
export function splitDocPrefix(value, docIds) {
  const text = value ?? "";
  const m = /^(zot_[0-9a-f]{16}):([\s\S]*)$/.exec(text);
  if (!m) return { doc: docIds.length ? 0 : -1, docId: docIds[0] ?? null, rest: text };
  return { doc: docIds.indexOf(m[1]), docId: m[1], rest: m[2] };
}

// The prefix a hand-over value needs for document `doc`: none for the first.
export const docPrefix = (docIds, doc) => (doc > 0 ? `${docIds[doc]}:` : "");
