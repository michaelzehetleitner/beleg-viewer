"""Agent chains: an agent's file naming statements in order, the transitions it claims between
them, the term families it marks, and a possible conclusion. The viewer reads it; it never
writes it (agents write and rewrite `chains/<name>.json`, write-temp-then-rename).

    {"title": str, "origin": str,
     "rows": [{"key": "r1", "id": "S-90016"}
              | {"key": "r2", "ref": {"list": "<waiting list>", "label": "M23"}}
              | {"key": "r3", "draft": {"text": str, "text_lang": "de"|"en",
                                        "belege": [<Beleg in ingestion shape>]}}],
     "transitions": [{"from": ["r1", "r2"], "to": "r3",
                      "type": "supports"|"derived_from"|"qualifies"|"contradicts",
                      "note": str, "roles": {"r1": "Prämisse", "r3": "Möglicher Schluss"}}],
     "families": [{"name": str, "color": 1..8, "spans": {"r2": ["Akzeptanz"], "conclusion": [...]}}],
     "wording": {"r1": "sha256:<hex>"},
     "conclusion": {"ref": {"list": ..., "label": ...}, "from": ["r1"], "open": [str],
                    "roles": {"r1": "Definition", "conclusion": "Möglicher Schluss"}}}

A row is exactly one of id / ref / draft and is referred to by its key only; display numbers
are computed from row order. New chains name drafts by `ref` and hold no copied proposed
sentence (the runtime boundary); the older forms — `draft` rows and a conclusion with
`text` and `text_lang` instead of `ref` — are read as before and are never editable. `parse_chain` checks the whole file and refuses it with one
message naming the first fault: a chain is shown whole or not at all.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .aussagewerk import LIST_NAME, STATEMENT_ID, list_stem

CHAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
ROW_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,40}$")
HASH = re.compile(r"^sha256:[0-9a-f]{64}$")
CONCLUSION = "conclusion"
TYPES = ("supports", "derived_from", "qualifies", "contradicts")
LANGS = ("de", "en")
PALETTE = (  # Okabe-Ito, in the requirement's order (colour 1..8)
    ("Orange", "#E69F00"), ("Blau", "#0072B2"), ("Pink", "#CC79A7"), ("Blaugrün", "#009E73"),
    ("Himmelblau", "#56B4E9"), ("Gelb", "#F0E442"), ("Zinnoberrot", "#D55E00"),
    ("Schwarz", "#000000"),
)
TOP_KEYS = {"title", "origin", "rows", "transitions", "families", "wording", "conclusion"}


class ChainError(ValueError):
    """A chain that cannot be shown: its name, its file, its JSON or its format."""


def wording_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def find_chain(chains_dir: Path, name: str) -> Path:
    if not CHAIN_NAME.match(name or ""):
        raise ChainError(f"not a chain name: {name!r}")
    root = chains_dir.resolve()
    path = (root / f"{name}.json").resolve()
    if path.parent != root or not path.is_file():
        raise ChainError(f"no chain {name!r} in {chains_dir}")
    return path


def _text(value, where: str, *, empty: bool = False) -> str:
    if not isinstance(value, str) or (not empty and not value.strip()):
        raise ChainError(f"{where} must be a non-empty string")
    return value


def _keys(value, where: str, known: dict, *, allow_conclusion: bool = False) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ChainError(f"{where} must be a non-empty list of row keys")
    out = []
    for key in value:
        if not (isinstance(key, str) and (key in known or (allow_conclusion and key == CONCLUSION))):
            raise ChainError(f"{where} names {key!r}, which is not a row key")
        if key in out:
            raise ChainError(f"{where} names {key!r} twice")
        out.append(key)
    return out


def _roles(value, where: str, allowed: set[str]) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ChainError(f"{where} must be an object of row key -> role")
    for key, role in value.items():
        if key not in allowed:
            raise ChainError(f"{where} names {key!r}, which is not part of this transition")
        _text(role, f"{where}[{key!r}]")
    return dict(value)


def _ref(ref, where: str) -> dict:
    if not isinstance(ref, dict) or set(ref) != {"list", "label"}:
        raise ChainError(f'{where}: ref must be {{"list": ..., "label": ...}}')
    name = ref["list"]
    if not isinstance(name, str) or not LIST_NAME.match(name) or ".." in name:
        raise ChainError(f"{where}: {name!r} is not a waiting-list name")
    return {"list": name, "label": _text(ref["label"], f"{where} ref label")}


def _row(raw, number: int, rows: dict) -> dict:
    where = f"row {number}"
    if not isinstance(raw, dict):
        raise ChainError(f"{where} is not a JSON object")
    extra = set(raw) - {"key", "id", "ref", "draft"}
    if extra:
        raise ChainError(f"{where} has unknown fields: {', '.join(sorted(extra))}")
    key = raw.get("key")
    if not isinstance(key, str) or not ROW_KEY.match(key) or key == CONCLUSION:
        raise ChainError(f"{where} needs a key of letters, digits, '_' or '-' (not 'conclusion')")
    if key in rows:
        raise ChainError(f"{where}: key {key!r} is used twice")
    kinds = [k for k in ("id", "ref", "draft") if k in raw]
    if len(kinds) != 1:
        raise ChainError(f"{where} ({key}) must have exactly one of id, ref, draft")
    kind = kinds[0]
    row = {"key": key, "kind": kind}
    if kind == "id":
        if not isinstance(raw["id"], str) or not STATEMENT_ID.match(raw["id"]):
            raise ChainError(f"{where} ({key}): {raw['id']!r} is not a statement id")
        row["id"] = raw["id"]
    elif kind == "ref":
        row["ref"] = _ref(raw["ref"], f"{where} ({key})")
    else:
        draft = raw["draft"]
        if not isinstance(draft, dict):
            raise ChainError(f"{where} ({key}): draft must be an object")
        extra = set(draft) - {"text", "text_lang", "belege"}
        if extra:
            raise ChainError(f"{where} ({key}): draft has unknown fields: {', '.join(sorted(extra))}")
        text = _text(draft.get("text"), f"{where} ({key}) draft text")
        lang = draft.get("text_lang")
        if lang not in LANGS:
            raise ChainError(f"{where} ({key}): draft text_lang must be one of {', '.join(LANGS)}")
        belege = draft.get("belege", [])
        if not isinstance(belege, list) or not all(isinstance(b, dict) for b in belege):
            raise ChainError(f"{where} ({key}): draft belege must be a list of objects")
        row["draft"] = {"text": text, "text_lang": lang, "belege": belege}
    return row


def _transition(raw, number: int, rows: dict) -> dict:
    where = f"transition {number}"
    if not isinstance(raw, dict):
        raise ChainError(f"{where} is not a JSON object")
    extra = set(raw) - {"from", "to", "type", "note", "roles"}
    if extra:
        raise ChainError(f"{where} has unknown fields: {', '.join(sorted(extra))}")
    sources = _keys(raw.get("from"), f"{where} from", rows)
    target = raw.get("to")
    if not isinstance(target, str) or target not in rows:
        raise ChainError(f"{where} to names {target!r}, which is not a row key")
    if target in sources:
        raise ChainError(f"{where} leads from {target!r} to itself")
    if raw.get("type") not in TYPES:
        raise ChainError(f"{where} type must be one of {', '.join(TYPES)}")
    note = raw.get("note")
    if note is not None:
        _text(note, f"{where} note")
    roles = _roles(raw.get("roles"), f"{where} roles", {*sources, target})
    return {"from": sources, "to": target, "type": raw["type"], "note": note, "roles": roles,
            "index": number}


def _families(value, rows: dict) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ChainError("families must be a list")
    if len(value) > len(PALETTE):
        raise ChainError(f"{len(value)} term families, but only {len(PALETTE)} distinguishable "
                         "colours: split the argument into shorter chains")
    out, names, taken = [], set(), {}
    for number, raw in enumerate(value, 1):
        where = f"family {number}"
        if not isinstance(raw, dict) or set(raw) - {"name", "color", "spans"}:
            raise ChainError(f"{where} must be {{\"name\", \"color\" (optional), \"spans\"}}")
        name = _text(raw.get("name"), f"{where} name")
        if name in names:
            raise ChainError(f"{where}: the name {name!r} is used twice")
        names.add(name)
        color = raw.get("color")
        if color is not None:
            if not isinstance(color, int) or isinstance(color, bool) or not 1 <= color <= 8:
                raise ChainError(f"{where} ({name}): color must be a whole number 1..8")
            if color in taken:
                raise ChainError(f"{where} ({name}): colour {color} is already {taken[color]!r}")
            taken[color] = name
        spans = raw.get("spans")
        if not isinstance(spans, dict) or not spans:
            raise ChainError(f"{where} ({name}): spans must be an object of row key -> surfaces")
        for key, surfaces in spans.items():
            if key not in rows and key != CONCLUSION:
                raise ChainError(f"{where} ({name}) spans name {key!r}, which is not a row key")
            if (not isinstance(surfaces, list) or not surfaces
                    or not all(isinstance(s, str) and s.strip() for s in surfaces)):
                raise ChainError(f"{where} ({name}) spans of {key!r} must be non-empty strings")
        out.append({"name": name, "color": color, "spans": spans})
    free = [c for c in range(1, len(PALETTE) + 1) if c not in taken]
    for family in out:  # colours without a number, in order of first use
        if family["color"] is None:
            family["color"] = free.pop(0)
        family["hex"] = PALETTE[family["color"] - 1][1]
        family["hue"] = PALETTE[family["color"] - 1][0]
    return out


def _wording(value, rows: dict, conclusion: dict | None) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ChainError("wording must be an object of row key -> 'sha256:<hex>'")
    for key, digest in value.items():
        if key == CONCLUSION and conclusion and conclusion.get("ref"):
            pass  # a conclusion in the waiting room: its current Fassung, like a ref row
        elif key not in rows:
            raise ChainError(f"wording names {key!r}, which is not a row key")
        elif rows[key]["kind"] == "draft":
            raise ChainError(f"wording of {key!r}: a draft carries its wording in the file")
        if not isinstance(digest, str) or not HASH.match(digest):
            raise ChainError(f"wording of {key!r} must be 'sha256:' and 64 lowercase hex digits")
    return dict(value)


def _conclusion(value, rows: dict) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"ref", "text", "text_lang", "from", "open", "roles"}:
        raise ChainError("conclusion must be {ref, from, open, roles (optional)}")
    ref, text, lang = None, None, None
    if "ref" in value:
        if "text" in value or "text_lang" in value:
            raise ChainError("the conclusion names a draft (ref) and so holds no text of its own")
        ref = _ref(value["ref"], "conclusion")
        for row in rows.values():
            if row.get("ref") and (list_stem(row["ref"]["list"]), row["ref"]["label"]) == (
                    list_stem(ref["list"]), ref["label"]):
                raise ChainError(f"the conclusion repeats the draft of row {row['key']!r}")
    else:  # the older form: the agent's own sentence
        text = _text(value.get("text"), "conclusion text")
        lang = value.get("text_lang", "de")
        if lang not in LANGS:
            raise ChainError(f"conclusion text_lang must be one of {', '.join(LANGS)}")
    sources = _keys(value.get("from"), "conclusion from", rows)
    open_ = value.get("open", [])
    if not isinstance(open_, list) or not all(isinstance(o, str) and o.strip() for o in open_):
        raise ChainError("conclusion open must be a list of non-empty strings")
    roles = _roles(value.get("roles"), "conclusion roles", {*sources, CONCLUSION})
    return {"ref": ref, "text": text, "text_lang": lang, "from": sources, "open": open_,
            "roles": roles}


def parse_chain(raw: str, name: str) -> dict:
    """The chain, checked whole; ChainError names the first fault."""
    if not raw.strip():
        raise ChainError("the chain file is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ChainError(f"the chain file is not JSON: {error}") from error
    if not isinstance(data, dict):
        raise ChainError("the chain must be a JSON object")
    extra = set(data) - TOP_KEYS
    if extra:
        raise ChainError(f"unknown fields: {', '.join(sorted(extra))}")
    title = data.get("title", name)
    _text(title, "title")
    origin = data.get("origin", "")
    _text(origin, "origin", empty=True)
    if not isinstance(data.get("rows"), list) or not data["rows"]:
        raise ChainError("rows must be a non-empty list")
    rows: dict[str, dict] = {}
    seen: dict[str, str] = {}
    for number, raw_row in enumerate(data["rows"], 1):
        row = _row(raw_row, number, rows)
        ident = row.get("id") or (row["ref"]["list"] + "#" + row["ref"]["label"]
                                  if "ref" in row else None)
        if ident and ident in seen:
            raise ChainError(f"row {number} ({row['key']}) repeats {ident}, already row {seen[ident]!r}")
        if ident:
            seen[ident] = row["key"]
        rows[row["key"]] = row
    transitions = data.get("transitions", [])
    if not isinstance(transitions, list):
        raise ChainError("transitions must be a list")
    conclusion = _conclusion(data.get("conclusion"), rows)
    return {
        "title": title,
        "origin": origin,
        "rows": list(rows.values()),
        "transitions": [_transition(t, n, rows) for n, t in enumerate(transitions, 1)],
        "families": _families(data.get("families"), rows),
        "wording": _wording(data.get("wording"), rows, conclusion),
        "conclusion": conclusion,
    }


def read_chain(chains_dir: Path, name: str) -> tuple[Path, dict]:
    path = find_chain(chains_dir, name)
    return path, parse_chain(path.read_text(encoding="utf-8"), name)
