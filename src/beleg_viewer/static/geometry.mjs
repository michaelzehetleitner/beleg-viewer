// Pure helpers of the viewer: page labels, positions of passages, and the card layout.
// No DOM, no pdf.js — tests/js/geometry.test.mjs runs them under `node --test`.
//
// Rectangles arrive from the server as line bars in fractions [0, 1] of the DISPLAYED page
// (x0, y0, x1, y1, top-left origin, after the page's /Rotate; see frames.py). The client only
// scales them: a fraction times the page box is a CSS position, at every zoom.

export const GAP = 8; // pixels between stacked margin cards

// "S. 389", "S. 389–390"; pages without a printed number are named by their PDF position,
// never as a printed page: "PDF 12", or "S. 389 · PDF 13" when only some pages have one.
export function pagesLabel(pageIndexes, printed) {
  const known = [];
  const unknown = [];
  pageIndexes.forEach((pi, i) => {
    const p = printed?.[i] ?? null;
    if (p) known.push(p);
    else unknown.push(pi + 1);
  });
  const uniq = [...new Set(known)];
  const parts = [];
  if (uniq.length) parts.push("S. " + (uniq.length > 1 ? `${uniq[0]}–${uniq.at(-1)}` : uniq[0]));
  const pdf = [...new Set(unknown)];
  if (pdf.length) parts.push("PDF " + (pdf.length > 1 ? `${pdf[0]}–${pdf.at(-1)}` : pdf[0]));
  return parts.join(" · ") || "?";
}

// One page's label under the page and on the rail: printed first, PDF position second.
export function pageLabel(pageIndex, printedMap) {
  const p = printedMap?.[String(pageIndex)];
  return p ? `S. ${p} · PDF ${pageIndex + 1}` : `PDF ${pageIndex + 1}`;
}

// Where a passage starts: its first page carrying rectangles and the top of its first bar.
export function firstPos(pages) {
  const g = (pages ?? []).find((page) => page.rects?.length);
  if (!g) return null;
  return { pi: g.page_index, y: Math.min(...g.rects.map((r) => r[1])) };
}

// Where a leader line meets a passage, in pixels of the page stack: the right edge of the
// passage's text on its first page, level with the middle of its first line.
export function anchorPoint(pages, pageBox) {
  const g = (pages ?? []).find((page) => page.rects?.length);
  if (!g || !pageBox) return null;
  const first = g.rects[0];
  const right = Math.max(...g.rects.map((r) => r[2]));
  return {
    pi: g.page_index,
    x: pageBox.left + right * pageBox.width + 3,
    y: pageBox.top + ((first[1] + first[3]) / 2) * pageBox.height,
  };
}

// A rectangle in fractions as CSS percentages, padded a little in points (the prototype's look).
export function rectStyle(rect, pageWidthPt, pageHeightPt, padPt = 1.2) {
  const [x0, y0, x1, y1] = rect;
  const px = padPt / pageWidthPt;
  const py = (padPt * 0.66) / pageHeightPt;
  const pct = (v) => `${(v * 100).toFixed(4)}%`;
  return {
    left: pct(x0 - px),
    top: pct(y0 - py),
    width: pct(x1 - x0 + 2 * px),
    height: pct(y1 - y0 + 2 * py),
  };
}

// Does a point (fractions of the page) fall into a rectangle, with a little tolerance?
export function inRect(fx, fy, rect, tol = 0.002) {
  return fx >= rect[0] - tol && fx <= rect[2] + tol && fy >= rect[1] - tol && fy <= rect[3] + tol;
}

// Cards pushed down from a floor: overlapping cards merge into a block that centres on the
// positions they wish for (each card: {want, h}); sets `top` on every card.
export function stackDown(list, floor) {
  const blocks = [];
  for (const c of list) {
    blocks.push({ cards: [c], top: c.want, h: c.h });
    while (blocks.length > 1) {
      const b = blocks.at(-1);
      const a = blocks.at(-2);
      if (a.top + a.h + GAP <= b.top) break;
      blocks.pop();
      a.cards.push(...b.cards);
      a.h += GAP + b.h;
      let off = 0;
      let sum = 0;
      for (const x of a.cards) {
        sum += x.want - off;
        off += x.h + GAP;
      }
      a.top = sum / a.cards.length;
    }
  }
  for (const b of blocks) {
    let t = Math.max(b.top, floor);
    for (const c of b.cards) {
      c.top = t;
      t += c.h + GAP;
    }
    floor = t;
  }
  return list;
}

// The cards in the order they are stacked: by the level they wish, and where two levels are the
// very same (two passages that start at the same place) by first passage, in the order the
// passages come. So the cards of one passage always stand together, and pinning their group later
// puts no other card between them. Cards {want, first: key of the passage they wish for}.
export function sortCards(cards) {
  const rank = new Map();
  for (const c of cards) if (!rank.has(c.first)) rank.set(c.first, rank.size);
  return cards.sort((a, b) => a.want - b.want || rank.get(a.first) - rank.get(b.first));
}

// Which cards a selection pins, and to which passage: always the whole group of cards that cite
// the selected passage, together and in the order they already had. A click on a card selects
// its passage like a click on the passage in the PDF does; the card is only highlighted (by the
// caller). Pinned alone, it would be put ahead of the others of its passage and jump to the top
// of its group. `passages` maps a passage key to {statements}, `statements` a card id to
// {passages}, `handed` is the passage a thread handed over ({statements, pages}).
export function focusOf(sel, { passages, statements, handed }) {
  if (!sel) return null;
  if (sel.kind === "aw") return { ids: passages.get(sel.id)?.statements ?? [], key: sel.id };
  if (sel.kind === "st" && statements[sel.id]) {
    const key = statements[sel.id].passages[sel.i ?? 0];
    return { ids: passages.get(key)?.statements ?? [sel.id], key };
  }
  if (sel.kind === "handed") return { ids: handed?.statements ?? [], key: null, pages: handed?.pages };
  return null;
}

// A selection pins its cards level with the selected passage (at `y0`); the other cards give
// way above and below, as comments do in a word processor. The pinned cards keep the order of
// `cards`, whatever the order of `focusIds`.
export function placeCards(cards, focusIds, y0, minTop = 10) {
  const focus = focusIds ? cards.filter((c) => focusIds.includes(c.id)) : [];
  if (!focus.length) return stackDown(cards, minTop);
  const top0 = Math.max(minTop, y0);
  let t = top0;
  for (const c of focus) {
    c.top = t;
    t += c.h + GAP;
  }
  // A card that wishes exactly the pinned place (another passage that starts at the same place)
  // stays on the side of the group's own cards where it stood in the list; it never jumps over
  // them. (A card of the group from elsewhere, which cites the passage second or third, is
  // gathered here and does not count.)
  const first = cards.findIndex((c) => c.want === top0 && focus.includes(c));
  const rest = cards.filter((c) => !focus.includes(c));
  const above = rest.filter((c) => c.want < top0 || (c.want === top0 && cards.indexOf(c) < first));
  const below = rest.filter((c) => !above.includes(c));
  let ceil = top0 - GAP;
  for (const c of [...above].reverse()) {
    c.top = Math.min(c.want, ceil - c.h);
    ceil = c.top - GAP;
  }
  stackDown(below, t);
  if (above.length && above[0].top < minTop) {
    let floor = minTop;
    for (const c of [...above, ...focus, ...below]) {
      c.top = Math.max(c.top, floor);
      floor = c.top + c.h + GAP;
    }
  }
  return cards;
}

// Margin counts: passages whose first line starts on the same line sit side by side.
// Returns, per passage key, how many places it is shifted outwards. Among several documents a
// line is one of its document's pages (`doc`, absent for a single document).
export function markerShifts(passages) {
  const onLine = new Map();
  const shifts = new Map();
  for (const p of passages) {
    const pos = firstPos(p.pages);
    if (!pos) continue;
    const line = `${p.doc ?? 0}:${pos.pi}:${Math.round(pos.y * 200)}`;
    const shift = onLine.get(line) ?? 0;
    onLine.set(line, shift + 1);
    shifts.set(p.key, shift);
  }
  return shifts;
}

// The query's words as a pattern for marking them in a snippet (word start, light stem).
export function termRegex(query) {
  const parts = String(query ?? "")
    .split(/\s+/)
    .map((w) => w.replace(/^["„“]+|["“”*]+$/g, ""))
    .filter((w) => w.length > 1)
    .map((w) => w.slice(0, Math.max(5, w.length - 2)).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!parts.length) return null;
  return new RegExp(`(?<![\\p{L}\\p{N}])(${parts.join("|")})[\\p{L}\\p{N}]*`, "giu");
}
