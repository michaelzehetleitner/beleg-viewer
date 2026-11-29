"""Agent notes (parsing, checking, names) and the Aussagewerk adapter (door, fixture, refusal)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from beleg_viewer.aussagewerk import (
    AussagewerkSettings,
    DoorRefusal,
    door_command,
    read_command,
    read_statements_of_paper,
    show_statements,
    waiting_status,
)
from beleg_viewer.notes import NoteError, check_beleg, find_note, parse_note, word_diff

DOC = "zot_000000000000900d"


# --- notes ------------------------------------------------------------------------------------

def test_parse_note_json():
    raw = json.dumps({"title": "T", "origin": "O", "boxes": [
        {"text": "a", "belege": [{"doc_id": DOC, "text_start": 1, "text_end": 5, "quote": "x"}]}]})
    note = parse_note(raw, "n")
    assert note["format"] == "json" and note["title"] == "T" and note["origin"] == "O"
    assert note["boxes"][0]["belege"][0]["text_end"] == 5


def test_parse_note_jsonl_ingestion_records_ignore_extra_keys():
    lines = [
        {"text": "erste", "belege": [{"doc_id": DOC, "text_start": 1, "text_end": 2, "quote": "q"}],
         "kind": "definition", "terms": ["x"]},
        {"text": "zweite", "belege": [{"doc_id": DOC, "table": 0, "row": "r", "column": "c",
                                       "value": "1"}]},
    ]
    note = parse_note("\n".join(json.dumps(x) for x in lines) + "\n", "ernte")
    assert note["format"] == "jsonl" and note["title"] == "ernte"
    assert [b["text"] for b in note["boxes"]] == ["erste", "zweite"]
    # the older form, whatever extra keys the record carries (its own "kind" among them)
    assert [b["kind"] for b in note["boxes"]] == ["legacy", "legacy"]
    assert set(note["boxes"][0]) == {"kind", "text", "comment", "belege", "ref", "id"}


def test_parse_note_boxes_by_reference_and_commentary():
    raw = json.dumps({"boxes": [
        {"ref": {"list": "liste", "label": "M23"}, "comment": "  daneben  "},
        {"id": "S-90016"},
        {"comment": "eigener Kommentar", "belege": [{"doc_id": DOC, "text_start": 1, "text_end": 5,
                                                     "quote": "x"}]},
        {"text": "ältere Form", "belege": []}]})
    boxes = parse_note(raw, "n")["boxes"]
    assert [b["kind"] for b in boxes] == ["ref", "statement", "comment", "legacy"]
    assert boxes[0]["ref"] == {"list": "liste", "label": "M23"} and boxes[0]["comment"] == "daneben"
    assert boxes[0]["text"] is None and boxes[0]["belege"] == []
    assert boxes[1]["id"] == "S-90016" and boxes[1]["comment"] is None
    assert boxes[2]["text"] == "eigener Kommentar" and boxes[2]["comment"] is None
    # JSON Lines are always the older form, even with an "id" or "ref" key
    lines = parse_note(json.dumps({"text": "t", "id": "S-1", "belege": []}), "n")
    assert lines["boxes"][0]["kind"] == "legacy"


@pytest.mark.parametrize("box,message", [
    ({"ref": {"list": "l", "label": "M1"}, "text": "kopiert"}, "holds no text"),
    ({"ref": {"list": "l", "label": "M1"}, "belege": []}, "holds no belege"),
    ({"id": "S-1", "text": "kopiert", "belege": []}, "holds no text and no belege"),
    ({"ref": {"list": "l", "label": "M1"}, "id": "S-1"}, "one of them"),
    ({"ref": {"list": "../l", "label": "M1"}}, "not a waiting-list name"),
    ({"ref": {"list": "l", "label": "a b"}}, "not a draft's label"),
    ({"ref": {"list": "l"}}, "ref must be"),
    ({"id": "S 1"}, "not a statement id"),
    ({"comment": "k", "text": "t"}, "text and comment"),
    ({"comment": " "}, "non-empty"),
])
def test_parse_note_refuses_a_copied_sentence_beside_a_reference(box, message):
    with pytest.raises(NoteError, match=message):
        parse_note(json.dumps({"boxes": [box]}), "n")


@pytest.mark.parametrize("raw,message", [
    ("", "empty"),
    ('{"text": "a"}\nnot json', "line 2"),
    ('{"boxes": [{"belege": []}]}', "box 1 has no text"),
    ('{"boxes": [{"text": "a", "belege": {}}]}', "belege must be a list"),
])
def test_parse_note_refuses(raw, message):
    with pytest.raises(NoteError, match=message):
        parse_note(raw, "n")


def test_find_note_stays_inside_the_folder(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    (tmp_path / "b.jsonl").write_text("")
    assert find_note(tmp_path, "a").name == "a.json"
    assert find_note(tmp_path, "b").name == "b.jsonl"
    for bad in ("../a", "a/../../x", ".hidden", "", "a b"):
        with pytest.raises(NoteError):
            find_note(tmp_path, bad)
    with pytest.raises(NoteError, match="no note"):
        find_note(tmp_path, "missing")


def test_word_diff_names_the_differing_words():
    runs = word_diff("dem momentan dringendsten Versuch", "dem momentan stärksten Versuch")
    assert runs == [["=", "dem momentan"], ["-", "dringendsten"], ["+", "stärksten"],
                    ["=", "Versuch"]]
    assert word_diff("a  b", "a b")[-1][0] == "~"  # only the spacing differs: still a mismatch


class FakeLibrary:
    """Just enough of Library for check_beleg."""

    text_of = "Koordination bedeutet in diesem Test"

    def document(self, doc_id):
        from beleg_viewer.library import NotFound
        if doc_id != DOC:
            raise NotFound(doc_id)

    def text(self, doc_id, start, end):
        return self.text_of

    def table_cell(self, doc_id, index, row, column):
        class Cell:
            value, page_index, bbox = "0.42", 3, [1, 2, 3, 4]
        return Cell() if (row, column) == ("Alter", "r") else None


def test_check_beleg_passage_and_cell():
    lib = FakeLibrary()
    good = check_beleg(lib, {"doc_id": DOC, "text_start": 1, "text_end": 9,
                             "quote": FakeLibrary.text_of})
    assert good["matches"] and "diff" not in good
    bad = check_beleg(lib, {"doc_id": DOC, "text_start": 1, "text_end": 9,
                            "quote": "Koordination heißt in diesem Test"})
    assert not bad["matches"] and ["-", "heißt"] in bad["diff"]
    cell = check_beleg(lib, {"doc_id": DOC, "table": 0, "row": "Alter", "column": "r",
                             "value": "0.42"})
    assert cell["kind"] == "cell" and cell["matches"]
    wrong = check_beleg(lib, {"doc_id": DOC, "table": 0, "row": "Alter", "column": "r",
                              "value": "0.24"})
    assert not wrong["matches"] and wrong["diff"]
    absent = check_beleg(lib, {"doc_id": DOC, "table": 0, "row": "x", "column": "y", "value": "1"})
    assert not absent["matches"] and "no cell" in absent["message"]
    elsewhere = check_beleg(lib, {"doc_id": "zot_0000000000000000", "text_start": 1,
                                  "text_end": 2, "quote": "q"})
    assert "not in the library" in elsewhere["message"]


# --- the Aussagewerk adapter ------------------------------------------------------------------

def _door(tmp_path: Path, body: str) -> Path:
    system = tmp_path / "aw" / "system"
    system.mkdir(parents=True)
    door = system / "aussagewerk.py"
    door.write_text(body)
    return door


ANSWER = {"doc_id": DOC, "scope": "discussable", "outside_scope": 1, "statements": [
    {"id": "S-1", "text": "t", "text_lang": "de", "status": "proposed", "kind": "claim",
     "belege_here": [{"position": 0, "text_start": 1, "text_end": 5, "quote": "q",
                      "printed_pages": ["3"], "verified": None}],
     "belege_elsewhere": [{"doc_id": None, "work": "alt", "printed_pages": []}]}]}


def test_door_command_carries_store_and_scope():
    settings = AussagewerkSettings(Path("/x/system/aussagewerk.py"), Path("/s"))
    assert door_command(settings, DOC, True)[1:] == [
        "/x/system/aussagewerk.py", "--store", "/s", "belege", "--doc", DOC, "--all", "--json"]


def test_adapter_reads_the_door(tmp_path):
    door = _door(tmp_path, f"import json,sys\nassert sys.argv[1:4]==['belege','--doc','{DOC}']\n"
                           f"print(json.dumps({ANSWER!r}))\n")
    got = read_statements_of_paper(AussagewerkSettings(door, python=sys.executable), DOC)
    assert got["source"]["kind"] == "door" and got["outside_scope"] == 1
    assert got["statements"][0]["belege_here"][0]["text_end"] == 5


def test_adapter_falls_back_to_a_fixture_when_the_verb_is_missing(tmp_path):
    door = _door(tmp_path, "import sys\nsys.stderr.write(\"aussagewerk: error: argument command: "
                           "invalid choice: 'belege'\")\nsys.exit(2)\n")
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    fixture = {**ANSWER, "scope": "all", "outside_scope": 0,
               "statements": ANSWER["statements"] + [{**ANSWER["statements"][0], "id": "S-2",
                                                      "status": "parked"}]}
    (fixtures / f"{DOC}.json").write_text(json.dumps(fixture))
    settings = AussagewerkSettings(door, fixtures=fixtures, python=sys.executable)
    got = read_statements_of_paper(settings, DOC)
    assert got["source"]["kind"] == "fixture"
    assert [s["id"] for s in got["statements"]] == ["S-1"] and got["outside_scope"] == 1
    everything = read_statements_of_paper(settings, DOC, include_all=True)
    assert [s["id"] for s in everything["statements"]] == ["S-1", "S-2"]


def test_adapter_says_why_it_is_empty(tmp_path):
    missing = read_statements_of_paper(AussagewerkSettings(tmp_path / "none.py"), DOC)
    assert missing["statements"] == [] and missing["source"]["kind"] == "unavailable"
    door = _door(tmp_path, "import sys\nsys.stderr.write('store locked')\nsys.exit(1)\n")
    refused = read_statements_of_paper(AussagewerkSettings(door, python=sys.executable), DOC)
    assert refused["source"]["kind"] == "unavailable" and "store locked" in refused["source"]["message"]
    with pytest.raises(ValueError):
        read_statements_of_paper(AussagewerkSettings(door), "../etc")


# --- the allow-list: read verbs only, never --write -------------------------------------------

SETTINGS = AussagewerkSettings(Path("/x/system/aussagewerk.py"))


@pytest.mark.parametrize("verb,args", [
    (("belege",), ["--doc", DOC, "--json"]),
    (("belege",), ["--doc", DOC, "--all", "--json"]),
    (("statement", "show"), ["S-1", "H2-066", "--full", "--json"]),
    (("waiting", "status"), ["demo-liste", "--json"]),
])
def test_read_command_builds_the_read_verbs(verb, args):
    assert read_command(SETTINGS, verb, args) == ["python3", "/x/system/aussagewerk.py", *verb, *args]


@pytest.mark.parametrize("verb", [
    ("ingest",), ("apply",), ("select",), ("origin",), ("beleg",), ("backup",), ("import-files",),
    ("index",), ("segmentations",), ("ask",), ("derivation",), ("chains",), ("notes",),
    ("statement", "attest"), ("statement", "note"), ("waiting", "submit"), ("waiting", "update"),
    ("waiting", "check"), ("waiting", "list"), ("waiting", "show"), ("statement",), ("waiting",),
])
def test_read_command_refuses_every_other_verb(verb):
    with pytest.raises(DoorRefusal, match="not a read verb"):
        read_command(SETTINGS, verb, ["--json"])


@pytest.mark.parametrize("verb,args,message", [
    (("statement", "show"), ["S-1", "--write"], "--write"),
    (("waiting", "status"), ["l", "--write=yes"], "--write"),
    (("belege",), ["--doc", "--write"], "--write"),
    (("belege",), ["--doc"], "lacks its value"),
    (("statement", "show"), ["S-1", "--depth", "3"], "not allowed"),
    (("waiting", "status"), ["l", "--werkbank-url", "http://x"], "not allowed"),
    (("belege",), ["--doc", "-x"], "a flag where a value belongs"),
    (("statement", "show"), [7], "not a command-line word"),
])
def test_read_command_refuses_writes_and_other_flags(verb, args, message):
    with pytest.raises(DoorRefusal, match=message):
        read_command(SETTINGS, verb, args)


def test_show_statements_and_waiting_status_refuse_bad_names():
    with pytest.raises(DoorRefusal):
        show_statements(SETTINGS, ["S-1", "--write"])
    with pytest.raises(DoorRefusal):
        show_statements(SETTINGS, ["S-1; rm -rf /"])
    for bad in ("../x", "-x", "a b", ""):
        with pytest.raises(DoorRefusal):
            waiting_status(SETTINGS, bad)


def test_show_statements_calls_the_door_once_with_full(tmp_path):
    door = _door(tmp_path, "import json,sys\n"
                           "assert sys.argv[1:] == ['statement','show','S-1','S-2','--full','--json'], sys.argv\n"
                           "print(json.dumps({'roots': sys.argv[3:5], 'depth': 0, 'nodes': [], "
                           "'edges': [], 'warnings': []}))\n")
    got = show_statements(AussagewerkSettings(door, python=sys.executable), ["S-1", "S-2", "S-1"])
    assert got["roots"] == ["S-1", "S-2"] and got["source"]["kind"] == "door"


def test_waiting_status_passes_on_the_doors_missing_answer(tmp_path):
    door = _door(tmp_path, "import json,sys\n"
                           "assert sys.argv[1:] == ['waiting','status','weg','--json'], sys.argv\n"
                           "print(json.dumps({'ok': False, 'state': 'missing', 'drafts': [], "
                           "'problems': ['no list']}))\nsys.exit(1)\n")
    got = waiting_status(AussagewerkSettings(door, python=sys.executable), "weg")
    assert got["state"] == "missing" and got["problems"] == ["no list"]


def test_fixtures_answer_in_the_doors_shape(tmp_path):
    fixtures = Path(__file__).resolve().parent / "fixtures/aussagewerk"
    settings = AussagewerkSettings(tmp_path / "no-door.py", fixtures=fixtures)
    got = show_statements(settings, ["S-90017", "S-99999"])
    assert [n["id"] for n in got["nodes"]] == ["S-90017", "S-99999"]
    assert got["nodes"][1]["available"] is False
    assert got["warnings"] == ["S-99999: no statement with this id in this store"]
    assert waiting_status(settings, "demo-liste.md")["counts"]["entered"] == 1
    assert waiting_status(settings, "weg")["state"] == "missing"
