"""The viewer's address: one document, or several in one scroll (`/viewer/<doc_id>+<doc_id>+…`).

Pure: the route table and `parse_viewer_docs`, no library needed. That every named paper is in
the index, and what the server answers, is tested against the generated invented library in test_server.py.
"""

from __future__ import annotations

from http import HTTPStatus

import pytest

from beleg_viewer.server import MAX_DOCS, ROUTES, Refusal, parse_viewer_docs

A = "zot_0000000000009007"  # Beispielautor (2020), Kapitel 19
B = "zot_0000000000009009"  # Kapitel 20
C = "zot_0000000000009001"  # Kapitel 22


def _route(path: str):
    for pattern, name in ROUTES:
        match = pattern.match(path)
        if match:
            return name, match
    return None, None


def _docs(path: str) -> list[str]:
    name, match = _route(path)
    assert name == "viewer", path
    return parse_viewer_docs(match.group(1))


def test_one_id_is_the_single_view():
    assert _docs(f"/viewer/{A}") == [A]
    assert _docs(f"/viewer/{A}/") == [A]


def test_several_ids_keep_their_order():
    assert _docs(f"/viewer/{A}+{B}+{C}") == [A, B, C]
    assert _docs(f"/viewer/{C}+{A}+{B}") == [C, A, B]
    assert _docs(f"/viewer/{B}+{A}") == [B, A]


@pytest.mark.parametrize("segment", [
    f"{A}+zot_000000000000900z",  # not hex
    f"{A}+zot_000000000000900",  # one digit short
    f"{A}+{B.upper()}",
    f"{A}+",  # an empty part
    f"+{A}",
    f"{A} {B}",
    f"{A},{B}",
    "server.py",
])
def test_a_bad_id_in_the_list_is_refused(segment):
    with pytest.raises(Refusal) as refused:
        parse_viewer_docs(segment)
    assert refused.value.status == HTTPStatus.NOT_FOUND
    assert "not a Belegwerk document id" in refused.value.message


def test_an_id_named_twice_or_too_many_are_refused():
    with pytest.raises(Refusal) as twice:
        parse_viewer_docs(f"{A}+{B}+{A}")
    assert twice.value.status == HTTPStatus.BAD_REQUEST
    many = "+".join(f"zot_{i:016x}" for i in range(MAX_DOCS + 1))
    with pytest.raises(Refusal) as too_many:
        parse_viewer_docs(many)
    assert too_many.value.status == HTTPStatus.BAD_REQUEST
    assert len(parse_viewer_docs("+".join(f"zot_{i:016x}" for i in range(MAX_DOCS)))) == MAX_DOCS


def test_the_other_routes_are_untouched():
    assert _route(f"/viewer/{A}/pdf")[0] is None  # one path segment only
    assert _route(f"/api/doc/{A}")[0] == "doc"
    assert _route(f"/api/doc/{A}+{B}")[0] is None  # the JSON endpoints stay per document
    assert _route(f"/api/find_quote/{A}")[0] == "find_quote"  # marking asks per document too
    assert _route(f"/api/find_quote/{A}+{B}")[0] is None
    assert _route("/api/settings")[0] == "settings"
    assert _route(f"/pdf/{A}")[0] == "pdf"
    assert _route("/kette/demo")[0] == "kette"
