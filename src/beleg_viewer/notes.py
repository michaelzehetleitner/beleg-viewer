"""Agent notes: an agent's own text in boxes, each box tied to Belege in one or more papers.

A note is one file in the notes folder (default `beleg-viewer/notes/`, git-ignored):

    {"title": "...", "origin": "...", "boxes": [
        {"comment": "the agent's own commentary", "belege": [<Beleg>, ...]},
        {"ref": {"list": "<waiting list>", "label": "M23"}, "comment": "optional"},
        {"id": "S-90016", "comment": "optional"}]}

A box names a waiting-room draft (`ref`: its current Fassung and its Belege come from `waiting
status`) or a statement of the store (`id`: wording and Belege from `statement show`), or holds
the agent's own commentary with its Belege; a box that names a draft or a statement copies
neither its sentence nor its Belege (the runtime boundary). The older form — boxes
`{"text", "belege"}`, and JSON Lines of ingestion records (`{"text", "belege", ...}`, extra keys
ignored), one box per record — is shown as before and is never editable. A Beleg has the
ingestion shape exactly: a passage `{"doc_id", "text_start", "text_end", "quote"}` or a table
cell `{"doc_id", "table", "row", "column", "value"}`.

Boxes by reference are resolved at request time (`resolve_boxes`): one `waiting status` per list
the note names, one `statement show` for its statements and for drafts that have entered; a
draft's current Fassung and the earlier ones travel with its box (fassungen.draft_view).

Every passage quote is checked against the paper's text at its range (Contract B `text()`),
every table cell against `table()`. A mismatch is reported with the words that differ — never
repaired, never hidden. Nothing is written anywhere.

Geometry is shared by location: two boxes citing the same range share one passage and its bars.
The check is not: each box–Beleg pair keeps its own claimed quote, result and differing words
in the passage's `checks`; the passage's own `matches` only summarises them for its highlight.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from .aussagewerk import (
    DRAFT_LABEL,
    LIST_NAME,
    STATEMENT_ID,
    AussagewerkSettings,
    list_stem,
    show_statements,
    waiting_status,
)
from .fassungen import draft_view
from .library import Library, NotFound
from .wording import capital, say

NOTE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
SUFFIXES = (".json", ".jsonl")


class NoteError(ValueError):
    """A note that cannot be read: its name, its file or its JSON."""


def find_note(notes_dir: Path, name: str) -> Path:
    if not NOTE_NAME.match(name or ""):
        raise NoteError(f"not a note name: {name!r}")
    root = notes_dir.resolve()
    for suffix in SUFFIXES:
        path = (root / f"{name}{suffix}").resolve()
        if path.parent == root and path.is_file():
            return path
    raise NoteError(f"no note {name!r} in {notes_dir}")


def _belege(box: dict, where: str) -> list:
    belege = box.get("belege")
    belege = [] if belege is None else belege
    if not isinstance(belege, list):
        raise NoteError(f"{where}: belege must be a list")
    return belege


def _box(box, number: int, fmt: str) -> dict:
    """One box as {kind, text, comment, belege, ref, id}: kind ref, statement, comment or legacy
    (the older form, whose `text` may be a copied proposed sentence)."""
    where = f"box {number}"
    if not isinstance(box, dict):
        raise NoteError(f"{where} has no text")
    out = {"kind": "legacy", "text": None, "comment": None, "belege": [], "ref": None, "id": None}
    if fmt == "json" and ("ref" in box or "id" in box):
        if "ref" in box and "id" in box:
            raise NoteError(f"{where} names a draft (ref) and a statement (id); one of them")
        copied = [key for key in ("text", "belege") if key in box]
        if copied:
            raise NoteError(f"{where} names a {'draft' if 'ref' in box else 'statement'} and so "
                            f"holds no {' and no '.join(copied)} of its own (commentary: comment)")
        comment = box.get("comment")
        if comment is not None and not isinstance(comment, str):
            raise NoteError(f"{where}: comment must be text")
        out["comment"] = (comment or "").strip() or None
        if "id" in box:
            if not isinstance(box["id"], str) or not STATEMENT_ID.match(box["id"]):
                raise NoteError(f"{where}: {box['id']!r} is not a statement id")
            return {**out, "kind": "statement", "id": box["id"]}
        ref = box["ref"]
        if not isinstance(ref, dict) or set(ref) != {"list", "label"}:
            raise NoteError(f'{where}: ref must be {{"list": ..., "label": ...}}')
        if not isinstance(ref["list"], str) or not LIST_NAME.match(ref["list"]) or ".." in ref["list"]:
            raise NoteError(f"{where}: {ref['list']!r} is not a waiting-list name")
        if not isinstance(ref["label"], str) or not DRAFT_LABEL.match(ref["label"]):
            raise NoteError(f"{where}: {ref['label']!r} is not a draft's label")
        return {**out, "kind": "ref", "ref": {"list": ref["list"], "label": ref["label"]}}
    if fmt == "json" and "comment" in box:
        if "text" in box:
            raise NoteError(f"{where} has text and comment; commentary goes in comment alone")
        if not isinstance(box["comment"], str) or not box["comment"].strip():
            raise NoteError(f"{where}: comment must be non-empty text")
        return {**out, "kind": "comment", "text": box["comment"], "belege": _belege(box, where)}
    if not isinstance(box.get("text"), str):
        raise NoteError(f"{where} has no text")
    return {**out, "text": box["text"], "belege": _belege(box, where)}


def parse_note(raw: str, name: str) -> dict:
    """The note as {title, origin, format, boxes: [{kind, text, comment, belege, ref, id}]},
    from either accepted format."""
    stripped = raw.strip()
    if not stripped:
        raise NoteError("the note is empty")
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("boxes"), list):
        boxes, fmt = data["boxes"], "json"
        title, origin = data.get("title") or name, data.get("origin") or ""
    else:
        boxes, fmt, title, origin = [], "jsonl", name, ""
        for number, line in enumerate(stripped.splitlines(), 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise NoteError(f"line {number} is not JSON: {error}") from error
            if not isinstance(record, dict):
                raise NoteError(f"line {number} is not a JSON object")
            boxes.append(record)
    out = [_box(box, number, fmt) for number, box in enumerate(boxes, 1)]
    return {"title": str(title), "origin": str(origin), "format": fmt, "boxes": out}


def word_diff(note: str, pdf: str) -> list[list[str]]:
    """The two wordings as runs: ["=", words both have], ["-", only the note], ["+", only the PDF]."""
    a, b = note.split(), pdf.split()
    runs: list[list[str]] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            runs.append(["=", " ".join(a[i1:i2])])
            continue
        if i2 > i1:
            runs.append(["-", " ".join(a[i1:i2])])
        if j2 > j1:
            runs.append(["+", " ".join(b[j1:j2])])
    if not any(op != "=" for op, _ in runs) and note != pdf:
        runs.append(["~", "the words agree; spacing or line breaks differ"])
    return runs


def pair_check(statement: str, position, claimed, found: str | None, *, checkable: bool = True,
               message: str | None = None, **extra) -> dict:
    """One statement–Beleg pair's own check: its claimed quote (or cell value) against what the
    library holds at the location (`found`; None when the library has nothing there). Two pairs
    at one location share the location's geometry, never this check."""
    check = {"statement": statement, "position": position, "quote": claimed, "matches": None,
             "diff": None, "message": message, **extra}
    if not checkable:
        return check
    if found is None or not isinstance(claimed, str):
        return {**check, "matches": False}
    matches = claimed == found
    return {**check, "matches": matches, "diff": None if matches else word_diff(claimed, found)}


def summary_of(checks: list[dict]) -> bool | None:
    """A location's summary for its highlight: False when any pair's quote differs, True when
    every checked pair's quote matches, None when none could be checked."""
    values = [c["matches"] for c in checks if c["matches"] is not None]
    return all(values) if values else None


def _passage_key(beleg: dict) -> str:
    return f"n:{beleg['text_start']}:{beleg['text_end']}"


def _cell_key(beleg: dict) -> str:
    return f"nc:{beleg['table']}:{beleg['row']}:{beleg['column']}"


def check_beleg(library: Library, beleg: dict) -> dict:
    """One Beleg against the paper: {kind, doc_id, matches, found, diff | message, ...}."""
    doc_id = beleg.get("doc_id")
    is_cell = "table" in beleg and "text_start" not in beleg
    result = {"kind": "cell" if is_cell else "passage", "doc_id": doc_id, "matches": False}
    try:
        library.document(str(doc_id))
    except NotFound:
        return {**result, "message": f"paper {doc_id} is not in the library"}
    if is_cell:
        for key in ("table", "row", "column", "value"):
            if key not in beleg:
                return {**result, "message": f"the table cell has no {key}"}
        try:
            cell = library.table_cell(doc_id, int(beleg["table"]), beleg["row"], beleg["column"])
        except (NotFound, ValueError) as error:
            return {**result, "message": str(error)}
        if cell is None:
            return {**result, "message": "table() has no cell with these headers"}
        matches = cell.value == beleg["value"]
        return {**result, "matches": matches, "cell": cell, "pdf": cell.value,
                "note": beleg["value"],
                **({} if matches else {"diff": word_diff(beleg["value"], cell.value)})}
    try:
        start, end = int(beleg["text_start"]), int(beleg["text_end"])
    except (KeyError, TypeError, ValueError):
        return {**result, "message": "the passage has no whole-number text_start/text_end"}
    if not 0 <= start < end:
        return {**result, "message": "the passage needs 0 <= text_start < text_end"}
    quote = beleg.get("quote")
    text = library.text(doc_id, start, end)
    if not isinstance(quote, str):
        return {**result, "start": start, "end": end, "pdf": text,
                "message": "the passage has no quote to check"}
    matches = text == quote
    return {**result, "matches": matches, "start": start, "end": end, "pdf": text, "note": quote,
            **({} if matches else {"diff": word_diff(quote, text)})}


def ingestion_shape(beleg: dict) -> dict:
    """A stored table Beleg in the ingestion shape check_beleg reads; passages pass unchanged."""
    if "table_index" in beleg and "text_start" not in beleg:
        return {"doc_id": beleg.get("doc_id"), "table": beleg.get("table_index"),
                "row": beleg.get("row_header"), "column": beleg.get("column_header"),
                "value": beleg.get("cell_value")}
    return beleg


def _statement_of(node: dict | None, door_ok: bool, statement_id: str,
                  variant: str = "research") -> tuple[dict | None, str | None]:
    if node is None or not node.get("available"):
        return None, (f"{capital(say(variant, 'no_entry'))} · {statement_id}"
                      if door_ok and node is not None
                      else f"Aussagewerk nicht erreichbar · {statement_id}")
    return {"id": node["id"], "status": node.get("status"), "text": node.get("text"),
            "text_lang": (node.get("metadata") or {}).get("text_lang"),
            "discussable": node.get("discussable"),
            "belege": [ingestion_shape(b) for b in node.get("belege") or [] if isinstance(b, dict)]}, None


def resolve_boxes(settings: AussagewerkSettings | None, boxes: list[dict],
                  variant: str = "research") -> tuple[list[dict], dict]:
    """The boxes with what the waiting room and the store say of them now, and the door's cost.

    A draft (`ref`) carries its view (state, current Fassung, the earlier ones, editable) as
    `draft`; its sentence and Belege are the waiting room's, or the store's once it has entered.
    A statement (`id`) carries the store's wording and Belege. Commentary and the older form pass
    unchanged. `problem` says why a box has no sentence (not found, door unavailable)."""
    cost = {"waiting_calls": 0, "waiting_ms": 0, "door_calls": 0, "door_ms": 0}
    lists: dict[str, dict] = {}
    for box in boxes:
        if box["kind"] == "ref" and list_stem(box["ref"]["list"]) not in lists:
            stem = list_stem(box["ref"]["list"])
            lists[stem] = (waiting_status(settings, stem) if settings is not None else
                           {"state": "unavailable", "problems": ["no Aussagewerk door configured"]})
            cost["waiting_calls"] += 1
            cost["waiting_ms"] += (lists[stem].get("source") or {}).get("wall_ms") or 0
    views = [draft_view(lists[list_stem(b["ref"]["list"])], b["ref"]["list"], b["ref"]["label"])
             if b["kind"] == "ref" else None for b in boxes]
    ids = [b["id"] for b in boxes if b["kind"] == "statement"]
    ids += [v["statement_id"] for v in views if v and v["state"] == "entered" and v["statement_id"]]
    answer = show_statements(settings, ids) if ids and settings is not None else {}
    if ids and (answer.get("source") or {}).get("kind") == "door":
        cost["door_calls"] += 1
        cost["door_ms"] += answer["source"].get("wall_ms") or 0
    door_ok = (answer.get("source") or {}).get("kind") in ("door", "fixture")
    nodes = {n.get("id"): n for n in answer.get("nodes") or []}
    out = []
    for box, view in zip(boxes, views, strict=True):
        box = {**box, "draft": None, "statement": None, "problem": None}
        if view is not None:
            box["draft"] = {k: v for k, v in view.items() if k not in ("belege", "origin")}
            box["text"], box["belege"] = view["text"], view["belege"]
            box["problem"] = view["problem"]
            if view["state"] == "entered" and view["statement_id"]:
                statement, _unread = _statement_of(nodes.get(view["statement_id"]), door_ok,
                                                   view["statement_id"])
                if statement:
                    box.update(statement=statement, text=statement["text"], belege=statement["belege"])
        elif box["kind"] == "statement":
            statement, box["problem"] = _statement_of(nodes.get(box["id"]), door_ok, box["id"],
                                                      variant)
            if statement:
                box.update(statement=statement, text=statement["text"], belege=statement["belege"])
        out.append(box)
    return out, cost


def note_payload(library: Library, notes_dir: Path, name: str, doc_id: str,
                 settings: AussagewerkSettings | None = None, variant: str = "research") -> dict:
    """The note as the viewer of `doc_id` shows it: boxes, their Belege here, the rest elsewhere."""
    path = find_note(notes_dir, name)
    raw = path.read_text(encoding="utf-8")
    note = parse_note(raw, name)
    resolved, door_cost = resolve_boxes(settings, note["boxes"], variant)
    passages: dict[str, dict] = {}
    boxes, counts = [], {"belege": 0, "here": 0, "elsewhere": 0, "mismatch": 0, "unchecked": 0}
    for number, box in enumerate(resolved, 1):
        box_id = f"{name}#{number}"
        keys, others = [], []
        for position, beleg in enumerate(box["belege"]):
            counts["belege"] += 1
            if not isinstance(beleg, dict):
                others.append({"position": position, "matches": False,
                               "message": "a Beleg must be a JSON object"})
                counts["unchecked"] += 1
                continue
            checked = check_beleg(library, beleg)
            if checked.get("diff"):
                counts["mismatch"] += 1
            elif checked.get("message"):
                counts["unchecked"] += 1
            if checked["doc_id"] != doc_id:
                counts["elsewhere"] += 1
                other = {"position": position, "doc_id": checked["doc_id"],
                         "kind": checked["kind"], "matches": checked["matches"],
                         "message": checked.get("message")}
                if checked.get("start") is not None:
                    other["start"], other["end"] = checked["start"], checked["end"]
                if checked.get("message") is None or "not in the library" not in checked["message"]:
                    try:
                        other["work"] = library.work(checked["doc_id"])
                        other["printed_pages"] = _printed_elsewhere(library, checked)
                    except NotFound:
                        pass
                others.append(other)
                continue
            counts["here"] += 1
            key = _cell_key(beleg) if checked["kind"] == "cell" else (
                _passage_key(beleg) if "start" in checked else f"nx:{number}:{position}")
            keys.append(key)
            if key not in passages:
                passages[key] = _place_checked(library, doc_id, key, checked)
            passages[key]["statements"].append(box_id)
            passages[key]["checks"].append({
                "statement": box_id, "position": position, "quote": checked.get("note"),
                "matches": checked["matches"], "diff": checked.get("diff"),
                "message": checked.get("message")})
        boxes.append({"id": box_id, "n": number, "kind": box["kind"], "text": box["text"],
                      "comment": box["comment"], "ref": box["ref"], "statement_id": box["id"],
                      "draft": box["draft"], "statement": _public(box["statement"]),
                      "problem": box["problem"], "passages": keys, "others": others})
    for passage in passages.values():
        passage["matches"] = summary_of(passage["checks"])
    ordered = sorted(passages.values(), key=lambda p: (p.get("start") is None, p.get("start") or 0))
    return {"name": name, "file": path.name, "format": note["format"], "title": note["title"],
            "origin": note["origin"], "raw": raw, "boxes": boxes, "passages": ordered,
            "counts": counts, "door_cost": door_cost}


def _public(statement: dict | None) -> dict | None:
    return None if statement is None else {k: v for k, v in statement.items() if k != "belege"}


def _printed_elsewhere(library: Library, checked: dict) -> list[str]:
    if checked["kind"] == "cell" and checked.get("cell") is not None:
        page_indexes = [checked["cell"].page_index]
    elif checked.get("start") is not None:
        page_indexes = [p["page_index"] for p in
                        library.place(checked["doc_id"], checked["start"], checked["end"])["pages"]]
    else:
        return []
    return [p for p in library.printed_of(checked["doc_id"], page_indexes) if p]


def _place_checked(library: Library, doc_id: str, key: str, checked: dict) -> dict:
    """The location's shared part: its geometry and the library's text there (the checks are
    per box, in `checks`)."""
    entry = {"key": key, "kind": checked["kind"], "matches": None, "text": checked.get("pdf"),
             "checks": [], "statements": [], "pages": [], "printed": [], "certain": True,
             "start": checked.get("start"), "end": checked.get("end")}
    if checked["kind"] == "cell" and checked.get("cell") is not None:
        cell = checked["cell"]
        page = library.place_box(doc_id, cell.page_index, cell.bbox)
        entry.update(pages=[page], printed=library.printed_of(doc_id, [cell.page_index]),
                     certain=page["certain"])
    elif checked.get("start") is not None:
        placed = library.place(doc_id, checked["start"], checked["end"])
        entry.update(pages=placed["pages"], printed=placed["printed"], certain=placed["certain"])
    return entry
