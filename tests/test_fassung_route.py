"""POST /api/fassung and the adapter's one write verb (the runtime boundaryrule "Read-only").

A stand-in door (a script in a temporary folder) records every call — its argv and the request
on stdin — and answers as `waiting reword` does, keeping the draft's Fassung number in its own
file. The route must call only `waiting reword - --write --json`, always `by: <owner token>` (the
profile's person.owner_token: the legacy `mz` role here and an invented role in its own test), only
for a draft the note or chain names by ref, and write nothing in the viewer's folders. Needs no
library: the route reads only the note or chain file.
"""

from __future__ import annotations

import http.client
import json
import sys
import threading
from pathlib import Path

import pytest

from beleg_viewer import api
from beleg_viewer.aussagewerk import (
    AussagewerkSettings,
    DoorRefusal,
    check_reword,
    read_command,
    reword,
    write_command,
)
from beleg_viewer.server import HOST, STATIC, make_server

FAKE_DOOR = r'''
import json, sys
from pathlib import Path
here = Path(__file__).parent
request = json.loads(sys.stdin.read())
with (here / "calls.jsonl").open("a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "request": request}) + "\n")
state = here / "wording.json"
current = json.loads(state.read_text()) if state.exists() else {"wording": 1, "text": "Erste Fassung."}
answer = {"ok": False, "name": request["name"] + ".md", "label": request["label"], "problems": [],
          "warnings": [], "current": current, "wording": None, "written": False}
if request["label"] == "ZU":
    answer.update(state="refused", problems=["ZU is closed"])
elif request["based_on"] != current["wording"]:
    answer.update(state="conflict", problems=["a newer Fassung"])
elif request["text"] == current["text"]:
    answer.update(ok=True, state="unchanged")
else:
    new = {"wording": current["wording"] + 1, "text": request["text"], "text_lang": "de",
           "by": request["by"], "where": request["where"],
           "where_detail": request.get("where_detail"), "at": "2026-09-30T12:00:00Z"}
    state.write_text(json.dumps(new))
    answer.update(ok=True, state="written", written=True, previous=current, current=new, wording=new)
print(json.dumps(answer))
sys.exit(0 if answer["ok"] else 1)
'''

NOTE = {"title": "Notiz mit Verweisen", "boxes": [
    {"ref": {"list": "pilot-liste", "label": "P1"}, "comment": "Kommentar des Agenten"},
    {"id": "S-1"},
    {"comment": "eigener Text", "belege": []}]}
OLD_NOTE = {"title": "ältere Form", "boxes": [{"text": "kopierter Satz", "belege": []}]}
CHAIN = {"title": "Kette", "rows": [{"key": "a", "id": "S-1"},
                                    {"key": "b", "ref": {"list": "pilot-liste.md", "label": "P2"}}],
         "conclusion": {"ref": {"list": "pilot-liste", "label": "P3"}, "from": ["a", "b"]}}


def _snapshot(*roots: Path) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns)
            for root in roots for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture(params=["mz"])
def viewer(tmp_path, request):
    door_dir = tmp_path / "door" / "system"
    door_dir.mkdir(parents=True)
    door = door_dir / "aussagewerk.py"
    door.write_text(FAKE_DOOR)
    notes, chains = tmp_path / "notes", tmp_path / "chains"
    notes.mkdir()
    chains.mkdir()
    (notes / "verweise.json").write_text(json.dumps(NOTE))
    (notes / "alt.json").write_text(json.dumps(OLD_NOTE))
    (chains / "kette.json").write_text(json.dumps(CHAIN))
    settings = AussagewerkSettings(door, tmp_path / "store", python=sys.executable,
                                   owner=request.param)
    config = api.ViewerConfig(None, notes, settings, STATIC, chains)
    httpd = make_server(0, config)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd, door_dir, notes, chains
    httpd.shutdown()
    httpd.server_close()


def _post(port: int, body, *, path="/api/fassung", headers=None, raw: bytes | None = None):
    data = raw if raw is not None else json.dumps(body).encode("utf-8")
    sent = {"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}",
            "Sec-Fetch-Site": "same-origin", "X-Beleg-Viewer": "1",
            "Content-Type": "application/json", **(headers or {})}
    sent = {k: v for k, v in sent.items() if v is not None}
    connection = http.client.HTTPConnection(HOST, port, timeout=30)
    connection.request("POST", path, body=data, headers=sent)
    response = connection.getresponse()
    payload = response.read()
    connection.close()
    try:
        return response.status, json.loads(payload)
    except json.JSONDecodeError:
        return response.status, payload


def _calls(door_dir: Path) -> list[dict]:
    log = door_dir / "calls.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


NOTE_BODY = {"list": "pilot-liste", "label": "P1", "based_on": 1, "text": "Zweite Fassung.",
             "text_lang": "de", "where": "viewer", "note": "verweise"}


def test_a_fassung_goes_to_the_one_write_verb_and_nothing_is_written_here(viewer, tmp_path):
    httpd, door_dir, notes, chains = viewer
    port = httpd.server_address[1]
    before = _snapshot(notes, chains, STATIC)
    status, answer = _post(port, NOTE_BODY)
    assert status == 200 and answer["state"] == "written" and answer["current"]["wording"] == 2
    assert answer["previous"]["text"] == "Erste Fassung."
    assert answer["source"]["kind"] == "door" and answer["source"]["wall_ms"] >= 0
    (call,) = _calls(door_dir)
    assert call["argv"] == ["--store", str(tmp_path / "store"), "waiting", "reword", "-", "--write", "--json"]
    assert call["request"] == {"name": "pilot-liste", "label": "P1", "based_on": 1,
                               "text": "Zweite Fassung.", "text_lang": "de", "by": "mz",
                               "where": "viewer", "where_detail": "Notiz verweise"}
    # A second tab, still on Fassung 1: refused, the newer Fassung handed back, nothing written.
    status, answer = _post(port, {**NOTE_BODY, "text": "Andere Fassung."})
    assert status == 409 and answer["state"] == "conflict"
    assert answer["current"]["text"] == "Zweite Fassung."
    status, answer = _post(port, {**NOTE_BODY, "based_on": 2})
    assert status == 200 and answer["state"] == "unchanged"
    assert _snapshot(notes, chains, STATIC) == before  # the viewer's own folders: untouched
    assert all(c["argv"][2:] == ["waiting", "reword", "-", "--write", "--json"] for c in _calls(door_dir))


def test_a_chain_row_and_its_conclusion(viewer):
    httpd, door_dir, *_ = viewer
    port = httpd.server_address[1]
    body = {"list": "pilot-liste", "label": "P2", "based_on": 1, "text": "Satz der Zeile.",
            "where": "forschungsbank", "chain": "kette"}
    assert _post(port, body)[0] == 200
    assert _post(port, {**body, "label": "P3", "based_on": 2, "text": "Schluss."})[0] == 200
    requests = [c["request"] for c in _calls(door_dir)]
    assert [r["where_detail"] for r in requests] == ["Kette kette", "Kette kette"]
    assert {r["where"] for r in requests} == {"forschungsbank"} and "text_lang" not in requests[0]


def test_the_door_refusing_a_closed_draft_is_passed_on(viewer):
    httpd, *_ = viewer
    (Path(viewer[2]) / "zu.json").write_text(json.dumps(
        {"boxes": [{"ref": {"list": "pilot-liste", "label": "ZU"}}]}))
    status, answer = _post(httpd.server_address[1], {**NOTE_BODY, "label": "ZU", "note": "zu"})
    assert status == 409 and answer["state"] == "refused"


@pytest.mark.parametrize("change,status", [
    ({"headers": {"Origin": None}}, 403),
    ({"headers": {"Origin": "http://evil.example"}}, 403),
    ({"headers": {"Sec-Fetch-Site": "cross-site"}}, 403),
    ({"headers": {"X-Beleg-Viewer": None}}, 403),
    ({"headers": {"Host": "evil.example"}}, 403),
    ({"headers": {"Content-Type": "text/plain"}}, 415),
    ({"raw": b"not json"}, 400),
    ({"raw": b"x" * (16 * 1024 + 1)}, 413),
    ({"body": {**NOTE_BODY, "by": "agent"}}, 400),  # the page never says who: the owner token
    ({"body": {**NOTE_BODY, "label": "P9"}}, 400),  # the note names no such draft
    ({"body": {**NOTE_BODY, "note": "alt"}}, 400),  # the older form names no draft
    ({"body": {**NOTE_BODY, "note": "fehlt"}}, 400),
    ({"body": {**NOTE_BODY, "where": "forschungsbank"}}, 400),  # a chain row needs a chain
    ({"body": {**NOTE_BODY, "where": "werkbank"}}, 400),
    ({"body": {**NOTE_BODY, "based_on": 0}}, 400),
    ({"body": {**NOTE_BODY, "text": "   "}}, 400),
    ({"body": {**NOTE_BODY, "text_lang": "fr"}}, 400),
    ({"body": {"list": "pilot-liste", "label": "P2", "based_on": 1, "text": "x",
               "where": "forschungsbank", "chain": "fehlt"}}, 400),
    ({"path": "/api/doc/zot_0000000000000000"}, 405),
    ({"path": "/api/fassung/x"}, 405),
])
def test_refusals_never_reach_the_door(viewer, change, status):
    httpd, door_dir, *_ = viewer
    got, answer = _post(httpd.server_address[1], change.get("body", NOTE_BODY),
                        path=change.get("path", "/api/fassung"), headers=change.get("headers"),
                        raw=change.get("raw"))
    assert got == status, (got, answer)
    assert _calls(door_dir) == []


def test_with_fixtures_no_fassung_is_written(tmp_path):
    settings = AussagewerkSettings(tmp_path / "door.py", fixtures=tmp_path, owner="mz")
    got = reword(settings, {"name": "l", "label": "P1", "based_on": 1, "text": "x", "by": "mz",
                            "where": "viewer"})
    assert got["state"] == "unavailable" and "fixtures" in got["problems"][0]


# --- the allow-list: one write verb, exactly its flags ----------------------------------------

SETTINGS = AussagewerkSettings(Path("/x/system/aussagewerk.py"), Path("/s"))


def test_write_command_is_exactly_the_one_write_verb():
    assert write_command(SETTINGS, ("waiting", "reword"), ["-", "--write", "--json"]) == [
        "python3", "/x/system/aussagewerk.py", "--store", "/s", "waiting", "reword", "-", "--write", "--json"]


@pytest.mark.parametrize("verb,args", [
    (("waiting", "submit"), ["-", "--write", "--json"]),
    (("waiting", "update"), ["-", "--write", "--json"]),
    (("ingest",), ["-", "--write", "--json"]),
    (("statement", "attest"), ["-", "--write", "--json"]),
    (("waiting", "reword"), ["-", "--json"]),
    (("waiting", "reword"), ["request.json", "--write", "--json"]),
    (("waiting", "reword"), ["-", "--write", "--json", "--werkbank-url", "http://x"]),
    (("waiting", "reword"), ["-", "--json", "--write"]),
])
def test_write_command_refuses_everything_else(verb, args):
    with pytest.raises(DoorRefusal):
        write_command(SETTINGS, verb, args)


def test_read_command_still_refuses_the_write_verb_and_any_write():
    with pytest.raises(DoorRefusal, match="not a read verb"):
        read_command(SETTINGS, ("waiting", "reword"), ["-", "--json"])
    with pytest.raises(DoorRefusal, match="--write"):
        read_command(SETTINGS, ("waiting", "status"), ["l", "--write"])


GOOD = {"name": "l", "label": "P1", "based_on": 1, "text": "Ein Satz.", "by": "mz", "where": "viewer"}


@pytest.mark.parametrize("change", [
    {"by": "agent"}, {"where": "thread"}, {"where": "werkbank"}, {"based_on": True},
    {"based_on": "1"}, {"name": "../x"}, {"label": "a b"}, {"text": ""}, {"text": "x" * 4001},
    {"text_lang": "fr"}, {"where_detail": "x" * 301}, {"extra": 1},
])
def test_check_reword_refuses_what_the_viewer_never_sends(change):
    with pytest.raises(DoorRefusal):
        check_reword({**GOOD, **change}, "mz")
    assert check_reword(GOOD, "mz") == GOOD


@pytest.mark.parametrize("viewer", ["kim"], indirect=True)
def test_another_owner_token_is_the_by_of_the_fassung(viewer):
    """An invented profile's person.owner_token goes to the door as `by`; the page still never
    names who wrote."""
    httpd, door_dir, *_ = viewer
    port = httpd.server_address[1]
    status, answer = _post(port, NOTE_BODY)
    assert status == 200 and answer["current"]["by"] == "kim"
    assert [c["request"]["by"] for c in _calls(door_dir)] == ["kim"]
    assert _post(port, {**NOTE_BODY, "by": "kim"})[0] == 400  # not a key the page sends
    with pytest.raises(DoorRefusal, match="by must be kim"):
        check_reword(GOOD, "kim")
    assert check_reword({**GOOD, "by": "kim"}, "kim")["by"] == "kim"
