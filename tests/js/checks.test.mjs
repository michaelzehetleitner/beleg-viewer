// node --test tests/js — quote checks per statement–Beleg pair (review 2026-09-26, finding 5).
import test from "node:test";
import assert from "node:assert/strict";
import { checksOf, mismatchedIds, pairMatches } from "../../src/beleg_viewer/static/checks.mjs";

const at = (checks) => ({ key: "a:1:9", matches: checks.some((c) => c.matches === false) ? false : true, checks });

for (const order of [["S-1", "S-2"], ["S-2", "S-1"]]) {
  test(`one place, two statements (${order.join(", ")}): each keeps its own check`, () => {
    const own = { "S-1": { statement: "S-1", matches: true, diff: null },
                  "S-2": { statement: "S-2", matches: false, diff: [["-", "stärksten"], ["+", "dringendsten"]] } };
    const p = at(order.map((id) => own[id]));
    assert.equal(pairMatches(p, "S-1"), true);
    assert.equal(pairMatches(p, "S-2"), false);
    assert.deepEqual(mismatchedIds(p), ["S-2"]);
    assert.deepEqual(checksOf(p, "S-2")[0].diff[0], ["-", "stärksten"]);
  });
}

test("a statement citing one place twice differs when either quote differs; unchecked is null", () => {
  const p = at([{ statement: "S-1", matches: true }, { statement: "S-1", matches: false }]);
  assert.equal(pairMatches(p, "S-1"), false);
  assert.equal(pairMatches({ checks: [{ statement: "S-1", matches: null }] }, "S-1"), null);
  assert.equal(pairMatches(undefined, "S-1"), null);
  assert.deepEqual(checksOf({}, "S-1"), []);
});
