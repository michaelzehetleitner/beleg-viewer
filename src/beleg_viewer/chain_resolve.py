"""Resolve a chain's references through Aussagewerk and check every evidence quote.

Stored statements use `statement show`; waiting references use `waiting status`.
The viewer preserves missing, unverified, and mismatching evidence distinctly."""

from __future__ import annotations

import time
from pathlib import Path

from . import chain_labels as cl
from .aussagewerk import list_stem, show_statements, waiting_status
from .chains import CONCLUSION, read_chain, wording_hash
from .fassungen import draft_view
from .library import Library, NotFound
from .notes import check_beleg, ingestion_shape
from .wording import capital, say


class Reads:
    """The Belegwerk reads one request makes, counted and timed."""

    def __init__(self, library: Library, variant: str = "research"):
        self.library = library
        self.variant = variant  # domain.variant: the words of the messages (wording.py)
        self.text_reads = self.table_reads = self.locate_reads = 0
        self.ms = 0.0

    def card(self, beleg: dict, row_key: str, position: int, source: str,
             statement_id: str | None) -> dict:
        started = time.perf_counter()
        try:
            return self._card(beleg, row_key, position, source, statement_id)
        finally:
            self.ms += (time.perf_counter() - started) * 1000

    def _card(self, beleg, row_key, position, source, statement_id) -> dict:
        doc_id = beleg.get("doc_id")
        card = {"key": f"{row_key}:{position}", "row": row_key, "source": source,
                "doc_id": doc_id, "work": None, "kind": "unplaced", "start": None, "end": None,
                "pages": [], "printed": [], "quote": beleg.get("quote"), "matches": None,
                "diff": None, "message": None, "link": None}
        shaped = ingestion_shape(beleg)
        is_cell = "table" in shaped and "text_start" not in shaped
        if not doc_id or (not is_cell and shaped.get("text_start") is None):
            return {**card, "message": "Beleg ohne Zeichenbereich (ältere Form): nicht prüfbar"}
        try:
            card["work"] = self.library.work(doc_id)
        except NotFound:
            return {**card, "work": beleg.get("work"),
                    "message": say(self.variant, "work_missing", doc_id=doc_id)}
        if is_cell:
            self.table_reads += 1
        else:
            self.text_reads += 1
        checked = check_beleg(self.library, shaped)
        card.update(kind=checked["kind"], matches=checked["matches"], diff=checked.get("diff"),
                    message=checked.get("message"))
        if is_cell:
            cell = checked.get("cell")
            card["quote"] = shaped.get("value")
            card["table"] = {"index": shaped.get("table"), "row": shaped.get("row"),
                             "column": shaped.get("column")}
            if cell is not None:
                card["pages"] = [cell.page_index]
                card["printed"] = self.library.printed_of(doc_id, [cell.page_index])
            card["link"] = (f"/viewer/{doc_id}#aussage={statement_id}" if statement_id
                            else f"/viewer/{doc_id}#kapitel")
            return card
        if checked.get("start") is not None:
            start, end = checked["start"], checked["end"]
            card.update(start=start, end=end, link=f"/viewer/{doc_id}#stelle={start}:{end}")
            self.locate_reads += 1
            card["pages"] = self.library.pages_of_range(doc_id, start, end)
            card["printed"] = self.library.printed_of(doc_id, card["pages"])
        return card


def _ref_row(row: dict, status: dict) -> dict:
    """A ref row after `waiting status`: stored (entered), waiting, or missing — never presented
    as 'noch nicht im Aussagewerk' unless it waits."""
    ref = dict(row["ref"])
    label, name = ref["label"], ref["list"]
    drafts = {d.get("label"): d for d in status.get("drafts") or []}
    if not drafts and status.get("state") in ("missing", "unavailable", "invalid", "conflict", "error"):
        problem = (status.get("problems") or [""])[0]
        if status.get("state") == "missing":
            return {**row, "kind": "missing", "ref": ref, "missing": "nicht gefunden",
                    "missing_text": f"nicht gefunden · Liste {name}"}
        return {**row, "kind": "missing", "ref": ref, "missing": "nicht lesbar",
                "missing_text": f"Warteraum nicht lesbar · {name}: {problem}".rstrip(": ")}
    draft = drafts.get(label)
    if draft is None:
        return {**row, "kind": "missing", "ref": ref, "missing": "nicht gefunden",
                "missing_text": f"nicht gefunden · {name} · {label}"}
    record = draft.get("record") or {}
    ref.update(state=draft.get("state"), werkbank_url=draft.get("werkbank_url"),
               statement_id=draft.get("statement_id"))
    view = draft_view(status, name, label)
    base = {**row, "ref": ref, "text": draft.get("text") or record.get("text"),
            "lang": draft.get("text_lang") or record.get("text_lang"),
            "fassung": {k: v for k, v in view.items() if k not in ("belege", "origin")}}
    state = draft.get("state")
    if state == "entered" and draft.get("statement_id"):
        return {**base, "kind": "stored", "id": draft["statement_id"]}
    if state == "replaced":
        return {**base, "kind": "missing", "missing": "ersetzt",
                "missing_text": f"Entwurf ersetzt · {name} · {label} → {draft.get('replaced_by')}"}
    if state == "closed":
        reason = draft.get("closed_reason")
        return {**base, "kind": "missing", "missing": "geschlossen",
                "missing_text": f"Entwurf geschlossen · {name} · {label}"
                                + (f" ({reason})" if reason else "")}
    if state in ("unreviewed", "marked"):
        return {**base, "kind": "waiting", "belege_raw": list(record.get("belege") or []),
                "origin": record.get("origin")}
    return {**base, "kind": "missing", "missing": "nicht gefunden",
            "missing_text": f"Warteraum: Zustand {state!r} · {name} · {label}"}


def _stored_row(row: dict, node: dict | None, door_ok: bool, variant: str = "research") -> dict:
    if node is None or not node.get("available"):
        unknown = door_ok and node is not None
        why = say(variant, "no_entry") if unknown else "Aussagewerk nicht erreichbar"
        return {**row, "kind": "missing", "missing": why,
                "missing_text": (capital(why) if unknown else why) + f" · {row['id']}"}
    links = node.get("links") or []
    meta = node.get("metadata") or {}
    rests = any(link.get("direction") == "outgoing" and link.get("link_type") in cl.REST_TYPES
                for link in links)
    earlier = meta.get("text_original")
    return {**row, "kind": "stored", "text": node.get("text"), "lang": meta.get("text_lang"),
            "links": links, "status": node.get("status"), "discussable": node.get("discussable"),
            "ohne_beleg": not node.get("belege") and not rests,
            "belege_raw": list(node.get("belege") or []),
            "earlier_wording": earlier if earlier and earlier != node.get("text") else None,
            "origin": meta.get("origin"), "statement_kind": node.get("kind"),
            "author": node.get("statement_author")}


def ref_rows(chain: dict, lists: dict[str, dict]) -> list[dict]:
    """The rows with their refs resolved by the waiting room; id rows still bare."""
    rows = []
    for n, raw in enumerate(chain["rows"], 1):
        row = {"key": raw["key"], "n": n, "kind": raw["kind"], "id": raw.get("id"),
               "text": None, "lang": None, "links": [], "status": None, "discussable": None,
               "ohne_beleg": False, "missing": None, "missing_text": None,
               "ref": raw.get("ref"), "belege_raw": [], "earlier_wording": None,
               "origin": None, "notices": [], "fassung": None}
        if raw["kind"] == "draft":
            row.update(kind="draft", text=raw["draft"]["text"], lang=raw["draft"]["text_lang"],
                       belege_raw=list(raw["draft"]["belege"]))
        elif raw["kind"] == "ref":
            row = _ref_row(row, lists.get(list_stem(raw["ref"]["list"])) or {})
        else:
            row["kind"] = "stored"
        rows.append(row)
    return rows


def resolve_rows(chain: dict, answer: dict, lists: dict[str, dict],
                 variant: str = "research") -> list[dict]:
    """The chain's rows with what the door says of them (pure: door answers in, rows out)."""
    rows = ref_rows(chain, lists)
    door_ok = (answer.get("source") or {}).get("kind") in ("door", "fixture", "none")
    nodes = {node.get("id"): node for node in answer.get("nodes") or []}
    first_of: dict[str, int] = {}
    for i, row in enumerate(rows):
        if row["kind"] != "stored":
            continue
        rows[i] = _stored_row(row, nodes.get(row["id"]), door_ok, variant)
        if rows[i]["kind"] == "stored":
            if row["id"] in first_of:
                rows[i]["notices"].append({"kind": "duplicate",
                                           "text": f"dieselbe Aussage wie Zeile {first_of[row['id']]}"})
            else:
                first_of[row["id"]] = row["n"]
    return rows


def _tint_row(row: dict, families: list[dict], expected: str | None) -> dict:
    surfaces = [(i, s) for i, fam in enumerate(families) for s in fam["spans"].get(row["key"], [])]
    text = row.get("text")
    if not text:
        return {"segments": [], "notices": [
            {"kind": "span", "text": f"Markierung ohne Wortlaut: „{s}“"} for _, s in surfaces]}
    if expected and wording_hash(text) != expected:
        notices = [{"kind": "wording", "text": "Wortlaut geändert, seit die Kette geschrieben "
                    "wurde: Markierungen ausgesetzt; Übergänge der Kette am heutigen Wortlaut prüfen"}]
        notices += [{"kind": "span", "text": f"Markierung veraltet: „{s}“ ({families[i]['name']})"}
                    for i, s in surfaces]
        return {"segments": [[text, None]], "notices": notices, "stale": True}
    segments, missing = cl.tint(text, surfaces)
    fam_of = {s: families[i]["name"] for i, s in surfaces}
    return {"segments": segments, "notices": [
        {"kind": "span", "text": f"nicht im Wortlaut: „{s}“ ({fam_of[s]})"} for s in missing]}


def _conclusion_view(conclusion: dict, lists: dict[str, dict]) -> dict:
    """What the conclusion is now: the agent's own sentence (older form, `kind` text) or a draft
    of the waiting room: waiting, stored (entered) or missing, with its Fassungen."""
    if not conclusion.get("ref"):
        return {"kind": "text", "text": conclusion["text"], "lang": conclusion["text_lang"],
                "draft": None, "id": None, "belege_raw": [], "problem": None,
                "bestand": {"text": "Neu vorgeschlagen"}}
    ref = conclusion["ref"]
    view = draft_view(lists.get(list_stem(ref["list"])) or {}, ref["list"], ref["label"])
    out = {"kind": "waiting", "text": view["text"], "lang": view["text_lang"], "id": None,
           "draft": {k: v for k, v in view.items() if k not in ("belege", "origin")},
           "belege_raw": view["belege"], "problem": view["problem"],
           "bestand": {"text": "Entwurf im Warteraum", "detail": f"{ref['list']} · {ref['label']}"}}
    if not view["found"]:
        return {**out, "kind": "missing", "bestand": {"text": "Warteraum: nicht gefunden",
                                                      "detail": view["problem"]}}
    if view["state"] == "entered" and view["statement_id"]:
        return {**out, "kind": "stored", "id": view["statement_id"],
                "bestand": {"text": "Im Aussagewerk", "detail": view["statement_id"]}}
    if view["state"] not in ("unreviewed", "marked"):
        return {**out, "kind": "missing", "bestand": {"text": view["state_text"],
                                                      "detail": f"{ref['list']} · {ref['label']}"}}
    return out


def chain_payload(library: Library, settings, chains_dir: Path, name: str,
                  variant: str = "research") -> dict:
    """The chain as /api/kette/<name> answers it, its messages in the variant's words."""
    started = time.perf_counter()
    path, chain = read_chain(chains_dir, name)
    cost = {"door_ms": 0, "door_calls": 0, "waiting_ms": 0, "waiting_calls": 0}
    lists: dict[str, dict] = {}
    refs = [raw["ref"] for raw in chain["rows"] if raw["kind"] == "ref"]
    if chain["conclusion"] and chain["conclusion"].get("ref"):
        refs.append(chain["conclusion"]["ref"])
    for ref in refs:
        stem = list_stem(ref["list"])
        if stem not in lists:
            lists[stem] = waiting_status(settings, stem)
            cost["waiting_calls"] += 1
            cost["waiting_ms"] += (lists[stem].get("source") or {}).get("wall_ms") or 0
    concl = _conclusion_view(chain["conclusion"], lists) if chain["conclusion"] else None
    ids = [r["id"] for r in ref_rows(chain, lists) if r["kind"] == "stored"]
    if concl and concl["kind"] == "stored" and concl["id"] not in ids:
        ids.append(concl["id"])
    answer = show_statements(settings, ids)
    if ids and (answer.get("source") or {}).get("kind") != "none":
        cost["door_calls"] += 1
        cost["door_ms"] += (answer.get("source") or {}).get("wall_ms") or 0
    rows = resolve_rows(chain, answer, lists, variant)

    stored = cl.stored_relations(rows)
    claims = cl.claimed_relations(chain["transitions"], stored)
    cycles = cl.find_cycles(rows, stored, claims)
    labels = cl.overview(rows, stored, claims, cycles)
    if concl and concl["kind"] == "stored":  # the conclusion entered: the store's wording
        node = next((n for n in answer.get("nodes") or [] if n.get("id") == concl["id"]), None)
        if node and node.get("available"):
            concl.update(text=node.get("text"), belege_raw=list(node.get("belege") or []),
                         lang=(node.get("metadata") or {}).get("text_lang") or concl["lang"])
    blocks = cl.blocks(rows, stored, claims, chain["transitions"],
                       {**chain["conclusion"], "kind": concl["kind"], "id": concl["id"],
                        "bestand": concl["bestand"]} if concl else None)

    reads = Reads(library, variant)
    families = chain["families"]
    out_rows, counts = [], {"rows": len(rows), "stored": 0, "draft": 0, "waiting": 0,
                            "missing": 0, "belege": 0, "mismatch": 0, "unchecked": 0}
    for row in rows:
        counts[row["kind"]] += 1
        tinted = _tint_row(row, families, chain["wording"].get(row["key"]))
        cards = [reads.card(b, row["key"], i, {"stored": "store", "draft": "draft"}.get(
                     row["kind"], "waiting"), row["id"] if row["kind"] == "stored" else None)
                 for i, b in enumerate(row["belege_raw"]) if isinstance(b, dict)]
        counts["belege"] += len(cards)
        counts["mismatch"] += sum(1 for c in cards if c["matches"] is False and c["diff"])
        counts["unchecked"] += sum(1 for c in cards if c["matches"] is not True and not c["diff"])
        view = labels[row["key"]]
        out_rows.append({
            "key": row["key"], "n": row["n"], "kind": row["kind"], "id": row["id"],
            "text": row["text"], "lang": row["lang"], "segments": tinted["segments"],
            "markers": view["markers"], "labels": view["labels"], "outside": view["outside"],
            "notices": row["notices"] + view["notices"] + tinted["notices"],
            "bestand": cl.bestand(row), "earlier_wording": row.get("earlier_wording"),
            "details": {k: row.get(k) for k in ("origin", "statement_kind", "author", "ref",
                                                 "missing_text") if row.get(k)},
            "belege": cards, "draft": row.get("fassung"),
        })
    conclusion = None
    if chain["conclusion"]:
        c = chain["conclusion"]
        tinted = _tint_row({"key": CONCLUSION, "text": concl["text"]}, families,
                           chain["wording"].get(CONCLUSION))
        numbers = [next(r["n"] for r in rows if r["key"] == k) for k in c["from"]]
        source = "store" if concl["kind"] == "stored" else "waiting"
        cards = [reads.card(b, CONCLUSION, i, source, concl["id"])
                 for i, b in enumerate(concl["belege_raw"]) if isinstance(b, dict)]
        counts["belege"] += len(cards)
        counts["mismatch"] += sum(1 for card in cards if card["matches"] is False and card["diff"])
        conclusion = {"text": concl["text"], "lang": concl["lang"], "segments": tinted["segments"],
                      "notices": tinted["notices"], "from": sorted(numbers),
                      "title": f"Mögliche Folgerung aus {cl.span_of(numbers)}",
                      "open": c["open"], "kind": concl["kind"], "id": concl["id"],
                      "ref": c.get("ref"), "draft": concl["draft"], "problem": concl["problem"],
                      "bestand": concl["bestand"], "belege": cards}
    warnings = [f"Aussagewerk: {w}" for w in answer.get("warnings") or []]
    src = answer.get("source") or {}
    if src.get("kind") == "unavailable":
        warnings.insert(0, f"Aussagewerk nicht erreichbar: {src.get('message')}")
    for stem, status in lists.items():
        if (status.get("source") or {}).get("kind") == "unavailable":
            warnings.append(f"Warteraum nicht erreichbar ({stem}): {(status.get('problems') or [''])[0]}")
    num = {r["key"]: r["n"] for r in rows}
    for cycle in cycles:
        ring = [num[k] for k in cycle] + [num[cycle[0]]]
        warnings.append("Kreis in der Kette: " + " → ".join(map(str, ring)))
    cost.update(text_reads=reads.text_reads, table_reads=reads.table_reads,
                locate_reads=reads.locate_reads, check_ms=round(reads.ms),
                total_ms=round((time.perf_counter() - started) * 1000))
    return {
        "name": name, "file": path.name, "title": chain["title"], "origin": chain["origin"],
        "families": [{"index": i, "name": f["name"], "color": f["color"], "hex": f["hex"],
                      "hue": f["hue"]} for i, f in enumerate(families)],
        "rows": out_rows, "blocks": blocks, "conclusion": conclusion,
        "cycles": [[num[k] for k in cycle] for cycle in cycles], "warnings": warnings,
        "sources": {"statements": src,
                    "waiting": {stem: status.get("source") for stem, status in lists.items()}},
        "counts": counts, "cost": cost,
    }
