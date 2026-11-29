"""Build invented PDFs and a Contract-A store for independent viewer integration tests.

Nothing here reads a user's library or calls an embedding service. Every string,
document identifier, and author is invented. The SQLite schema follows Contract A.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import struct
from pathlib import Path

import pymupdf
from belegwerk_search.index import build_index
from belegwerk_search.store import open_store

DOC = "zot_000000000000900d"
MORE = ("zot_0000000000009009", "zot_0000000000009004")
OTHER = "zot_0000000000009005"
QUOTE = "Projektleitung nennt hier eine erfundene Aufgabe: Termine planen und Aufgaben verteilen."
COORDINATION = "Koordination beginnt im Test mit dem momentan dringendsten Versuch."
SECOND = "Ein erfundener Lernversuch beginnt mit einer gemeinsam vereinbarten Frage."
LETTER_TEXT = "Unsere Lern-\n\naufgabe soll die Teilnehm enden zum vergrö-\n\nßern einladen."
LETTER_SELECTION = "Unsere Lernaufgabe soll die Teilnehmenden zum vergrößern einladen."

SCHEMA = """
CREATE TABLE text(utf8 BLOB NOT NULL);
CREATE TABLE structure(
 ordinal INTEGER, record_id TEXT UNIQUE, kind TEXT, text_start INTEGER,
 text_end INTEGER, parent_id TEXT, role TEXT, source TEXT, payload BLOB,
 page_index INTEGER, source_rotate INTEGER, source_media_box BLOB,
 source_crop_box BLOB, parsed_rotate INTEGER, parsed_media_box BLOB,
 parsed_crop_box BLOB);
CREATE TABLE "references"(ordinal INTEGER, record_id TEXT, kind TEXT,
 text_start INTEGER, text_end INTEGER, bibliography_entry_id TEXT, payload BLOB);
CREATE TABLE receipt(source_sha256 TEXT, route TEXT, parsed_pdf_sha256 TEXT,
 recipe_version TEXT, zotero_library_id TEXT, item_key TEXT, attachment_key TEXT,
 built_at TEXT, quality_verdicts TEXT, engine_versions TEXT);
CREATE TABLE tokens(encoding TEXT, token_count INTEGER, packed BLOB);
CREATE TABLE chunks(chunk_id TEXT, ordinal INTEGER, text_start INTEGER,
 text_end INTEGER, text_ranges BLOB, payload BLOB);
CREATE TABLE lean_component_heads(stream_id TEXT, version_id TEXT);
CREATE TABLE lean_component_versions(stream_id TEXT, version_id TEXT, payload BLOB);
"""


def build_paper(store: Path, doc_id: str, pages: list[str], *, rotate=0, crop=None,
                parsed_rotate=None) -> dict:
    directory = store / "documents" / doc_id
    directory.mkdir(parents=True)
    pdf = pymupdf.open()
    for text in pages:
        page = pdf.new_page(width=612, height=792)
        page.insert_text((80, 130), text, fontsize=10)
        if crop:
            page.set_cropbox(pymupdf.Rect(*crop))
        page.set_rotation(rotate)
    pdf.save(directory / "source.pdf")
    source_sha = hashlib.sha256((directory / "source.pdf").read_bytes()).hexdigest()
    full, records, tokens, ordinal = "", [], [], 0
    for pi, page in enumerate(pdf):
        page_text = page.get_text()
        start, cursor = len(full), 0
        full += page_text + "\n"
        for word in page.get_text("words"):
            offset = page_text.index(word[4], cursor)
            cursor = offset + len(word[4])
            tokens.append(struct.pack("<I4dII", pi, *word[:4], start + offset, len(word[4])))
        prov = {"page_no": pi + 1, "bbox": {"l": 80, "b": 100, "r": 540, "t": 500,
                                                "coord_origin": "BOTTOMLEFT"}}
        payload = json.dumps({"content_layer": "body", "item": {"label": "text",
                             "prov": [prov]}, "source_ref": f"role-{pi}"}).encode()
        records.append((ordinal, f"role-{pi}", "role", start, len(full) - 1,
                        None, "text", "docling", payload, pi, *([None] * 6)))
        ordinal += 1
        media, box = struct.pack("<4d", *page.mediabox), struct.pack("<4d", *page.cropbox)
        records.append((ordinal, f"frame-{pi}", "page_frame", None, None, None, None,
                        "pdf", b'{}', pi, rotate, media, box,
                        rotate if parsed_rotate is None else parsed_rotate, media, box))
        ordinal += 1
        furniture = {"item": {"text": str(10 + pi), "prov": [prov]}}
        records.append((ordinal, f"folio-{pi}", "furniture_role", None, None,
                        None, "page_footer", "docling", json.dumps(furniture).encode(),
                        None, *([None] * 6)))
        ordinal += 1
    pdf.close()
    with sqlite3.connect(directory / "paper.sqlite") as connection:
        connection.executescript(SCHEMA)
        connection.execute("INSERT INTO text VALUES(?)", (full.encode(),))
        connection.executemany("INSERT INTO structure VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                               records)
        connection.execute("INSERT INTO tokens VALUES(?,?,?)", (
            "bwt1-le-f64-u32", len(tokens),
            struct.pack("<4sI", b"BWT1", len(tokens)) + b"".join(tokens)))
        connection.execute("INSERT INTO receipt VALUES(?,?,?,?,?,?,?,?,?,?)", (
            source_sha, "native", source_sha, "invented-viewer-tests", "invented-library",
            doc_id[-8:], doc_id[-8:], "2025-01-01T00:00:00Z", "{}", "{}"))
    return {"text": full, "ranges": {value: (full.index(value), full.index(value) + len(value))
                                     for value in (QUOTE, COORDINATION, SECOND)
                                     if value in full}}


def build_library(root: Path, *, geometry=None) -> tuple[Path, Path, dict]:
    store = root / "store"
    store.mkdir(parents=True)
    (store / "store-format.json").write_text(json.dumps({
        "schema": "belegwerk/lean-paper-store.v1", "documents": "documents",
        "store_instance_id": "invented-viewer-tests"}))
    info = {}
    if geometry is not None:
        rotate, crop, parsed_rotate = geometry
        info[DOC] = build_paper(store, DOC, [
            "Independent invented coordinatecheck reproducibility testingwords."
        ] * 3, rotate=rotate, crop=crop, parsed_rotate=parsed_rotate)
    else:
        pages = [f"Invented page {i + 1}. Learningproject evidence and planning." for i in range(24)]
        for pi in (3, 4):
            pages[pi] += " Sharedmeasurement."
        pages[9] = COORDINATION
        pages[10] = QUOTE + "\nTaskorder Taskorder Taskorder."
        for pi in (2, 5, 6):
            pages[pi] += " Taskorder."
        pages[11] = LETTER_TEXT
        info[DOC] = build_paper(store, DOC, pages)
        for d, count in zip(MORE, (43, 35), strict=True):
            contents = [f"Invented chapter page {i + 1}. Learningproject." for i in range(count)]
            contents[1] = SECOND
            info[d] = build_paper(store, d, contents)
        info[OTHER] = build_paper(store, OTHER, [SECOND] * 3)
    index, report = build_index(open_store(store), root / "indexes", "v4", no_embed=True)
    with sqlite3.connect(index / "index.sqlite") as connection:
        connection.execute("UPDATE documents SET title=?, authors_json=?, year=?", (
            "An invented learning project", json.dumps([{"lastName": "Example"}]), 2025))
    assert report.papers_failed == 0
    return index, store, info


def occurrences(text: str, value: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(re.escape(value), text)]
