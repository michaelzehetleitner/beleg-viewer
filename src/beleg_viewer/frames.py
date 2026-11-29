"""Map parsed PDF word boxes onto the displayed source page.

PyMuPDF measures word boxes in the unrotated crop-box frame. The viewer displays
the source crop box with its rotation. Native pages use the corresponding exact
transform; rewritten OCR frames use token extents to choose the coordinate space
and remain explicitly uncertain. Contract-A page_frame rows are read-only.
Printed pagination is independent of geometry."""

from __future__ import annotations

import sqlite3
import struct
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

Rect = Sequence[float]

SLACK_PT = 2.0  # a word box may overhang the page edge by this much and still "fit" a frame
SAME_SIZE_PT = 1.0


@dataclass(frozen=True)
class RawFrame:
    """One `page_frame` row: the source page's and the parsed page's /Rotate and boxes."""

    page_index: int
    source_rotate: int
    source_media: tuple[float, float, float, float] | None
    source_crop: tuple[float, float, float, float] | None
    parsed_rotate: int
    parsed_media: tuple[float, float, float, float] | None
    parsed_crop: tuple[float, float, float, float] | None


@dataclass(frozen=True)
class PageFrame:
    """How the rectangles of one page reach the displayed source page."""

    page_index: int
    rotate: int  # the source page's /Rotate, clockwise, one of 0, 90, 180, 270
    width: float  # the source crop box, unrotated, in points
    height: float
    space: str  # "unrotated": boxes in the unrotated crop frame; "display": boxes as displayed
    certain: bool
    reason: str

    @property
    def display_width(self) -> float:
        return self.height if self.rotate % 180 else self.width

    @property
    def display_height(self) -> float:
        return self.width if self.rotate % 180 else self.height

    def as_json(self) -> dict:
        return {
            "page_index": self.page_index,
            "rotate": self.rotate,
            "width": round(self.display_width, 3),
            "height": round(self.display_height, 3),
            "certain": self.certain,
            "reason": self.reason,
        }


def _box(blob: object) -> tuple[float, float, float, float] | None:
    if not isinstance(blob, bytes) or len(blob) != 32:
        return None
    x0, y0, x1, y1 = struct.unpack("<4d", blob)
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _turn(value: object) -> int:
    try:
        return int(value or 0) % 360
    except (TypeError, ValueError):
        return 0


def read_raw_frames(paper_sqlite: Path) -> dict[int, RawFrame]:
    """Every page_frame row of one paper, read-only (Contract A §A.2.1); {} when unreadable."""
    if not paper_sqlite.is_file():
        return {}
    try:
        connection = sqlite3.connect(f"file:{paper_sqlite}?mode=ro", uri=True)
    except sqlite3.Error:
        return {}
    try:
        rows = connection.execute(
            "SELECT page_index, source_rotate, source_media_box, source_crop_box, "
            "parsed_rotate, parsed_media_box, parsed_crop_box FROM structure "
            "WHERE kind='page_frame' ORDER BY page_index"
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        connection.close()
    return {
        int(row[0]): RawFrame(
            int(row[0]), _turn(row[1]), _box(row[2]), _box(row[3]),
            _turn(row[4]), _box(row[5]), _box(row[6]),
        )
        for row in rows
        if row[0] is not None
    }


def _visible_box(crop, media):
    """pdf.js shows the crop box clipped to the media box; PyMuPDF measures in the same box."""
    if crop and media:
        clipped = (max(crop[0], media[0]), max(crop[1], media[1]),
                   min(crop[2], media[2]), min(crop[3], media[3]))
        if clipped[2] > clipped[0] and clipped[3] > clipped[1]:
            return clipped
    return crop or media


def _size(box) -> tuple[float, float] | None:
    return None if box is None else (box[2] - box[0], box[3] - box[1])


def decide_frame(
    raw: RawFrame, extent: Callable[[], tuple[float, float] | None]
) -> PageFrame | None:
    """The rule for one page. `extent` lazily gives the page's token extent (max x1, max y1)."""
    source = _size(_visible_box(raw.source_crop, raw.source_media))
    if source is None:
        return None
    width, height = source
    sr, pr = raw.source_rotate, raw.parsed_rotate
    parsed = _size(raw.parsed_crop or raw.parsed_media) or source
    same_size = abs(parsed[0] - width) <= SAME_SIZE_PT and abs(parsed[1] - height) <= SAME_SIZE_PT

    def frame(space: str, certain: bool, reason: str) -> PageFrame:
        return PageFrame(raw.page_index, sr, width, height, space, certain, reason)

    if same_size and sr == pr:
        return frame("unrotated", True, "source and parsed page frames agree")
    if same_size and sr == 0:
        # Measured: 39 of 39 sampled pages (parsed turned by OCR, source not turned) fit exactly.
        return frame("unrotated", True, "source page not turned; OCR turned only the parsed copy")
    reason = f"OCR rewrote the page frame (source /Rotate {sr}, parsed /Rotate {pr}"
    reason += ")" if same_size else ", parsed page size differs)"
    display = (height, width) if sr % 180 else (width, height)
    reach = extent()
    fits_unrotated = fits_display = True
    if reach is not None:
        fits_unrotated = reach[0] <= width + SLACK_PT and reach[1] <= height + SLACK_PT
        fits_display = reach[0] <= display[0] + SLACK_PT and reach[1] <= display[1] + SLACK_PT
    if fits_display and not fits_unrotated:
        return frame("display", False, reason)
    if fits_unrotated and not fits_display:
        return frame("unrotated", False, reason)
    # Both frames hold the boxes (a 180° turn, or no tokens): the measured majority decides —
    # a parsed page of another size, or a source turned by 180°, carries the boxes as displayed
    # (the ambiguity stays visible to the reader).
    return frame("display" if (not same_size or sr == 180) else "unrotated", False, reason)


def decide_frames(
    raws: dict[int, RawFrame],
    extents: Callable[[], dict[int, tuple[float, float]]],
) -> dict[int, PageFrame]:
    """The rule for every page; token extents are computed only when a page needs them."""
    cache: dict[str, dict[int, tuple[float, float]]] = {}

    def extent_of(page_index: int) -> Callable[[], tuple[float, float] | None]:
        def read() -> tuple[float, float] | None:
            if "all" not in cache:
                cache["all"] = extents()
            return cache["all"].get(page_index)

        return read

    frames: dict[int, PageFrame] = {}
    for page_index, raw in raws.items():
        decided = decide_frame(raw, extent_of(page_index))
        if decided is not None:
            frames[page_index] = decided
    return frames


def fallback_frame(page_index: int, display_width: float, display_height: float) -> PageFrame:
    """No page_frame row: take locate()'s displayed size and say the placement is unchecked."""
    return PageFrame(page_index, 0, display_width, display_height, "display", False,
                     "the library has no page frame for this page")


def to_display(rect: Rect, frame: PageFrame) -> tuple[float, float, float, float]:
    """One box in points on the displayed page (top-left origin), turned clockwise by /Rotate."""
    x0, y0, x1, y1 = (float(v) for v in rect[:4])
    if frame.space == "display" or frame.rotate == 0:
        return (x0, y0, x1, y1)
    w, h = frame.width, frame.height
    if frame.rotate == 90:
        return (h - y1, x0, h - y0, x1)
    if frame.rotate == 180:
        return (w - x1, h - y1, w - x0, h - y0)
    return (y0, w - x1, y1, w - x0)  # 270


def to_fractions(rect: Rect, frame: PageFrame) -> list[float]:
    """One box as fractions [0, 1] of the displayed page: what the client lays out in percent."""
    x0, y0, x1, y1 = to_display(rect, frame)
    dw, dh = frame.display_width, frame.display_height

    def clamp(value: float) -> float:
        return round(min(1.0, max(0.0, value)), 5)

    return [clamp(x0 / dw), clamp(y0 / dh), clamp(x1 / dw), clamp(y1 / dh)]


def merge_line_bars(rects: Iterable[Rect]) -> list[list[float]]:
    """Word boxes in reading order → one bar per stretch of a line (the prototype's rule).

    Merged in the tokens' own frame, before turning, so a line stays a line on a rotated page.
    A box joins the previous bar when its vertical centre lies inside that bar and it starts no
    more than 14 pt after the bar ends (and not more than 3 pt before)."""
    bars: list[list[float]] = []
    for rect in rects:
        x0, y0, x1, y1 = (float(v) for v in rect[:4])
        centre = (y0 + y1) / 2
        last = bars[-1] if bars else None
        if last and last[1] < centre < last[3] and x0 >= last[2] - 3 and x0 - last[2] < 14:
            last[2] = max(last[2], x1)
            last[1] = min(last[1], y0)
            last[3] = max(last[3], y1)
        else:
            bars.append([x0, y0, x1, y1])
    return bars


def token_extents(pages: Iterable[object]) -> dict[int, tuple[float, float]]:
    """Per page, the furthest right and lowest word edge of a whole-document locate()."""
    extents: dict[int, tuple[float, float]] = {}
    for page in pages:
        rects = getattr(page, "rects", None) or []
        if rects:
            extents[int(page.page_index)] = (
                max(float(r[2]) for r in rects),
                max(float(r[3]) for r in rects),
            )
    return extents
