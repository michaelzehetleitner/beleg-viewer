"""Line budget: every Python module <= 700 lines excluding tests; JavaScript modules
of our own kept in the same order of size (<= 700 lines; vendored pdf.js and the find modules
copied from belegwerk-annotator are listed but not ours to shorten)."""

from pathlib import Path

FILE_BUDGET = 700
root = Path(__file__).resolve().parent.parent / "src/beleg_viewer"
over = False
for pattern, label in (("*.py", "python"), ("static/*.mjs", "js"), ("static/find/*.mjs", "js, from the annotator")):
    for path in sorted(root.glob(pattern)):
        count = len(path.read_text(encoding="utf-8").splitlines())
        bad = count > FILE_BUDGET and label != "js, from the annotator"
        over |= bad
        print(f"{'OVER' if bad else '  ok'}  {count:5d}  {path.relative_to(root)}  ({label})")
raise SystemExit(1 if over else 0)
