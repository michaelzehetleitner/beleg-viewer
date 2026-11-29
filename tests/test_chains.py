"""The chain format: every refusal names its fault; a chain is shown whole or not at all."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from beleg_viewer.chain_labels import tint
from beleg_viewer.chains import ChainError, find_chain, parse_chain, wording_hash

FIXTURES = Path(__file__).resolve().parent / "fixtures"
H = "sha256:" + "0" * 64


def chain(**over) -> dict:
    base = {"title": "T", "origin": "O",
            "rows": [{"key": "r1", "id": "S-1"}, {"key": "r2", "ref": {"list": "l", "label": "M1"}},
                     {"key": "r3", "draft": {"text": "t", "text_lang": "de"}}]}
    base.update(over)
    return base


def refuse(data, message: str) -> None:
    raw = data if isinstance(data, str) else json.dumps(data)
    with pytest.raises(ChainError, match=message):
        parse_chain(raw, "n")


def test_the_demo_chain_parses_whole():
    got = parse_chain((FIXTURES / "chains/demo-measurement-review.json").read_text(), "demo")
    assert [r["key"] for r in got["rows"]] == ["r1", "r2", "r3", "r4"]
    assert [r["kind"] for r in got["rows"]] == ["id", "id", "id", "draft"]
    assert got["transitions"][0] == {"from": ["r3"], "to": "r4", "type": "supports",
                                     "note": got["transitions"][0]["note"],
                                     "roles": {"r3": "Prämisse", "r4": "Zusatzannahme"}, "index": 1}
    assert [(f["name"], f["color"], f["hex"]) for f in got["families"]] == [
        ("Akzeptanz", 1, "#E69F00"), ("Messabweichung", 2, "#0072B2")]
    assert got["conclusion"]["from"] == ["r3", "r4"] and len(got["conclusion"]["open"]) == 2


def test_defaults_and_colours_in_order_of_first_use():
    data = chain(families=[
        {"name": "a", "spans": {"r1": ["x"]}}, {"name": "b", "color": 1, "spans": {"r3": ["y"]}},
        {"name": "c", "spans": {"conclusion": ["z"]}}])
    del data["title"]
    got = parse_chain(json.dumps(data), "fallback")
    assert got["title"] == "fallback" and got["transitions"] == [] and got["conclusion"] is None
    assert [(f["name"], f["color"]) for f in got["families"]] == [("a", 2), ("b", 1), ("c", 3)]


@pytest.mark.parametrize("data,message", [
    ("", "empty"),
    ("{not json", "not JSON"),
    ("[1]", "JSON object"),
    (chain(extra=1), "unknown fields: extra"),
    (chain(title=""), "title"),
    (chain(title=3), "title"),
    (chain(origin=None), "origin"),
    (chain(rows=[]), "rows must be a non-empty list"),
    ({"title": "T"}, "rows must be a non-empty list"),
    (chain(rows=["S-1"]), "row 1 is not a JSON object"),
    (chain(rows=[{"key": "r1", "id": "S-1", "text": "x"}]), "unknown fields: text"),
    (chain(rows=[{"id": "S-1"}]), "needs a key"),
    (chain(rows=[{"key": "a b", "id": "S-1"}]), "needs a key"),
    (chain(rows=[{"key": "conclusion", "id": "S-1"}]), "needs a key"),
    (chain(rows=[{"key": "r1", "id": "S-1"}, {"key": "r1", "id": "S-2"}]), "used twice"),
    (chain(rows=[{"key": "r1"}]), "exactly one of id, ref, draft"),
    (chain(rows=[{"key": "r1", "id": "S-1", "draft": {"text": "t", "text_lang": "de"}}]), "exactly one"),
    (chain(rows=[{"key": "r1", "id": "--write"}]), "not a statement id"),
    (chain(rows=[{"key": "r1", "id": 5}]), "not a statement id"),
    (chain(rows=[{"key": "r1", "ref": {"list": "l"}}]), "ref must be"),
    (chain(rows=[{"key": "r1", "ref": {"list": "l", "label": "a", "x": 1}}]), "ref must be"),
    (chain(rows=[{"key": "r1", "ref": {"list": "../x", "label": "a"}}]), "not a waiting-list name"),
    (chain(rows=[{"key": "r1", "ref": {"list": "l", "label": ""}}]), "ref label"),
    (chain(rows=[{"key": "r1", "draft": "t"}]), "draft must be an object"),
    (chain(rows=[{"key": "r1", "draft": {"text": "t", "text_lang": "de", "id": 1}}]), "unknown fields: id"),
    (chain(rows=[{"key": "r1", "draft": {"text": " ", "text_lang": "de"}}]), "draft text"),
    (chain(rows=[{"key": "r1", "draft": {"text": "t", "text_lang": "fr"}}]), "text_lang"),
    (chain(rows=[{"key": "r1", "draft": {"text": "t", "text_lang": "de", "belege": {}}}]), "belege must be a list"),
    (chain(rows=[{"key": "r1", "draft": {"text": "t", "text_lang": "de", "belege": ["q"]}}]), "list of objects"),
    (chain(rows=[{"key": "r1", "id": "S-1"}, {"key": "r2", "id": "S-1"}]), "repeats"),
    (chain(rows=[{"key": "a", "ref": {"list": "l", "label": "1"}},
                 {"key": "b", "ref": {"list": "l", "label": "1"}}]), "repeats"),
    (chain(transitions={}), "transitions must be a list"),
    (chain(transitions=["r1"]), "transition 1 is not a JSON object"),
    (chain(transitions=[{"from": ["r1"], "to": "r3", "type": "supports", "why": "x"}]), "unknown fields: why"),
    (chain(transitions=[{"from": [], "to": "r3", "type": "supports"}]), "non-empty list of row keys"),
    (chain(transitions=[{"from": "r1", "to": "r3", "type": "supports"}]), "non-empty list of row keys"),
    (chain(transitions=[{"from": ["rx"], "to": "r3", "type": "supports"}]), "'rx', which is not a row key"),
    (chain(transitions=[{"from": ["r1", "r1"], "to": "r3", "type": "supports"}]), "twice"),
    (chain(transitions=[{"from": ["r1"], "to": "rx", "type": "supports"}]), "to names 'rx'"),
    (chain(transitions=[{"from": ["r1", "r3"], "to": "r3", "type": "supports"}]), "to itself"),
    (chain(transitions=[{"from": ["r1"], "to": "r3", "type": "implies"}]), "type must be one of"),
    (chain(transitions=[{"from": ["r1"], "to": "r3", "type": "supports", "note": ""}]), "note"),
    (chain(transitions=[{"from": ["r1"], "to": "r3", "type": "supports", "roles": ["x"]}]), "roles must be"),
    (chain(transitions=[{"from": ["r1"], "to": "r3", "type": "supports", "roles": {"r2": "P"}}]),
     "not part of this transition"),
    (chain(transitions=[{"from": ["r1"], "to": "r3", "type": "supports", "roles": {"r1": ""}}]), "roles"),
    (chain(families={}), "families must be a list"),
    (chain(families=[{"name": str(i), "spans": {"r1": ["x"]}} for i in range(9)]), "only 8"),
    (chain(families=[{"name": "a", "spans": {"r1": ["x"]}, "hue": "red"}]), "family 1 must be"),
    (chain(families=[{"name": "", "spans": {"r1": ["x"]}}]), "family 1 name"),
    (chain(families=[{"name": "a", "spans": {"r1": ["x"]}}, {"name": "a", "spans": {"r1": ["y"]}}]),
     "used twice"),
    (chain(families=[{"name": "a", "color": 9, "spans": {"r1": ["x"]}}]), "1..8"),
    (chain(families=[{"name": "a", "color": True, "spans": {"r1": ["x"]}}]), "1..8"),
    (chain(families=[{"name": "a", "color": "1", "spans": {"r1": ["x"]}}]), "1..8"),
    (chain(families=[{"name": "a", "color": 2, "spans": {"r1": ["x"]}},
                     {"name": "b", "color": 2, "spans": {"r1": ["y"]}}]), "already 'a'"),
    (chain(families=[{"name": "a", "spans": {}}]), "spans must be"),
    (chain(families=[{"name": "a", "spans": {"rx": ["x"]}}]), "'rx', which is not a row key"),
    (chain(families=[{"name": "a", "spans": {"r1": []}}]), "non-empty strings"),
    (chain(families=[{"name": "a", "spans": {"r1": ["x", " "]}}]), "non-empty strings"),
    (chain(wording=["x"]), "wording must be"),
    (chain(wording={"rx": H}), "'rx', which is not a row key"),
    (chain(wording={"r3": H}), "a draft carries its wording"),
    (chain(wording={"r1": "sha256:abc"}), "64 lowercase hex"),
    (chain(wording={"r1": "md5:" + "0" * 64}), "64 lowercase hex"),
    (chain(conclusion="x"), "conclusion must be"),
    (chain(conclusion={"text": "t", "from": ["r1"], "why": 1}), "conclusion must be"),
    (chain(conclusion={"text": "", "from": ["r1"]}), "conclusion text"),
    (chain(conclusion={"text": "t", "text_lang": "xx", "from": ["r1"]}), "conclusion text_lang"),
    (chain(conclusion={"text": "t", "from": []}), "conclusion from"),
    (chain(conclusion={"text": "t", "from": ["rx"]}), "conclusion from"),
    (chain(conclusion={"text": "t", "from": ["r1"], "open": "x"}), "conclusion open"),
    (chain(conclusion={"text": "t", "from": ["r1"], "open": [""]}), "conclusion open"),
    (chain(conclusion={"text": "t", "from": ["r1"], "roles": {"r2": "P"}}), "not part of"),
    (chain(conclusion={"ref": {"list": "l", "label": "M2"}, "text": "kopiert", "from": ["r1"]}),
     "holds no text"),
    (chain(conclusion={"ref": {"list": "l"}, "from": ["r1"]}), "ref must be"),
    (chain(conclusion={"ref": {"list": "../l", "label": "M2"}, "from": ["r1"]}), "waiting-list name"),
    (chain(conclusion={"ref": {"list": "l.md", "label": "M1"}, "from": ["r1"]}), "repeats the draft of row 'r2'"),
    (chain(wording={"conclusion": H}, conclusion={"text": "t", "from": ["r1"]}), "not a row key"),
])
def test_parse_chain_refuses(data, message):
    refuse(data, message)


def test_a_conclusion_in_the_waiting_room():
    got = parse_chain(json.dumps(chain(conclusion={"ref": {"list": "l", "label": "M2"}, "from": ["r1", "r2"],
                                                   "open": ["offen"]},
                                       wording={"conclusion": H, "r2": H})), "n")
    assert got["conclusion"]["ref"] == {"list": "l", "label": "M2"}
    assert got["conclusion"]["text"] is None and got["wording"]["conclusion"] == H
    older = parse_chain(json.dumps(chain(conclusion={"text": "t", "from": ["r1"]})), "n")["conclusion"]
    assert older["ref"] is None and older["text"] == "t" and older["text_lang"] == "de"


def test_find_chain_stays_inside_the_folder(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    assert find_chain(tmp_path, "a").name == "a.json"
    for bad in ("../a", "a/../../x", ".hidden", "", "a b", "a.json/.."):
        with pytest.raises(ChainError):
            find_chain(tmp_path, bad)
    with pytest.raises(ChainError, match="no chain"):
        find_chain(tmp_path, "missing")


def test_wording_hash_is_of_the_exact_utf8_wording():
    assert wording_hash("Akzeptanz") == wording_hash("Akzeptanz")
    assert wording_hash("Akzeptanz") != wording_hash("Akzeptanz ")
    assert wording_hash("x").startswith("sha256:") and len(wording_hash("x")) == 71


def test_tint_marks_every_occurrence_leftmost_longest_and_reports_the_missing():
    segments, missing = tint("Akzeptanz und Akzeptanzverlust, Akzeptanz.", [(0, "Akzeptanz"), (1, "Akzeptanzverlust"),
                                                               (1, "Ablehnung")])
    assert segments == [["Akzeptanz", 0], [" und ", None], ["Akzeptanzverlust", 1], [", ", None],
                        ["Akzeptanz", 0], [".", None]]
    assert missing == ["Ablehnung"]
    assert "".join(s for s, _ in segments) == "Akzeptanz und Akzeptanzverlust, Akzeptanz."
    assert tint("abc", []) == ([["abc", None]], [])
