"""A waiting draft's wordings and the owner's new wording handed to the door.

Current and historical wordings come from `waiting status`. This module prepares
the guarded `waiting reword` request and writes no file. The owner role comes from
`person.owner_token`; legacy `mz` role values remain valid for existing stores."""

from __future__ import annotations

from pathlib import Path

from .aussagewerk import DoorRefusal, list_stem

PAGE_KEYS = {"list", "label", "based_on", "text", "text_lang", "where", "note", "chain"}
OPEN_STATES = ("unreviewed", "marked")


def _refs_of_note(notes_dir: Path, name: str) -> set[tuple[str, str]]:
    from .notes import find_note, parse_note

    path = find_note(notes_dir, name)
    note = parse_note(path.read_text(encoding="utf-8"), name)
    return {(list_stem(b["ref"]["list"]), b["ref"]["label"])
            for b in note["boxes"] if b["kind"] == "ref"}


def _refs_of_chain(chains_dir: Path | None, name: str) -> set[tuple[str, str]]:
    from .chains import ChainError, read_chain

    if chains_dir is None:
        raise ChainError("no chains folder configured (--chains)")
    _path, chain = read_chain(chains_dir, name)
    refs = [row["ref"] for row in chain["rows"] if row["kind"] == "ref"]
    if chain["conclusion"] and chain["conclusion"].get("ref"):
        refs.append(chain["conclusion"]["ref"])
    return {(list_stem(ref["list"]), ref["label"]) for ref in refs}


def door_request(body, notes_dir: Path, chains_dir: Path | None, owner: str) -> dict:
    """The page's request as the door takes it, or DoorRefusal (the note or chain missing or not
    naming the draft raises NoteError / ChainError)."""
    if not isinstance(body, dict):
        raise DoorRefusal("the request must be one JSON object")
    unknown = set(body) - PAGE_KEYS
    if unknown:
        raise DoorRefusal("unknown keys: " + ", ".join(sorted(map(str, unknown))))
    where = body.get("where")
    if where == "viewer" and isinstance(body.get("note"), str) and "chain" not in body:
        refs, detail = _refs_of_note(notes_dir, body["note"]), f"Notiz {body['note']}"
    elif where == "forschungsbank" and isinstance(body.get("chain"), str) and "note" not in body:
        refs, detail = _refs_of_chain(chains_dir, body["chain"]), f"Kette {body['chain']}"
    else:
        raise DoorRefusal("where is viewer with a note, or forschungsbank with a chain")
    name, label = body.get("list"), body.get("label")
    if not isinstance(name, str) or not isinstance(label, str) or (list_stem(name), label) not in refs:
        raise DoorRefusal(f"{detail} names no draft {name!r} · {label!r} by ref")
    request = {"name": name, "label": label, "based_on": body.get("based_on"),
               "text": body.get("text"), "by": owner, "where": where, "where_detail": detail}
    if "text_lang" in body:
        request["text_lang"] = body["text_lang"]
    return request


def draft_view(status: dict, name: str, label: str) -> dict:
    """One draft as a note card or a chain row shows it: its state in words, whether the owner may
    write a new Fassung, the current Fassung and the earlier ones. `found` is False when the
    list or the draft could not be read (then `problem` says why)."""
    view = {"list": name, "label": label, "found": False, "state": None, "state_text": None,
            "editable": False, "wording": None, "wordings": [], "text": None, "text_lang": None,
            "statement_id": None, "werkbank_url": None, "mark_lapsed": False, "belege": [],
            "origin": None, "problem": None}
    drafts = {d.get("label"): d for d in status.get("drafts") or [] if isinstance(d, dict)}
    draft = drafts.get(label)
    if draft is None:
        if status.get("state") == "missing" or drafts:
            problem = f"nicht gefunden · {name} · {label}"
        else:
            problem = f"Warteraum nicht lesbar · {name}: {(status.get('problems') or [''])[0]}"
        return {**view, "problem": problem.rstrip(": ")}
    record = draft.get("record") or {}
    state = draft.get("state")
    wordings = [w for w in draft.get("wordings") or [] if isinstance(w, dict)]
    view.update(found=True, state=state, text=draft.get("text") or record.get("text"),
                text_lang=draft.get("text_lang") or record.get("text_lang"),
                wording=draft.get("wording") or (wordings[-1].get("wording") if wordings else 1),
                wordings=wordings, statement_id=draft.get("statement_id"),
                werkbank_url=draft.get("werkbank_url"), mark_lapsed=bool(draft.get("mark_lapsed")),
                belege=[b for b in record.get("belege") or [] if isinstance(b, dict)],
                origin=record.get("origin"))
    harvested = status.get("state") == "harvested"
    if state in OPEN_STATES:
        view["state_text"] = "Entwurf im Warteraum" + (" · vorgemerkt" if state == "marked" else "")
        view["editable"] = not harvested and "wording" in draft
        if harvested:
            view["state_text"] += " · Liste abgeschlossen"
        elif "wording" not in draft:  # a door before Fassungen (brief version 6)
            view["state_text"] += " · diese Aussagewerk-Tür kennt noch keine Fassungen"
    elif state == "entered":
        view["state_text"] = f"eingetragen als {draft.get('statement_id') or '?'}"
    elif state == "replaced":
        view["state_text"] = f"Entwurf ersetzt durch {draft.get('replaced_by') or '?'}"
    elif state == "closed":
        reason = draft.get("closed_reason")
        view["state_text"] = "Entwurf geschlossen" + (f" ({reason})" if reason else "")
    else:
        view["state_text"] = f"Warteraum: Zustand {state!r}"
    return view
