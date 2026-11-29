"""The JSON the viewer asks for, one function per endpoint; the server only routes to them.

Every payload carries rectangles as line bars in fractions of the displayed source page (see
frames.py) and printed page numbers where the Belegwerk knows them (never `page_index + 1`).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .aussagewerk import AussagewerkSettings, is_table_beleg, read_statements_of_paper
from .chain_resolve import chain_payload
from .chains import ChainError
from .library import MODES, Library, NotFound
from .marking import find_selection
from .notes import note_payload, pair_check, summary_of

CONTEXT_CHARS = 4000  # the most context /api/text hands out on either side of a passage


@dataclass
class ViewerConfig:
    """What the server works with, flags and profile already resolved (server.py parse_args)."""
    library: Library
    notes_dir: Path
    aussagewerk: AussagewerkSettings  # its `owner` is the profile's person.owner_token
    static_dir: Path
    chains_dir: Path | None = None
    werkbank: str | None = None  # where a composed statement is handed over (--werkbank, services)
    name: str | None = None  # person.name, shown as who marked a passage; None names nobody
    embeddings: str = "off"  # features.embeddings: "off" offers lexical search only
    variant: str = "research"  # domain.variant (§F.5): the pages' words and the messages' words

    @property
    def modes(self) -> tuple[str, ...]:
        """The search modes offered: meaning and hybrid only with embeddings."""
        return ("lexical",) if self.embeddings == "off" else MODES


def document(config: ViewerConfig, doc_id: str) -> dict:
    return config.library.document_payload(doc_id)


def locate(config: ViewerConfig, doc_id: str, start: int, end: int) -> dict:
    """A handed-over range (#stelle=<start>:<end>): its words' bars and its text."""
    library = config.library
    placed = library.place(doc_id, start, end)
    return {**placed, "text": library.text(doc_id, start, end)}


def search(config: ViewerConfig, doc_id: str, query: str, mode: str, also: list[str],
           limit: int) -> dict:
    if mode in MODES and mode not in config.modes:
        raise ValueError(f"search mode {mode} is off: features.embeddings = {config.embeddings}")
    return config.library.search(doc_id, query, mode=mode, also=also, limit=limit)


def find_quote(config: ViewerConfig, doc_id: str, selection: str, page: int | None,
               point: tuple[float, float] | None) -> dict:
    """A selection in the PDF as a Beleg (marking.py): Contract B `find_quote`, then the
    occurrence on the selected page; not found is said, never guessed."""
    return find_selection(config.library, doc_id, selection, page, point, config.variant)


def settings(config: ViewerConfig) -> dict:
    """What the pages take from the profile, and from nowhere else: the Werkbank's address and
    the link form (null: no hand-over), who owns this viewer (`owner_token`, the `by` of the
    owner's Fassungen; `name` for labels, null names nobody), the search modes offered and
    whether costs are shown (`embeddings`), and the domain variant. The viewer stores nothing;
    the Werkbank writes on its owner's click."""
    werkbank = config.werkbank
    return {"werkbank": werkbank, "hand_over": f"{werkbank}/neu#record=" if werkbank else None,
            "owner_token": config.aussagewerk.owner, "name": config.name,
            "embeddings": config.embeddings, "modes": list(config.modes),
            "variant": config.variant}


def _table_passage(library: Library, doc_id: str, key: str, beleg: dict) -> dict:
    """A table cell's location: its box and the value table() gives (checks come per pair)."""
    entry = {"key": key, "kind": "cell", "start": None, "end": None, "statements": [],
             "checks": [], "table_index": beleg.get("table_index"), "row": beleg.get("row_header"),
             "column": beleg.get("column_header"), "text": None, "matches": None, "pages": [],
             "printed": [], "certain": True, "message": None}
    try:
        cell = library.table_cell(doc_id, int(beleg["table_index"]), beleg.get("row_header", ""),
                                  beleg.get("column_header", ""))
    except (NotFound, KeyError, TypeError, ValueError) as error:
        return {**entry, "message": f"table() does not answer: {error}"}
    if cell is None:
        return {**entry, "message": "table() has no cell with these headers"}
    page = library.place_box(doc_id, cell.page_index, cell.bbox)
    return {**entry, "text": cell.value, "pages": [page],
            "printed": library.printed_of(doc_id, [cell.page_index]), "certain": page["certain"]}


def _text_passage(library: Library, doc_id: str, key: str, beleg: dict) -> dict:
    """A range's location: its bars and the paper's text there (checks come per pair)."""
    start, end = int(beleg["text_start"]), int(beleg["text_end"])
    placed = library.place(doc_id, start, end)
    return {"key": key, "kind": "passage", "start": start, "end": end, "statements": [],
            "checks": [], "text": library.text(doc_id, start, end), "matches": None,
            "pages": placed["pages"], "printed": placed["printed"],
            "certain": placed["certain"], "message": None}


def _unplaced_passage(key: str, beleg: dict) -> dict:
    return {"key": key, "kind": "unplaced", "start": None, "end": None, "statements": [],
            "checks": [], "quote": beleg.get("quote"), "text": None, "matches": None, "pages": [],
            "printed": [], "certain": True,
            "message": "Beleg ohne Zeichenbereich (ältere Form): im PDF nicht markierbar"}


def aussagewerk(config: ViewerConfig, doc_id: str, include_all: bool) -> dict:
    """Every statement with a Beleg in the paper, and every passage those Belege mark.

    A passage is a location: statements citing the same range (or table cell) share its
    geometry and the library's text there. The check is per statement–Beleg pair, in the
    passage's `checks` ({statement, position, quote, matches, diff, verified}); the passage's
    `matches` only summarises them (False when any pair's quote differs)."""
    library = config.library
    library.document(doc_id)
    data = read_statements_of_paper(config.aussagewerk, doc_id, include_all=include_all)
    started = time.perf_counter()
    passages: dict[str, dict] = {}
    statements = []
    for statement in data.get("statements", []):
        keys: list[str] = []
        for beleg in statement.get("belege_here", []):
            checkable = True
            if is_table_beleg(beleg):
                key = (f"t:{beleg.get('table_index')}:{beleg.get('row_header')}:"
                       f"{beleg.get('column_header')}")
                if key not in passages:
                    passages[key] = _table_passage(library, doc_id, key, beleg)
                claimed = beleg.get("cell_value")
            elif beleg.get("text_start") is None or beleg.get("text_end") is None:
                # An old Beleg that names the paper but no range: listed, never placed.
                key = f"q:{statement['id']}:{beleg.get('position')}"
                passages[key] = _unplaced_passage(key, beleg)
                claimed, checkable = beleg.get("quote"), False
            else:
                key = f"a:{beleg['text_start']}:{beleg['text_end']}"
                if key not in passages:
                    passages[key] = _text_passage(library, doc_id, key, beleg)
                claimed = beleg.get("quote")
            passage = passages[key]
            passage["checks"].append(pair_check(
                statement["id"], beleg.get("position"), claimed, passage["text"],
                checkable=checkable, verified=beleg.get("verified")))
            if statement["id"] not in passage["statements"]:
                passage["statements"].append(statement["id"])
            if key not in keys:
                keys.append(key)
        others = []
        for beleg in statement.get("belege_elsewhere", []):
            other = {"doc_id": beleg.get("doc_id"), "work": beleg.get("work"),
                     "printed_pages": beleg.get("printed_pages") or []}
            if other["doc_id"]:
                try:
                    library.document(other["doc_id"])
                    if config.variant == "legal":  # the door's label is "Author (Year)"
                        other["work"] = library.work(other["doc_id"])
                except NotFound:
                    other["missing"] = True
            others.append(other)
        statements.append({
            "id": statement["id"], "text": statement.get("text", ""),
            "lang": statement.get("text_lang"), "status": statement.get("status"),
            "kind": statement.get("kind"), "passages": keys, "others": others,
        })
    for passage in passages.values():
        passage["matches"] = summary_of(passage["checks"])
    ordered = sorted(passages.values(),
                     key=lambda p: (p["start"] is None, p["start"] or 0, p["key"]))
    return {
        "doc_id": doc_id,
        "scope": data.get("scope"),
        "outside_scope": data.get("outside_scope", 0),
        "source": data.get("source", {}),
        "statements": statements,
        "passages": ordered,
        "cost": {"door_ms": data.get("source", {}).get("wall_ms"),
                 "place_ms": round((time.perf_counter() - started) * 1000)},
    }


def note(config: ViewerConfig, name: str, doc_id: str) -> dict:
    config.library.document(doc_id)
    started = time.perf_counter()
    payload = note_payload(config.library, config.notes_dir, name, doc_id, config.aussagewerk,
                           config.variant)
    door = payload.pop("door_cost")
    payload["cost"] = {"check_ms": max(0, round((time.perf_counter() - started) * 1000
                                                - door["waiting_ms"] - door["door_ms"])), **door}
    return payload


def notes_list(config: ViewerConfig) -> dict:
    """The note files in the notes folder, newest first (names only; nothing is parsed)."""
    folder = config.notes_dir
    files = [p for p in folder.glob("*") if p.suffix in (".json", ".jsonl")] if folder.is_dir() else []
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return {"folder": str(folder), "notes": [p.stem for p in files]}


def kette(config: ViewerConfig, name: str) -> dict:
    """An agent chain, resolved now (chain_resolve.py); nothing kept for the next request."""
    if config.chains_dir is None:
        raise ChainError("no chains folder configured (--chains)")
    return chain_payload(config.library, config.aussagewerk, config.chains_dir, name,
                         config.variant)


def text_window(config: ViewerConfig, doc_id: str, start: int, end: int, chars: int) -> dict:
    """A passage and up to `chars` characters of the paper's text on either side (Contract B
    `text()`), for unfolding a Beleg's context step by step; the sentence cut is the client's."""
    library = config.library
    length = library.text_len(doc_id)
    if not 0 <= start < end <= max(1, length):
        raise ValueError(f"a range needs 0 <= start < end <= {length}")
    chars = max(0, min(CONTEXT_CHARS, chars))
    before_start, after_end = max(0, start - chars), min(length, end + chars)
    started = time.perf_counter()
    payload = {
        "doc_id": doc_id, "start": start, "end": end, "chars": chars, "text_len": length,
        "before_start": before_start, "after_end": after_end,
        "before": library.text(doc_id, before_start, start) if before_start < start else "",
        "text": library.text(doc_id, start, end),
        "after": library.text(doc_id, end, after_end) if end < after_end else "",
    }
    payload["cost"] = {"text_reads": 1 + (before_start < start) + (end < after_end),
                       "text_ms": round((time.perf_counter() - started) * 1000)}
    return payload
