# Beleg-Viewer

Beleg-Viewer shows source PDFs together with evidence passages from Belegwerk,
statements from Aussagewerk, notes, and argument chains. It is a public alpha for
academic work. Commercial use is permitted under GNU Affero General Public
License version 3 only. User documents and stores remain private local data.

The application serves the local browser at `http://127.0.0.1:8791`. It refuses
requests addressed to another host. It reads PDFs, indexes, notes, and chains;
it never writes these files. Its one write operation sends an edited waiting-room
wording to the Aussagewerk door. Marking a passage composes a proposed statement
in the browser and hands it to Werkbank; the owner explicitly saves it there.

## Install and run

Use the compatible release versions of `belegwerk-cutter`, `belegwerk-search`,
`beleg-viewer`, and `aussagewerk` in sibling directories. Python 3.12 or newer and
`uv` are required. The first release targets macOS on Apple Silicon.
Follow the [complete installation guide](https://github.com/michaelzehetleitner/belegwerk-door/blob/v0.1.0-alpha.6.1/INSTALL.md) for the
matched six-component release, prerequisites and fictional demonstration.

Keep code, configuration, and data separate. Set `BELEGWERK_DATA` to a private data
folder outside the application repositories and save its configuration in
`$BELEGWERK_DATA/profile.toml`. See [Contract F](CONTRACT-F.md) for the shared profile.
A minimal viewer profile is:

```toml
[person]
owner_token = "owner"

[paths]
stores = "library/stores"
indexes = "library/indexes"
viewer_notes = "viewer/notes"
viewer_chains = "viewer/chains"

[library]
store = "library"
index_profile = "current"

[features]
embeddings = "off"

[services]
viewer_port = 8791
werkbank_port = 8796
```

From the viewer checkout, using an existing ingested library and search index:

```sh
export BELEGWERK_DATA="$HOME/Belegwerk-Daten"
uv sync --locked --no-dev
uv run --no-sync beleg-viewer \
  --aussagewerk-door ../aussagewerk/system/aussagewerk.py \
  --aussagewerk-store "$BELEGWERK_DATA/aussagewerk"
```

No profile is created automatically. Without one, the viewer warns and keeps its
notes and chains in ignored checkout folders. Create a profile before using real
data. The example launch agent in [ops](ops/beleg-viewer.plist.example) requires
replacement of all absolute-path placeholders before installation.

Flags override environment variables, which override the profile. The main flags
are `--port`, `--index`, `--store`, `--notes`, `--chains`, `--aussagewerk-door`,
`--aussagewerk-store`, and `--werkbank`. `AUSSAGEWERK_DOOR` and
`AUSSAGEWERK_STORE` configure the door and its store. The door defaults to the
sibling `aussagewerk/system/aussagewerk.py` checkout.

`--aussagewerk-fixtures` reads invented door responses instead of the real door
for notes and chains; fixture mode cannot save a new wording. Legacy
`BELEGWERK_WORKSPACE` installations can still select `var/stores` and
`var/search-indexes`; the private data profile is recommended for new installs.

## Open a document or argument

| Address | Result |
|---|---|
| `/viewer/<doc_id>#kapitel` | Entire PDF with statements and evidence |
| `/viewer/<doc_id>#stelle=<start>:<end>` | Evidence passage at half-open Unicode character offsets |
| `/viewer/<doc_id>#aussage=<id>` | One statement and its evidence |
| `/viewer/<doc_id>#suche=<query>` | Lexical search inside the document |
| `/viewer/<doc_id>#notiz=<name>` | A note from the configured notes folder |
| `/viewer/<id>+<id>#kapitel` | Several documents in the order named |
| `/kette/<name>` | An argument chain from the configured chains folder |

A document identifier has the form `zot_` followed by 16 hexadecimal digits.
Passage and search links can prefix their document identifier when several PDFs
are open. Printed page numbers come from recovered pagination. A PDF position is
labelled as a PDF position and is never substituted for a printed page number.

Evidence from Aussagewerk is amber, search passages are blue, and notes are violet.
Every statement–evidence pair keeps its own quote check even when geometry is
shared. A mismatch stays visible, with the differing words shown. Uncertain
coordinate placement is labelled. No quotation is silently repaired.

Select text in the PDF to make a new proposal. Hold Shift to add further evidence,
including passages from other open documents. A passage must be found in the
library text on the selected page. An unavailable match is reported rather than
guessed. The outgoing Werkbank link carries a base64url JSON record containing
`text`, `text_lang`, `belege`, and `origin`.

## Notes and chains

Private note files are JSON objects with `title`, optional `origin`, and `boxes`.
Each box is either a commentary with evidence, a statement identifier, or a waiting
reference. The following identifiers and text are explicitly invented examples:

```json
{"title":"Invented example","boxes":[
  {"id":"S-90001","comment":"Check this statement."},
  {"ref":{"list":"example","label":"01"},"comment":"Review this draft."},
  {"comment":"My own observation.","belege":[]}
]}
```

A chain has a `title`, `rows` with unique keys, optional `transitions`, and optional
term `families`. Stored statements use `id`; waiting drafts use
`ref: {"list", "label"}`. The conclusion can also be a waiting reference. The
viewer resolves current wording and links through the Aussagewerk door. Row order
and matching colours do not establish a relation. Stored links, proposed
transitions, missing entries, and open assumptions remain distinct.

Legacy notes or chains with copied draft wording remain readable and cannot edit
that wording. New proposals belong in Aussagewerk's waiting room before a note
or chain refers to them. Local notes and chains are private data and need backup.
Each installation owner arranges their own backups; the project offers no backup
service.

For an open waiting reference, the owner can edit its wording. The viewer submits
`waiting reword - --write --json` with the expected wording number. A conflict
shows the newer wording and preserves the unsaved edit. Closed or entered drafts
cannot be edited through this route. The route is restricted to loopback and
same-origin requests with the required application header. The configured owner
role is `person.owner_token`; historical `mz` role values remain supported.

`domain.variant = "research"` uses academic wording and author/year work labels.
`domain.variant = "legal"` uses document titles and legal-work terminology.
Lexical search is the default. Enabling `features.embeddings = "openai"` offers
semantic and hybrid searches; these can require an API key and incur costs.

## Development checks

```sh
uv sync --locked
uv run --no-sync pytest
node --test tests/js/*.test.mjs   # Node.js 22 or newer
uv run --no-sync ruff check src tests scripts
uv run --no-sync python scripts/loc.py
```

All bundled JSON fixtures and generated test documents are invented. Automated
checks require no personal library, credentials, or paid queries. The 14–15 October
2026 isolated native Apple Silicon walkthrough passed browser rendering of native
and scanned PDF pages, evidence highlights, notes and chains, human entry of a
fictional statement, and persistence after same-store service restart. Native
prerequisite installation on a fresh Mac remains unverified; the walkthrough
reused existing OCR/PDF tools read-only.

Release `v0.1.0-alpha.6.1` was checked twice on 29 November 2026 on a native Apple
Silicon Mac with a fresh installation of the six components. The first, full run
(freshly installed private tools, cold caches) took place before the final document
corrections in all six repositories and small Aussagewerk code changes. In a
Chromium-based browser both pages of the demonstration PDF rendered, the Belegwerk
search hit was highlighted on the scanned page, the note showed three boxes with
four verified pieces of evidence, and the chain resolved the waiting drafts and,
after the owner's entry, the entered statement. After two restarts of the services
everything was unchanged, and the browser console showed no errors. A repeat run
on the corrected files passed the installation and, in the browser, the start
page, both PDF pages, the note with its verified evidence, the chain and the
Werkbank list without console errors; the owner's entry and the restarts were not
repeated. The automated tests passed: 335 Python tests and 73 JavaScript tests
(the JavaScript tests need Node.js 22 or newer). Not checked in a real browser:
the fix for blank pages in tagged PDFs (an automated test covers it). The optional
embeddings were not checked.

## License and support

Copyright 2026 Michael Zehetleitner. Original application material is licensed under
[GNU Affero General Public License version 3 only](LICENSE). See
[third-party notices](THIRD_PARTY_NOTICES.md) for dependencies and bundled PDF.js.
Support and bug reports use
[GitHub Issues](https://github.com/michaelzehetleitner/beleg-viewer/issues).

## For maintainers

Before a public push, activate `git config core.hooksPath .githooks` and run `python3 scripts/check_public_release_files.py --history --data "$BELEGWERK_DATA"` with an external private-data profile. The check reports locations/categories without matched values.
