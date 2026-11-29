"""The profile (Contract F §F.3): one person's settings for the viewer, read once at start.

The data folder is `$BELEGWERK_DATA`, else `~/Belegwerk-Daten` (DATA_FOLDER, §F.2); the profile
is `<data>/profile.toml`. The viewer reads only its own sections (§F.4): `person`, `paths`,
`services`, `library`, `features.embeddings` and `domain`. A path is relative to the data folder
unless absolute, `~` expanded. Unknown keys are ignored, so a newer profile does not break this
viewer; a known key of the wrong kind stops the start and names the key. A change takes effect
on restart.

Generic defaults (§F.3.1) are numbers and switches only — never a person's name, e-mail, home
path or account. Without a profile, `found` is False and every value is its generic default;
the server then keeps the notes and chains in this repository and says so (§F.7, transition).
Precedence (server.py `parse_args`): flag > environment variable > profile > generic default.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DATA_ENV = "BELEGWERK_DATA"
DATA_FOLDER = "~/Belegwerk-Daten"  # §F.2: the one place this name is written
PROFILE_FILE = "profile.toml"

VIEWER_PORT = 8791
WERKBANK_PORT = 8796
OWNER_TOKEN = "owner"  # §F.8 point 1: the role token stored for "the owner"
AGENT_TOKEN = "agent"  # what the Aussagewerk stores for an agent's Fassung; never an owner's
STORE = "library"
INDEX_PROFILE = "current"
EMBEDDINGS = ("off", "openai", "ollama")
VARIANTS = ("research", "legal")
PATHS = {"stores": "library/stores", "indexes": "library/indexes",
         "viewer_notes": "viewer/notes", "viewer_chains": "viewer/chains"}
TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class ProfileError(ValueError):
    """The profile cannot be read, or one of its keys has the wrong kind: no start."""


@dataclass(frozen=True)
class Profile:
    data: Path  # the data folder
    file: Path  # <data>/profile.toml
    found: bool  # False: no profile, every value below is its generic default
    stores: Path  # paths.stores: Contract A stores, one folder per store
    indexes: Path  # paths.indexes: Contract B index root, <store>/<index profile>/
    viewer_notes: Path  # paths.viewer_notes
    viewer_chains: Path  # paths.viewer_chains
    name: str | None = None  # person.name, shown in labels; None names nobody
    owner_token: str = OWNER_TOKEN  # person.owner_token, the `by` of the owner's Fassungen
    viewer_port: int = VIEWER_PORT
    werkbank_port: int = WERKBANK_PORT
    store: str = STORE  # library.store
    index_profile: str = INDEX_PROFILE  # library.index_profile
    embeddings: str = "off"  # features.embeddings: "off" offers lexical search only
    variant: str = "research"  # domain.variant (§F.5): the pages' words and the work label

    @property
    def index_dir(self) -> Path:
        return self.indexes / self.store / self.index_profile

    @property
    def store_dir(self) -> Path:
        return self.stores / self.store


def data_folder(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    return Path(env.get(DATA_ENV) or DATA_FOLDER).expanduser()


def _table(raw: dict, name: str) -> dict:
    value = raw.get(name, {})
    if not isinstance(value, dict):
        raise ProfileError(f"[{name}] must be a table")
    return value


def _text(table: dict, where: str, default, choices: tuple[str, ...] | None = None,
          pattern: re.Pattern | None = None):
    key = where.rsplit(".", 1)[1]
    if key not in table:
        return default
    value = table[key]
    if not isinstance(value, str) or not value.strip():
        raise ProfileError(f"{where} must be non-empty text")
    if choices and value not in choices:
        raise ProfileError(f"{where} must be one of: {', '.join(choices)}")
    if pattern and not pattern.match(value):
        raise ProfileError(f"{where} must be one word of letters, digits, '.', '_' or '-'")
    return value


def _port(table: dict, key: str, default: int) -> int:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ProfileError(f"services.{key} must be a port number, 1 … 65535")
    return value


def _path(data: Path, table: dict, key: str) -> Path:
    path = Path(_text(table, f"paths.{key}", PATHS[key])).expanduser()
    return path if path.is_absolute() else data / path


def read_profile(environ: Mapping[str, str] | None = None) -> Profile:
    """The profile of the data folder, or every generic default when it has none."""
    data = data_folder(environ)
    file = data / PROFILE_FILE
    raw: dict = {}
    found = file.is_file()
    if found:
        try:
            raw = tomllib.loads(file.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise ProfileError(f"{file} is not readable as TOML: {error}") from error
    person, paths, services = _table(raw, "person"), _table(raw, "paths"), _table(raw, "services")
    library, features, domain = _table(raw, "library"), _table(raw, "features"), _table(raw, "domain")
    owner = _text(person, "person.owner_token", OWNER_TOKEN, pattern=TOKEN)
    if owner == AGENT_TOKEN:
        raise ProfileError(f"person.owner_token cannot be {AGENT_TOKEN!r}: the Aussagewerk "
                           "stores that for agents")
    return Profile(
        data=data, file=file, found=found,
        stores=_path(data, paths, "stores"), indexes=_path(data, paths, "indexes"),
        viewer_notes=_path(data, paths, "viewer_notes"),
        viewer_chains=_path(data, paths, "viewer_chains"),
        name=_text(person, "person.name", None), owner_token=owner,
        viewer_port=_port(services, "viewer_port", VIEWER_PORT),
        werkbank_port=_port(services, "werkbank_port", WERKBANK_PORT),
        store=_text(library, "library.store", STORE, pattern=TOKEN),
        index_profile=_text(library, "library.index_profile", INDEX_PROFILE, pattern=TOKEN),
        embeddings=_text(features, "features.embeddings", "off", choices=EMBEDDINGS),
        variant=_text(domain, "domain.variant", "research", choices=VARIANTS),
    )
