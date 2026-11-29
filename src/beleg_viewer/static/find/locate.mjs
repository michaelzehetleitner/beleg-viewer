// Copied unchanged from belegwerk-annotator src/annotator/ui/pdfviewer/src/locate.mjs (2026-09-25);
// its tests (and normalize.mjs's rules JSON with the drift guard) live there.
import { normalizeMappedItems, normalizeText } from "./normalize.mjs";

const FOUND_STATUSES = new Set(["unique", "disambiguated"]);

function sourceKey(source) {
  return `${source.itemIndex}:${source.start}:${source.end}`;
}

function rawSourcesFor(entries, start, end) {
  const sources = [];
  const seen = new Set();

  for (const entry of entries.slice(start, end)) {
    for (const token of entry.sources) {
      if (!token.source) {
        continue;
      }
      const key = sourceKey(token.source);
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      sources.push(token.source);
    }
  }

  return sources;
}

function rawTextFor(entries, start, end) {
  let out = "";
  // Entries produced by a one-to-many fold (ligatures) share one source token;
  // emit each raw source once or the ligature would be repeated per entry.
  const seen = new Set();

  for (const entry of entries.slice(start, end)) {
    for (const token of entry.sources) {
      if (!token.source) {
        out += token.rawText;
        continue;
      }
      const key = sourceKey(token.source);
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      out += token.source.rawText;
    }
  }

  return out;
}

function segmentsFor(sources) {
  const segments = [];

  for (const source of sources) {
    const previous = segments[segments.length - 1];
    if (
      previous &&
      previous.itemIndex === source.itemIndex &&
      previous.end === source.start
    ) {
      previous.end = source.end;
      continue;
    }

    segments.push({
      itemIndex: source.itemIndex,
      start: source.start,
      end: source.end,
    });
  }

  return segments;
}

function occurrenceKey(entries, start, end) {
  const sources = rawSourcesFor(entries, start, end);
  if (sources.length === 0) {
    return `virtual:${start}:${end}`;
  }
  const first = sources[0];
  const last = sources[sources.length - 1];
  return `${first.itemIndex}:${first.start}:${last.itemIndex}:${last.end}`;
}

function findAllOccurrences(normalized, needle) {
  const starts = [];
  if (!needle) {
    return starts;
  }

  let searchFrom = 0;
  while (searchFrom <= normalized.length) {
    const index = normalized.indexOf(needle, searchFrom);
    if (index === -1) {
      break;
    }
    starts.push(index);
    searchFrom = index + 1;
  }
  return starts;
}

function collectOccurrences(items, normalizedExact) {
  // Each line boundary can be joined two independent ways: a hyphenated break
  // keeps or removes the "-", and a plain break keeps or removes the space the
  // DOM selection may have dropped. Enumerate all four combinations so a
  // selection that crosses either kind of break (or both) still reconciles.
  // Occurrences are unioned and de-duped by raw source span, so extra variants
  // can only add candidate spans (→ ambiguous/fail-closed), never silently
  // pick a different one than a currently-resolving anchor.
  const variants = [
    normalizeMappedItems(items, { lineBreakHyphen: "keep", lineBreakSpace: "keep" }),
    normalizeMappedItems(items, { lineBreakHyphen: "remove", lineBreakSpace: "keep" }),
    normalizeMappedItems(items, { lineBreakHyphen: "keep", lineBreakSpace: "remove" }),
    normalizeMappedItems(items, { lineBreakHyphen: "remove", lineBreakSpace: "remove" }),
  ];
  const seen = new Set();
  const occurrences = [];

  for (const variant of variants) {
    for (const start of findAllOccurrences(variant.text, normalizedExact)) {
      const end = start + normalizedExact.length;
      const key = occurrenceKey(variant.entries, start, end);
      if (seen.has(key)) {
        continue;
      }
      seen.add(key);
      occurrences.push({
        key,
        start,
        end,
        normalizedText: variant.text,
        entries: variant.entries,
      });
    }
  }

  return occurrences;
}

function qualifiesByContext(occurrence, normalizedPrefix, normalizedSuffix) {
  const before = occurrence.normalizedText.slice(0, occurrence.start);
  const after = occurrence.normalizedText.slice(occurrence.end);
  return before.endsWith(normalizedPrefix) && after.startsWith(normalizedSuffix);
}

function found(status, occurrence, occurrences) {
  const sources = rawSourcesFor(occurrence.entries, occurrence.start, occurrence.end);
  return {
    status,
    segments: segmentsFor(sources),
    matchedText: rawTextFor(occurrence.entries, occurrence.start, occurrence.end),
    occurrences,
  };
}

function miss(status, occurrences = 0) {
  return {
    status,
    segments: [],
    matchedText: "",
    occurrences,
  };
}

// Reader-affordance search (Slice 14): every occurrence of a needle on ONE
// page's items, in document order, with segments for display highlighting.
// Navigation only — results never become anchors, carry no status, and anchor
// resolution stays stated-page-only through locate() below.
export function findAll({ items, needle }) {
  const normalized = normalizeText(needle);
  if (!normalized) {
    return [];
  }
  return collectOccurrences(items ?? [], normalized)
    .map((occurrence) => ({
      segments: segmentsFor(
        rawSourcesFor(occurrence.entries, occurrence.start, occurrence.end),
      ),
      matchedText: rawTextFor(occurrence.entries, occurrence.start, occurrence.end),
    }))
    .filter((hit) => hit.segments.length > 0)
    .sort(
      (a, b) =>
        a.segments[0].itemIndex - b.segments[0].itemIndex ||
        a.segments[0].start - b.segments[0].start,
    );
}

export function locate({ items, exact, prefix = "", suffix = "" }) {
  const normalizedExact = normalizeText(exact);
  if (!normalizedExact) {
    return miss("not_found");
  }

  const occurrences = collectOccurrences(items ?? [], normalizedExact);
  if (occurrences.length === 0) {
    return miss("not_found");
  }
  if (occurrences.length === 1) {
    return found("unique", occurrences[0], occurrences.length);
  }

  const normalizedPrefix = normalizeText(prefix);
  const normalizedSuffix = normalizeText(suffix);
  const qualified = occurrences.filter((occurrence) =>
    qualifiesByContext(occurrence, normalizedPrefix, normalizedSuffix)
  );
  if (qualified.length === 1) {
    return found("disambiguated", qualified[0], occurrences.length);
  }

  return miss("ambiguous", occurrences.length);
}

export function located(result) {
  return FOUND_STATUSES.has(result?.status);
}
