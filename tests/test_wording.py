"""The domain variants (Contract F §F.5) on the server: the work label and the messages' words.
Research keeps today's wording exactly; legal labels a document by its title, else its doc id,
and names it a "Dokument". Invented data, no library needed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from beleg_viewer.chain_resolve import _stored_row
from beleg_viewer.library import work_label
from beleg_viewer.marking import find_selection
from beleg_viewer.notes import _statement_of
from beleg_viewer.wording import WORDING, say

DOC = "zot_00000000000000a1"
ONE, TWO = [{"lastName": "Beispielautor"}], [{"lastName": "Alpha"}, {"name": "Beta"}]


def test_research_label_is_unchanged():
    assert work_label(ONE, 2020, "Kapitel 14") == "Beispielautor (2020)"
    assert work_label(TWO, 2019, None) == "Alpha & Beta (2019)"
    assert work_label(ONE * 3, 2018, None) == "Beispielautor et al. (2018)"
    assert work_label([], 2021, "Ein Titel") == "Ein Titel (2021)"
    assert work_label([], None, None, doc_id=DOC) == "?"  # research as before, even with an id


@pytest.mark.parametrize("authors,year,title,label", [
    ([], None, "Satzung des Vereins 2024", "Satzung des Vereins 2024"),
    (ONE, 2020, "  Bescheid vom 3. Mai  ", "Bescheid vom 3. Mai"),  # authors and year unused
    ([], None, None, DOC), ([], None, "   ", DOC), (ONE, 2020, "", DOC),
])
def test_legal_label_is_title_else_doc_id_never_a_question_mark(authors, year, title, label):
    assert work_label(authors, year, title, "legal", DOC) == label


def test_both_tables_have_the_same_keys_and_research_is_todays_wording():
    assert set(WORDING["legal"]) == set(WORDING["research"])
    assert say("research", "work_missing", doc_id=DOC) == f"Das Werk {DOC} ist nicht im Belegwerk"
    assert say("legal", "work_missing", doc_id=DOC) == f"Das Dokument {DOC} ist nicht im Belegwerk"
    assert say("unbekannt", "no_entry") == "kein Werk-Eintrag gefunden"  # unknown variant: research


def test_a_statement_the_aussagewerk_does_not_know_in_both_variants():
    row = {"key": "r1", "id": "S-1", "kind": "stored"}
    research = _stored_row(row, {"available": False}, True)
    assert (research["missing"], research["missing_text"]) == (
        "kein Werk-Eintrag gefunden", "Kein Werk-Eintrag gefunden · S-1")
    assert _stored_row(row, {"available": False}, True, "legal")["missing_text"] == (
        "Kein Eintrag im Aussagewerk gefunden · S-1")
    assert _stored_row(row, None, False, "legal")["missing_text"] == "Aussagewerk nicht erreichbar · S-1"
    assert _statement_of({"available": False}, True, "S-2")[1] == "Kein Werk-Eintrag gefunden · S-2"
    assert _statement_of({"available": False}, True, "S-2", "legal")[1] == (
        "Kein Eintrag im Aussagewerk gefunden · S-2")


class Library:
    """A document whose text never holds the selection."""

    def document(self, doc_id):
        return SimpleNamespace(page_count=3)

    def find_quote(self, doc_id, quote):
        return []

    def text_len(self, doc_id):
        return 7

    def text(self, doc_id, start, end):
        return "abcdefg"[start:end]

    def work(self, doc_id):
        return "Satzung"


def test_a_selection_not_found_names_the_text_it_was_sought_in():
    research = find_selection(Library(), DOC, "steht nirgends", 1, None)["message"]
    legal = find_selection(Library(), DOC, "steht nirgends", 1, None, "legal")["message"]
    assert research.startswith("Die Auswahl steht so nicht im Text der Bibliothek, auch nicht")
    assert legal.startswith("Die Auswahl steht so nicht im Text des Dokuments, auch nicht")
    assert research.replace("der Bibliothek", "des Dokuments") == legal
