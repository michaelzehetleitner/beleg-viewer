// Copied unchanged from belegwerk-annotator src/annotator/ui/pdfviewer/src/highlight.mjs (2026-09-25);
// its tests (and normalize.mjs's rules JSON with the drift guard) live there.
const MIN_RECT_SIZE = 0.5;

function finiteNumber(value, fallback = 0) {
  return Number.isFinite(value) ? value : fallback;
}

function vectorLength(x, y) {
  return Math.hypot(x, y);
}

function unitVector(x, y, fallback) {
  const length = vectorLength(x, y);
  if (length <= 0) {
    return fallback;
  }
  return [x / length, y / length];
}

function viewportPoint(viewport, x, y) {
  if (typeof viewport?.convertToViewportPoint === "function") {
    return viewport.convertToViewportPoint(x, y);
  }
  if (Array.isArray(viewport?.transform) && viewport.transform.length >= 6) {
    const [a, b, c, d, e, f] = viewport.transform;
    return [a * x + c * y + e, b * x + d * y + f];
  }
  throw new Error("viewport must expose convertToViewportPoint() or transform");
}

function rectFromPoints(points) {
  const xs = points.map((point) => point[0]);
  const ys = points.map((point) => point[1]);
  const left = Math.min(...xs);
  const right = Math.max(...xs);
  const top = Math.min(...ys);
  const bottom = Math.max(...ys);
  const width = right - left;
  const height = bottom - top;
  if (width < MIN_RECT_SIZE || height < MIN_RECT_SIZE) {
    return null;
  }
  return { left, top, width, height, right, bottom };
}

function itemIndex(item, fallback) {
  return Number.isInteger(item?.index) ? item.index : fallback;
}

function segmentRect(segment, item, viewport) {
  const text = String(item?.str ?? "");
  const start = Math.max(0, Math.min(text.length, finiteNumber(segment.start)));
  const end = Math.max(start, Math.min(text.length, finiteNumber(segment.end)));
  if (start === end || text.slice(start, end).trim() === "") {
    return null;
  }

  const transform = item?.transform;
  if (!Array.isArray(transform) || transform.length < 6) {
    return null;
  }

  const [a, b, c, d, e, f] = transform.map((value) => finiteNumber(value));
  const width = finiteNumber(item.width);
  const height = finiteNumber(item.height);
  if (width <= 0 || height <= 0 || text.length === 0) {
    return null;
  }

  const [xUnitX, xUnitY] = unitVector(a, b, [1, 0]);
  const [yUnitX, yUnitY] = unitVector(c, d, [-xUnitY, xUnitX]);
  const startDistance = width * (start / text.length);
  const endDistance = width * (end / text.length);

  const baseStart = {
    x: e + xUnitX * startDistance,
    y: f + xUnitY * startDistance,
  };
  const baseEnd = {
    x: e + xUnitX * endDistance,
    y: f + xUnitY * endDistance,
  };
  const topEnd = {
    x: baseEnd.x + yUnitX * height,
    y: baseEnd.y + yUnitY * height,
  };
  const topStart = {
    x: baseStart.x + yUnitX * height,
    y: baseStart.y + yUnitY * height,
  };

  return rectFromPoints([
    viewportPoint(viewport, baseStart.x, baseStart.y),
    viewportPoint(viewport, baseEnd.x, baseEnd.y),
    viewportPoint(viewport, topEnd.x, topEnd.y),
    viewportPoint(viewport, topStart.x, topStart.y),
  ]);
}

function mergeLineRects(lineRects) {
  const left = Math.min(...lineRects.map((rect) => rect.left));
  const top = Math.min(...lineRects.map((rect) => rect.top));
  const right = Math.max(...lineRects.map((rect) => rect.right));
  const bottom = Math.max(...lineRects.map((rect) => rect.bottom));
  return {
    left,
    top,
    width: right - left,
    height: bottom - top,
    right,
    bottom,
  };
}

function mergeRectsPerLine(rects) {
  const lines = [];
  for (const rect of rects) {
    const centerY = rect.top + rect.height / 2;
    const tolerance = Math.max(2, rect.height * 0.6);
    let line = lines.find((candidate) => Math.abs(candidate.centerY - centerY) <= Math.max(candidate.tolerance, tolerance));
    if (!line) {
      line = { centerY, tolerance, rects: [] };
      lines.push(line);
    }
    line.rects.push(rect);
    line.centerY = line.rects.reduce((sum, item) => sum + item.top + item.height / 2, 0) / line.rects.length;
    line.tolerance = Math.max(line.tolerance, tolerance);
  }

  return lines
    .map((line) => mergeLineRects(line.rects))
    .sort((a, b) => a.top - b.top || a.left - b.left);
}

export function highlightRectsForSegments({ segments, items, viewport }) {
  const itemsByIndex = new Map();
  (items ?? []).forEach((item, fallbackIndex) => {
    itemsByIndex.set(itemIndex(item, fallbackIndex), item);
  });

  const rects = [];
  for (const segment of segments ?? []) {
    const item = itemsByIndex.get(segment?.itemIndex);
    if (!item) {
      continue;
    }
    const rect = segmentRect(segment, item, viewport);
    if (rect) {
      rects.push(rect);
    }
  }

  return mergeRectsPerLine(rects);
}
