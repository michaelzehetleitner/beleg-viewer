"""Coordinate mapping: a word box as Contract A stores it lands where the displayed page shows it.

Each case builds a synthetic PDF page with PyMuPDF, draws a black word-sized block, turns the
page (/Rotate) and/or shifts its crop box, measures the "word" the way belegwerk-pdf2multiview
does (`page.get_text("words")`), maps it with frames.py, and compares the result with the ink
PyMuPDF renders for the displayed page — an independent renderer, not our own arithmetic.
"""

from __future__ import annotations

import numpy as np
import pymupdf
import pytest

from beleg_viewer.frames import (
    RawFrame,
    decide_frame,
    merge_line_bars,
    to_display,
    to_fractions,
)

WORD = pymupdf.Rect(80, 120, 230, 150)  # unrotated page space, top-left origin, in points


def _page(rotate: int, crop: tuple[float, float, float, float] | None):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((WORD.x0, WORD.y1 - 6), "Wortkasten", fontsize=26)
    if crop is not None:
        page.set_cropbox(pymupdf.Rect(*crop))
    page.set_rotation(rotate)
    return doc, page


def _ink_box(page, dpi=72):
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    ink = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width) < 128
    ys, xs = np.nonzero(ink)
    return (xs.min() / pix.width, ys.min() / pix.height, (xs.max() + 1) / pix.width,
            (ys.max() + 1) / pix.height)


def _raw(page, rotate: int) -> RawFrame:
    """The page_frame row pdf2multiview would write for a native page (source == parsed)."""
    media = tuple(page.mediabox)
    crop = tuple(page.cropbox)
    return RawFrame(0, rotate, media, crop, rotate, media, crop)


def _overlap(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [None, (30.0, 45.0, 590.0, 770.0)], ids=["mediabox", "shifted-crop"])
def test_word_box_lands_on_the_displayed_ink(rotate, crop):
    doc, page = _page(rotate, crop)
    words = page.get_text("words")
    assert len(words) == 1
    word = words[0][:4]
    frame = decide_frame(_raw(page, rotate), lambda: None)
    assert frame.certain and frame.space == "unrotated" and frame.rotate == rotate
    placed = to_fractions(word, frame)
    ink = _ink_box(page)
    # The word box is the font's box (ascender to descender); the ink sits inside it.
    assert _overlap(placed, ink) > 0.45, (placed, ink)
    assert placed[0] <= ink[0] + 0.01 and placed[2] >= ink[2] - 0.01
    assert placed[1] <= ink[1] + 0.01 and placed[3] >= ink[3] - 0.01
    # The displayed size is the crop box, turned.
    assert (frame.display_width, frame.display_height) == pytest.approx(
        (page.rect.width, page.rect.height))
    doc.close()


def test_pymupdf_measures_words_unrotated_and_from_the_crop_corner():
    """The premise of frames.py, pinned: /Rotate does not move get_text() boxes, the crop does."""
    boxes = {}
    for rotate in (0, 90):
        for crop in (None, (30.0, 45.0, 590.0, 770.0)):
            doc, page = _page(rotate, crop)
            boxes[rotate, crop] = [round(v) for v in page.get_text("words")[0][:4]]
            doc.close()
    assert boxes[0, None] == boxes[90, None]
    assert boxes[0, (30.0, 45.0, 590.0, 770.0)] == boxes[90, (30.0, 45.0, 590.0, 770.0)]
    shifted = boxes[0, (30.0, 45.0, 590.0, 770.0)]
    assert shifted[0] == boxes[0, None][0] - 30 and shifted[1] == boxes[0, None][1] - 45


def test_turns_by_hand():
    raw = RawFrame(0, 90, (0, 0, 600, 800), None, 90, (0, 0, 600, 800), None)
    frame = decide_frame(raw, lambda: None)
    assert (frame.display_width, frame.display_height) == (800, 600)
    assert to_display((10, 20, 30, 40), frame) == (760, 10, 780, 30)
    frame180 = decide_frame(RawFrame(0, 180, (0, 0, 600, 800), None, 180, (0, 0, 600, 800), None),
                            lambda: None)
    assert to_display((10, 20, 30, 40), frame180) == (570, 760, 590, 780)
    frame270 = decide_frame(RawFrame(0, 270, (0, 0, 600, 800), None, 270, (0, 0, 600, 800), None),
                            lambda: None)
    assert to_display((10, 20, 30, 40), frame270) == (20, 570, 40, 590)
    assert to_fractions((10, 20, 30, 40), frame270) == [0.025, 0.95, 0.05, 0.98333]


def test_crop_box_is_clipped_to_the_media_box():
    raw = RawFrame(0, 0, (0, 0, 600, 800), (-20, -20, 650, 820), 0, (0, 0, 600, 800), None)
    frame = decide_frame(raw, lambda: None)
    assert (frame.width, frame.height) == (600, 800)


def test_ocr_turned_only_the_parsed_copy_is_certain():
    raw = RawFrame(0, 0, (0, 0, 600, 800), None, 90, (0, 0, 600, 800), None)
    frame = decide_frame(raw, lambda: None)
    assert frame.certain and frame.space == "unrotated" and frame.rotate == 0


def test_parsed_page_of_another_size_is_taken_as_displayed_and_flagged():
    # Source /Rotate 270 on a landscape media box; OCR baked the turn into a portrait page.
    raw = RawFrame(0, 270, (0, 0, 842, 595), None, 0, (0, 0, 595, 842), None)
    frame = decide_frame(raw, lambda: (560.0, 800.0))  # the boxes reach below 595: portrait
    assert frame.space == "display" and not frame.certain
    assert "parsed page size differs" in frame.reason
    assert to_display((10, 20, 30, 40), frame) == (10, 20, 30, 40)


def test_extent_decides_between_frames_when_only_one_holds_the_boxes():
    raw = RawFrame(0, 90, (0, 0, 595, 842), None, 0, (0, 0, 595, 842), None)
    reaches_below_landscape = decide_frame(raw, lambda: (560.0, 800.0))
    assert reaches_below_landscape.space == "unrotated" and not reaches_below_landscape.certain
    reaches_right_of_portrait = decide_frame(raw, lambda: (800.0, 560.0))
    assert reaches_right_of_portrait.space == "display"


def test_source_turned_by_180_against_an_unturned_copy_is_taken_as_displayed():
    raw = RawFrame(0, 180, (0, 0, 482, 680), None, 0, (0, 0, 482, 680), None)
    frame = decide_frame(raw, lambda: (400.0, 600.0))
    assert frame.space == "display" and not frame.certain


def test_merge_line_bars_joins_words_of_one_line_only():
    words = [(10, 10, 40, 20), (43, 10, 80, 20), (83, 11, 120, 21), (10, 25, 50, 35),
             (200, 25, 240, 35)]
    assert merge_line_bars(words) == [[10, 10, 120, 21], [10, 25, 50, 35], [200, 25, 240, 35]]
