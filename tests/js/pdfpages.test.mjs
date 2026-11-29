// node --test tests/js — a page leaving the paint margin while pdf.js still streams its text layer.
//
// The page stack paints a page when it comes near the view and unpaints it when it leaves
// (pdfpages.mjs). pdf.js 4.8.69's TextLayer writes each piece of text into the marked-content
// span it is in and climbs back with `parentNode` at the span's end. Emptying the page's text
// layer while the stream still runs detached that span: the climb ended at null and the next
// piece of text failed with "Cannot read properties of null (reading 'append')" — an uncaught
// page error — and the page's paint never ended, so the page stayed blank when scrolled back.
//
// The real pdf.js TextLayer runs here on a few lines of stand-ins: an element knows its
// children, parent and text; a canvas measures every text 10 px wide; the page's text arrives
// through a stream the test feeds piece by piece, as the pdf.js worker sends it.
import test from "node:test";
import assert from "node:assert/strict";

function element(tagName) {
  const el = {
    tagName, children: [], parentNode: null, style: {}, dataset: {}, attributes: {}, className: "", own: "",
    classList: { add(c) { el.className = `${el.className} ${c}`.trim(); } },
    setAttribute(k, v) { el.attributes[k] = String(v); },
    get textContent() { return el.own + el.children.map((c) => c.textContent).join(""); },
    set textContent(v) { el.own = String(v); },
    get firstChild() { return el.own ? { nodeType: 3 } : el.children[0] ?? null; },
    append(...nodes) {
      for (const n of nodes) {
        n.parentNode?.children.splice(n.parentNode.children.indexOf(n), 1);
        n.parentNode = el;
        el.children.push(n);
      }
    },
    prepend(n) { el.append(n); el.children.unshift(el.children.pop()); },
    remove() {
      el.parentNode?.children.splice(el.parentNode.children.indexOf(el), 1);
      el.parentNode = null;
    },
    replaceChildren() {
      for (const c of el.children) c.parentNode = null;
      el.children = [];
    },
    querySelectorAll(tag) {
      return el.children.flatMap((c) => [...(c.tagName === tag ? [c] : []), ...c.querySelectorAll(tag)]);
    },
    getBoundingClientRect: () => ({ left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 }),
    getContext: () => ({
      canvas: el, font: "",
      measureText: () => ({ width: 10, fontBoundingBoxAscent: 8, fontBoundingBoxDescent: 2 }),
    }),
  };
  return el;
}
globalThis.document = { createElement: element, body: element("body") };
globalThis.window = { devicePixelRatio: 1 };
globalThis.IntersectionObserver = class { observe() {} unobserve() {} };

const { PageStack } = await import("../../src/beleg_viewer/static/pdfpages.mjs");

const STYLES = { f1: { fontFamily: "sans-serif", ascent: 0.8, descent: -0.2, vertical: false } };
const text = (str) => ({ str, dir: "ltr", width: 20, height: 10, transform: [10, 0, 0, 10, 50, 700], fontName: "f1", hasEOL: false });
const begin = { type: "beginMarkedContent", id: null };
const end = { type: "endMarkedContent" };

// The page's text as the pdf.js worker sends it: chunk by chunk, as the test pushes them.
function textStream() {
  let feed;
  const stream = new ReadableStream({ start(c) { feed = c; }, cancel() { stream.cancelled = true; } });
  stream.push = (items) => { if (!stream.cancelled) feed.enqueue({ items, styles: STYLES, lang: "en" }); };
  stream.close = () => { if (!stream.cancelled) feed.close(); };
  return stream;
}

function pdfWith(streams) {
  const viewport = ({ scale = 1 } = {}) => ({ width: 600 * scale, height: 800 * scale, scale, rotation: 0,
    rawDims: { pageWidth: 600, pageHeight: 800, pageX: 0, pageY: 0 } });
  const page = { getViewport: viewport, render: () => ({ promise: Promise.resolve(), cancel() {} }),
    streamTextContent: () => streams.shift() };
  return { numPages: 1, getPage: async () => page };
}

function pageOf(stack) {
  const el = element("div");
  const textEl = element("div");
  el.append(textEl);
  return { pi: 0, gi: 0, doc: 0, stack, el, textEl, overlay: element("div"), findLayer: element("div"),
           w: 600, h: 800, frame: {}, canvas: null, painted: 0, busy: null, task: null, text: null, viewport: null };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
const spansOf = (p) => p.textEl.querySelectorAll("span").filter((s) => s.className !== "markedContent").map((s) => s.textContent);

test("a page unpainted while its text layer streams stops that stream and paints again afresh", async () => {
  const errors = [];
  const onError = (error) => errors.push(error);
  process.on("unhandledRejection", onError);
  process.on("uncaughtException", onError);
  try {
    const first = textStream();
    const second = textStream();
    const painted = [];
    const stack = new PageStack({ stage: {}, container: element("div"), printed: {}, onPaint: (p) => painted.push(p.pi) });
    stack.pdf = pdfWith([first, second]);
    const p = pageOf(stack);

    const paint = stack.paint(p);
    await settle();
    first.push([begin, text("Alpha")]); // pdf.js is inside a marked-content span
    await settle();
    stack.unpaint(p); // the page leaves the paint margin
    first.push([text("Beta"), end, text("Gamma")]);
    first.close();
    const gave = await Promise.race([paint, settle().then(settle).then(() => "still painting")]);

    assert.deepEqual(errors.map(String), [], "no page error");
    assert.equal(gave, false, "the interrupted paint ends, unfinished");
    assert.equal(first.cancelled, true, "the abandoned text stream is cancelled");
    assert.equal(p.busy, null);
    assert.deepEqual(spansOf(p), [], "nothing of the abandoned stream lands in the page");
    assert.deepEqual(painted, []);

    const again = stack.paint(p); // scrolled back: a fresh text layer, the text once
    await settle();
    second.push([begin, text("Alpha"), text("Beta"), end, text("Gamma")]);
    second.close();
    assert.equal(await again, true);
    assert.deepEqual(spansOf(p), ["Alpha", "Beta", "Gamma"]);
    assert.deepEqual(painted, [0]);
    assert.deepEqual(errors.map(String), []);
  } finally {
    process.off("unhandledRejection", onError);
    process.off("uncaughtException", onError);
  }
});

test("unpainting a page whose text layer is complete only empties it", async () => {
  const stream = textStream();
  const stack = new PageStack({ stage: {}, container: element("div"), printed: {}, onPaint: () => {} });
  stack.pdf = pdfWith([stream]);
  const p = pageOf(stack);
  const paint = stack.paint(p);
  await settle();
  stream.push([begin, text("Alpha"), end]);
  stream.close();
  assert.equal(await paint, true);
  assert.deepEqual(spansOf(p), ["Alpha"]);
  stack.unpaint(p);
  assert.equal(stream.cancelled, undefined);
  assert.deepEqual(spansOf(p), []);
  assert.equal(p.text, null);
});
