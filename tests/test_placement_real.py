"""Placement on generated invented library pages: turned pages (/Rotate 90 and 270) and shifted crop boxes.

For each page a word is taken from source.pdf with PyMuPDF and placed on the DISPLAYED page by
PyMuPDF's own transform (`page.rotation_matrix`) — independent of frames.py. The same word is
then searched through the viewer's scoped search (Contract B search + locate, the endpoint's
code path), and the rectangle the viewer would draw must cover PyMuPDF's box.
"""

from __future__ import annotations

import re

import pymupdf
import pytest
from generated_library import DOC, build_library

from beleg_viewer.library import Library

# The documents are generated in the test's private temporary folder. Every word is invented.
CASES = [(90, None), (90, (30.0, 45.0, 590.0, 770.0)),
         (270, None), (270, (30.0, 45.0, 590.0, 770.0)),
         (0, None), (0, (30.0, 45.0, 590.0, 770.0)),
         (180, None), (180, (30.0, 45.0, 590.0, 770.0))]


@pytest.fixture(params=CASES, ids=lambda x: f"rotation-{x[0]}-crop-{x[1] is not None}")
def library(tmp_path, request):
    index, store, _ = build_library(tmp_path, geometry=(*request.param, None))
    lib = Library(index, store)
    yield lib, store
    lib._worker.shutdown()


def _words_on_display(page: pymupdf.Page) -> dict[str, list[pymupdf.Rect]]:
    """Every word of the page by its lower-cased letters, boxed on the DISPLAYED page."""
    boxes: dict[str, list[pymupdf.Rect]] = {}
    for w in page.get_text("words"):
        core = re.sub(r"[^\wÄÖÜäöüß]", "", w[4]).lower()
        if core:
            boxes.setdefault(core, []).append(pymupdf.Rect(w[:4]) * page.rotation_matrix)
    return boxes


def _cover(outer, inner) -> float:
    """Share of `inner` inside `outer` (both x0, y0, x1, y1)."""
    ix = max(0.0, min(outer[2], inner[2]) - max(outer[0], inner[0]))
    iy = max(0.0, min(outer[3], inner[3]) - max(outer[1], inner[1]))
    return ix * iy / ((inner[2] - inner[0]) * (inner[3] - inner[1]))


def test_a_searched_word_lands_on_the_word(library):
    library, store = library
    doc_id, page_index = DOC, 1
    pdf_path = store / "documents" / doc_id / "source.pdf"
    frame = library.frames(doc_id)[page_index]
    assert frame.certain, frame.reason
    with pymupdf.open(pdf_path) as pdf:
        page = pdf[page_index]
        width, height = page.rect.width, page.rect.height
        assert (round(frame.display_width), round(frame.display_height)) == (round(width), round(height))
        words = _words_on_display(page)
    candidates = [w for w, boxes in words.items() if len(w) >= 8 and w.isalpha()]
    checked = 0
    for word in candidates[:15]:
        result = library.search(doc_id, word, mode="lexical", limit=20)
        rects = [r for h in result["hits"] for t in h["terms"] if t["page_index"] == page_index
                 for r in t["rects"]]
        if not rects:
            continue  # the index cut the word differently (hyphenation, ligature): try another
        expected = [(b.x0 / width, b.y0 / height, b.x1 / width, b.y1 / height) for b in words[word]]
        for rect in rects:  # every rectangle drawn for the word sits on one of its boxes
            assert max(_cover(rect, e) for e in expected) > 0.6, (word, rect, expected)
        checked += 1
        if checked == 3:
            break
    assert checked, f"no candidate word of page {page_index} was found by the search"
    print(f"{doc_id} p{page_index} /Rotate {frame.rotate}: {checked} words placed")


def test_ocr_pages_whose_frame_was_rewritten_are_flagged(tmp_path):
    index, store, _ = build_library(tmp_path, geometry=(180, None, 0))
    library = Library(index, store)
    try:
        frame = library.frames(DOC)[1]
        assert frame.space == "display" and not frame.certain
        assert 1 in library.document_payload(DOC)["uncertain_pages"]
    finally:
        library._worker.shutdown()
