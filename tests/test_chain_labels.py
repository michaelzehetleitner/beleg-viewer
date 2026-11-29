"""Chains resolved against the door's answers (invented fixtures) and the labels,
markers and blocks computed from them: one test per rule of the overview column and the blocks."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from beleg_viewer import chain_labels as cl
from beleg_viewer.aussagewerk import AussagewerkSettings
from beleg_viewer.chain_resolve import chain_payload, resolve_rows
from beleg_viewer.chains import parse_chain, wording_hash
from beleg_viewer.library import NotFound

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SHOW = json.loads((FIXTURES / "aussagewerk/statement-show.json").read_text())
WAITING = json.loads((FIXTURES / "aussagewerk/waiting-status-demo-liste.json").read_text())
DOC = "zot_000000000000900d"


def answer(*patches) -> dict:
    """The invented door answer for S-90016, S-90012, S-90017, with patches applied to copies."""
    data = copy.deepcopy(SHOW)
    data["source"] = {"kind": "fixture", "wall_ms": 0}
    for patch in patches:
        patch(data)
    return data


def node(data: dict, statement_id: str) -> dict:
    return next(n for n in data["nodes"] if n["id"] == statement_id)


def resolve(chain: dict, data: dict | None = None, lists: dict | None = None):
    parsed = parse_chain(json.dumps(chain), "t")
    rows = resolve_rows(parsed, data or answer(), lists or {})
    stored = cl.stored_relations(rows)
    claims = cl.claimed_relations(parsed["transitions"], stored)
    cycles = cl.find_cycles(rows, stored, claims)
    view = cl.overview(rows, stored, claims, cycles)
    blocks = cl.blocks(rows, stored, claims, parsed["transitions"], parsed["conclusion"])
    return rows, view, blocks, cycles


def ids(*statement_ids, **extra) -> dict:
    return {"title": "t", "rows": [{"key": f"r{i}", "id": s} for i, s in enumerate(statement_ids, 1)],
            **extra}


def texts(view: dict, key: str) -> list[str]:
    return [label["text"] for label in view[key]["labels"]]


DEMO = json.loads((FIXTURES / "chains/demo-measurement-review.json").read_text())


# --- the overview column --------------------------------------------------------------------

def test_demo_labels_start_unchecked_several_premises_and_open_draft():
    rows, view, _, cycles = resolve(DEMO)
    assert [r["kind"] for r in rows] == ["stored", "stored", "stored", "draft"]
    assert rows[0]["text"] == "Je mehr Messabweichung, desto mehr Kritik."  # from the door
    assert texts(view, "r1") == ["Ausgangspunkt"]
    assert texts(view, "r2") == ["Ausgangspunkt"]  # a second premise: nothing leads to it
    stored = view["r3"]["labels"]
    assert stored == [{"kind": "stored", "type": "derived_from",
                       "text": "1 + 2 → 3 · im Werk verknüpft",
                       "detail": "Aussagen 1 und 2 als Prämissen bei 3"}]
    draft = view["r4"]["labels"][0]
    assert draft["text"] == "3 → 4 · offen"
    assert draft["detail"] == "mögliche Aussage, noch nicht im Aussagewerk"
    assert draft["claim"] == "in der Kette behauptet: 3 als Beleg bei 4"
    assert cycles == []


def test_outside_premises_are_counted_and_listed():
    _, view, _, _ = resolve(DEMO)
    (outside,) = view["r1"]["outside"]
    assert outside["text"] == "4 Prämissen außerhalb der Kette"
    assert [i["id"] for i in outside["items"]] == ["S-90002", "S-90014", "S-90013", "S-90006"]
    assert outside["items"][0]["text"].startswith("Die anderen prüfen den abweichenden Messwert")
    _, view, _, _ = resolve(ids("S-90016", "S-90017"))
    assert texts(view, "r2") == ["1 → 2 · im Werk verknüpft"]
    assert view["r2"]["labels"][0]["detail"] == "Aussage 1 als Prämisse bei 2"
    assert [o["text"] for o in view["r2"]["outside"]] == ["+ 1 weitere Prämisse außerhalb der Kette"]
    assert view["r2"]["outside"][0]["items"][0]["id"] == "S-90012"


def test_relations_come_from_the_links_not_from_row_order():
    _, view, _, _ = resolve(ids("S-90017", "S-90016"))  # the conclusion first
    assert texts(view, "r1") == ["2 → 1 · im Werk verknüpft"]
    assert texts(view, "r2") == ["Ausgangspunkt"]
    _, view, _, _ = resolve(ids("S-90012", "S-90016"))  # neighbours without a stored link
    assert texts(view, "r1") == ["Ausgangspunkt"] and texts(view, "r2") == ["Ausgangspunkt"]


def test_ohne_beleg_marks_a_stored_row_without_belege_or_what_it_rests_on():
    rows, view, _, _ = resolve(DEMO)
    assert [r["ohne_beleg"] for r in rows[:3]] == [False, True, False]
    assert view["r2"]["markers"] == [{"kind": "ohne_beleg", "text": "Im Aussagewerk · ohne Beleg"}]
    assert view["r1"]["markers"] == [] and view["r3"]["markers"] == []  # no status chip


def test_a_claim_between_stored_rows_is_a_possible_transition():
    chain = ids("S-90012", "S-90016", transitions=[{"from": ["r1"], "to": "r2", "type": "supports",
                                                 "note": "n"}])
    _, view, blocks, _ = resolve(chain)
    label = view["r2"]["labels"][0]
    assert label["text"] == "1 → 2 · möglicher Übergang" and label["detail"] == ""
    assert label["note"] == "n"
    assert blocks[0]["goal"]["action"].startswith("Verknüpfung nur vorgeschlagen; kein Eintragsweg")


def test_a_stored_link_covers_a_claim_for_the_same_pair():
    chain = dict(DEMO, transitions=[{"from": ["r1"], "to": "r3", "type": "supports"}])
    _, view, blocks, _ = resolve(chain)
    assert len(view["r3"]["labels"]) == 1
    assert view["r3"]["labels"][0]["covered"] == "Übergang der Kette von 1: im Werk bereits verknüpft"
    assert blocks[0]["goal"]["action"] == "Bereits verknüpft; keine neue Aktion"


def test_a_draft_source_into_a_stored_row():
    chain = dict(DEMO, transitions=[{"from": ["r4"], "to": "r2", "type": "supports"}])
    _, view, blocks, _ = resolve(chain)
    label = view["r2"]["labels"][0]
    assert label["text"] == "4 → 2 · möglicher Übergang"
    assert label["detail"] == "4 noch nicht im Aussagewerk"
    goal = next(b for b in blocks if b["target"] == "r2")["goal"]
    assert goal["action"].startswith("4 zur Aufnahme vorschlagen; Verknüpfung nur vorgeschlagen")
    assert goal["action"].endswith("Beleg oder begründende Aussagen ergänzen")  # S-90012 ohne Beleg


def test_other_stored_link_types_are_named_with_the_doors_phrase():
    def contradicts(data):
        node(data, "S-90012")["links"].append({"link_type": "contradicts", "direction": "outgoing",
                                             "phrase": "widerspricht", "id": "S-90016", "text": "",
                                             "status": "attested", "position": 1, "available": True})
    _, view, blocks, _ = resolve(ids("S-90016", "S-90012"), answer(contradicts))
    assert view["r2"]["labels"] == [{"kind": "lateral", "type": "contradicts",
                                     "text": "2 → 1 · im Werk verknüpft",
                                     "detail": "Aussage 2 widerspricht 1"}]
    assert texts(view, "r1") == ["Ausgangspunkt"]
    assert blocks == []  # no premise, no block


def test_parked_row_is_marked_out_of_the_discussable_set():
    def park(data):
        n = node(data, "S-90012")
        n["status"], n["discussable"] = "parked", False
    rows, view, _, _ = resolve(DEMO, answer(park))
    assert {"kind": "status", "text": "geparkt · außerhalb der besprechbaren Menge"} in view["r2"]["markers"]
    assert cl.bestand(rows[1]) == {"text": "Im Aussagewerk · ohne Beleg · geparkt",
                                   "detail": "außerhalb der besprechbaren Menge"}


def test_unknown_id_is_no_work_entry_never_a_draft():
    rows, view, _, _ = resolve(ids("S-90016", "S-99999"), answer(lambda d: d["nodes"].append({
        "id": "S-99999", "available": False, "text": None, "links": [], "belege": [],
        "metadata": {}})))
    assert rows[1]["kind"] == "missing" and cl.bestand(rows[1])["text"] == "Kein Werk-Eintrag gefunden"
    assert view["r2"]["markers"][0]["text"] == "Kein Werk-Eintrag gefunden · S-99999"
    assert texts(view, "r2") == ["Verbindung nicht geprüft"]  # its links could not be read


def test_cycles_are_found_and_warned_never_followed():
    chain = dict(DEMO, transitions=[{"from": ["r3"], "to": "r1", "type": "derived_from"}])
    _, view, _, cycles = resolve(chain)
    assert cycles == [["r1", "r3"]]
    assert {"kind": "cycle", "text": "Kreis: 1 → 3 → 1"} in view["r1"]["notices"]
    assert {"kind": "cycle", "text": "Kreis: 1 → 3 → 1"} in view["r3"]["notices"]
    assert texts(view, "r1") == ["3 → 1 · möglicher Übergang"]


# --- waiting refs ---------------------------------------------------------------------------

def ref_chain(*labels, transitions=()) -> dict:
    rows = [{"key": "s", "id": "S-90016"}] + [
        {"key": f"w{label}", "ref": {"list": "demo-liste", "label": label}} for label in labels]
    return {"title": "t", "rows": rows, "transitions": list(transitions)}


def test_refs_resolve_by_their_state_in_the_waiting_room():
    chain = ref_chain("01", "02", "03", "04", "05", "99",
                      transitions=[{"from": ["s"], "to": "w01", "type": "derived_from"}])
    rows, view, blocks, _ = resolve(chain, lists={"demo-liste": WAITING})
    kinds = {r["key"]: (r["kind"], r.get("missing")) for r in rows}
    assert kinds == {"s": ("stored", None), "w01": ("waiting", None), "w02": ("waiting", None),
                     "w03": ("stored", None), "w04": ("missing", "ersetzt"),
                     "w05": ("missing", "geschlossen"), "w99": ("missing", "nicht gefunden")}
    assert rows[3]["id"] == "S-90017" and rows[3]["text"] == "Je mehr Messabweichung, desto weniger Akzeptanz."
    assert view["w01"]["labels"][0]["detail"] == "Entwurf im Warteraum · demo-liste · 01"
    assert view["w02"]["markers"] == [{"kind": "waiting", "text": "Entwurf im Warteraum · markiert"}]
    assert view["w04"]["markers"][0]["text"] == "Entwurf ersetzt · demo-liste · 04 → 04b"
    assert view["w05"]["markers"][0]["text"] == "Entwurf geschlossen · demo-liste · 05 (doppelt)"
    assert view["w99"]["markers"][0]["text"] == "nicht gefunden · demo-liste · 99"
    for key in ("w04", "w05", "w99"):
        assert texts(view, key) == ["Verbindung nicht geprüft"]
    assert texts(view, "w02") == ["Ausgangspunkt"]  # a waiting draft nothing leads to
    for key in ("w04", "w05", "w99"):
        shown = json.dumps(view[key], ensure_ascii=False)
        assert "noch nicht im Aussagewerk" not in shown
    assert texts(view, "w03") == ["1 → 4 · im Werk verknüpft"]  # entered: its stored link counts
    goal = next(b for b in blocks if b["target"] == "w01")["goal"]
    assert goal["bestand"] == {"text": "Entwurf im Warteraum", "detail": "demo-liste · 01"}
    assert goal["action"] == "2 liegt im Warteraum; 1 als Prämisse mit 2 verknüpfen"


def test_an_unknown_list_is_not_found():
    missing = {"ok": False, "name": "weg.md", "state": "missing", "drafts": [],
               "problems": ["no waiting or harvested list named 'weg.md'"]}
    rows, view, _, _ = resolve({"title": "t", "rows": [{"key": "a", "ref": {"list": "weg", "label": "1"}}]},
                               lists={"weg": missing})
    assert rows[0]["kind"] == "missing" and view["a"]["markers"][0]["text"] == "nicht gefunden · Liste weg"


# --- wording, spans ---------------------------------------------------------------------------

class FakeLibrary:
    """Enough of Library for the Beleg cards: one paper whose text at 101:249 is known."""

    text_of = "Projektleitung nennt hier eine erfundene Aufgabe."

    def document(self, doc_id):
        if doc_id != DOC:
            raise NotFound(doc_id)

    def work(self, doc_id):
        self.document(doc_id)
        return "Beispielautor (2020)"

    def text(self, doc_id, start, end):
        return self.text_of

    def pages_of_range(self, doc_id, start, end):
        return [10]

    def printed_of(self, doc_id, pages):
        return ["399" for _ in pages]


def payload(tmp_path: Path, chain: dict) -> dict:
    (tmp_path / "c.json").write_text(json.dumps(chain))
    settings = AussagewerkSettings(None, fixtures=FIXTURES / "aussagewerk")
    return chain_payload(FakeLibrary(), settings, tmp_path, "c")


def test_payload_with_fixtures_cards_costs_and_tints(tmp_path):
    chain = dict(DEMO, rows=DEMO["rows"][:3] + [
        {"key": "r4", "draft": {"text": "Projektleitung setzt Ziele.", "text_lang": "de", "belege": [
            {"doc_id": DOC, "text_start": 101, "text_end": 249, "quote": FakeLibrary.text_of},
            {"doc_id": DOC, "text_start": 101, "text_end": 249, "quote": "Projektleitung nennt dort eine erfundene Aufgabe."},
            {"doc_id": "zot_0000000000000000", "text_start": 1, "text_end": 2, "quote": "q"}]}},
        {"key": "r5", "ref": {"list": "demo-liste", "label": "03"}}])
    got = payload(tmp_path, chain)
    assert [r["kind"] for r in got["rows"]] == ["stored", "stored", "stored", "draft", "stored"]
    assert got["rows"][4]["notices"][0] == {"kind": "duplicate", "text": "dieselbe Aussage wie Zeile 3"}
    cards = got["rows"][3]["belege"]
    assert [c["matches"] for c in cards] == [True, False, None]
    assert ["-", "dort"] in cards[1]["diff"] and cards[1]["link"] == f"/viewer/{DOC}#stelle=101:249"
    assert cards[0]["pages"] == [10] and cards[0]["printed"] == ["399"] and cards[0]["work"] == "Beispielautor (2020)"
    assert "nicht im Belegwerk" in cards[2]["message"]
    assert got["counts"] == {"rows": 5, "stored": 4, "draft": 1, "waiting": 0, "missing": 0,
                                  "belege": 3, "mismatch": 1, "unchecked": 1}
    assert got["cost"]["waiting_calls"] == 1 and got["cost"]["door_calls"] == 1
    assert got["cost"]["text_reads"] == 2 and got["sources"]["statements"]["kind"] == "fixture"
    assert got["rows"][2]["segments"] == [["Je mehr ", None], ["Messabweichung", 1],
                                          [", desto weniger ", None], ["Akzeptanz", 0], [".", None]]
    assert got["conclusion"]["segments"][1] == ["Messabweichung", 1]
    assert got["conclusion"]["title"] == "Mögliche Folgerung aus 3 und 4"


def test_a_changed_wording_suppresses_the_spans_and_shows_the_earlier_one(tmp_path):
    chain = dict(DEMO, wording={"r1": wording_hash("Je mehr Messabweichung, desto mehr Tadel."),
                                "r3": wording_hash("Je mehr Messabweichung, desto weniger Akzeptanz.")})
    got = payload(tmp_path, chain)
    r1, r3 = got["rows"][0], got["rows"][2]
    assert r1["segments"] == [["Je mehr Messabweichung, desto mehr Kritik.", None]]
    kinds = [n["kind"] for n in r1["notices"]]
    assert kinds == ["wording", "span"] and "Markierung veraltet" in r1["notices"][1]["text"]
    assert r3["notices"] == [] and any(f == 1 for _, f in r3["segments"])  # hash matches


def test_the_earlier_wording_comes_from_text_original(tmp_path):
    fixtures = tmp_path / "fx"
    fixtures.mkdir()
    data = answer()
    node(data, "S-90012")["metadata"]["text_original"] = "Je mehr Kritik, desto weniger Akzeptanz."
    (fixtures / "statement-show.json").write_text(json.dumps(data))
    (tmp_path / "c.json").write_text(json.dumps(DEMO))
    got = chain_payload(FakeLibrary(), AussagewerkSettings(None, fixtures=fixtures), tmp_path, "c")
    assert got["rows"][1]["earlier_wording"] == "Je mehr Kritik, desto weniger Akzeptanz."
    assert got["rows"][0]["earlier_wording"] is None


def test_a_span_not_in_the_wording_is_reported(tmp_path):
    chain = dict(DEMO, families=[{"name": "Akzeptanz", "spans": {"r2": ["Akzeptanz", "Ablehnung"]}}])
    got = payload(tmp_path, chain)
    assert {"kind": "span", "text": "nicht im Wortlaut: „Ablehnung“ (Akzeptanz)"} in got["rows"][1]["notices"]


def test_without_a_door_nothing_is_called_missing_from_the_store(tmp_path):
    (tmp_path / "c.json").write_text(json.dumps(DEMO))
    got = chain_payload(FakeLibrary(), AussagewerkSettings(tmp_path / "none.py"), tmp_path, "c")
    assert got["warnings"][0].startswith("Aussagewerk nicht erreichbar")
    assert all(r["markers"][0]["text"].startswith("Aussagewerk nicht erreichbar")
               for r in got["rows"][:3])
    assert [r["labels"][0]["text"] for r in got["rows"][:3]] == ["Verbindung nicht geprüft"] * 3


# --- blocks -----------------------------------------------------------------------------------

def test_blocks_of_the_demo():
    _, _, blocks, _ = resolve(DEMO)
    assert [b["target"] for b in blocks] == ["r3", "r4", "conclusion"]
    first = blocks[0]
    assert first["title"] == "Aussage 3" and first["sub"] == "Prämissen 1 und 2 · darunter 3"
    assert [(p["key"], p["bestand"]["text"], p["role"], p["action"]) for p in first["premises"]] == [
        ("r1", "Im Aussagewerk", "—", "—"),
        ("r2", "Im Aussagewerk · ohne Beleg", "—", "Beleg oder begründende Aussagen ergänzen")]
    assert first["goal"] == {"key": "r3", "bestand": {"text": "Im Aussagewerk"}, "role": "—",
                             "chain_role": None, "action": "Bereits verknüpft; keine neue Aktion"}
    assert [p["chain_role"] for p in first["premises"]] == [None, None]  # the page shows only these
    second = blocks[1]
    assert second["title"] == "Vorschlag 4"
    assert second["premises"][0]["role"] == "Prämisse"
    assert second["goal"]["bestand"] == {"text": "Neu vorgeschlagen"}
    assert second["goal"]["role"] == "Zusatzannahme"
    assert second["goal"]["action"] == "4 zur Aufnahme vorschlagen; 3 als stützende Aussage mit 4 verknüpfen"
    assert second["notes"] == [DEMO["transitions"][0]["note"]]
    last = blocks[2]
    assert last["title"] == "Mögliche Folgerung aus 3 und 4"
    assert [p["role"] for p in last["premises"]] == ["Prämisse", "vorgeschlagene Prämisse"]
    assert [p["chain_role"] for p in last["premises"]] == ["Prämisse", "vorgeschlagene Prämisse"]
    assert last["goal"]["role"] == "Möglicher Schluss unter den vorgeschlagenen Annahmen"
    assert last["goal"]["action"] == ("4 und die Folgerung zur Aufnahme vorschlagen; anschließend 3 und 4 "
                                      "als Prämissen mit der Folgerung verknüpfen")
    assert last["open"] == DEMO["conclusion"]["open"]


def test_a_block_lists_several_premises_with_their_own_numbers():
    chain = dict(DEMO, transitions=[{"from": ["r1", "r3"], "to": "r4", "type": "derived_from"}],
                 conclusion=None)
    _, view, blocks, _ = resolve(chain)
    assert texts(view, "r4") == ["1 + 3 → 4 · offen"]
    block = next(b for b in blocks if b["target"] == "r4")
    assert [p["key"] for p in block["premises"]] == ["r1", "r3"]
    assert block["goal"]["role"] == "—"  # no role in the file: never inferred
    assert block["goal"]["action"] == "4 zur Aufnahme vorschlagen; 1 und 3 als Prämissen mit 4 verknüpfen"


@pytest.mark.parametrize("numbers,expected", [([1], "1"), ([1, 2], "1 und 2"), ([1, 2, 3], "1–3"),
                                              ([1, 3, 4], "1, 3 und 4")])
def test_span_of(numbers, expected):
    assert cl.span_of(numbers) == expected


# --- Fassungen (the runtime boundary): refs editable while they wait ----------------

FASSUNGEN = {"list": "fassungen-liste"}


def test_ref_rows_carry_their_fassungen_only_waiting_ones_are_editable(tmp_path):
    chain = {"title": "t", "rows": [
        {"key": "s", "id": "S-90016"},
        {"key": "a", "ref": {**FASSUNGEN, "label": "F1"}},
        {"key": "b", "ref": {**FASSUNGEN, "label": "F3"}},
        {"key": "c", "ref": {**FASSUNGEN, "label": "F5"}},
        {"key": "d", "draft": {"text": "Ein älterer Entwurf.", "text_lang": "de"}}],
        "conclusion": {"ref": {**FASSUNGEN, "label": "F2"}, "from": ["s", "a"]},
        "families": [{"name": "E", "spans": {"conclusion": ["Entwurf"]}}],
        "wording": {"conclusion": wording_hash("Ein zweiter Entwurf, der wartet.")}}
    got = payload(tmp_path, chain)
    rows = {r["key"]: r for r in got["rows"]}
    assert rows["a"]["text"] == "Wer plant, verteilt die erfundenen Lernaufgaben."  # the current Fassung
    assert rows["a"]["draft"]["editable"] and rows["a"]["draft"]["wording"] == 3
    assert [w["wording"] for w in rows["a"]["draft"]["wordings"]] == [1, 2, 3]
    assert rows["b"]["kind"] == "stored" and rows["b"]["id"] == "S-90017"
    assert not rows["b"]["draft"]["editable"] and rows["b"]["draft"]["state_text"] == "eingetragen als S-90017"
    assert rows["c"]["kind"] == "missing" and not rows["c"]["draft"]["editable"]
    assert rows["s"]["draft"] is None and rows["d"]["draft"] is None  # a statement, the older form
    concl = got["conclusion"]
    assert concl["kind"] == "waiting" and concl["draft"]["editable"]
    assert concl["text"] == "Ein zweiter Entwurf, der wartet." and concl["notices"] == []
    assert concl["segments"] == [["Ein zweiter ", None], ["Entwurf", 0], [", der wartet.", None]]
    goal = got["blocks"][-1]["goal"]
    assert goal["bestand"] == {"text": "Entwurf im Warteraum", "detail": "fassungen-liste · F2"}
    assert goal["action"] == ("Folgerung liegt im Warteraum; anschließend 1 und 2 als Prämissen mit "
                              "der Folgerung verknüpfen")
    assert got["cost"]["waiting_calls"] == 1  # rows and conclusion from one list: one read


def test_a_conclusion_that_entered_is_gone_or_is_the_older_form(tmp_path):
    base = {"title": "t", "rows": [{"key": "s", "id": "S-90016"}]}
    got = payload(tmp_path, {**base, "conclusion": {"ref": {**FASSUNGEN, "label": "F3"}, "from": ["s"]}})
    concl = got["conclusion"]
    assert concl["kind"] == "stored" and concl["id"] == "S-90017" and not concl["draft"]["editable"]
    assert concl["text"] == "Je mehr Messabweichung, desto weniger Akzeptanz."
    assert got["blocks"][-1]["goal"]["action"].startswith("Folgerung ist eingetragen (S-90017)")
    gone = payload(tmp_path, {**base, "conclusion": {"ref": {**FASSUNGEN, "label": "F9"},
                                                     "from": ["s"]}})["conclusion"]
    assert gone["kind"] == "missing" and gone["text"] is None
    assert gone["problem"] == "nicht gefunden · fassungen-liste · F9"
    older = payload(tmp_path, {**base, "conclusion": {"text": "Ein Satz der Kette.", "from": ["s"]}})
    assert older["conclusion"]["kind"] == "text" and older["conclusion"]["draft"] is None
    assert older["blocks"][-1]["goal"]["bestand"] == {"text": "Neu vorgeschlagen"}
    assert older["blocks"][-1]["goal"]["action"].startswith("Folgerung zur Aufnahme vorschlagen")


def test_a_new_fassung_makes_the_conclusions_spans_stale(tmp_path):
    chain = {"title": "t", "rows": [{"key": "s", "id": "S-90016"}],
             "conclusion": {"ref": {**FASSUNGEN, "label": "F2"}, "from": ["s"]},
             "families": [{"name": "E", "spans": {"conclusion": ["Entwurf"]}}],
             "wording": {"conclusion": wording_hash("Die Fassung, gegen die die Kette schrieb.")}}
    concl = payload(tmp_path, chain)["conclusion"]
    assert concl["segments"] == [["Ein zweiter Entwurf, der wartet.", None]]
    assert concl["notices"][0]["kind"] == "wording"
