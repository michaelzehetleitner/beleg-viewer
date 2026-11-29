"""Real HTTP routes against generated, invented PDFs, indexes, and door responses.

The integration cases use no personal data, credentials, existing services, or paid
search. They preserve the read-only walk, host/method/path refusals, quote selection,
PDF Range, reference resolution, and multi-document boundary checks.
"""

from __future__ import annotations

import ast
import dataclasses
import http.client
import json
import shutil
import sys
import threading
from pathlib import Path
from urllib.parse import urlencode

import pytest
from generated_library import (
    COORDINATION,
    DOC,
    LETTER_SELECTION,
    MORE,
    OTHER,
    QUOTE,
    SECOND,
    build_library,
    occurrences,
)

from beleg_viewer import api
from beleg_viewer.aussagewerk import AussagewerkSettings
from beleg_viewer.chain_resolve import chain_payload
from beleg_viewer.library import Library
from beleg_viewer.server import HOST, STATIC, make_server

FIXTURES = Path(__file__).parent / "fixtures"
PACKAGE = Path(__file__).resolve().parents[1] / "src/beleg_viewer"


@pytest.fixture(scope="module")
def environment(tmp_path_factory):
    root = tmp_path_factory.mktemp("invented-viewer")
    index, store, info = build_library(root)
    fixtures = root / "fixtures"
    shutil.copytree(FIXTURES / "aussagewerk", fixtures)
    start, end = info[DOC]["ranges"][QUOTE]
    waiting = json.loads((fixtures / "waiting-status-fassungen-liste.json").read_text())
    waiting["drafts"][0]["record"]["belege"][0].update(
        doc_id=DOC, text_start=start, text_end=end, quote=QUOTE,
        printed_pages=["20"], work="Example (2025)")
    (fixtures / "waiting-status-fassungen-liste.json").write_text(json.dumps(waiting))
    statements = [{"id": f"S-{91000+i}", "text": f"Invented observation {i}.",
                   "text_lang": "en", "status": "proposed", "kind": "claim",
                   "belege_here": [{"position": 0, "text_start": start, "text_end": end,
                                    "quote": QUOTE, "printed_pages": ["20"], "verified": None}],
                   "belege_elsewhere": []} for i in range(20)]
    for d in (DOC, *MORE):
        (fixtures / f"{d}.json").write_text(json.dumps({"doc_id": d, "scope": "discussable",
            "outside_scope": 0, "statements": statements if d == DOC else []}))
    notes, chains = root / "notes", root / "chains"
    notes.mkdir()
    shutil.copytree(FIXTURES / "chains", chains)
    note = {"title": "Invented planning note", "boxes": [
        {"comment": "Planning", "belege": [
            {"doc_id": DOC, "text_start": start, "text_end": end, "quote": QUOTE},
            {"doc_id": OTHER, "text_start": 0, "text_end": len(SECOND), "quote": SECOND}]},
        {"comment": "Planning again", "belege": [
            {"doc_id": DOC, "text_start": start, "text_end": end, "quote": QUOTE}]},
        {"comment": "Intentional mismatch", "belege": []}]}
    cs, ce = info[DOC]["ranges"][COORDINATION]
    note["boxes"][2]["belege"] = [
        {"doc_id": DOC, "text_start": cs, "text_end": ce,
         "quote": COORDINATION.replace("dringendsten", "stärksten")},
        {"doc_id": DOC, "text_start": cs, "text_end": ce, "quote": COORDINATION}]
    (notes / "demo-planning.json").write_text(json.dumps(note))
    ref = {"title": "Invented references", "boxes": [
        {"ref": {"list": "fassungen-liste", "label": "F1"}, "comment": "Comment"},
        {"id": json.loads((fixtures / "statement-show.json").read_text())["roots"][0]},
        {"comment": "Own comment", "belege": [
            {"doc_id": DOC, "text_start": cs, "text_end": ce, "quote": COORDINATION}]}]}
    (notes / "references.json").write_text(json.dumps(ref))
    test_chain = json.loads((chains / "test-belege.json").read_text())
    test_chain["rows"][3]["draft"]["belege"] = [
        {"doc_id": DOC, "text_start": start, "text_end": end, "quote": QUOTE},
        {"doc_id": DOC, "text_start": cs, "text_end": ce,
         "quote": COORDINATION.replace("dringendsten", "stärksten")}]
    (chains / "test-belege.json").write_text(json.dumps(test_chain))
    (chains / "broken.json").write_text('{"title":"partial","rows":[')
    settings = AussagewerkSettings(None, fixtures=fixtures, owner="owner")
    lib = Library(index, store)
    config = api.ViewerConfig(lib, notes, settings, STATIC, chains,
                             werkbank="http://127.0.0.1:8796", name="Kim Example", embeddings="off")
    server = make_server(0, config)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"root": root, "index": index, "store": store, "info": info, "library": lib,
           "fixtures": fixtures, "notes": notes, "chains": chains, "settings": settings,
           "port": server.server_address[1]}
    server.shutdown()
    server.server_close()
    lib._worker.shutdown()


def get(env, path, method="GET", headers=None):
    port = env["port"]
    connection = http.client.HTTPConnection(HOST, port, timeout=15)
    connection.request(method, path, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
    response = connection.getresponse()
    body = response.read()
    connection.close()
    return response, body


def payload(env, path):
    response, body = get(env, path)
    assert response.status == 200, body[:200]
    return json.loads(body)


def find(env, query, doc=DOC, **params):
    return payload(env, f"/api/find_quote/{doc}?{urlencode({'q': query, **params})}")


def fractions(pages):
    for p in pages:
        for x0, y0, x1, y1 in p["rects"]:
            assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1


def test_document(environment):
    d = payload(environment, f"/api/doc/{DOC}")
    assert d["page_count"] == 24 and d["work"] == "Example (2025)"
    assert d["printed"]["0"] == "10" and len(d["frames"]) == 24
    assert d["uncertain_pages"] == []


def test_legal_variant_labels_a_work_by_its_title(environment):
    lib = Library(environment["index"], environment["store"], variant="legal")
    try:
        d = lib.document_payload(DOC)
        assert d["work"] == d["title"] == lib.work(DOC) != "Example (2025)"
    finally:
        lib._worker.shutdown()


def test_locate_and_text_window(environment):
    start, end = environment["info"][DOC]["ranges"][QUOTE]
    d = payload(environment, f"/api/locate/{DOC}?start={start}&end={end}")
    assert d["text"] == QUOTE and d["printed"] == ["20"] and d["certain"]
    assert d["pages"] and sum(len(p["rects"]) for p in d["pages"]) <= 4
    fractions(d["pages"])
    t = payload(environment, f"/api/text/{DOC}?start={start}&end={end}&chars=120")
    assert t["text"] == QUOTE and len(t["before"]) == len(t["after"]) == 120
    assert get(environment, f"/api/text/{DOC}?start=5&end=2")[0].status == 400
    assert get(environment, f"/api/text/{DOC}?start=0&end=99999999")[0].status == 400


def test_search_lexical(environment):
    d = payload(environment, f"/api/search/{DOC}?q=Learningproject&mode=lexical")
    assert d["hits"] and d["cost"]["spend_usd"] == 0
    assert d["hits"][0]["pages"] and d["hits"][0]["terms"]
    fractions(d["hits"][0]["pages"])


def test_note_and_reference_checks(environment):
    n = payload(environment, f"/api/note/demo-planning?doc={DOC}")
    assert n["counts"] == {"belege": 5, "here": 4, "elsewhere": 1, "mismatch": 1, "unchecked": 0}
    bad = [p for p in n["passages"] if not p["matches"]]
    assert len(bad) == 1 and ["-", "stärksten"] in bad[0]["checks"][0]["diff"]
    assert n["boxes"][0]["others"][0]["doc_id"] == OTHER
    assert n["boxes"][0]["others"][0]["printed_pages"]
    refs = payload(environment, f"/api/note/references?doc={DOC}")
    assert [b["kind"] for b in refs["boxes"]] == ["ref", "statement", "comment"]
    assert len(refs["boxes"][0]["draft"]["wordings"]) == 3
    assert refs["counts"]["mismatch"] == 0 and refs["cost"]["waiting_calls"] == 1


def test_aussagewerk(environment):
    d = payload(environment, f"/api/aussagewerk/{DOC}")
    assert len(d["statements"]) == 20 and d["passages"]
    for p in d["passages"]:
        assert p["kind"] in ("passage", "cell")
        fractions(p["pages"])


def test_several_documents_in_one_view(environment):
    page = (STATIC / "index.html").read_bytes()
    for path in (f"/viewer/{DOC}+{MORE[0]}+{MORE[1]}", f"/viewer/{MORE[1]}+{DOC}/"):
        response, body = get(environment, path)
        assert response.status == 200 and body == page
    assert get(environment, f"/viewer/{DOC}+{MORE[0]}", "HEAD")[0].status == 200
    for suffix, status in (("+zot_0000000000000000", 404), ("+zot_nothex", 404),
                           ("+", 404), (f"+{MORE[0]}+{DOC}", 400)):
        assert get(environment, f"/viewer/{DOC}{suffix}")[0].status == status


def test_chain_and_fassungen(environment):
    c = payload(environment, "/api/kette/test-belege")
    assert [r["kind"] for r in c["rows"]] == ["stored", "stored", "waiting", "draft"]
    good, bad = c["rows"][3]["belege"]
    assert good["matches"] and good["printed"] == ["20"] and good["work"] == "Example (2025)"
    assert not bad["matches"] and ["-", "stärksten"] in bad["diff"]
    assert c["cost"]["text_reads"] == 2 and c["cost"]["waiting_calls"] == 1
    c = payload(environment, "/api/kette/test-fassungen")
    assert c["rows"][1]["draft"]["editable"] and c["rows"][1]["belege"][0]["matches"]
    assert c["rows"][2]["kind"] == "stored" and not c["rows"][2]["draft"]["editable"]
    assert c["conclusion"]["draft"]["editable"] and c["cost"]["waiting_calls"] == 1


def test_find_quote_found_once(environment):
    d = find(environment, QUOTE, page=10)
    assert d["found"] and d["count"] == 1 and d["chosen_by"] == "only"
    assert (d["text_start"], d["text_end"]) == environment["info"][DOC]["ranges"][QUOTE]
    assert d["quote"] == QUOTE and d["exact"] and d["printed"] == ["20"]
    fractions(d["pages"])


def test_find_quote_page_and_position(environment):
    for pi in (3, 4):
        d = find(environment, "Sharedmeasurement", page=pi)
        assert d["count"] == 2 and d["chosen_by"] == "page" and d["printed"] == [str(pi + 10)]
    d = find(environment, "Taskorder", page=10, x=0.7, y=0.15)
    assert d["count"] == 6 and d["on_page"] == 3 and d["chosen_by"] == "position"
    assert d["text_start"] in [a for a, _ in occurrences(environment["info"][DOC]["text"], "Taskorder")]
    none = find(environment, "Taskorder", page=0)
    assert not none["found"] and none["count"] == 6 and none["on_page"] == 0
    assert "text_start" not in none


def test_find_quote_not_found_and_letters_fallback(environment):
    absent = find(environment, "This phrase occurs nowhere", page=10)
    assert not absent["found"] and absent["count"] == 0 and "nie geraten" in absent["message"]
    d = find(environment, LETTER_SELECTION, page=11, x=0.2, y=0.2)
    assert d["found"] and d["match"] == "letters" and not d["exact"]
    back = payload(environment, f"/api/text/{DOC}?start={d['text_start']}&end={d['text_end']}&chars=0")
    assert back["text"] == d["quote"]
    assert not find(environment, LETTER_SELECTION, page=3)["found"]


def test_find_quote_in_a_second_document(environment):
    second = MORE[1]
    d = find(environment, SECOND, doc=second, page=1)
    assert d["found"] and d["doc_id"] == second and d["quote"] == SECOND
    assert d["printed"] == ["11"] and [p["page_index"] for p in d["pages"]] == [1]
    assert not find(environment, SECOND, page=1)["found"]


@pytest.mark.parametrize("suffix", ["", "?q=%20%20", f"?q={'x'*4001}",
    "?q=plan&page=24", "?q=plan&page=1&x=2&y=0.5"])
def test_find_quote_refusals(environment, suffix):
    assert get(environment, f"/api/find_quote/{DOC}{suffix}")[0].status == 400


def test_settings(environment):
    assert payload(environment, "/api/settings") == {
        "werkbank": "http://127.0.0.1:8796", "hand_over": "http://127.0.0.1:8796/neu#record=",
        "owner_token": "owner", "name": "Kim Example", "embeddings": "off",
        "modes": ["lexical"], "variant": "research"}


def test_chain_refusals(environment):
    for p in ("/kette/nope", "/api/kette/nope", "/api/kette/..%2Fsecret"):
        assert get(environment, p)[0].status == 404
    response, body = get(environment, "/api/kette/broken")
    assert response.status == 400 and b"not JSON" in body


def test_demo_chain_through_a_generated_door(environment, tmp_path):
    door = tmp_path / "aussagewerk.py"
    show = (environment["fixtures"] / "statement-show.json").read_text()
    door.write_text("import json,sys\nassert sys.argv[1:3] == ['statement','show']\n"
                    "assert '--full' in sys.argv and '--json' in sys.argv\n"
                    f"print({show!r})\n")
    settings = dataclasses.replace(environment["settings"], door=door, fixtures=None,
                                   python=sys.executable)
    shutil.copy(FIXTURES / "chains/demo-measurement-review.json", tmp_path)
    d = chain_payload(environment["library"], settings, tmp_path, "demo-measurement-review")
    assert d["sources"]["statements"]["kind"] == "door"
    assert [r["kind"] for r in d["rows"]] == ["stored", "stored", "stored", "draft"]
    assert all(r["text"] for r in d["rows"]) and d["cost"]["door_calls"] == 1


def test_pdf_with_range(environment):
    size = (environment["store"] / "documents" / DOC / "source.pdf").stat().st_size
    head, _ = get(environment, f"/pdf/{DOC}", "HEAD")
    assert head.status == 200 and int(head.getheader("Content-Length")) == size
    assert head.getheader("Accept-Ranges") == "bytes"
    part, body = get(environment, f"/pdf/{DOC}", headers={"Range": "bytes=0-1023"})
    assert part.status == 206 and body[:5] == b"%PDF-" and len(body) == 1024
    assert part.getheader("Content-Range") == f"bytes 0-1023/{size}"
    tail, body = get(environment, f"/pdf/{DOC}", headers={"Range": "bytes=-100"})
    assert tail.status == 206 and len(body) == 100
    assert get(environment, f"/pdf/{DOC}", headers={"Range": f"bytes={size}-"})[0].status == 416


@pytest.mark.parametrize("path", ["/api/doc/zot_0000000000000000", "/api/doc/..%2F..%2Fetc",
    "/static/../server.py", f"/api/note/..%2Fsecret?doc={DOC}"])
def test_refusals(environment, path):
    assert get(environment, path)[0].status == 404


def test_foreign_host_is_refused(environment):
    assert get(environment, f"/api/doc/{DOC}", headers={"Host": "evil.example:80"})[0].status == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def test_no_method_but_get_and_head(environment, method):
    response, _ = get(environment, f"/api/doc/{DOC}", method)
    assert response.status == 405 and response.getheader("Allow") == "GET, HEAD"


def snapshot(*roots):
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for root in roots
            for p in root.rglob("*") if p.is_file() and not p.name.endswith("-shm")}


def test_nothing_is_written(environment):
    roots = [environment[k] for k in ("store", "index", "notes", "chains", "fixtures")]
    before = snapshot(*roots)
    for d in (DOC, *MORE):
        for path in (f"/viewer/{d}", f"/api/doc/{d}", f"/api/aussagewerk/{d}",
                     f"/api/note/demo-planning?doc={d}", f"/pdf/{d}",
                     f"/api/find_quote/{d}?q=Learningproject&page=1"):
            assert get(environment, path)[0].status == 200
    for path in ("/", "/api/notes", "/api/settings", "/kette/test-belege",
                 "/api/kette/test-belege", "/api/kette/demo-measurement-review",
                 "/api/kette/test-fassungen", "/kette/test-fassungen"):
        assert get(environment, path)[0].status == 200
    for file in STATIC.rglob("*"):
        if file.is_file():
            assert get(environment, f"/static/{file.relative_to(STATIC).as_posix()}")[0].status == 200
    assert snapshot(*roots) == before


def test_the_package_has_no_write_call():
    writers = {"write_text", "write_bytes", "unlink", "rmdir", "mkdir", "rename", "replace",
               "touch", "remove", "rmtree", "symlink_to", "chmod"}
    for path in PACKAGE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in writers, f"{path.name}:{node.lineno}"
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "open":
                modes = [a.value for a in node.args[1:2] if isinstance(a, ast.Constant)]
                modes += [k.value.value for k in node.keywords if k.arg == "mode" and isinstance(k.value, ast.Constant)]
                assert not any(set(str(m)) & set("wax+") for m in modes)
        for line in path.read_text().splitlines():
            if "sqlite3.connect(" in line:
                assert "mode=ro" in line and "uri=True" in line
