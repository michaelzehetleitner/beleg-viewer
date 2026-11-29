"""Note boxes by reference (the runtime boundary): a draft in its current Fassung with
the earlier ones, editable only while it waits; a statement from the store; commentary and the
older form unchanged. The door's answers come from tests/fixtures/aussagewerk (a `waiting
status` in the door's shape of brief version 6, and one from before Fassungen)."""

from __future__ import annotations

from pathlib import Path

from beleg_viewer.aussagewerk import AussagewerkSettings
from beleg_viewer.fassungen import draft_view
from beleg_viewer.notes import resolve_boxes

FIXTURES = Path(__file__).resolve().parent / "fixtures/aussagewerk"


def box(kind, **fields):
    return {"kind": kind, "text": None, "comment": None, "belege": [], "ref": None, "id": None, **fields}


def ref(label, name="fassungen-liste", **fields):
    return box("ref", ref={"list": name, "label": label}, **fields)


def test_boxes_by_reference_are_resolved_now(tmp_path):
    settings = AussagewerkSettings(tmp_path / "no-door.py", fixtures=FIXTURES)
    boxes = [ref("F1", comment="daneben"), ref("F3"), ref("F4"), ref("F5"), ref("F9"),
             ref("F1", name="weg"), box("statement", id="S-90016"), box("statement", id="S-99999"),
             box("comment", text="eigener Kommentar", belege=[{"doc_id": "zot_x"}]),
             box("legacy", text="kopierter Satz")]
    got, cost = resolve_boxes(settings, boxes)
    waiting, entered, replaced, closed, no_label, no_list, stored, unknown, comment, legacy = got

    assert waiting["text"] == "Wer plant, verteilt die erfundenen Lernaufgaben."  # the current Fassung
    assert waiting["draft"]["editable"] and waiting["draft"]["wording"] == 3
    assert [w["wording"] for w in waiting["draft"]["wordings"]] == [1, 2, 3]
    assert waiting["draft"]["state_text"] == "Entwurf im Warteraum · vorgemerkt"
    assert waiting["belege"][0]["text_start"] == 101  # the draft's Belege, from the record
    assert waiting["comment"] == "daneben" and "belege" not in waiting["draft"]

    assert entered["draft"]["state_text"] == "eingetragen als S-90017" and not entered["draft"]["editable"]
    assert entered["statement"]["id"] == "S-90017" and entered["text"].startswith("Je mehr Messabweichung")
    assert replaced["draft"]["state_text"] == "Entwurf ersetzt durch F4b" and not replaced["draft"]["editable"]
    assert closed["draft"]["state_text"] == "Entwurf geschlossen (doppelt)" and not closed["draft"]["editable"]
    assert no_label["text"] is None and no_label["problem"] == "nicht gefunden · fassungen-liste · F9"
    assert no_list["problem"] == "nicht gefunden · weg · F1"

    assert stored["text"] == "Je mehr Messabweichung, desto mehr Kritik."
    assert stored["statement"]["status"] == "attested" and stored["draft"] is None
    assert unknown["text"] is None and unknown["problem"] == "Kein Werk-Eintrag gefunden · S-99999"
    assert comment["text"] == "eigener Kommentar" and comment["belege"] == [{"doc_id": "zot_x"}]
    assert legacy["text"] == "kopierter Satz" and legacy["draft"] is None
    assert cost["waiting_calls"] == 2  # one per list, however many boxes name it


def test_a_door_before_fassungen_shows_the_draft_but_offers_no_change():
    settings = AussagewerkSettings(Path("/none/door.py"), fixtures=FIXTURES)
    (waiting,), _ = resolve_boxes(settings, [ref("01", name="demo-liste")])
    assert waiting["text"] == "Ein Beispielentwurf, der noch wartet."
    assert not waiting["draft"]["editable"] and "keine Fassungen" in waiting["draft"]["state_text"]


def test_no_door_says_why():
    (waiting,), cost = resolve_boxes(None, [ref("F1")])
    assert waiting["text"] is None and "no Aussagewerk door" in waiting["problem"]
    assert cost["waiting_calls"] == 1


def test_a_harvested_list_takes_no_fassung():
    status = {"state": "harvested", "drafts": [{"label": "A", "state": "unreviewed", "text": "t",
                                                "wording": 1, "wordings": [], "record": {}}]}
    view = draft_view(status, "l", "A")
    assert not view["editable"] and view["state_text"].endswith("Liste abgeschlossen")
