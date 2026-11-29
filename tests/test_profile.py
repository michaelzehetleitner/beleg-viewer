"""The profile (Contract F §F.3) and what the viewer takes from it: the reader's defaults and
refusals, the order flag > environment > profile > generic default, the settings endpoint, and
meaning search switched off. Every value here is invented; needs no library.
"""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

import pytest

from beleg_viewer import api
from beleg_viewer.aussagewerk import AussagewerkSettings
from beleg_viewer.profile import ProfileError, read_profile
from beleg_viewer.server import HOST, REPO, STATIC, describe_profile, make_server, parse_args

PROFILE = """
[person]
name = "Kim Beispiel"
email = "kim@example.org"
owner_token = "kim"

[paths]
stores = "bibliothek/stores"
indexes = "/srv/indizes"
viewer_notes = "~/notizen"

[services]
viewer_port = 9201
werkbank_port = 9202
label_prefix = "org.example"

[library]
store = "testbestand"
index_profile = "p7"
metadata_source = "files"

[features]
embeddings = "openai"
grobid = "off"

[domain]
variant = "legal"

[later]
something = "a newer profile's section"
"""


def _data(tmp_path: Path, text: str | None = PROFILE) -> dict[str, str]:
    data = tmp_path / "daten"
    data.mkdir(parents=True)
    if text is not None:
        (data / "profile.toml").write_text(text, encoding="utf-8")
    return {"BELEGWERK_DATA": str(data)}


def test_without_a_profile_every_value_is_generic(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    profile = read_profile({})
    assert profile.data == tmp_path / "Belegwerk-Daten" and not profile.found
    assert (profile.name, profile.owner_token) == (None, "owner")
    assert (profile.viewer_port, profile.werkbank_port) == (8791, 8796)
    assert (profile.embeddings, profile.variant) == ("off", "research")
    assert profile.index_dir == tmp_path / "Belegwerk-Daten/library/indexes/library/current"
    assert profile.store_dir == tmp_path / "Belegwerk-Daten/library/stores/library"
    assert profile.viewer_notes == tmp_path / "Belegwerk-Daten/viewer/notes"
    assert profile.viewer_chains == tmp_path / "Belegwerk-Daten/viewer/chains"


def test_a_profile_relative_absolute_and_home_paths_unknown_keys_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))
    env = _data(tmp_path)
    profile = read_profile(env)
    data = Path(env["BELEGWERK_DATA"])
    assert profile.found and profile.file == data / "profile.toml"
    assert (profile.name, profile.owner_token) == ("Kim Beispiel", "kim")
    assert (profile.viewer_port, profile.werkbank_port) == (9201, 9202)
    assert profile.store_dir == data / "bibliothek/stores/testbestand"
    assert profile.index_dir == Path("/srv/indizes/testbestand/p7")
    assert profile.viewer_notes == tmp_path / "heim/notizen"
    assert profile.viewer_chains == data / "viewer/chains"  # not named: the data folder's
    assert (profile.embeddings, profile.variant) == ("openai", "legal")


@pytest.mark.parametrize("text,key", [
    ('[services]\nviewer_port = "9201"', "services.viewer_port"),
    ("[services]\nwerkbank_port = 70000", "services.werkbank_port"),
    ('[features]\nembeddings = "maybe"', "features.embeddings"),
    ('[person]\nowner_token = "agent"', "person.owner_token"),
    ('[person]\nowner_token = "zwei worte"', "person.owner_token"),
    ("[person]\nname = 7", "person.name"),
    ('[library]\nstore = "../anderswo"', "library.store"),
    ('[domain]\nvariant = "medizin"', "domain.variant"),
    ('paths = "x"', "[paths]"),
    ("[person\nname = 'kaputt'", "not readable as TOML"),
])
def test_a_wrong_key_stops_the_start_and_names_the_key(tmp_path, text, key):
    with pytest.raises(ProfileError, match=key.replace("[", r"\[").replace("]", r"\]")):
        read_profile(_data(tmp_path, text))


def test_precedence_flag_environment_profile(tmp_path):
    env = _data(tmp_path)
    data = Path(env["BELEGWERK_DATA"])
    args = parse_args([], env)
    assert args.port == 9201 and args.werkbank == "http://127.0.0.1:9202"
    assert args.index == Path("/srv/indizes/testbestand/p7")
    assert args.store == data / "bibliothek/stores/testbestand"
    assert args.chains == data / "viewer/chains"
    # The workspace variable beats the profile's paths; the store's name stays the profile's.
    ws = {**env, "BELEGWERK_WORKSPACE": str(tmp_path / "ws")}
    args = parse_args([], ws)
    assert args.index == tmp_path / "ws/var/search-indexes/testbestand/p7"
    assert args.store == tmp_path / "ws/var/stores/testbestand"
    # A flag beats both.
    args = parse_args(["--port", "9301", "--index", "/i", "--store", "/s", "--notes", "/n",
                       "--chains", "/c", "--werkbank", "http://127.0.0.1:9302/"], ws)
    assert (args.port, args.index, args.store, args.notes, args.chains, args.werkbank) == (
        9301, Path("/i"), Path("/s"), Path("/n"), Path("/c"), "http://127.0.0.1:9302")


def test_without_a_profile_notes_and_chains_stay_in_the_repository_with_a_warning(tmp_path):
    env = _data(tmp_path, None)
    args = parse_args([], env)
    assert not args.profile.found
    assert (args.notes, args.chains) == (REPO / "notes", REPO / "chains")
    assert args.port == 8791 and args.werkbank == "http://127.0.0.1:8796"
    warning = describe_profile(args.profile)
    assert warning.startswith("WARNING: no profile at ") and str(REPO / "notes") in warning
    # A profile that names no paths puts them in the data folder (§F.2).
    env = _data(tmp_path / "zwei", '[person]\nowner_token = "kim"\n')
    args = parse_args([], env)
    data = Path(env["BELEGWERK_DATA"])
    assert (args.notes, args.chains) == (data / "viewer/notes", data / "viewer/chains")
    assert "owner kim, no name" in describe_profile(args.profile)


def test_a_broken_profile_ends_the_start(tmp_path, capsys):
    with pytest.raises(SystemExit):
        parse_args([], _data(tmp_path, '[services]\nviewer_port = "x"'))
    assert "services.viewer_port" in capsys.readouterr().err


@pytest.fixture()
def serve(tmp_path):
    servers = []

    def start(**fields):
        settings = AussagewerkSettings(None, owner=fields.pop("owner", "owner"))
        config = api.ViewerConfig(None, tmp_path, settings, STATIC, tmp_path, **fields)
        httpd = make_server(0, config)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        servers.append(httpd)
        return httpd.server_address[1]

    yield start
    for httpd in servers:
        httpd.shutdown()
        httpd.server_close()


def _get(port: int, path: str):
    connection = http.client.HTTPConnection(HOST, port, timeout=10)
    connection.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
    response = connection.getresponse()
    body = json.loads(response.read())
    connection.close()
    return response.status, body


def test_the_settings_endpoint_hands_the_page_the_profiles_values(serve):
    port = serve(owner="kim", name="Kim Beispiel", werkbank="http://127.0.0.1:9202",
                 embeddings="openai", variant="legal")
    status, got = _get(port, "/api/settings")
    assert status == 200 and got == {
        "werkbank": "http://127.0.0.1:9202", "hand_over": "http://127.0.0.1:9202/neu#record=",
        "owner_token": "kim", "name": "Kim Beispiel", "embeddings": "openai",
        "modes": ["lexical", "semantic", "hybrid"], "variant": "legal"}


def test_embeddings_off_offers_lexical_search_only(serve):
    port = serve(embeddings="off")
    status, got = _get(port, "/api/settings")
    assert status == 200 and got["modes"] == ["lexical"] and got["embeddings"] == "off"
    assert (got["werkbank"], got["hand_over"], got["name"]) == (None, None, None)
    for mode in ("semantic", "hybrid"):
        status, got = _get(port, f"/api/search/zot_0123456789abcdef?q=Wort&mode={mode}")
        assert status == 400 and "features.embeddings = off" in got["error"]
