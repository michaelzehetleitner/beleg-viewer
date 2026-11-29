"""The server's own words that differ by domain variant (Contract F §F.5), one table per variant.

`research` is today's wording, word for word; `legal` the wording for legal casework. These are
the messages the payloads carry; the pages' words are static/wording.mjs. A key a variant lacks
keeps its research words.
"""

from __future__ import annotations

WORDING = {
    "research": {
        "work_missing": "Das Werk {doc_id} ist nicht im Belegwerk",
        "no_entry": "kein Werk-Eintrag gefunden",
        "library_text": "Text der Bibliothek",
    },
    "legal": {
        "work_missing": "Das Dokument {doc_id} ist nicht im Belegwerk",
        "no_entry": "kein Eintrag im Aussagewerk gefunden",
        "library_text": "Text des Dokuments",
    },
}


def say(variant: str, key: str, **values) -> str:
    """One message in the variant's words, its `{name}` places filled from `values`."""
    words = WORDING.get(variant, {}).get(key) or WORDING["research"][key]
    return words.format(**values)


def capital(text: str) -> str:
    """'kein …' at the start of a sentence: 'Kein …'."""
    return text[:1].upper() + text[1:]
