"""The check is per statement–Beleg pair, the geometry per location (architecture review of
2026-09-26, finding 5): one correct and one miscopied quote at the same offsets, in both orders,
must each keep their own result. Runs without the library (a fake stands in for it)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from beleg_viewer import api
from beleg_viewer.aussagewerk import AussagewerkSettings
from beleg_viewer.library import NotFound
from beleg_viewer.notes import note_payload, pair_check, summary_of

DOC = "zot_000000000000900d"
TEXT = "Koordination im Test beginnt mit dem momentan dringendsten Versuch."
START, END = 100, 100 + len(TEXT)
WRONG = TEXT.replace("dringendsten", "stärksten")


class FakeLibrary:
    """Just enough of Library for api.aussagewerk and note_payload; counts its text reads."""

    def __init__(self):
        self.text_reads = 0
        self.place_calls = 0

    def document(self, doc_id):
        if doc_id != DOC:
            raise NotFound(doc_id)

    def text(self, doc_id, start, end):
        self.text_reads += 1
        assert (start, end) == (START, END)
        return TEXT

    def place(self, doc_id, start, end):
        self.place_calls += 1
        return {"start": start, "end": end, "printed": ["399"], "certain": True,
                "pages": [{"page_index": 10, "rects": [[0.1, 0.2, 0.9, 0.22]], "words": 12,
                           "certain": True}]}

    def printed_of(self, doc_id, page_indexes):
        return ["399" for _ in page_indexes]

    def work(self, doc_id):
        return "Beispielautor (2020)"


def _statement(sid: str, quote: str, position: int) -> dict:
    return {"id": sid, "text": f"Aussage {sid}", "text_lang": "de", "status": "proposed",
            "kind": "claim", "belege_elsewhere": [],
            "belege_here": [{"position": position, "text_start": START, "text_end": END,
                             "quote": quote, "printed_pages": ["399"],
                             "verified": {"exact": quote == TEXT}}]}


def _aussagewerk(tmp_path: Path, statements: list[dict]) -> tuple[dict, FakeLibrary]:
    (tmp_path / f"{DOC}.json").write_text(json.dumps(
        {"doc_id": DOC, "scope": "discussable", "outside_scope": 0, "statements": statements}))
    settings = AussagewerkSettings(tmp_path / "no-door.py", fixtures=tmp_path)
    library = FakeLibrary()
    config = api.ViewerConfig(library, tmp_path, settings, tmp_path)
    return api.aussagewerk(config, DOC, False), library


@pytest.mark.parametrize("order", [("S-1", "S-2"), ("S-2", "S-1")])
def test_two_statements_at_one_place_keep_their_own_check(tmp_path, order):
    quotes = {"S-1": TEXT, "S-2": WRONG}  # S-1 copied correctly, S-2 miscopied
    got, library = _aussagewerk(tmp_path, [_statement(s, quotes[s], i) for i, s in enumerate(order)])
    (passage,) = got["passages"]  # one place: the geometry is shared
    assert passage["statements"] == list(order) and library.place_calls == 1
    assert library.text_reads == 1 and passage["text"] == TEXT
    by = {c["statement"]: c for c in passage["checks"]}
    assert set(by) == {"S-1", "S-2"} and len(passage["checks"]) == 2
    assert by["S-1"]["matches"] is True and by["S-1"]["diff"] is None
    assert by["S-1"]["quote"] == TEXT and by["S-1"]["verified"] == {"exact": True}
    assert by["S-2"]["matches"] is False and by["S-2"]["quote"] == WRONG
    assert ["-", "stärksten"] in by["S-2"]["diff"] and ["+", "dringendsten"] in by["S-2"]["diff"]
    assert by["S-2"]["verified"] == {"exact": False}
    assert passage["matches"] is False  # the highlight's summary: one pair differs
    assert "quote" not in passage  # no claimed quote stands for the place


def test_one_statement_citing_one_place_twice_keeps_both_checks(tmp_path):
    statement = _statement("S-1", TEXT, 0)
    statement["belege_here"].append({**statement["belege_here"][0], "position": 1, "quote": WRONG})
    got, _ = _aussagewerk(tmp_path, [statement])
    (passage,) = got["passages"]
    assert passage["statements"] == ["S-1"] and got["statements"][0]["passages"] == [passage["key"]]
    assert [(c["position"], c["matches"]) for c in passage["checks"]] == [(0, True), (1, False)]


@pytest.mark.parametrize("first_right", [True, False])
def test_two_note_boxes_at_one_place_keep_their_own_check(tmp_path, first_right):
    right = {"text": "richtig", "belege": [{"doc_id": DOC, "text_start": START, "text_end": END,
                                            "quote": TEXT}]}
    wrong = {"text": "falsch", "belege": [{"doc_id": DOC, "text_start": START, "text_end": END,
                                           "quote": WRONG}]}
    boxes = [right, wrong] if first_right else [wrong, right]
    (tmp_path / "zwei.json").write_text(json.dumps({"title": "t", "boxes": boxes}))
    got = note_payload(FakeLibrary(), tmp_path, "zwei", DOC)
    (passage,) = got["passages"]
    by = {c["statement"]: c for c in passage["checks"]}
    good, bad = ("zwei#1", "zwei#2") if first_right else ("zwei#2", "zwei#1")
    assert by[good]["matches"] is True and by[good]["diff"] is None
    assert by[bad]["matches"] is False and ["-", "stärksten"] in by[bad]["diff"]
    assert passage["matches"] is False and got["counts"]["mismatch"] == 1


def test_pair_check_and_summary():
    assert pair_check("S-1", 0, "a b", "a b")["matches"] is True
    assert pair_check("S-1", 0, "a c", "a b")["diff"] == [["=", "a"], ["-", "c"], ["+", "b"]]
    assert pair_check("S-1", 0, "q", None)["matches"] is False  # nothing in the library there
    assert pair_check("S-1", 0, None, "a")["matches"] is False  # no quote claimed
    assert pair_check("S-1", 0, "q", None, checkable=False)["matches"] is None
    assert summary_of([{"matches": True}, {"matches": None}]) is True
    assert summary_of([{"matches": True}, {"matches": False}]) is False
    assert summary_of([{"matches": None}]) is None and summary_of([]) is None
