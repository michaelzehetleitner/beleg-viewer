// Copied unchanged from belegwerk-annotator src/annotator/ui/pdfviewer/src/normalize.mjs (2026-09-25);
// its tests (and normalize.mjs's rules JSON with the drift guard) live there.
// Character-level fold tables. Single source of truth is
// src/normalization_rules.json; test/normalize.test.mjs drift-guards this file
// against it so the two cannot diverge. Every fold here is applied to BOTH the
// anchor selector strings and the live text-layer, never to the displayed
// document. Targeted folds only — never blanket NFKC, which would also collapse
// meaning-bearing distinctions like 10² ≡ 102.

// Latin f-ligatures fold to their letter sequences. The DOM text layer keeps the
// raw ligature code points (disableNormalization: true) while page items arrive
// PDF.js-default-normalized, so matching must fold BOTH sides onto the expanded
// form or a selection through "identiﬁed" can never anchor.
export const LIGATURE_FOLDS = Object.freeze({
  "ﬀ": "ff",
  "ﬁ": "fi",
  "ﬂ": "fl",
  "ﬃ": "ffi",
  "ﬄ": "ffl",
  "ﬅ": "st",
  "ﬆ": "st",
});

export const SINGLE_QUOTE_CHARS = Object.freeze(["‘", "’", "‚", "‛"]);
export const DOUBLE_QUOTE_CHARS = Object.freeze(["“", "”", "„", "‟"]);
export const DASH_CHARS = Object.freeze([
  "‐", "‑", "‒", "–", "—", "―",
  "−", "﹘", "﹣", "－",
]);
export const SOFT_HYPHEN = "­";
// Markdown emphasis and LaTeX inline-math delimiters: authoring markup emitted by
// the claim-extraction format, not lexical text. Deleted from both sides so a
// *word* / $x$ selector matches the plain glyphs on the page.
export const MARKUP_DELETE_CHARS = Object.freeze(["*", "$"]);
export const DELETE_CHARS = Object.freeze([SOFT_HYPHEN, ...MARKUP_DELETE_CHARS]);

function charClass(chars) {
  const body = chars.map((char) => char.replace(/[\\\]^-]/g, "\\$&")).join("");
  return new RegExp(`[${body}]`, "g");
}

const LIGATURES = charClass(Object.keys(LIGATURE_FOLDS));
const SINGLE_QUOTES = charClass(SINGLE_QUOTE_CHARS);
const DOUBLE_QUOTES = charClass(DOUBLE_QUOTE_CHARS);
const DASHES = charClass(DASH_CHARS);
const DELETE = charClass(DELETE_CHARS);
const DELETE_SET = new Set(DELETE_CHARS);

function foldChar(char) {
  if (DELETE_SET.has(char)) {
    return "";
  }
  const ligature = LIGATURE_FOLDS[char];
  if (ligature) {
    return ligature;
  }
  return char
    .replace(SINGLE_QUOTES, "'")
    .replace(DOUBLE_QUOTES, "\"")
    .replace(DASHES, "-");
}

function isWhitespace(char) {
  return /\s/u.test(char);
}

function hasLineBreak(raw) {
  return /\r|\n/u.test(raw);
}

function textTokens(value, sourceFor) {
  const tokens = [];
  const text = String(value ?? "");

  for (let offset = 0; offset < text.length;) {
    const codePoint = text.codePointAt(offset);
    const rawText = String.fromCodePoint(codePoint);
    const end = offset + rawText.length;
    tokens.push({
      rawText,
      source: sourceFor ? sourceFor(offset, end, rawText) : null,
      virtual: false,
    });
    offset = end;
  }

  return tokens;
}

function foldedToken(token) {
  return foldChar(token.rawText.normalize("NFC"));
}

function collectWhitespace(tokens, start) {
  const sources = [];
  let sawLineBreak = false;
  let end = start;

  while (end < tokens.length) {
    const folded = foldedToken(tokens[end]);
    if (!folded) {
      end += 1;
      continue;
    }
    if (!isWhitespace(folded)) {
      break;
    }
    sources.push(tokens[end]);
    sawLineBreak = sawLineBreak || tokens[end].virtual || hasLineBreak(tokens[end].rawText);
    end += 1;
  }

  return { end, sawLineBreak, sources };
}

function lineBreakHyphenEnd(tokens, hyphenIndex, entries) {
  if (entries.length === 0 || entries[entries.length - 1].text === " ") {
    return null;
  }

  const whitespace = collectWhitespace(tokens, hyphenIndex + 1);
  if (!whitespace.sawLineBreak) {
    return null;
  }
  if (whitespace.end >= tokens.length) {
    return null;
  }

  const next = foldedToken(tokens[whitespace.end]);
  if (!next || isWhitespace(next)) {
    return null;
  }

  return whitespace.end;
}

function normalizeTokens(tokens, { lineBreakHyphen = "keep", lineBreakSpace = "keep" } = {}) {
  const entries = [];

  for (let index = 0; index < tokens.length; index += 1) {
    const token = tokens[index];
    const folded = foldedToken(token);
    if (!folded) {
      continue;
    }

    if (isWhitespace(folded)) {
      const whitespace = collectWhitespace(tokens, index);
      // A whitespace run that spans a line break (a hasEOL virtual newline or a
      // literal EOL) is the join between two wrapped lines. A DOM text selection
      // sometimes concatenates the two lines with no separator, so the "remove"
      // variant drops that join entirely. Intra-line spaces (no line break) are
      // always kept — only the line-join gap is made optional, never ordinary
      // word spacing, so this stays a verbatim match rather than fuzzy matching.
      const dropLineJoin = lineBreakSpace === "remove" && whitespace.sawLineBreak;
      if (entries.length > 0 && !dropLineJoin) {
        const previous = entries[entries.length - 1];
        if (previous.text === " ") {
          previous.sources.push(...whitespace.sources);
        } else {
          entries.push({ text: " ", sources: whitespace.sources });
        }
      }
      index = whitespace.end - 1;
      continue;
    }

    if (folded === "-") {
      const hyphenEnd = lineBreakHyphenEnd(tokens, index, entries);
      if (hyphenEnd !== null) {
        if (lineBreakHyphen === "keep") {
          entries.push({ text: "-", sources: [token] });
        }
        index = hyphenEnd - 1;
        continue;
      }
    }

    // A fold may expand one code point into several characters (ligatures).
    // Downstream, entry index == offset in the joined normalized string, so
    // each character becomes its own entry; they share the one source token.
    for (const char of folded) {
      entries.push({ text: char, sources: [token] });
    }
  }

  while (entries.length > 0 && entries[0].text === " ") {
    entries.shift();
  }
  while (entries.length > 0 && entries[entries.length - 1].text === " ") {
    entries.pop();
  }

  return {
    text: entries.map((entry) => entry.text).join(""),
    entries,
  };
}

export function normalizeText(value) {
  return String(value ?? "")
    .normalize("NFC")
    .replace(LIGATURES, (char) => LIGATURE_FOLDS[char])
    .replace(DELETE, "")
    .replace(SINGLE_QUOTES, "'")
    .replace(DOUBLE_QUOTES, "\"")
    .replace(DASHES, "-")
    .replace(/([^\s])-\s*\r?\n\s*([^\s])/g, "$1-$2")
    .replace(/\s+/g, " ")
    .trim();
}

export function normalizedIncludes(haystack, needle) {
  return normalizeText(haystack).includes(normalizeText(needle));
}

export function normalizeMappedItems(items, options = {}) {
  const tokens = [];

  items.forEach((item, arrayIndex) => {
    const itemIndex = Number.isInteger(item?.index) ? item.index : arrayIndex;
    tokens.push(
      ...textTokens(item?.str ?? "", (start, end, rawText) => ({
        itemIndex,
        start,
        end,
        rawText,
      })),
    );
    if (item?.hasEOL) {
      tokens.push({
        rawText: "\n",
        source: null,
        virtual: true,
      });
    }
  });

  return normalizeTokens(tokens, options);
}
