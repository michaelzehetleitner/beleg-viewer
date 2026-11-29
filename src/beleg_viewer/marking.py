"""Step 2, marking: a selection in the PDF's text layer becomes a Beleg in the library's terms.

The reader selects text in the pdf.js text layer; the client sends the selected text, the PDF
page it was selected on (`page`, 0-based) and where on that page the selection starts (`x`,
`y`, fractions of the displayed page). Contract B `find_quote` finds the text in the paper's
text: exactly first, then with whitespace, line-break hyphens, ligatures and diacritics
normalised. Only where it finds nothing, the same letters are sought with every whitespace and
hyphen left out on both sides (`match: "letters"`): the library's text carries extraction
seams the PDF does not show — a hyphen before a blank line ("vergrö-\n\nßern"), a space after
a ligature ("Betreff ende") — and a selection across them is still the same passage. The letters
themselves must agree one for one. An occurrence is taken only when it lies on the selected page — its word boxes
(locate) are there, or, where the paper has no word boxes, its page range says so — and among
several on that page, the one starting nearest to the selection. The answer carries the
library's offsets, the library's own text at those offsets as the quote (the ingestion refuses
any other bytes), the printed pages and the bars.

Not found is said, never guessed: no occurrence, or none on the selected page, is an answer
with `found: false` and the count. Nothing is written: the Beleg lives in the page
(static/markieren.mjs) until the reader hands the draft to the Werkbank, which writes on the owner's
click.
"""

from __future__ import annotations

import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass

from .library import Library
from .notes import word_diff
from .wording import say

MAX_CHARS = 4000  # the longest selection taken (a GET line stays far below the server's limit)
PLACED_AT_MOST = 25  # occurrences on one page placed to compare their positions
LETTERS_CACHED = 4  # papers whose letter sequence is kept between requests (memory only)
HYPHENS = "-\u00ad\u2010\u2011"  # hyphen-minus, soft hyphen, hyphen, non-breaking hyphen
FOLD = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"', "„": '"',
                      "‟": '"', "«": '"', "»": '"'})


@dataclass(frozen=True)
class Occurrence:
    """An occurrence found by its letters (Contract B's Locator has the same first fields)."""
    text_start: int
    text_end: int
    pages: tuple = ()
    exact: bool = False


def letters(text: str) -> tuple[str, list[int]]:
    """The text's letters without whitespace and hyphens, ligatures and diacritics folded as
    Contract B folds them, with each letter's offset in `text`."""
    out: list[str] = []
    at: list[int] = []
    for index, char in enumerate(text):
        if char.isspace() or char in HYPHENS:
            continue
        for part in unicodedata.normalize("NFKD", char.translate(FOLD)):
            if not unicodedata.combining(part) and not part.isspace():
                out.append(part)
                at.append(index)
    return "".join(out), at


_letters_cache: OrderedDict[tuple[str, int], tuple[str, list[int]]] = OrderedDict()


def find_by_letters(library: Library, doc_id: str, selection: str) -> list[Occurrence]:
    """Every place where the paper's letters are the selection's letters, as text ranges from
    the first letter to the last (whitespace and hyphens around them are not taken)."""
    needle, _ = letters(selection)
    if len(needle) < 2:
        return []
    key = (doc_id, library.text_len(doc_id))
    if key not in _letters_cache:
        _letters_cache[key] = letters(library.text(doc_id, 0, key[1]))
        while len(_letters_cache) > LETTERS_CACHED:
            _letters_cache.popitem(last=False)
    _letters_cache.move_to_end(key)
    haystack, at = _letters_cache[key]
    found, offset = [], 0
    while (hit := haystack.find(needle, offset)) >= 0:
        found.append(Occurrence(at[hit], at[hit + len(needle) - 1] + 1))
        offset = hit + 1
    return found


def _start_of(placed: dict, page: int) -> tuple[float, float] | None:
    """Where an occurrence starts on `page`: its first bar's top left, in fractions."""
    for g in placed["pages"]:
        if g["page_index"] == page and g["rects"]:
            x0, y0 = min((r[1], r[0]) for r in g["rects"])[::-1]
            return x0, y0
    return None


def choose_occurrence(library: Library, doc_id: str, found: list, page: int | None,
                      point: tuple[float, float] | None) -> dict:
    """The occurrence the selection means, or why there is none: {chosen, placed, on_page,
    chosen_by, reason, locate_reads}. Never falls back to an occurrence on another page."""
    out = {"chosen": None, "placed": None, "on_page": 0, "chosen_by": None, "reason": None,
           "locate_reads": 0}
    if not found:
        out["reason"] = "absent"
        return out
    if page is None:
        if len(found) == 1:
            out["locate_reads"] += 1
            return {**out, "chosen": found[0], "on_page": 1, "chosen_by": "only",
                    "placed": library.place(doc_id, found[0].text_start, found[0].text_end)}
        out["reason"] = "ambiguous"
        return out
    here = []
    for locator in found:
        # Page ranges are coarse (a paragraph may span two pages): they only pre-select; the
        # word boxes decide. A paper without word boxes falls back on its page ranges.
        if len(found) > 1 and locator.pages and page not in locator.pages:
            continue
        if out["locate_reads"] >= PLACED_AT_MOST:
            break
        placed = library.place(doc_id, locator.text_start, locator.text_end)
        out["locate_reads"] += 1
        boxed = [g["page_index"] for g in placed["pages"] if g["rects"]]
        if boxed:
            on_page = page in boxed
        elif locator.pages:
            on_page = page in locator.pages
        else:
            on_page = len(found) == 1  # nothing says where it lies: only a sole occurrence
        if on_page:
            here.append((locator, placed))
    out["on_page"] = len(here)
    if not here:
        out["reason"] = "elsewhere"
        return out
    if len(here) == 1:
        by = "only" if len(found) == 1 else "page"
        return {**out, "chosen": here[0][0], "placed": here[0][1], "chosen_by": by}
    if point is None:
        return {**out, "chosen": here[0][0], "placed": here[0][1], "chosen_by": "first on page"}
    px, py = point

    def distance(item) -> float:
        start = _start_of(item[1], page)
        if start is None:
            return float("inf")
        return 4 * abs(start[1] - py) + abs(start[0] - px)  # a line off counts more than a word

    locator, placed = min(here, key=distance)
    return {**out, "chosen": locator, "placed": placed, "chosen_by": "position"}


REASONS = {  # {text}: "Text der Bibliothek", in the legal variant "Text des Dokuments"
    "absent": "Die Auswahl steht so nicht im {text}, auch nicht nach Angleichung von "
              "Leerraum, Trennstrichen, Ligaturen und Akzenten. Nichts übernommen (nie geraten); "
              "Kopf- und Fußzeilen einer anderen Seite gehören nicht zum Text.",
    "elsewhere": "Die Auswahl steht im {text}, aber nicht auf der Seite, auf der sie "
                 "markiert wurde. Nichts übernommen (nie geraten).",
    "ambiguous": "Die Auswahl kommt mehrfach vor und die Seite fehlt. Nichts übernommen.",
}


def find_selection(library: Library, doc_id: str, selection: str, page: int | None,
                   point: tuple[float, float] | None, variant: str = "research") -> dict:
    """A selection as a Beleg: offsets, the library's quote, printed pages and bars — or why not."""
    started = time.perf_counter()
    doc = library.document(doc_id)
    if not selection.strip():
        raise ValueError("an empty selection")
    if len(selection) > MAX_CHARS:
        raise ValueError(f"a selection of {len(selection)} characters; at most {MAX_CHARS}")
    if page is not None and not 0 <= page < max(1, int(doc.page_count or 0)):
        raise ValueError(f"page must be a PDF page index 0 … {int(doc.page_count or 0) - 1}")
    found = library.find_quote(doc_id, selection)
    how = ("exact" if found[0].exact else "normalised") if found else None
    if not found:
        found = find_by_letters(library, doc_id, selection)
        how = "letters" if found else None
    find_ms = round((time.perf_counter() - started) * 1000)
    pick = choose_occurrence(library, doc_id, found, page, point)
    answer = {"doc_id": doc_id, "work": library.work(doc_id), "selection": selection,
              "page": page, "found": pick["chosen"] is not None, "match": how,
              "count": len(found), "on_page": pick["on_page"], "chosen_by": pick["chosen_by"],
              "message": REASONS[pick["reason"]].format(text=say(variant, "library_text"))
              if pick["reason"] else None}
    text_reads = 0
    if pick["chosen"] is not None:
        locator, placed = pick["chosen"], pick["placed"]
        quote = library.text(doc_id, locator.text_start, locator.text_end)
        text_reads += 1
        answer.update(
            text_start=locator.text_start, text_end=locator.text_end, quote=quote,
            exact=quote == selection, pages=placed["pages"], printed=placed["printed"],
            certain=placed["certain"],
            selection_diff=None if quote == selection else word_diff(selection, quote))
    answer["cost"] = {"find_ms": find_ms, "locate_reads": pick["locate_reads"],
                      "text_reads": text_reads,
                      "total_ms": round((time.perf_counter() - started) * 1000)}
    return answer
