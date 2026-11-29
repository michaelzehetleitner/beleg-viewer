"""The Belegwerk side: one paper's text, pages, rectangles and scoped searches, read-only.

Everything goes through Contract B §B.7 (`belegwerk_search`, imported the way the door imports
it), except the page frames, which Contract B does not expose (see frames.py). The library's
`source.pdf` is only ever opened for reading, by the server's PDF route.

Rectangles leave this module as line bars in fractions [0, 1] of the displayed source page.
Printed page numbers come from `pagination()` (high band only); a page without one has none —
`page_index + 1` is never handed out under the name of a printed page.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .frames import (
    PageFrame,
    decide_frames,
    fallback_frame,
    merge_line_bars,
    read_raw_frames,
    to_fractions,
    token_extents,
)

DOC_ID = re.compile(r"^zot_[0-9a-f]{16}$")
MODES = ("lexical", "semantic", "hybrid")
CACHE_DOCS = 16
TERM_MATCHES_PER_HIT = 24


class NotFound(LookupError):
    """An unknown paper, table or cell: the server answers 404."""


def _lru_put(cache: OrderedDict, key, value, size: int = CACHE_DOCS):
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > size:
        cache.popitem(last=False)
    return value


def work_label(authors: list, year: int | None, title: str | None, variant: str = "research",
               doc_id: str = "") -> str:
    """'Beispielautor (2020)', 'A & B (2019)', 'A et al. (2018)' — the way a thread cites a work.

    In the legal variant (Contract F §F.5) documents carry no authors or year: the label is the
    title (for files without metadata, the file name without extension), else the doc id. Contract
    B hands out no original file name of its own, so the title stands for it."""
    if variant == "legal":
        return (title or "").strip() or doc_id
    names = [
        (a.get("lastName") or a.get("name") or "").strip()
        for a in authors or []
        if isinstance(a, dict)
    ]
    names = [n for n in names if n]
    who = (names[0] if len(names) == 1 else f"{names[0]} & {names[1]}" if len(names) == 2
           else f"{names[0]} et al." if names else (title or "?"))
    return f"{who} ({year})" if year else who


def term_patterns(query: str) -> list[re.Pattern]:
    """The query's terms as the lexical leg applies them, as patterns over the paper's text."""
    from belegwerk_search import lexical_query

    patterns = []
    for term in lexical_query(query).terms:
        text = term.strip()
        prefix = text.endswith("*")
        text = text.rstrip("*").strip('"')
        words = [w for w in re.split(r"\s+", text) if w]
        if not words:
            continue
        body = r"[\W_]+".join(re.escape(w) for w in words)
        patterns.append(re.compile(rf"(?<!\w){body}" + ("" if prefix else r"(?!\w)"), re.IGNORECASE))
    return patterns


class Library:
    """One open index plus the store it was built from; every call is read-only."""

    def __init__(self, index_root: Path, store_root: Path, variant: str = "research"):
        from belegwerk_search import open_index

        self.variant = variant  # domain.variant of the profile: how work() labels a document
        # SQLite ties the index's connection to the thread that opened it, and the server
        # answers on many threads: every index call runs on this one thread (which also
        # serialises them, as the door does).
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="belegwerk-index")
        started = time.perf_counter()
        self._index = self._worker.submit(open_index, str(index_root)).result()
        self.open_ms = round((time.perf_counter() - started) * 1000)
        self.index_root = Path(index_root)
        self.documents_root = Path(store_root) / "documents"
        self._frames: OrderedDict[str, dict[int, PageFrame]] = OrderedDict()
        self._printed: OrderedDict[str, dict[int, str]] = OrderedDict()
        self._tables: OrderedDict[tuple[str, int], object] = OrderedDict()
        self._sizes: OrderedDict[str, dict[int, tuple[float, float]]] = OrderedDict()

    # --- the paper -------------------------------------------------------------------------

    def document(self, doc_id: str):
        if not DOC_ID.match(doc_id or ""):
            raise NotFound(f"not a Belegwerk document id: {doc_id!r}")
        try:
            return self._call("document", doc_id)
        except KeyError as error:
            raise NotFound(f"no paper {doc_id} in the index") from error

    def _call(self, name: str, *args, **kwargs):
        """One Contract B call, run on the index's own thread."""
        return self._worker.submit(getattr(self._index, name), *args, **kwargs).result()

    def source_pdf(self, doc_id: str) -> Path:
        """Contract A's `documents/<doc_id>/source.pdf`, nothing outside the store."""
        self.document(doc_id)
        path = (self.documents_root / doc_id / "source.pdf").resolve()
        if self.documents_root.resolve() not in path.parents or not path.is_file():
            raise NotFound(f"no source.pdf for {doc_id} in the library")
        return path

    def work(self, doc_id: str) -> str:
        doc = self.document(doc_id)
        return work_label(doc.authors, doc.year, doc.title, self.variant, doc.doc_id)

    def printed_pages(self, doc_id: str) -> dict[int, str]:
        if doc_id in self._printed:
            return self._printed[doc_id]
        pagination = self._call("pagination", doc_id)
        printed = {int(i): p.printed_page for i, p in pagination.pages.items()}
        return _lru_put(self._printed, doc_id, printed)

    def printed_of(self, doc_id: str, page_indexes) -> list[str | None]:
        printed = self.printed_pages(doc_id)
        return [printed.get(int(i)) for i in page_indexes]

    def frames(self, doc_id: str) -> dict[int, PageFrame]:
        if doc_id in self._frames:
            return self._frames[doc_id]
        doc = self.document(doc_id)
        raws = read_raw_frames(self.documents_root / doc_id / "paper.sqlite")
        frames = decide_frames(raws, lambda: token_extents(self._whole_locate(doc).pages))
        return _lru_put(self._frames, doc_id, frames)

    def _whole_locate(self, doc):
        return self._call("locate", doc.doc_id, 0, max(1, doc.text_len))

    def frame_of(self, doc_id: str, page_index: int, width: float, height: float) -> PageFrame:
        frame = self.frames(doc_id).get(page_index)
        return frame or fallback_frame(page_index, width, height)

    def document_payload(self, doc_id: str) -> dict:
        doc = self.document(doc_id)
        printed = self.printed_pages(doc_id)
        frames = self.frames(doc_id)
        uncertain = sorted(i for i, f in frames.items() if not f.certain)
        return {
            "doc_id": doc.doc_id,
            "title": doc.title,
            "work": work_label(doc.authors, doc.year, doc.title, self.variant, doc.doc_id),
            "authors": [a for a in doc.authors or [] if isinstance(a, dict)],
            "year": doc.year,
            "venue": doc.venue,
            "route": doc.route,
            "page_count": doc.page_count,
            "text_len": doc.text_len,
            "printed": {str(i): p for i, p in sorted(printed.items())},
            "frames": [frames[i].as_json() for i in sorted(frames)],
            "uncertain_pages": uncertain,
        }

    # --- rectangles --------------------------------------------------------------------------

    def text(self, doc_id: str, start: int, end: int) -> str:
        self.document(doc_id)
        return self._call("text", doc_id, start, end)

    def text_len(self, doc_id: str) -> int:
        return int(self.document(doc_id).text_len or 0)

    def find_quote(self, doc_id: str, quote: str) -> list:
        """Contract B `find_quote`: every occurrence of `quote` in the paper's text — exact first,
        else whitespace-, hyphen-, ligature- and diacritic-normalised — as Locators
        (text_start, text_end, pages, exact)."""
        self.document(doc_id)
        return self._call("find_quote", doc_id, quote)

    def pages_of_range(self, doc_id: str, start: int, end: int) -> list[int]:
        """The PDF pages a text range lies on (locate() only: no frames, no rectangles)."""
        return [page.page_index for page in self._call("locate", doc_id, start, end).pages]

    def place(self, doc_id: str, start: int, end: int) -> dict:
        """A text range as line bars per displayed page, with printed pages and certainty."""
        doc = self.document(doc_id)
        if start < 0 or end <= start or start >= max(1, doc.text_len):
            raise ValueError(f"a range needs 0 <= start < end and start < {doc.text_len}")
        geometry = self._call("locate", doc_id, start, end)
        pages = []
        for page in geometry.pages:
            frame = self.frame_of(doc_id, page.page_index, page.width, page.height)
            pages.append({
                "page_index": page.page_index,
                "rects": [to_fractions(bar, frame) for bar in merge_line_bars(page.rects)],
                "words": len(page.rects),
                "certain": frame.certain,
            })
        return {
            "start": start,
            "end": end,
            "pages": pages,
            "printed": self.printed_of(doc_id, [p["page_index"] for p in pages]),
            "certain": all(p["certain"] for p in pages),
        }

    def place_box(self, doc_id: str, page_index: int, box) -> dict:
        """One box in locate()'s space (a table cell) on the displayed page."""
        size = self._page_size(doc_id, page_index)
        frame = self.frame_of(doc_id, page_index, *size)
        return {
            "page_index": page_index,
            "rects": [to_fractions(box, frame)],
            "words": 1,
            "certain": frame.certain,
        }

    def _page_size(self, doc_id: str, page_index: int) -> tuple[float, float]:
        if doc_id not in self._sizes:
            doc = self.document(doc_id)
            _lru_put(self._sizes, doc_id,
                     {p.page_index: (p.width, p.height) for p in self._whole_locate(doc).pages})
        return self._sizes[doc_id].get(page_index, (612.0, 792.0))

    # --- tables ------------------------------------------------------------------------------

    def table(self, doc_id: str, index: int):
        key = (doc_id, int(index))
        if key in self._tables:
            return self._tables[key]
        self.document(doc_id)
        try:
            table = self._call("table", doc_id, int(index))
        except IndexError as error:
            raise NotFound(f"no table {index} in {doc_id}") from error
        return _lru_put(self._tables, key, table, 64)

    def table_cell(self, doc_id: str, index: int, row: str, column: str):
        """The cell whose headers are `row` and `column` (as table() gives them), or None."""
        def norm(text: str) -> str:
            return " ".join(str(text or "").split())

        table = self.table(doc_id, index)
        for cell in table.cells:
            if norm(cell.row_header) == norm(row) and norm(cell.column_header) == norm(column):
                return cell
        return None

    # --- search ------------------------------------------------------------------------------

    def search(self, doc_id: str, query: str, *, mode: str = "lexical",
               also: list[str] | None = None, limit: int = 10) -> dict:
        """A search inside one paper; each hit with its paragraph's bars and its terms' bars."""
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        self.document(doc_id)
        also = [a for a in (also or []) if a.strip()] or None
        started = time.perf_counter()
        def run():
            found = self._index.search(query, mode=mode, limit=limit, doc_ids=[doc_id], also=also)
            # Query metrics are not in Contract B's public API; the engine keeps them here.
            return found, getattr(self._index, "_last_query_metrics", None)

        hits, metrics = self._worker.submit(run).result()
        search_ms = round((time.perf_counter() - started) * 1000)
        patterns = term_patterns(query)
        rows = []
        for hit in hits:
            chunk = self._call("chunk", doc_id, hit.chunk_id)
            text = self.text(doc_id, chunk.text_start, chunk.text_end)
            placed = self.place(doc_id, chunk.text_start, chunk.text_end)
            terms, found = [], 0
            for pattern in patterns:
                for match in pattern.finditer(text):
                    found += 1
                    if found > TERM_MATCHES_PER_HIT:
                        break
                    at = self.place(doc_id, chunk.text_start + match.start(),
                                    chunk.text_start + match.end())
                    terms += [{"page_index": p["page_index"], "rects": p["rects"]}
                              for p in at["pages"]]
            rows.append({
                "rank": hit.rank,
                "chunk_id": hit.chunk_id,
                "score": hit.score,
                "lexical_rank": hit.lexical_rank,
                "semantic_rank": hit.semantic_rank,
                "heading": list(hit.heading_path or []),
                "role": chunk.role,
                "start": chunk.text_start,
                "end": chunk.text_end,
                "text": text,
                "pages": placed["pages"],
                "printed": placed["printed"],
                "certain": placed["certain"],
                "terms": terms,
            })
        return {
            "query": query,
            "also": also or [],
            "mode": mode,
            "hits": rows,
            "terms": [p.pattern for p in patterns],
            "cost": {
                "search_ms": search_ms,
                "engine_ms": round(metrics.latency_ms) if metrics else None,
                "input_tokens": metrics.input_tokens if metrics else 0,
                "spend_usd": metrics.spend_usd if metrics else 0.0,
                "place_ms": round((time.perf_counter() - started) * 1000) - search_ms,
            },
        }
