// Beleg cards beside the rows of the chain's blocks: one card per Beleg of each statement in
// each block (anchored "<block>:<row key>"), level with its row, placed by the pure layout of
// geometry.mjs (placeCards / stackDown), each with a leader line to its row. Hovering a card
// lights it, its line and its row; hovering a row lights its cards. A click on a row pins its
// cards level with it. "Kontext +" unfolds the passage's surroundings step by
// step through /api/text (the Belegwerk's text(), cut at sentence ends here).
import { placeCards } from "./geometry.mjs";
import { cardHtml, cutSentences, esc } from "./kette-render.mjs";

// Pure: where the cards go. `cards` [{key, row, h}] in Beleg order, `rowTop` {row key: top}.
export function planCards(cards, rowTop, focusRow = null) {
  const list = cards
    .map((c, i) => ({ id: c.key, row: c.row, want: rowTop[c.row] ?? 0, h: c.h, i }))
    .sort((a, b) => a.want - b.want || a.i - b.i);
  const focus = focusRow ? list.filter((c) => c.row === focusRow).map((c) => c.id) : null;
  placeCards(list, focus?.length ? focus : null, focusRow ? rowTop[focusRow] ?? 0 : 0, 0);
  return list;
}

// Pure: a leader line from the card's left edge (x1, y1) to the row's right edge (x2, y2).
export function leaderPath(x1, y1, x2, y2) {
  const dx = Math.max(24, (x1 - x2) * 0.5);
  return `M${x1},${y1} C${x1 - dx},${y1} ${x2 + dx},${y2} ${x2},${y2}`;
}

export const contextChars = (step) => Math.min(4000, 250 * (step + 1));

const NS = "http://www.w3.org/2000/svg";
let current = null; // the cards mounted last: the page draws them anew after a new Fassung

// `cards`: every card with its unique `key` and its row's anchor as `row` (blockCards).
export function mountCards(stage, cards) {
  const col = stage.querySelector(".k-cards");
  const svg = stage.querySelector(".k-links");
  const sheet = stage.querySelector(".k-blocks");
  const entries = new Map();
  col.innerHTML = "";
  for (const card of cards) {
    const el = document.createElement("div");
    el.className = "k-card";
    el.dataset.card = card.key;
    el.dataset.row = card.row;
    el.innerHTML = cardHtml(card);
    col.append(el);
    entries.set(card.key, { card, el, step: 0, top: 0 });
  }
  stage.classList.toggle("has-cards", entries.size > 0);
  let focusRow = null;
  const rowEl = (anchor) => sheet.querySelector(`[data-anchor="${CSS.escape(anchor)}"]`);

  function layout() {
    svg.innerHTML = "";
    if (!entries.size || stage.classList.contains("no-cards")) {
      col.style.minHeight = "";
      return;
    }
    const colBox = col.getBoundingClientRect();
    const rowTop = {};
    for (const tr of sheet.querySelectorAll("[data-anchor]")) rowTop[tr.dataset.anchor] = tr.getBoundingClientRect().top - colBox.top;
    const plan = planCards([...entries.values()].map((e) => ({ key: e.card.key, row: e.card.row, h: e.el.offsetHeight })), rowTop, focusRow);
    let bottom = 0;
    for (const c of plan) {
      const e = entries.get(c.id);
      e.top = c.top;
      e.el.style.top = `${c.top}px`;
      bottom = Math.max(bottom, c.top + c.h);
    }
    col.style.minHeight = `${bottom + 8}px`;
    const stageBox = stage.getBoundingClientRect();
    svg.setAttribute("width", stage.scrollWidth);
    svg.setAttribute("height", Math.max(stage.scrollHeight, bottom + colBox.top - stageBox.top));
    const x1 = colBox.left - stageBox.left - 1;
    for (const e of entries.values()) {
      const tr = rowEl(e.card.row);
      if (!tr) continue;
      const box = tr.getBoundingClientRect();
      const x2 = box.right - stageBox.left + 2;
      const y2 = box.top - stageBox.top + Math.min(22, box.height / 2);
      const y1 = colBox.top - stageBox.top + e.top + 14;
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", leaderPath(x1, y1, x2, y2));
      path.setAttribute("class", `k-link${e.card.matches === false ? " k-link-bad" : ""}`);
      path.dataset.card = e.card.key;
      path.dataset.row = e.card.row;
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", x2);
      dot.setAttribute("cy", y2);
      dot.setAttribute("r", 2.5);
      dot.setAttribute("class", "k-link-dot");
      dot.dataset.card = e.card.key;
      dot.dataset.row = e.card.row;
      svg.append(path, dot);
    }
  }

  function heat(row, card) {
    stage.querySelectorAll(".k-hot").forEach((el) => el.classList.remove("k-hot"));
    stage.classList.toggle("heating", !!row && entries.size > 0 && !stage.classList.contains("no-cards"));
    if (!row) return;
    rowEl(row)?.classList.add("k-hot");
    for (const e of entries.values()) {
      if (e.card.row !== row || (card && e.card.key !== card)) continue;
      e.el.classList.add("k-hot");
      stage.querySelectorAll(`[data-card="${CSS.escape(e.card.key)}"]`).forEach((el) => el.classList.add("k-hot"));
    }
  }

  async function unfold(entry, delta) {
    entry.step = Math.max(0, entry.step + delta);
    const box = entry.el.querySelector(".k-context");
    const less = entry.el.querySelector(".k-less");
    if (!entry.step) {
      box.hidden = true;
      less.hidden = true;
      layout();
      return;
    }
    const c = entry.card;
    box.hidden = false;
    box.textContent = "…";
    try {
      const res = await fetch(`/api/text/${c.doc_id}?start=${c.start}&end=${c.end}&chars=${contextChars(entry.step)}`);
      const t = await res.json();
      if (!res.ok) throw new Error(t.error ?? res.status);
      const cut = cutSentences(t.before, t.text, t.after, entry.step, {
        clippedBefore: t.before_start > 0, clippedAfter: t.after_end < t.text_len,
      });
      box.innerHTML = `${cut.moreBefore ? "… " : ""}${esc(cut.before)}<b class="k-passage">${esc(t.text)}</b>${esc(cut.after)}${cut.moreAfter ? " …" : ""}`;
    } catch (error) {
      box.textContent = `Kontext nicht lesbar: ${error.message}`;
    }
    less.hidden = false;
    layout();
  }

  function click(ev) {
    const more = ev.target.closest(".k-more, .k-less");
    if (more) {
      const entry = entries.get(more.dataset.card);
      if (entry) unfold(entry, more.classList.contains("k-more") ? 1 : -1);
      return;
    }
    if (ev.target.closest("a, summary, details, button, textarea, .fz-conflict")) return;
    const card = ev.target.closest(".k-card[data-card]");
    const tr = ev.target.closest("[data-anchor]");
    const row = card?.dataset.row ?? tr?.dataset.anchor ?? null;
    if (card) card.classList.toggle("k-open-quote");
    focusRow = row && row !== focusRow ? row : null;
    stage.querySelectorAll(".k-focus").forEach((el) => el.classList.remove("k-focus"));
    if (focusRow) rowEl(focusRow)?.classList.add("k-focus");
    layout();
  }

  current = { layout, heat, click };
  if (!stage.dataset.cardsWired) { // once per page: the handlers reach the cards mounted last
    stage.dataset.cardsWired = "1";
    stage.addEventListener("mouseover", (ev) => {
      const card = ev.target.closest(".k-card[data-card]");
      const tr = ev.target.closest("[data-anchor]");
      if (card) current.heat(card.dataset.row, card.dataset.card);
      else if (tr) current.heat(tr.dataset.anchor, null);
      else current.heat(null, null);
    });
    stage.addEventListener("mouseleave", () => current.heat(null, null));
    stage.addEventListener("click", (ev) => current.click(ev));
    sheet.addEventListener("toggle", () => current.layout(), true); // a <details> opened or closed
    let pending = false;
    const later = () => {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        current.layout();
      });
    };
    window.addEventListener("resize", later);
    document.fonts?.ready?.then(later);
  }
  layout();
  return { layout, count: entries.size };
}
