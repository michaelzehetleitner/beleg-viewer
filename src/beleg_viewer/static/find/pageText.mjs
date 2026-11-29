// Copied unchanged from belegwerk-annotator src/annotator/ui/pdfviewer/src/pageText.mjs (2026-09-25);
// its tests (and normalize.mjs's rules JSON with the drift guard) live there.
export const PAGE_TEXT_OPTIONS = Object.freeze({
  disableNormalization: false,
  includeMarkedContent: false,
});

export async function getPageItems(page) {
  const content = await page.getTextContent(PAGE_TEXT_OPTIONS);
  return snapshotTextItems(content);
}

export function snapshotTextItems(content) {
  return (content?.items ?? [])
    .filter((item) => typeof item.str === "string")
    .map((item, index) => ({
      index,
      str: item.str,
      dir: item.dir,
      width: item.width,
      height: item.height,
      transform: item.transform,
      hasEOL: Boolean(item.hasEOL),
    }));
}

export function lineSnapshots(items) {
  const lines = [];
  let current = [];
  let currentY = null;

  const flush = () => {
    if (!current.length) {
      return;
    }
    lines.push({
      index: lines.length,
      y: currentY,
      text: current.map((item) => item.str).join(""),
      item_indexes: current.map((item) => item.index),
    });
    current = [];
    currentY = null;
  };

  for (const item of items) {
    const y = Array.isArray(item.transform) ? Number(item.transform[5].toFixed(3)) : null;
    if (currentY !== null && y !== null && Math.abs(y - currentY) > 2) {
      flush();
    }
    if (currentY === null) {
      currentY = y;
    }
    current.push(item);
    if (item.hasEOL) {
      flush();
    }
  }
  flush();
  return lines;
}
