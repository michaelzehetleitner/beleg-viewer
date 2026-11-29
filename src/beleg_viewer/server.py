"""Serve the local PDF viewer on loopback only.

GET and HEAD read documents, notes, and chains. The one POST route forwards an
owner's waiting-room edit through `waiting reword - --write --json`, subject to
same-origin and application-header checks. No route writes a file directly."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import api
from .aussagewerk import AussagewerkSettings, DoorRefusal, reword
from .chains import ChainError, find_chain
from .fassungen import door_request
from .library import Library, NotFound
from .notes import NoteError
from .profile import VIEWER_PORT, WERKBANK_PORT, Profile, ProfileError, read_profile

HOST = "127.0.0.1"
REPO = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).resolve().parent / "static"
CHUNK = 256 * 1024
TYPES = {".mjs": "text/javascript", ".js": "text/javascript", ".css": "text/css",
         ".html": "text/html; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml"}
DOC = r"(zot_[0-9a-f]{16})"
DOC_ID = re.compile(r"zot_[0-9a-f]{16}")
MAX_DOCS = 100  # a bound on one page: it asks doc, aussagewerk and the PDF per document
MAX_BODY = 16 * 1024  # POST /api/fassung: one sentence and its draft's name
DRAIN = 1024 * 1024  # a longer body is not read at all; the connection closes
PAGE_HEADER = "X-Beleg-Viewer"  # a custom header: a page elsewhere cannot send it without a preflight
REWORD_STATUS = {"written": HTTPStatus.OK, "unchanged": HTTPStatus.OK,
                 "conflict": HTTPStatus.CONFLICT, "refused": HTTPStatus.CONFLICT,
                 "missing": HTTPStatus.NOT_FOUND, "invalid": HTTPStatus.BAD_REQUEST,
                 "error": HTTPStatus.BAD_GATEWAY}
ROUTES = [
    (re.compile(rf"^/api/doc/{DOC}$"), "doc"),
    (re.compile(rf"^/api/locate/{DOC}$"), "locate"),
    (re.compile(rf"^/api/search/{DOC}$"), "search"),
    (re.compile(rf"^/api/aussagewerk/{DOC}$"), "aussagewerk"),
    (re.compile(r"^/api/note/([A-Za-z0-9][A-Za-z0-9._-]{0,120})$"), "note"),
    (re.compile(r"^/api/notes$"), "notes"),
    (re.compile(r"^/api/kette/([A-Za-z0-9][A-Za-z0-9._-]{0,120})$"), "kette_json"),
    (re.compile(rf"^/api/text/{DOC}$"), "text"),
    (re.compile(rf"^/api/find_quote/{DOC}$"), "find_quote"),
    (re.compile(r"^/api/settings$"), "settings"),
    (re.compile(r"^/kette/([A-Za-z0-9][A-Za-z0-9._-]{0,120})/?$"), "kette"),
    (re.compile(rf"^/pdf/{DOC}$"), "pdf"),
    (re.compile(r"^/viewer/([^/]+)/?$"), "viewer"),  # <doc_id> or <doc_id>+<doc_id>+…
    (re.compile(r"^/static/([A-Za-z0-9_./-]+)$"), "static"),
    (re.compile(r"^/$"), "home"),
]


def log(line: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {line}", file=sys.stderr, flush=True)


class Refusal(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def parse_viewer_docs(segment: str) -> list[str]:
    """`/viewer/<doc_id>+<doc_id>+…`: the documents one page opens, in the order given.

    A single id is the single view as before. Every part must be a Belegwerk document id (else
    404, as an unknown paper); an id named twice or more than MAX_DOCS ids are refused (400).
    Whether each paper is in the index is checked by the route."""
    ids = segment.split("+")
    for doc_id in ids:
        if not DOC_ID.fullmatch(doc_id):
            raise Refusal(HTTPStatus.NOT_FOUND, f"not a Belegwerk document id: {doc_id!r}")
    if len(set(ids)) != len(ids):
        raise Refusal(HTTPStatus.BAD_REQUEST, "a document is named twice in /viewer/…")
    if len(ids) > MAX_DOCS:
        raise Refusal(HTTPStatus.BAD_REQUEST, f"at most {MAX_DOCS} documents in one view")
    return ids


def _fraction(query: dict, name: str) -> float | None:
    values = query.get(name)
    if not values:
        return None
    try:
        value = float(values[0])
    except ValueError as error:
        raise Refusal(HTTPStatus.BAD_REQUEST, f"?{name}= must be a number") from error
    if not 0 <= value <= 1:
        raise Refusal(HTTPStatus.BAD_REQUEST, f"?{name}= must be a fraction of the page, 0 … 1")
    return value


def _int(query: dict, name: str, default: int | None = None) -> int:
    values = query.get(name)
    if not values:
        if default is None:
            raise Refusal(HTTPStatus.BAD_REQUEST, f"missing ?{name}=")
        return default
    try:
        return int(values[0])
    except ValueError as error:
        raise Refusal(HTTPStatus.BAD_REQUEST, f"?{name}= must be a whole number") from error


class Handler(BaseHTTPRequestHandler):
    server_version = "beleg-viewer/1"
    protocol_version = "HTTP/1.1"
    config: api.ViewerConfig  # set on the class by make_server

    # --- methods -----------------------------------------------------------------------------

    def do_GET(self) -> None:
        self._serve(head=False)

    def do_HEAD(self) -> None:
        self._serve(head=True)

    def _refuse_method(self) -> None:
        started = time.perf_counter()
        body = b"read-only: this server answers GET and HEAD only\n"
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Allow", "GET, HEAD")
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self._log(HTTPStatus.METHOD_NOT_ALLOWED, len(body), started, "refused")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse_method

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/fassung":
            self.close_connection = True
            self._refuse_method()
            return
        self._post_fassung()

    # --- the one write: the owner's new Fassung, handed to the door ----------------------------------

    def _post_fassung(self) -> None:
        """POST /api/fassung: the page's request, checked, to `waiting reword - --write --json`;
        the door's answer unchanged. The viewer itself writes nothing."""
        started = time.perf_counter()
        self.close_connection = True
        note = ""
        try:
            raw = self._read_body()  # first, so a refusal leaves no unread bytes behind
            self._check_host()
            self._check_page_origin()
            body = self._parse_body(raw)
            request = door_request(body, self.config.notes_dir, self.config.chains_dir,
                                   self.config.aussagewerk.owner)
            answer = reword(self.config.aussagewerk, request)
            source = answer.get("source") or {}
            status = REWORD_STATUS.get(answer.get("state"), (
                HTTPStatus.SERVICE_UNAVAILABLE if source.get("kind") == "unavailable"
                else HTTPStatus.BAD_GATEWAY))
            status, size = self._send_json(answer, False, status)
            note = (f"list={request['name']} label={request['label']} where={request['where']} "
                    f"based_on={request['based_on']} state={answer.get('state')} "
                    f"door={source.get('wall_ms')} ms")
        except Refusal as refusal:
            status, size = self._send_json({"error": refusal.message}, False, refusal.status)
            note = refusal.message
        except (DoorRefusal, NoteError, ChainError, ValueError) as error:
            status, size = self._send_json({"error": str(error)}, False, HTTPStatus.BAD_REQUEST)
            note = str(error)
        except (BrokenPipeError, ConnectionResetError):
            status, size, note = 499, 0, "client went away"
        except Exception as error:  # noqa: BLE001 - one bad request must not stop the server
            status, size = self._send_json({"error": f"{type(error).__name__}: {error}"}, False,
                                           HTTPStatus.INTERNAL_SERVER_ERROR)
            note = f"{type(error).__name__}: {error}"
        self._log(status, size, started, note)

    def _check_page_origin(self) -> None:
        """Same-origin, from the viewer's own page: Origin names this server, the browser (where
        it says so) calls it same-origin, and the page's header and JSON body type are there."""
        port = self.server.server_address[1]
        ours = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost", "[::1]")}
        if self.headers.get("Origin") not in ours:
            raise Refusal(HTTPStatus.FORBIDDEN, "a Fassung is taken only from this viewer's page")
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise Refusal(HTTPStatus.FORBIDDEN, "a Fassung is taken only same-origin")
        if self.headers.get(PAGE_HEADER) != "1":
            raise Refusal(HTTPStatus.FORBIDDEN, f"a Fassung needs the header {PAGE_HEADER}: 1")
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise Refusal(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "a Fassung is sent as JSON")

    def _read_body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as error:
            raise Refusal(HTTPStatus.BAD_REQUEST, "Content-Length is not a number") from error
        if length < 0 or length > DRAIN:
            raise Refusal(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"a body of 1 … {MAX_BODY} bytes")
        return self.rfile.read(length) if length else b""

    @staticmethod
    def _parse_body(raw: bytes):
        if not raw or len(raw) > MAX_BODY:
            raise Refusal(HTTPStatus.REQUEST_ENTITY_TOO_LARGE if raw else HTTPStatus.BAD_REQUEST,
                          f"a body of 1 … {MAX_BODY} bytes")
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise Refusal(HTTPStatus.BAD_REQUEST, f"the body is not JSON: {error}") from error

    def log_message(self, format: str, *args) -> None:
        return

    # --- dispatch ----------------------------------------------------------------------------

    def _serve(self, head: bool) -> None:
        started = time.perf_counter()
        note = ""
        try:
            self._check_host()
            parts = urlsplit(self.path)
            path, query = unquote(parts.path), parse_qs(parts.query)
            for pattern, name in ROUTES:
                match = pattern.match(path)
                if match:
                    status, size, note = getattr(self, f"_route_{name}")(match, query, head)
                    break
            else:
                raise Refusal(HTTPStatus.NOT_FOUND, f"no route for {path}")
        except Refusal as refusal:
            status, size = self._send_json({"error": refusal.message}, head, refusal.status)
            note = refusal.message
        except NotFound as error:
            status, size = self._send_json({"error": str(error)}, head, HTTPStatus.NOT_FOUND)
            note = str(error)
        except ChainError as error:
            missing = str(error).startswith(("no chain ", "not a chain name"))
            status, size = self._send_json({"error": str(error)}, head,
                                           HTTPStatus.NOT_FOUND if missing else HTTPStatus.BAD_REQUEST)
            note = str(error)
        except (NoteError, ValueError) as error:
            status, size = self._send_json({"error": str(error)}, head, HTTPStatus.BAD_REQUEST)
            note = str(error)
        except (BrokenPipeError, ConnectionResetError):
            status, size, note = 499, 0, "client went away"
        except Exception as error:  # noqa: BLE001 - one bad request must not stop the server
            status, size = self._send_json({"error": f"{type(error).__name__}: {error}"}, head,
                                           HTTPStatus.INTERNAL_SERVER_ERROR)
            note = f"{type(error).__name__}: {error}"
        self._log(status, size, started, note)

    def _check_host(self) -> None:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise Refusal(HTTPStatus.FORBIDDEN, "this server answers requests to localhost only")

    def _log(self, status, size: int, started: float, note: str) -> None:
        ms = (time.perf_counter() - started) * 1000
        log(f"{self.command} {self.path} {int(status)} {ms:.0f} ms {size:,} B {note}".rstrip())

    # --- senders -----------------------------------------------------------------------------

    def _send_bytes(self, body: bytes, content_type: str, head: bool,
                    status: HTTPStatus = HTTPStatus.OK, cache: str = "no-store") -> tuple[int, int]:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if not head:
            self.wfile.write(body)
        return int(status), len(body)

    def _send_json(self, payload: dict, head: bool,
                   status: HTTPStatus = HTTPStatus.OK) -> tuple[int, int]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return self._send_bytes(body, "application/json; charset=utf-8", head, status)

    def _send_file(self, path: Path, head: bool, content_type: str,
                   cache: str = "no-cache") -> tuple[int, int]:
        return self._send_bytes(path.read_bytes(), content_type, head, cache=cache)

    # --- routes ------------------------------------------------------------------------------

    def _route_home(self, match, query, head):
        body = (STATIC / "home.html").read_bytes()
        status, size = self._send_bytes(body, TYPES[".html"], head)
        return status, size, ""

    def _route_viewer(self, match, query, head):
        ids = parse_viewer_docs(match.group(1))
        for doc_id in ids:
            self.config.library.document(doc_id)
        status, size = self._send_file(STATIC / "index.html", head, TYPES[".html"])
        return status, size, f"docs={len(ids)}" if len(ids) > 1 else ""

    def _route_static(self, match, query, head):
        root = STATIC.resolve()
        path = (root / match.group(1)).resolve()
        if root not in path.parents or not path.is_file():
            raise Refusal(HTTPStatus.NOT_FOUND, "no such file")
        kind = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        status, size = self._send_file(path, head, kind)
        return status, size, ""

    def _route_pdf(self, match, query, head):
        path = self.config.library.source_pdf(match.group(1))
        total = path.stat().st_size
        first, last, status = 0, total - 1, HTTPStatus.OK
        wanted = self.headers.get("Range")
        if wanted:
            found = re.fullmatch(r"bytes=(\d*)-(\d*)", wanted.strip())
            if not found or (found.group(1) == "" and found.group(2) == ""):
                return self._unsatisfiable(total, head)
            if found.group(1) == "":
                first = max(0, total - int(found.group(2)))
            else:
                first = int(found.group(1))
                last = min(total - 1, int(found.group(2))) if found.group(2) else total - 1
            if first > last or first >= total:
                return self._unsatisfiable(total, head)
            status = HTTPStatus.PARTIAL_CONTENT
        length = last - first + 1
        self.send_response(status)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "private, no-transform")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {first}-{last}/{total}")
        self.end_headers()
        if not head:
            with path.open("rb") as handle:  # read-only
                handle.seek(first)
                left = length
                while left > 0:
                    block = handle.read(min(CHUNK, left))
                    if not block:
                        break
                    self.wfile.write(block)
                    left -= len(block)
        return int(status), length, f"range {first}-{last}/{total}" if wanted else ""

    def _unsatisfiable(self, total: int, head: bool):
        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
        self.send_header("Content-Range", f"bytes */{total}")
        self.send_header("Content-Length", "0")
        self.end_headers()
        return int(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE), 0, "range not satisfiable"

    def _route_doc(self, match, query, head):
        payload = api.document(self.config, match.group(1))
        status, size = self._send_json(payload, head)
        return status, size, f"pages={payload['page_count']} uncertain={len(payload['uncertain_pages'])}"

    def _route_locate(self, match, query, head):
        start, end = _int(query, "start"), _int(query, "end")
        payload = api.locate(self.config, match.group(1), start, end)
        status, size = self._send_json(payload, head)
        return status, size, f"pages={len(payload['pages'])} bars={_bars(payload['pages'])}"

    def _route_search(self, match, query, head):
        text = (query.get("q") or [""])[0].strip()
        if not text:
            raise Refusal(HTTPStatus.BAD_REQUEST, "missing ?q=")
        mode = (query.get("mode") or ["lexical"])[0]
        limit = max(1, min(50, _int(query, "limit", 10)))
        payload = api.search(self.config, match.group(1), text, mode, query.get("also", []), limit)
        status, size = self._send_json(payload, head)
        cost = payload["cost"]
        bars = sum(_bars(h["pages"]) for h in payload["hits"])
        terms = sum(len(t["rects"]) for h in payload["hits"] for t in h["terms"])
        return status, size, (f"mode={mode} hits={len(payload['hits'])} bars={bars} "
                              f"term_rects={terms} search={cost['search_ms']} ms "
                              f"place={cost['place_ms']} ms tokens={cost['input_tokens']} "
                              f"spend=${cost['spend_usd']:.6f}")

    def _route_aussagewerk(self, match, query, head):
        include_all = (query.get("all") or ["0"])[0] in ("1", "true", "yes")
        payload = api.aussagewerk(self.config, match.group(1), include_all)
        status, size = self._send_json(payload, head)
        bars = sum(_bars(p["pages"]) for p in payload["passages"])
        return status, size, (f"source={payload['source'].get('kind')} "
                              f"statements={len(payload['statements'])} "
                              f"passages={len(payload['passages'])} bars={bars} "
                              f"door={payload['cost']['door_ms']} ms "
                              f"place={payload['cost']['place_ms']} ms")

    def _route_note(self, match, query, head):
        doc_id = (query.get("doc") or [""])[0]
        payload = api.note(self.config, match.group(1), doc_id)
        status, size = self._send_json(payload, head)
        counts = payload["counts"]
        c = payload["cost"]
        refs = sum(1 for b in payload["boxes"] if b["kind"] == "ref")
        return status, size, (f"boxes={len(payload['boxes'])} refs={refs} here={counts['here']} "
                              f"elsewhere={counts['elsewhere']} mismatch={counts['mismatch']} "
                              f"door={c['door_ms']} ms/{c['door_calls']} "
                              f"waiting={c['waiting_ms']} ms/{c['waiting_calls']} "
                              f"check={c['check_ms']} ms")

    def _route_notes(self, match, query, head):
        payload = api.notes_list(self.config)
        status, size = self._send_json(payload, head)
        return status, size, f"notes={len(payload['notes'])}"

    def _route_kette(self, match, query, head):
        if self.config.chains_dir is None:
            raise Refusal(HTTPStatus.NOT_FOUND, "no chains folder configured (--chains)")
        find_chain(self.config.chains_dir, match.group(1))
        status, size = self._send_file(STATIC / "kette.html", head, TYPES[".html"])
        return status, size, ""

    def _route_kette_json(self, match, query, head):
        payload = api.kette(self.config, match.group(1))
        status, size = self._send_json(payload, head)
        c, n = payload["cost"], payload["counts"]
        return status, size, (f"rows={n['rows']} stored={n['stored']} draft={n['draft']} "
                              f"waiting={n['waiting']} missing={n['missing']} "
                              f"blocks={len(payload['blocks'])} belege={n['belege']} "
                              f"mismatch={n['mismatch']} door={c['door_ms']} ms/{c['door_calls']} "
                              f"waiting={c['waiting_ms']} ms/{c['waiting_calls']} "
                              f"text_reads={c['text_reads']} table_reads={c['table_reads']} "
                              f"locate_reads={c['locate_reads']} check={c['check_ms']} ms "
                              f"total={c['total_ms']} ms")

    def _route_text(self, match, query, head):
        start, end = _int(query, "start"), _int(query, "end")
        chars = _int(query, "chars", 400)
        payload = api.text_window(self.config, match.group(1), start, end, chars)
        status, size = self._send_json(payload, head)
        c = payload["cost"]
        return status, size, (f"chars={payload['chars']} text_reads={c['text_reads']} "
                              f"text={c['text_ms']} ms")

    def _route_find_quote(self, match, query, head):
        selection = (query.get("q") or [""])[0]
        if not selection.strip():
            raise Refusal(HTTPStatus.BAD_REQUEST, "missing ?q=")
        page = _int(query, "page") if query.get("page") else None
        x, y = _fraction(query, "x"), _fraction(query, "y")
        point = (x, y) if x is not None and y is not None else None
        payload = api.find_quote(self.config, match.group(1), selection, page, point)
        status, size = self._send_json(payload, head)
        c = payload["cost"]
        return status, size, (f"chars={len(selection)} page={page} found={payload['found']} "
                              f"match={payload['match']} "
                              f"count={payload['count']} on_page={payload['on_page']} "
                              f"chosen={payload['chosen_by']} exact={payload.get('exact')} "
                              f"find={c['find_ms']} ms locate_reads={c['locate_reads']} "
                              f"text_reads={c['text_reads']} total={c['total_ms']} ms")

    def _route_settings(self, match, query, head):
        payload = api.settings(self.config)
        status, size = self._send_json(payload, head)
        return status, size, (f"werkbank={payload['werkbank']} owner={payload['owner_token']} "
                              f"embeddings={payload['embeddings']}")


def _bars(pages: list[dict]) -> int:
    return sum(len(p["rects"]) for p in pages)


def workspace_root() -> Path:
    return Path(os.environ.get("BELEGWERK_WORKSPACE") or REPO.parent)


def make_server(port: int, config: api.ViewerConfig) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"config": config})
    server = ThreadingHTTPServer((HOST, port), handler)
    server.daemon_threads = True
    return server


def werkbank_address(value: str) -> str:
    """--werkbank: an http(s) address without query or fragment; the page appends /neu#record=."""
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        raise argparse.ArgumentTypeError(f"not an http(s) address without query or fragment: {value!r}")
    return value.strip().rstrip("/")


def parse_args(argv: list[str] | None = None,
               environ: dict[str, str] | None = None) -> argparse.Namespace:
    """The flags, each absent one taken from the environment, the profile or its generic default
    (Contract F §F.3.1, in that order); `profile` is the profile read (profile.py)."""
    env = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Serve the Belegwerk PDF viewer on 127.0.0.1.")
    parser.add_argument("--port", type=int, default=None,
                        help=f"[services.viewer_port of the profile, else {VIEWER_PORT}]")
    parser.add_argument("--index", type=Path, default=None,
                        help="[$BELEGWERK_WORKSPACE/var/search-indexes, else paths.indexes; "
                             "then /<library.store>/<library.index_profile>]")
    parser.add_argument("--store", type=Path, default=None,
                        help="[$BELEGWERK_WORKSPACE/var/stores, else paths.stores; "
                             "then /<library.store>]")
    parser.add_argument("--notes", type=Path, default=None,
                        help="the folder agents write notes into [paths.viewer_notes]")
    parser.add_argument("--chains", type=Path, default=None,
                        help="the folder agents write chains into [paths.viewer_chains]")
    parser.add_argument("--aussagewerk-door", type=Path,
                        default=Path(env.get("AUSSAGEWERK_DOOR")
                                     or REPO.parent / "aussagewerk/system/aussagewerk.py"))
    parser.add_argument("--aussagewerk-store", type=Path,
                        default=Path(env["AUSSAGEWERK_STORE"]) if env.get("AUSSAGEWERK_STORE") else None)
    parser.add_argument("--werkbank", type=werkbank_address, default=None,
                        help="the Werkbank a composed statement is handed to, as "
                             "<werkbank>/neu#record=<base64url JSON> "
                             f"[http://127.0.0.1:<services.werkbank_port, else {WERKBANK_PORT}>]")
    parser.add_argument("--aussagewerk-fixtures", type=Path, default=None,
                        help="<doc_id>.json in the door's shape, read when the door lacks 'belege'; "
                             "for chains statement-show.json and waiting-status-<list>.json, "
                             "read instead of the door")
    args = parser.parse_args(argv)
    try:
        profile = read_profile(env)
    except ProfileError as error:
        parser.error(f"profile: {error}")
    ws = env.get("BELEGWERK_WORKSPACE")
    indexes = Path(ws) / "var/search-indexes" if ws else profile.indexes
    stores = Path(ws) / "var/stores" if ws else profile.stores
    args.profile = profile
    args.port = profile.viewer_port if args.port is None else args.port
    args.index = args.index or indexes / profile.store / profile.index_profile
    args.store = args.store or stores / profile.store
    # Without a profile the notes and chains stay where agents write them today (§F.7).
    args.notes = args.notes or (profile.viewer_notes if profile.found else REPO / "notes")
    args.chains = args.chains or (profile.viewer_chains if profile.found else REPO / "chains")
    args.werkbank = args.werkbank or f"http://127.0.0.1:{profile.werkbank_port}"
    return args


def describe_profile(profile: Profile) -> str:
    """One start line: which profile, or its absence and what that keeps."""
    if not profile.found:
        return (f"WARNING: no profile at {profile.file}: notes and chains stay in {REPO / 'notes'} "
                f"and {REPO / 'chains'} unless given; everything else takes its generic default "
                f"(owner token {profile.owner_token}, no name, embeddings off) — Contract F §F.7")
    return (f"profile {profile.file}: owner {profile.owner_token}"
            f"{' (' + profile.name + ')' if profile.name else ', no name'}; "
            f"embeddings {profile.embeddings}; variant {profile.variant}")


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    profile = args.profile
    log(describe_profile(profile))
    if not args.index.is_dir():
        raise SystemExit(f"beleg-viewer: no index at {args.index}: give --index or "
                         f"$BELEGWERK_WORKSPACE, or set paths.indexes, library.store and "
                         f"library.index_profile in {profile.file}")
    if not args.store.is_dir():
        raise SystemExit(f"beleg-viewer: no store at {args.store}: give --store or "
                         f"$BELEGWERK_WORKSPACE, or set paths.stores and library.store in "
                         f"{profile.file}")
    started = time.perf_counter()
    library = Library(args.index.resolve(), args.store, variant=profile.variant)
    config = api.ViewerConfig(
        library=library,
        notes_dir=args.notes,
        aussagewerk=AussagewerkSettings(args.aussagewerk_door, args.aussagewerk_store,
                                        args.aussagewerk_fixtures, owner=profile.owner_token),
        static_dir=STATIC,
        chains_dir=args.chains,
        werkbank=args.werkbank,
        name=profile.name,
        embeddings=profile.embeddings,
        variant=profile.variant,
    )
    server = make_server(args.port, config)
    log(f"index {library.index_root} opened in {library.open_ms} ms; "
        f"store {args.store}; notes {args.notes}; chains {args.chains}; "
        f"werkbank {args.werkbank}; door {args.aussagewerk_door}"
        f"{' --store ' + str(args.aussagewerk_store) if args.aussagewerk_store else ''}")
    log(f"serving http://{HOST}:{args.port}/viewer/<doc_id>[+<doc_id>…] "
        f"(ready in {(time.perf_counter() - started) * 1000:.0f} ms)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
