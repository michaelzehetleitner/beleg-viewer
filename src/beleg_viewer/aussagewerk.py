"""The Aussagewerk, only through its door: three read verbs and one write verb.

The door is called with one of three read verbs (READ_VERBS; every other verb, every flag
outside the verb's allow-list and any `--write` is refused before a process starts):

    python3 <door> [--store <store>] belege --doc <doc_id> [--all] --json
    python3 <door> [--store <store>] statement show <id>... --full --json
    python3 <door> [--store <store>] waiting status <list> --json

and with one write verb, exactly so, the request on standard input (the runtime boundary: the owner's
new Fassung of a waiting-room draft; `reword` checks the request before a process starts):

    python3 <door> [--store <store>] waiting reword - --write --json

`read_statements_of_paper` calls the first

and returns the door's object unchanged in shape:

    {"doc_id", "scope": "discussable"|"all", "outside_scope": int,
     "statements": [{"id", "text", "text_lang", "status", "kind",
                     "belege_here": [passage | table cell], "belege_elsewhere": [...]}]}

plus a `source` block saying where the answer came from and what it cost. The door path and
the store path are settings (see README.md). When the door has no such verb, a fixture file
`<doc_id>.json` of the same shape is read from a fixture directory, if one is configured;
otherwise the answer is empty and says why — an empty answer is never presented as "no statements there".

Nothing here writes a file. The read verbs only read the store;
the write verb hands the owner's sentence to the door, which appends it in the waiting room or refuses.

`show_statements` and `waiting_status` serve agent chains (chains.py): the full statement
objects of the given ids (always `--full`: quotes are trimmed at 200 characters otherwise) and
one waiting list's review state. When a fixture directory is configured they read
`statement-show.json` and `waiting-status-<list>.json` from it instead of calling the door
(same shape as the door's answer); when the door is missing and no fixtures are configured the
answer is empty and says why.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .profile import OWNER_TOKEN

DISCUSSABLE = ("proposed", "attested", "corrected", "conjectured")
DOC_ID = re.compile(r"^zot_[0-9a-f]{16}$")
TIMEOUT_S = 30


@dataclass(frozen=True)
class AussagewerkSettings:
    door: Path | None  # system/aussagewerk.py of an Aussagewerk checkout
    store: Path | None = None  # --store, when the door's checkout has no store of its own
    fixtures: Path | None = None  # <doc_id>.json in the door's shape, used when the verb is missing
    python: str = "python3"
    owner: str = OWNER_TOKEN  # person.owner_token: the `by` of the owner's Fassung (profile.py)


def _empty(doc_id: str, include_all: bool, why: str, **source) -> dict:
    return {
        "doc_id": doc_id,
        "scope": "all" if include_all else "discussable",
        "outside_scope": 0,
        "statements": [],
        "source": {"kind": "unavailable", "message": why, **source},
    }


def _read_fixture(settings: AussagewerkSettings, doc_id: str, include_all: bool, why: str) -> dict:
    path = settings.fixtures / f"{doc_id}.json" if settings.fixtures else None
    if path is None or not path.is_file():
        return _empty(doc_id, include_all, why)
    data = json.loads(path.read_text(encoding="utf-8"))
    statements = data.get("statements", [])
    left_out = 0
    if not include_all and data.get("scope") == "all":
        kept = [s for s in statements if s.get("status") in DISCUSSABLE]
        left_out = len(statements) - len(kept)
        statements = kept
    return {
        "doc_id": doc_id,
        "scope": "all" if include_all else "discussable",
        "outside_scope": data.get("outside_scope", 0) + left_out,
        "statements": statements,
        "source": {"kind": "fixture", "path": str(path), "message": why},
    }


# The door's read verbs this viewer may call, each with the flags it may pass (a flag that takes
# a value is followed by it). Nothing else crosses: no other verb, no other flag, no --write.
READ_VERBS: dict[tuple[str, ...], dict[str, bool]] = {
    ("belege",): {"--doc": True, "--all": False, "--json": False},
    ("statement", "show"): {"--full": False, "--json": False},
    ("waiting", "status"): {"--json": False},
}
STATEMENT_ID = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,15}-[A-Za-z0-9]{1,16}$")
LIST_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,179}$")


# The one write verb (the runtime boundary): exactly these words; the request on standard input.
WRITE_VERB = ("waiting", "reword")
WRITE_ARGS = ("-", "--write", "--json")
REWORD_KEYS = ("name", "label", "based_on", "text", "text_lang", "by", "where", "where_detail")
REWORD_WHERE = ("viewer", "forschungsbank")  # a note card, a chain row
DRAFT_LABEL = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
SENTENCE_LENGTH = 4000
DETAIL_LENGTH = 300


class DoorRefusal(ValueError):
    """A door call this viewer does not make: a verb or flag outside READ_VERBS and WRITE_VERB,
    `--write` with a read verb, or a Fassung request the viewer does not send."""


def read_command(settings: AussagewerkSettings, verb: tuple[str, ...], args: list[str]) -> list[str]:
    """The command line for one read verb; refuses anything else before a process starts."""
    if verb not in READ_VERBS:
        raise DoorRefusal(f"not a read verb this viewer calls: {' '.join(verb)!r}")
    flags = READ_VERBS[verb]
    expect_value = False
    for arg in args:
        if not isinstance(arg, str):
            raise DoorRefusal(f"not a command-line word: {arg!r}")
        if arg == "--write" or arg.startswith("--write="):
            raise DoorRefusal("--write is never passed to the door")
        if expect_value:
            if arg.startswith("-"):
                raise DoorRefusal(f"a flag where a value belongs: {arg!r}")
            expect_value = False
        elif arg.startswith("-"):
            if arg not in flags:
                raise DoorRefusal(f"flag {arg!r} is not allowed with {' '.join(verb)!r}")
            expect_value = flags[arg]
    if expect_value:
        raise DoorRefusal("a flag lacks its value")
    command = [settings.python, str(settings.door)]
    if settings.store is not None:
        command += ["--store", str(settings.store)]
    return command + list(verb) + list(args)


def write_command(settings: AussagewerkSettings, verb: tuple[str, ...], args: list[str]) -> list[str]:
    """The command line of the one write verb, with exactly its flags; refuses anything else."""
    if tuple(verb) != WRITE_VERB:
        raise DoorRefusal(f"not the write verb this viewer calls: {' '.join(verb)!r}")
    if list(args) != list(WRITE_ARGS):
        raise DoorRefusal(f"{' '.join(WRITE_VERB)} is called with exactly {' '.join(WRITE_ARGS)}")
    command = [settings.python, str(settings.door)]
    if settings.store is not None:
        command += ["--store", str(settings.store)]
    return command + list(WRITE_VERB) + list(WRITE_ARGS)


def door_command(settings: AussagewerkSettings, doc_id: str, include_all: bool) -> list[str]:
    return read_command(settings, ("belege",),
                        ["--doc", doc_id, *(["--all"] if include_all else []), "--json"])


def _run(settings: AussagewerkSettings, command: list[str],
         stdin: str | None = None) -> tuple[int | None, str, str, int]:
    """Run one door call; (returncode or None when it did not run, stdout, stderr or error, ms)."""
    started = time.perf_counter()
    try:
        done = subprocess.run(
            command, cwd=settings.door.parent.parent, capture_output=True, text=True,
            timeout=TIMEOUT_S, check=False, input=stdin,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, "", str(error), round((time.perf_counter() - started) * 1000)
    return done.returncode, done.stdout, done.stderr, round((time.perf_counter() - started) * 1000)


def read_statements_of_paper(
    settings: AussagewerkSettings, doc_id: str, *, include_all: bool = False
) -> dict:
    """Every statement with a Beleg in `doc_id`, in the door's shape, plus `source`."""
    if not DOC_ID.match(doc_id):
        raise ValueError(f"not a Belegwerk document id: {doc_id!r}")
    if settings.door is None or not settings.door.is_file():
        return _read_fixture(settings, doc_id, include_all,
                             f"no Aussagewerk door at {settings.door}")
    command = door_command(settings, doc_id, include_all)
    returncode, stdout, stderr, wall_ms = _run(settings, command)
    if returncode is None:
        return _empty(doc_id, include_all, f"the door did not answer: {stderr}")
    if returncode != 0:
        if "invalid choice: 'belege'" in stderr:
            return _read_fixture(settings, doc_id, include_all,
                                 "this Aussagewerk door has no 'belege' verb yet")
        tail = (stderr.strip().splitlines() or ["(no message)"])[-1]
        return _empty(doc_id, include_all, f"the door refused: {tail}", wall_ms=wall_ms)
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as error:
        return _empty(doc_id, include_all, f"the door's answer is not JSON: {error}",
                      wall_ms=wall_ms)
    data.setdefault("scope", "all" if include_all else "discussable")
    data.setdefault("outside_scope", 0)
    data.setdefault("statements", [])
    data["source"] = {"kind": "door", "command": " ".join(command[1:]), "wall_ms": wall_ms}
    return data


def is_table_beleg(beleg: dict) -> bool:
    return "table_index" in beleg and "text_start" not in beleg


# --- statements by id and waiting lists, for agent chains -------------------------------------

def _dangling(statement_id: str) -> dict:
    """The door's object for an id no statement has (presenter.dangling_node)."""
    return {"id": statement_id, "available": False, "text": None, "status": None,
            "discussable": None, "statement_author": None, "kind": None, "home": None,
            "derivation": None, "note": None, "metadata": {}, "belege": [],
            "negative_findings": [], "links": [], "chain": None}


def _unavailable_answer(ids: list[str], why: str, **source) -> dict:
    return {"roots": ids, "depth": 0, "nodes": [], "edges": [], "warnings": [],
            "source": {"kind": "unavailable", "message": why, **source}}


def show_statements(settings: AussagewerkSettings, ids: list[str]) -> dict:
    """`statement show <ids> --full --json`: the door's answer, plus `source` (kind, wall_ms).

    From the fixture `statement-show.json` when fixtures are configured: its nodes for the ids
    asked, and for an id it lacks the object the door gives an unknown id, with its warning."""
    ids = list(dict.fromkeys(ids))
    for statement_id in ids:
        if not STATEMENT_ID.match(statement_id):
            raise DoorRefusal(f"not a statement id: {statement_id!r}")
    if not ids:
        return {"roots": [], "depth": 0, "nodes": [], "edges": [], "warnings": [],
                "source": {"kind": "none", "wall_ms": 0}}
    if settings.fixtures is not None:
        path = settings.fixtures / "statement-show.json"
        if not path.is_file():
            return _unavailable_answer(ids, f"no fixture {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        by_id = {node.get("id"): node for node in data.get("nodes", [])}
        unknown = [i for i in ids if i not in by_id]
        return {"roots": ids, "depth": 0,
                "nodes": [by_id.get(i) or _dangling(i) for i in ids], "edges": [],
                "warnings": [f"{i}: no statement with this id in this store" for i in unknown],
                "source": {"kind": "fixture", "path": str(path), "wall_ms": 0}}
    if settings.door is None or not settings.door.is_file():
        return _unavailable_answer(ids, f"no Aussagewerk door at {settings.door}")
    command = read_command(settings, ("statement", "show"), [*ids, "--full", "--json"])
    returncode, stdout, stderr, wall_ms = _run(settings, command)
    if returncode != 0:
        tail = (stderr.strip().splitlines() or ["(no message)"])[-1]
        return _unavailable_answer(ids, f"the door refused: {tail}", wall_ms=wall_ms)
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as error:
        return _unavailable_answer(ids, f"the door's answer is not JSON: {error}", wall_ms=wall_ms)
    data["source"] = {"kind": "door", "command": " ".join(command[1:]), "wall_ms": wall_ms}
    return data


def list_stem(name: str) -> str:
    return name[:-3] if name.lower().endswith(".md") else name


def waiting_status(settings: AussagewerkSettings, name: str) -> dict:
    """`waiting status <list> --json`: the list's drafts and their states, plus `source`.

    The door answers a missing list with `ok` false and `state` "missing" (and exit code 1);
    that answer is passed on as it is. From `waiting-status-<list>.json` with fixtures."""
    if not LIST_NAME.match(name or "") or ".." in name:
        raise DoorRefusal(f"not a waiting-list name: {name!r}")
    unavailable = {"ok": False, "name": name, "state": "unavailable", "drafts": [],
                   "problems": []}
    if settings.fixtures is not None:
        path = settings.fixtures / f"waiting-status-{list_stem(name)}.json"
        if not path.is_file():
            return {**unavailable, "state": "missing",
                    "problems": [f"no waiting or harvested list named {name!r} (fixtures)"],
                    "source": {"kind": "fixture", "path": str(path), "wall_ms": 0}}
        data = json.loads(path.read_text(encoding="utf-8"))
        data["source"] = {"kind": "fixture", "path": str(path), "wall_ms": 0}
        return data
    if settings.door is None or not settings.door.is_file():
        return {**unavailable, "problems": [f"no Aussagewerk door at {settings.door}"],
                "source": {"kind": "unavailable", "wall_ms": 0}}
    command = read_command(settings, ("waiting", "status"), [name, "--json"])
    _returncode, stdout, stderr, wall_ms = _run(settings, command)  # exit 1 still answers JSON
    source = {"kind": "door", "command": " ".join(command[1:]), "wall_ms": wall_ms}
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        tail = (stderr.strip().splitlines() or ["(no message)"])[-1]
        return {**unavailable, "problems": [f"the door refused: {tail}"], "source": source}
    if not isinstance(data, dict):
        return {**unavailable, "problems": ["the door's answer is not an object"],
                "source": source}
    data["source"] = source
    return data


# --- the one write: the owner's new Fassung of a waiting-room draft ----------------------------------

def check_reword(request, owner: str) -> dict:
    """The request as the door takes it (`waiting reword --help`), or DoorRefusal: always
    `by: <owner>` (the profile's person.owner_token; legacy installations may use mz), `where` a note card
    (viewer) or a chain row (forschungsbank)."""
    if not isinstance(request, dict):
        raise DoorRefusal("a Fassung request is one JSON object")
    unknown = set(request) - set(REWORD_KEYS)
    if unknown:
        raise DoorRefusal("unknown keys in a Fassung request: " + ", ".join(sorted(map(str, unknown))))
    name, label = request.get("name"), request.get("label")
    if not isinstance(name, str) or not LIST_NAME.match(name) or ".." in name:
        raise DoorRefusal(f"not a waiting-list name: {name!r}")
    if not isinstance(label, str) or not DRAFT_LABEL.match(label):
        raise DoorRefusal(f"not a draft's label: {label!r}")
    based_on = request.get("based_on")
    if not isinstance(based_on, int) or isinstance(based_on, bool) or based_on < 1:
        raise DoorRefusal("based_on must be the number of the Fassung shown (1 or more)")
    text = request.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > SENTENCE_LENGTH:
        raise DoorRefusal(f"text must be a sentence of at most {SENTENCE_LENGTH} characters")
    if request.get("text_lang", "de") not in ("de", "en"):
        raise DoorRefusal("text_lang must be de or en")
    if request.get("by") != owner:
        raise DoorRefusal(f"the viewer writes its owner's Fassung only: by must be {owner}")
    if request.get("where") not in REWORD_WHERE:
        raise DoorRefusal("where must be " + " or ".join(REWORD_WHERE))
    detail = request.get("where_detail")
    if detail is not None and (not isinstance(detail, str) or len(detail) > DETAIL_LENGTH):
        raise DoorRefusal(f"where_detail must be text of at most {DETAIL_LENGTH} characters")
    return {key: request[key] for key in REWORD_KEYS if key in request}


def reword(settings: AussagewerkSettings, request: dict) -> dict:
    """`waiting reword - --write --json` with the owner's Fassung on stdin: the door's answer unchanged
    (state written, unchanged, conflict, refused, missing, invalid, error), plus `source`; state
    "unavailable" when no door answers (fixtures, a missing door, no JSON)."""
    request = check_reword(request, settings.owner)
    def unavailable(why: str, **source) -> dict:
        return {"ok": False, "state": "unavailable", "written": False, "name": request["name"],
                "label": request["label"], "problems": [why], "warnings": [], "current": None,
                "source": {"kind": "unavailable", **source}}
    if settings.fixtures is not None:
        return unavailable("the viewer reads fixtures (--aussagewerk-fixtures): no Fassung can "
                           "be written", wall_ms=0)
    if settings.door is None or not settings.door.is_file():
        return unavailable(f"no Aussagewerk door at {settings.door}", wall_ms=0)
    command = write_command(settings, WRITE_VERB, list(WRITE_ARGS))
    returncode, stdout, stderr, wall_ms = _run(settings, command,
                                               stdin=json.dumps(request, ensure_ascii=False))
    source = {"kind": "door", "command": " ".join(command[1:]), "wall_ms": wall_ms,
              "returncode": returncode}
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        tail = (stderr.strip().splitlines() or ["(no message)"])[-1]
        return {**unavailable(f"the door did not answer: {tail}"), "source": {**source, "kind": "failed"}}
    if not isinstance(data, dict) or "state" not in data:
        return {**unavailable("the door's answer is not a reword answer"),
                "source": {**source, "kind": "failed"}}
    data["source"] = source
    return data
