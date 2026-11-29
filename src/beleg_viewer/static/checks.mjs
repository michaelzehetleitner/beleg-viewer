// Quote checks per statement–Beleg pair. A passage is a location: every statement (or note box)
// citing the same range shares its bars and the library's text there, but each pair keeps its
// own check in `passage.checks` ({statement, position, quote, matches, diff, ...}). The
// passage's own `matches` only summarises them for its highlight. No DOM: tests/js runs these.

// The checks of one statement (or note box) at one passage; a statement may cite it twice.
export const checksOf = (passage, id) => (passage?.checks ?? []).filter((c) => c.statement === id);

// Does this statement's quote at this passage match? false when any of its checks differs,
// true when every checked one matches, null when none could be checked.
export function pairMatches(passage, id) {
  const values = checksOf(passage, id).map((c) => c.matches).filter((m) => m === true || m === false);
  return values.length ? values.every(Boolean) : null;
}

// The statements whose quote at this passage differs from the library's text.
export const mismatchedIds = (passage) =>
  [...new Set((passage?.checks ?? []).filter((c) => c.matches === false).map((c) => c.statement))];
