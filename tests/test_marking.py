"""Marking (marking.py): a selection becomes a Beleg only on the page it was made on; not found
is said, never guessed. A fake library stands in for the index (no library needed)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass

import pytest

from beleg_viewer import marking
from beleg_viewer.library import NotFound
from beleg_viewer.marking import choose_occurrence, find_by_letters, find_selection, letters
from beleg_viewer.server import werkbank_address

DOC = "zot_000000000000900d"


@dataclass
class Loc:
    text_start: int
    text_end: int
    pages: list
    exact: bool = True


class FakeLibrary:
    """A paper of PAGES pages; each character offset lies on page offset // 100; every range
    is one bar starting at x = (offset % 100) / 100, y = 0.5."""

    def __init__(self, text: str, found: list | None = None, boxes: bool = True):
        self.full, self.found, self.boxes = text, found, boxes
        self.place_calls = 0

    def document(self, doc_id):
        if doc_id != DOC:
            raise NotFound(doc_id)

        class Doc:
            page_count = 5
        return Doc()

    def work(self, doc_id):
        return "Beispielautor (2020)"

    def text_len(self, doc_id):
        return len(self.full)

    def text(self, doc_id, start, end):
        return self.full[start:end]

    def find_quote(self, doc_id, quote):
        if self.found is not None:
            return self.found
        out, at = [], self.full.find(quote)
        while at >= 0:
            out.append(Loc(at, at + len(quote), [at // 100], True))
            at = self.full.find(quote, at + 1)
        return out

    def place(self, doc_id, start, end):
        self.place_calls += 1
        page = start // 100
        rects = [[(start % 100) / 100, 0.5, 0.99, 0.52]] if self.boxes else []
        return {"pages": [{"page_index": page, "rects": rects, "certain": True}],
                "printed": [str(389 + page)], "certain": True}


def test_letters_leave_out_whitespace_and_hyphens_and_fold_like_contract_b():
    text, at = letters("Kör-\npervolumen „ﬁ“ ä")
    assert text == 'Körpervolumen"fi"a'.replace("ö", "o")
    assert at[0] == 0 and at[3] == 5  # "p" after "Kör-\n"
    assert letters("vergrö-\n\nßern")[0] == letters("vergrößern")[0]
    assert letters("Betreff ende")[0] == letters("Betreffende")[0]


def test_find_by_letters_spans_first_to_last_letter():
    marking._letters_cache.clear()
    text = "x" * 150 + "der Betreff ende in einer\n\nvergrö-\n\nßern Lage" + "y" * 10
    lib = FakeLibrary(text)
    (hit,) = find_by_letters(lib, DOC, "Betreffende in einer vergrö-\nßern")
    assert text[hit.text_start:hit.text_end] == "Betreff ende in einer\n\nvergrö-\n\nßern"
    assert find_by_letters(lib, DOC, "Betreffende im") == []
    assert find_by_letters(lib, DOC, " - ") == []  # no letters: nothing to seek


def test_choose_only_on_the_selected_page():
    text = ("a" * 30 + "Rangordnung" + "a" * 59) + ("b" * 20 + "Rangordnung" + "b" * 69) + (
        "c" * 10 + "Rangordnung" + "c" * 30 + "Rangordnung" + "c" * 38)
    lib = FakeLibrary(text)
    found = lib.find_quote(DOC, "Rangordnung")
    assert [f.pages for f in found] == [[0], [1], [2], [2]]
    one = choose_occurrence(lib, DOC, found, 1, None)
    assert one["chosen"].text_start == 120 and one["chosen_by"] == "page" and one["on_page"] == 1
    near = choose_occurrence(lib, DOC, found, 2, (0.52, 0.5))
    assert near["chosen"].text_start == 251 and near["chosen_by"] == "position"
    assert near["on_page"] == 2 and near["locate_reads"] == 2  # only the page's occurrences placed
    first = choose_occurrence(lib, DOC, found, 2, None)
    assert first["chosen"].text_start == 210 and first["chosen_by"] == "first on page"
    none = choose_occurrence(lib, DOC, found, 4, None)
    assert none["chosen"] is None and none["reason"] == "elsewhere"
    assert choose_occurrence(lib, DOC, found, None, None)["reason"] == "ambiguous"
    assert choose_occurrence(lib, DOC, [], 1, None)["reason"] == "absent"


def test_a_sole_occurrence_on_another_page_is_refused():
    lib = FakeLibrary("a" * 250 + "Blutsverwandtschaft" + "a" * 31)
    got = find_selection(lib, DOC, "Blutsverwandtschaft", 0, None)
    assert not got["found"] and got["count"] == 1 and got["on_page"] == 0
    assert "nicht auf der Seite" in got["message"] and "text_start" not in got
    here = find_selection(lib, DOC, "Blutsverwandtschaft", 2, None)
    assert here["found"] and here["chosen_by"] == "only" and here["printed"] == ["391"]


def test_without_word_boxes_the_page_ranges_decide():
    text = "a" * 50 + "Ziel" + "a" * 146
    lib = FakeLibrary(text, boxes=False)
    assert find_selection(lib, DOC, "Ziel", 0, None)["found"]
    assert not find_selection(lib, DOC, "Ziel", 1, None)["found"]


def test_the_quote_is_the_librarys_text_and_the_answer_says_how_it_was_found():
    marking._letters_cache.clear()
    text = "x" * 100 + "Projektleitung nennt hier eine Aufgabe als eine Position, die es erlaubt, dem Lern-\n\nprojekt Ziele zu setzen." + "y" * 50
    lib = FakeLibrary(text)
    exact = find_selection(lib, DOC, "Projektleitung nennt hier eine Aufgabe", 1, None)
    assert exact["match"] == "exact" and exact["exact"] and exact["selection_diff"] is None
    sel = "dem Lern-\nprojekt Ziele"
    got = find_selection(lib, DOC, sel, 1, (0.6, 0.5))
    assert got["found"] and got["match"] == "letters" and not got["exact"]
    assert got["quote"] == text[got["text_start"]:got["text_end"]] == "dem Lern-\n\nprojekt Ziele"
    assert got["cost"]["text_reads"] == 1 and got["cost"]["locate_reads"] == 1
    normalised = FakeLibrary(text, found=[Loc(100, 128, [1], False)])
    assert find_selection(normalised, DOC, "Projektleitung  nennt hier eine Aufgabe", 1, None)["match"] == "normalised"
    absent = find_selection(lib, DOC, "steht nirgends", 1, None)
    assert not absent["found"] and absent["match"] is None and "nie geraten" in absent["message"]


@pytest.mark.parametrize("selection,page,message", [
    ("  ", 0, "empty"), ("x" * (marking.MAX_CHARS + 1), 0, "at most"), ("Ziel", 5, "page must be"),
])
def test_find_selection_refuses(selection, page, message):
    with pytest.raises(ValueError, match=message):
        find_selection(FakeLibrary("Ziel" * 10), DOC, selection, page, None)


def test_werkbank_address():
    assert werkbank_address("http://127.0.0.1:8796/") == "http://127.0.0.1:8796"
    assert werkbank_address("https://werkbank.example/pfad") == "https://werkbank.example/pfad"
    for bad in ("127.0.0.1:8796", "ftp://x", "http://x/?a=1", "http://x/#neu", "http://"):
        with pytest.raises(argparse.ArgumentTypeError):
            werkbank_address(bad)
