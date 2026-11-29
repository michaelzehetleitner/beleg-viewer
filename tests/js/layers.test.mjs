// node --test tests/js — the Aussagewerk layer against the page stack it paints onto.
//
// layers.mjs paints into the DOM. A few lines of stand-ins are enough here: an element
// remembers its class, style, data and parent; the query selector understands ".a.b, .c" the
// way the module writes it; a page is its size and an overlay. The stack is the shelf's shape
// (shelf.mjs): `pages` by global index, `page(doc, pi)` for a document's own page.
import test from "node:test";
import assert from "node:assert/strict";

const elements = [];
function element() {
  const el = {
    className: "", style: {}, dataset: {}, textContent: "", parent: null,
    classList: { add() {}, remove() {}, toggle() {} },
    remove() {
      el.parent?.children.splice(el.parent.children.indexOf(el), 1);
      el.parent = null;
    },
  };
  elements.push(el);
  return el;
}
const hasClasses = (el, selector) =>
  selector.trim().slice(1).split(".").every((c) => el.className.split(" ").includes(c));
globalThis.document = {
  createElement: element,
  querySelectorAll: (selector) =>
    elements.filter((el) => el.parent && selector.split(",").some((one) => hasClasses(el, one))),
  querySelector: () => null,
};
globalThis.location = { pathname: "/viewer/zot_0123456789abcdef", hash: "" };

const layers = await import("../../src/beleg_viewer/static/layers.mjs");
const { takeAussagewerk } = await import("../../src/beleg_viewer/static/state.mjs");

const overlay = () => ({ children: [], append(el) { el.parent = this; this.children.push(el); } });
const page = (pi, doc = 0) => ({ pi, gi: pi, doc, w: 600, h: 800, overlay: overlay() });
const shelf = (pages) => ({ pages, page: (doc, pi) => (doc === 0 ? pages[pi] ?? null : null) });
const painted = () => elements.filter((el) => el.parent).map((el) => el.className);

// One statement with one Beleg on the third page, in the shape /api/aussagewerk answers.
const answer = {
  statements: [{ id: "S-1", text: "…", status: "proposed", passages: ["p:10:20"], others: [] }],
  passages: [{ key: "p:10:20", kind: "passage", statements: ["S-1"], start: 10, end: 20, matches: true,
               printed: {}, pages: [{ page_index: 2, rects: [[0.1, 0.2, 0.9, 0.22]] }] }],
  outside_scope: 0,
  source: { kind: "door" },
};

test("the door answering before the page stack has its pages does not break the layer", () => {
  // At boot the door and the PDF are asked at the same time; the door may answer first, while
  // the stack has no pages yet. Painting then must paint nothing — and throw nothing, or the
  // boot stops and the side panel stays empty.
  const stack = shelf([]);
  layers.useStack(stack);
  takeAussagewerk(0, answer); // the first (here the only) opened document
  assert.doesNotThrow(() => layers.paintAussagewerk());
  assert.deepEqual(painted(), []);

  // Once the stack has its pages, the same paint puts the bar and the count on the third page.
  stack.pages.push(page(0), page(1), page(2));
  layers.paintAussagewerk();
  assert.deepEqual(painted(), ["hl aw", "marker aw"]);
  const [bar, count] = stack.pages[2].overlay.children;
  assert.equal(bar.dataset.key, "zot_0123456789abcdef/p:10:20"); // keys carry their document
  assert.equal(count.style.top, "20%"); // level with the passage's first line
  assert.equal(String(count.textContent), "1");
  assert.equal(stack.pages[0].overlay.children.length + stack.pages[1].overlay.children.length, 0);

  // A repaint replaces, never doubles.
  layers.paintAussagewerk();
  assert.deepEqual(painted(), ["hl aw", "marker aw"]);
});
