"""What a chain's rows say about each other: relations, labels, blocks, cycles, tints. Pure.

Input is the resolved rows (chain_resolve.py): each row {key, n, kind, id, text, links, status,
discussable, ohne_beleg, missing, ref, ...}, `kind` one of

    stored   a statement of the Aussagewerk (an id row, or a ref whose draft has entered)
    draft    the agent's own sentence in the chain file: not in the Aussagewerk
    waiting  a ref to a draft still in the waiting room (unreviewed or marked)
    missing  an unknown id, or a ref not found, replaced, closed or unreadable (`missing` says)

Stored relations come from the door's link previews only (at depth 0 `edges` is empty): every
node names its links from both sides, so a pair is rebuilt as (carrier, target, type). For
derived_from, supports and components the carrier rests on the target, and the arrow runs from
the target to the carrier (X → Y: X is the premise, the statement bearing Y out, or Y's
component). For qualifies, contradicts and merge_candidate the arrow runs from the carrier to the
target, as the door's phrase reads. Row order never makes a relation.
"""

from __future__ import annotations

REST_TYPES = ("derived_from", "supports", "components")
CLAIM_REST_TYPES = ("derived_from", "supports")
STATUS_WORDS = {"parked": "geparkt", "rejected": "abgelehnt"}
CONCLUSION = "conclusion"

# The door's phrases (system/door/presenter.py PHRASES), used where a side's own preview is
# not in the answer (the other statement is not a row of the chain).
PHRASES = {
    ("derived_from", "outgoing"): "abgeleitet aus", ("derived_from", "incoming"): "daraus abgeleitet",
    ("supports", "outgoing"): "gestützt durch", ("supports", "incoming"): "stützt",
    ("contradicts", "outgoing"): "widerspricht", ("contradicts", "incoming"): "widersprochen durch",
    ("qualifies", "outgoing"): "qualifiziert", ("qualifies", "incoming"): "qualifiziert durch",
    ("components", "outgoing"): "Bestandteile", ("components", "incoming"): "Bestandteil von",
    ("merge_candidate", "outgoing"): "Zusammenführung vorgeschlagen mit",
    ("merge_candidate", "incoming"): "Zusammenführung vorgeschlagen von",
}


# --- words ------------------------------------------------------------------------------------

def und(items) -> str:
    items = [str(i) for i in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " und " + items[-1]


def plus(items) -> str:
    return " + ".join(str(i) for i in items)


def span_of(numbers: list[int]) -> str:
    """'1–3' for three or more consecutive numbers, else '1 und 3'."""
    numbers = sorted(numbers)
    if len(numbers) >= 3 and numbers == list(range(numbers[0], numbers[-1] + 1)):
        return f"{numbers[0]}–{numbers[-1]}"
    return und(numbers)


def _as(link_type: str, count: int) -> str:
    return {"derived_from": "als Prämisse" + ("n" if count > 1 else ""),
            "supports": "als Beleg" + ("e" if count > 1 else ""),
            }.get(link_type, "")


def _aussage(numbers: list[int]) -> str:
    return ("Aussagen " if len(numbers) > 1 else "Aussage ") + und(numbers)


def is_proposal(row: dict) -> bool:
    return row["kind"] in ("draft", "waiting")


# --- relations --------------------------------------------------------------------------------

def stored_relations(rows: list[dict]) -> list[dict]:
    """Every stored link between two rows, once, as {src, dst, type, carrier, target, phrases}."""
    by_id = {}
    for row in rows:
        if row["kind"] == "stored" and row["id"] not in by_id:
            by_id[row["id"]] = row["key"]
    found: dict[tuple, dict] = {}
    for row in rows:
        if row["kind"] != "stored" or by_id.get(row["id"]) != row["key"]:
            continue
        for link in row.get("links") or []:
            other = by_id.get(link.get("id"))
            if other is None or other == row["key"]:
                continue
            outgoing = link.get("direction") == "outgoing"
            carrier, target = (row["key"], other) if outgoing else (other, row["key"])
            kind = link.get("link_type")
            entry = found.setdefault((carrier, target, kind), {
                "carrier": carrier, "target": target, "type": kind,
                "src": target if kind in REST_TYPES else carrier,
                "dst": carrier if kind in REST_TYPES else target,
                "rest": kind in REST_TYPES,
                "phrase_carrier": PHRASES.get((kind, "outgoing"), kind),
                "phrase_target": PHRASES.get((kind, "incoming"), kind),
            })
            entry["phrase_carrier" if outgoing else "phrase_target"] = link.get("phrase") or (
                entry["phrase_carrier" if outgoing else "phrase_target"])
    return list(found.values())


def claimed_relations(transitions: list[dict], stored: list[dict]) -> list[dict]:
    """Every (source, target) pair a transition of the file claims; a stored link for the same
    pair and direction covers it (the stored link wins)."""
    pairs = {(r["src"], r["dst"]): r for r in stored}
    out = []
    for t in transitions:
        for src in t["from"]:
            hit = pairs.get((src, t["to"]))
            out.append({"src": src, "dst": t["to"], "type": t["type"], "note": t.get("note"),
                        "index": t["index"], "covered": hit is not None,
                        "stored_type": hit["type"] if hit else None})
    return out


def outside_links(row: dict, chain_ids: set[str]) -> dict[str, list[dict]]:
    """What a stored row rests on outside the chain, per link type (its premises elsewhere)."""
    out: dict[str, list[dict]] = {}
    if row["kind"] != "stored":
        return out
    for link in row.get("links") or []:
        if (link.get("direction") == "outgoing" and link.get("link_type") in REST_TYPES
                and link.get("id") not in chain_ids):
            out.setdefault(link["link_type"], []).append({
                "id": link.get("id"), "text": link.get("text"), "phrase": link.get("phrase"),
                "available": link.get("available", True),
                "status_word": STATUS_WORDS.get(link.get("status") or ""),
            })
    return out


def find_cycles(rows: list[dict], stored: list[dict], claims: list[dict]) -> list[list[str]]:
    """Directed cycles over what rests on what, stored or claimed; each once, never followed
    twice (strongly connected components with more than one row)."""
    edges: dict[str, set[str]] = {r["key"]: set() for r in rows}
    for r in stored:
        if r["rest"]:
            edges[r["src"]].add(r["dst"])
    for c in claims:
        if c["type"] in CLAIM_REST_TYPES:
            edges[c["src"]].add(c["dst"])
    order = [r["key"] for r in rows]
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = [0]

    def visit(start: str) -> None:  # iterative Tarjan
        work = [(start, iter(sorted(edges[start], key=order.index)))]
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on.add(start)
        while work:
            node, it = work[-1]
            advanced = False
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter[0]
                    counter[0] += 1
                    stack.append(nxt)
                    on.add(nxt)
                    work.append((nxt, iter(sorted(edges[nxt], key=order.index))))
                    advanced = True
                    break
                if nxt in on:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                group = []
                while True:
                    member = stack.pop()
                    on.discard(member)
                    group.append(member)
                    if member == node:
                        break
                if len(group) > 1:
                    out.append(sorted(group, key=order.index))

    for key in order:
        if key not in index:
            visit(key)
    return sorted(out, key=lambda g: order.index(g[0]))


# --- the overview table: one transition label per row -------------------------------------

def _missing_word(row: dict) -> str:
    return row.get("missing") or "nicht gefunden"


def _markers(row: dict, open_claim: bool) -> list[dict]:
    out = []
    if row["kind"] == "stored":
        if row.get("ohne_beleg"):
            out.append({"kind": "ohne_beleg", "text": "Im Aussagewerk · ohne Beleg"})
        if row.get("discussable") is False:
            word = STATUS_WORDS.get(row.get("status") or "", row.get("status") or "?")
            out.append({"kind": "status",
                        "text": f"{word} · außerhalb der besprechbaren Menge"})
    elif row["kind"] == "waiting":
        ref = row["ref"]
        out.append({"kind": "waiting", "text": "Entwurf im Warteraum"
                    + (" · markiert" if ref.get("state") == "marked" else "")})
    elif row["kind"] == "draft" and not open_claim:
        out.append({"kind": "draft", "text": "Neue Aussage · Entwurf"})
    elif row["kind"] == "missing":
        out.append({"kind": "missing", "text": row.get("missing_text") or _missing_word(row)})
    return out


def overview(rows: list[dict], stored: list[dict], claims: list[dict],
             cycles: list[list[str]]) -> dict[str, dict]:
    """Per row key: {labels, outside, markers, notices} for the column 'Übergang zur Aussage'.

    A row nothing leads to, stored or claimed, is an 'Ausgangspunkt' wherever it stands; only a
    row whose links could not be read (door unavailable, unknown id, a ref not found, replaced
    or closed) reads 'Verbindung nicht geprüft'."""
    by_key = {r["key"]: r for r in rows}
    num = {r["key"]: r["n"] for r in rows}
    chain_ids = {r["id"] for r in rows if r["kind"] == "stored"}
    out: dict[str, dict] = {}
    for row in rows:
        key, labels = row["key"], []
        for kind in REST_TYPES:  # stored links this row rests on, from other rows
            group = sorted((r for r in stored if r["dst"] == key and r["type"] == kind),
                           key=lambda r: num[r["src"]])
            if not group:
                continue
            srcs = [num[r["src"]] for r in group]
            covered = [c for c in claims if c["dst"] == key and c["covered"]
                       and c["src"] in {r["src"] for r in group}]
            detail = (f"{_aussage(srcs)} {_as(kind, len(srcs))} bei {row['n']}" if kind != "components"
                      else f"{_aussage(srcs)}: {group[0]['phrase_target']} {row['n']}")
            label = {"kind": "stored", "type": kind,
                     "text": f"{plus(srcs)} → {row['n']} · im Werk verknüpft", "detail": detail}
            if covered:
                label["covered"] = (f"Übergang der Kette von {und(sorted(num[c['src']] for c in covered))}: "
                                    "im Werk bereits verknüpft")
            labels.append(label)
        for r in stored:  # other stored links, shown on the later row of the pair
            if r["rest"] or key not in (r["src"], r["dst"]):
                continue
            other = r["src"] if r["dst"] == key else r["dst"]
            if num[other] > row["n"]:
                continue
            labels.append({"kind": "lateral", "type": r["type"],
                           "text": f"{num[r['carrier']]} → {num[r['target']]} · im Werk verknüpft",
                           "detail": f"Aussage {num[r['carrier']]} {r['phrase_carrier']} {num[r['target']]}"})
        seen_index = set()
        for claim in claims:  # claimed transitions into this row, per transition
            if claim["dst"] != key or claim["covered"] or claim["index"] in seen_index:
                continue
            seen_index.add(claim["index"])
            group = [c for c in claims if c["index"] == claim["index"] and not c["covered"]]
            srcs = sorted(num[c["src"]] for c in group)
            src_rows = [by_key[c["src"]] for c in group]
            arrow = f"{plus(srcs)} → {row['n']}"
            many = len(srcs) > 1
            said = {"derived_from": f"{und(srcs)} {_as('derived_from', len(srcs))} bei {row['n']}",
                    "supports": f"{und(srcs)} {_as('supports', len(srcs))} bei {row['n']}",
                    "qualifies": f"{und(srcs)} {'qualifizieren' if many else 'qualifiziert'} {row['n']}",
                    "contradicts": f"{und(srcs)} {'widersprechen' if many else 'widerspricht'} {row['n']}",
                    }[claim["type"]]
            if row["kind"] == "draft":
                label = {"kind": "open", "text": f"{arrow} · offen",
                         "detail": "mögliche Aussage, noch nicht im Aussagewerk"}
            elif row["kind"] == "waiting":
                label = {"kind": "open", "text": f"{arrow} · offen",
                         "detail": f"Entwurf im Warteraum · {row['ref']['list']} · {row['ref']['label']}"}
            elif row["kind"] == "missing":
                label = {"kind": "open", "text": f"{arrow} · offen",
                         "detail": f"{row['n']}: {_missing_word(row)}"}
            else:
                label = {"kind": "claimed", "text": f"{arrow} · möglicher Übergang", "detail": ""}
                drafts = [s["n"] for s in src_rows if s["kind"] == "draft"]
                waiting = [s["n"] for s in src_rows if s["kind"] == "waiting"]
                missing = [s["n"] for s in src_rows if s["kind"] == "missing"]
                extra = ([f"{und(drafts)} noch nicht im Aussagewerk"] if drafts else []) + (
                    [f"{und(waiting)} Entwurf im Warteraum"] if waiting else []) + (
                    [f"{und(missing)} nicht gefunden"] if missing else [])
                label["detail"] = "; ".join(extra)
            label["claim"] = f"in der Kette behauptet: {said}"
            label["type"] = claim["type"]
            if claim.get("note"):
                label["note"] = claim["note"]
            labels.append(label)
        if not labels:  # nothing leads here: a starting point, unless its links are unknown
            labels.append({"kind": "unchecked", "text": "Verbindung nicht geprüft"}
                          if row["kind"] == "missing" else {"kind": "start", "text": "Ausgangspunkt"})
        outside = []
        for kind, items in outside_links(row, chain_ids).items():
            word = {"derived_from": ("Prämisse", "Prämissen"),
                    "supports": ("stützende Aussage", "stützende Aussagen"),
                    "components": ("Bestandteil", "Bestandteile")}[kind][len(items) > 1]
            further = "weitere " if any(lb["kind"] in ("stored", "claimed", "open", "lateral")
                                        for lb in labels) else ""
            sign = "+ " if further else ""
            outside.append({"kind": "outside", "type": kind, "items": items,
                            "text": f"{sign}{len(items)} {further}{word} außerhalb der Kette"})
        notices = []
        for cycle in cycles:
            if key in cycle:
                ring = [num[k] for k in cycle] + [num[cycle[0]]]
                notices.append({"kind": "cycle", "text": "Kreis: " + " → ".join(map(str, ring))})
        open_claim = any(lb["kind"] == "open" for lb in labels)
        out[key] = {"labels": labels, "outside": outside, "markers": _markers(row, open_claim),
                    "notices": notices}
    return out


# --- blocks: one per statement with incoming relations (the requirement of 15:02) -----------

def bestand(row: dict) -> dict:
    """The 'Bestand' column in the requirement's words."""
    if row["kind"] == "stored":
        text = "Im Aussagewerk" + (" · ohne Beleg" if row.get("ohne_beleg") else "")
        if row.get("discussable") is False:
            word = STATUS_WORDS.get(row.get("status") or "", row.get("status") or "?")
            return {"text": f"{text} · {word}", "detail": "außerhalb der besprechbaren Menge"}
        return {"text": text}
    if row["kind"] == "draft":
        return {"text": "Neu vorgeschlagen"}
    if row["kind"] == "waiting":
        return {"text": "Entwurf im Warteraum", "detail": f"{row['ref']['list']} · {row['ref']['label']}"}
    word = _missing_word(row)
    if row.get("id") and not row.get("ref"):
        return {"text": "Kein Werk-Eintrag gefunden", "detail": row["id"]}
    return {"text": {"ersetzt": "Entwurf ersetzt", "geschlossen": "Entwurf geschlossen"}.get(
        word, f"Warteraum: {word}"), "detail": row.get("missing_text")}


def _premise_role(roles: dict, row: dict) -> str:
    if roles.get(row["key"]):
        return roles[row["key"]]
    return "vorgeschlagene Prämisse" if is_proposal(row) else "—"


def _premise_action(row: dict) -> str:
    return "Beleg oder begründende Aussagen ergänzen" if row.get("ohne_beleg") else "—"


def _link_words(kind: str, count: int) -> str:
    return {"derived_from": "als Prämisse" + ("n" if count > 1 else ""),
            "supports": "als stützende Aussage" + ("n" if count > 1 else ""),
            "qualifies": "als qualifizierende Aussage" + ("n" if count > 1 else ""),
            "contradicts": "als widersprechende Aussage" + ("n" if count > 1 else "")}[kind]


def _target_action(target: dict, stored_in: list[dict], open_claims: list[dict],
                   by_key: dict) -> str:
    """The proposed next step for the target row: computed text, never executed."""
    parts: list[str] = []
    if not open_claims:
        parts.append("Bereits verknüpft; keine neue Aktion")
    else:
        if stored_in:
            parts.append(f"{und(sorted(by_key[r['src']]['n'] for r in stored_in))} bereits verknüpft")
        sources = [by_key[c["src"]] for c in open_claims]
        if target["kind"] == "stored":
            new = sorted({s["n"] for s in sources if s["kind"] == "draft"})
            if new:
                parts.append(f"{und(new)} zur Aufnahme vorschlagen")
            parts.append("Verknüpfung nur vorgeschlagen; kein Eintragsweg (kein Akt fügt einer "
                         "bestehenden Aussage eine Verknüpfung hinzu)")
        elif target["kind"] in ("draft", "waiting"):
            new = sorted({r["n"] for r in [*sources, target] if r["kind"] == "draft"})
            waiting = sorted({r["n"] for r in [*sources, target] if r["kind"] == "waiting"})
            if new:
                parts.append(f"{und(new)} zur Aufnahme vorschlagen")
            if waiting:
                parts.append(f"{und(waiting)} {'liegt' if len(waiting) == 1 else 'liegen'} "
                             "im Warteraum")
            for kind in dict.fromkeys(c["type"] for c in open_claims):
                srcs = sorted({by_key[c["src"]]["n"] for c in open_claims if c["type"] == kind})
                parts.append(f"{und(srcs)} {_link_words(kind, len(srcs))} mit {target['n']} verknüpfen")
        else:
            parts.append(f"Ziel {target['n']} {_missing_word(target)}: Kette prüfen")
    if target.get("ohne_beleg"):
        parts.append("Beleg oder begründende Aussagen ergänzen")
    return "; ".join(parts)


def blocks(rows: list[dict], stored: list[dict], claims: list[dict], transitions: list[dict],
           conclusion: dict | None) -> list[dict]:
    """One block per row that is the target of an incoming relation (a stored derived_from or
    supports link, or a claimed transition), in row order, then one for the conclusion: its
    direct premises first, the target last. Components and the other stored link types are
    never premises. `chain_role` is the role the chain itself names (the page shows only that);
    `role`, `bestand` and `action` remain available through the API —
    the page no longer shows them (the runtime boundary)."""
    by_key = {r["key"]: r for r in rows}
    out = []
    for row in rows:
        key = row["key"]
        stored_in = [r for r in stored if r["dst"] == key and r["type"] in CLAIM_REST_TYPES]
        claims_in = [c for c in claims if c["dst"] == key]
        if not stored_in and not claims_in:
            continue
        roles: dict[str, str] = {}
        for t in transitions:
            if t["to"] == key:
                for k, role in t["roles"].items():
                    roles[k] = role if k not in roles or roles[k] == role else f"{roles[k]} · {role}"
        premises = sorted({r["src"] for r in stored_in} | {c["src"] for c in claims_in},
                          key=lambda k: by_key[k]["n"])
        open_claims = [c for c in claims_in if not c["covered"]]
        numbers = [by_key[k]["n"] for k in premises]
        kind_word = "Vorschlag" if is_proposal(row) else "Aussage"
        out.append({
            "target": key,
            "title": f"{kind_word} {row['n']}",
            "sub": f"{'Prämissen' if len(numbers) > 1 else 'Prämisse'} {und(numbers)} · darunter {row['n']}",
            "premises": [{"key": k, "bestand": bestand(by_key[k]),
                          "role": _premise_role(roles, by_key[k]), "chain_role": roles.get(k),
                          "action": _premise_action(by_key[k])} for k in premises],
            "goal": {"key": key, "bestand": bestand(row), "role": roles.get(key) or "—",
                     "chain_role": roles.get(key),
                     "action": _target_action(row, stored_in, open_claims, by_key)},
            "notes": [t["note"] for t in transitions if t["to"] == key and t.get("note")],
            "open": [],
        })
    if conclusion:
        premises = sorted(conclusion["from"], key=lambda k: by_key[k]["n"])
        roles = conclusion.get("roles") or {}
        proposals = [by_key[k] for k in premises if is_proposal(by_key[k])]
        default_role = ("Möglicher Schluss unter den vorgeschlagenen Annahmen" if proposals
                        else "Möglicher Schluss")
        numbers = [by_key[k]["n"] for k in premises]
        new = sorted({r["n"] for r in proposals if r["kind"] == "draft"})
        kind = conclusion.get("kind", "text")  # text (older form), waiting, stored, missing
        if kind == "text":
            action = ([f"{und(new)} und die Folgerung zur Aufnahme vorschlagen"] if new
                      else ["Folgerung zur Aufnahme vorschlagen"])
        else:
            action = [f"{und(new)} zur Aufnahme vorschlagen"] if new else []
            action.append({"waiting": "Folgerung liegt im Warteraum",
                           "stored": f"Folgerung ist eingetragen ({conclusion.get('id')})"}.get(
                               kind, "Folgerung im Warteraum nicht offen: Kette prüfen"))
        action.append(f"anschließend {und(numbers)} {_link_words('derived_from', len(numbers))} "
                      "mit der Folgerung verknüpfen")
        out.append({
            "target": CONCLUSION,
            "title": f"Mögliche Folgerung aus {span_of(numbers)}",
            "sub": f"{'Prämissen' if len(numbers) > 1 else 'Prämisse'} {und(numbers)} · darunter die Folgerung",
            "premises": [{"key": k, "bestand": bestand(by_key[k]),
                          "role": _premise_role(roles, by_key[k]), "chain_role": roles.get(k),
                          "action": _premise_action(by_key[k])} for k in premises],
            "goal": {"key": CONCLUSION,
                     "bestand": conclusion.get("bestand") or {"text": "Neu vorgeschlagen"},
                     "role": roles.get(CONCLUSION) or default_role,
                     "chain_role": roles.get(CONCLUSION), "action": "; ".join(action)},
            "notes": [],
            "open": list(conclusion.get("open") or []),
        })
    return out


# --- term families ----------------------------------------------------------------------------

def tint(text: str, surfaces: list[tuple[int, str]]) -> tuple[list[list], list[str]]:
    """The wording as segments [[text, family index or None], ...], every occurrence of every
    surface tinted (leftmost, then longest; no overlaps), and the surfaces not found in it."""
    hits = []
    missing = []
    for family, surface in surfaces:
        start, found = text.find(surface), False
        while start != -1:
            found = True
            hits.append((start, start + len(surface), family))
            start = text.find(surface, start + 1)
        if not found and surface not in missing:
            missing.append(surface)
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    segments, at = [], 0
    for start, end, family in hits:
        if start < at:
            continue
        if start > at:
            segments.append([text[at:start], None])
        segments.append([text[start:end], family])
        at = end
    if at < len(text):
        segments.append([text[at:], None])
    return segments, missing
