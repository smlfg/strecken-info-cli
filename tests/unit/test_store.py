from __future__ import annotations

import json
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
ACCEPTANCE = REPO_ROOT / "tests" / "acceptance"
if str(ACCEPTANCE) not in sys.path:
    sys.path.insert(0, str(ACCEPTANCE))

from support import Response, StubService, fixtures_handler, json_response  # noqa: E402

from strecken_info import commands  # noqa: E402
from strecken_info.store import (  # noqa: E402
    config_dir,
    config_path,
    load_config,
    load_watch_store,
    reset_config,
    save_config,
    save_watch_store,
)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_config_wird_mit_0600_und_verzeichnis_0700_gespeichert(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    path = save_config({"region": "suedwest", "ort": "Stuttgart", "strecke": "2800"})
    assert path == config_path()
    assert _mode(config_dir()) == 0o700
    assert _mode(path) == 0o600
    assert load_config() == {"region": "suedwest", "ort": "Stuttgart", "strecke": 2800}

    save_config({"region": "nord", "ort": "Stuttgart", "strecke": 2800})
    assert load_config() == {"region": "nord", "ort": "Stuttgart", "strecke": 2800}

    reset_config()
    assert not path.exists()
    assert load_config() == {}
    reset_config()


def test_watch_store_ist_0600(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    watch = {"id": 1, "suche": "Stuttgart", "region": "suedwest", "strecke": None, "typ": "beide"}
    path = save_watch_store({"watches": [watch], "staende": {}})
    assert _mode(path) == 0o600
    assert load_watch_store()["watches"] == [watch]


def test_watch_check_meldet_neu_dann_geaendert(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    watch = {"id": 1, "suche": None, "region": None, "strecke": None, "typ": "stoerungen"}
    save_watch_store({"watches": [watch], "staende": {}})
    state = {"text": "erste Meldung"}

    def handler(request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path == "/api/stoerungen":
            return json_response(
                [
                    {
                        "key": "BZI_1",
                        "text": state["text"],
                        "gleisEinschraenkung": "LEICHT",
                        "regionalbereiche": ["WEST"],
                    }
                ]
            )
        if request.method == "POST" and request.path == "/api/baustellen":
            return json_response([])
        return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")

    args = SimpleNamespace(json=True)
    with StubService(handler) as service:
        monkeypatch.setenv("STRECKEN_INFO_BASE_URL", service.base_url)
        assert commands.cmd_watch_check(args) == 0
        first = json.loads(capsys.readouterr().out)
        assert first["anzahl"] == 1
        assert [item["id"] for item in first["neu"]] == ["BZI_1"]

        assert commands.cmd_watch_check(args) == 0
        second = json.loads(capsys.readouterr().out)
        assert second["anzahl"] == 0
        assert second["neu"] == [] and second["geaendert"] == []

        state["text"] = "geänderte Meldung"
        assert commands.cmd_watch_check(args) == 0
        third = json.loads(capsys.readouterr().out)
        assert third["anzahl"] == 1
        assert third["neu"] == []
        assert [item["id"] for item in third["geaendert"]] == ["BZI_1"]


def test_watch_check_ignoriert_volatile_referenzzeit(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    watch = {"id": 1, "suche": None, "region": None, "strecke": None, "typ": "stoerungen"}
    save_watch_store({"watches": [watch], "staende": {}})
    state = {"referenz": "2026-12-19T00:00:00.000000001"}

    def handler(request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path == "/api/stoerungen":
            return json_response(
                [
                    {
                        "key": "BZI_15178",
                        "text": "unverändert",
                        "gleisEinschraenkung": "SCHWER",
                        "regionalbereiche": ["WEST"],
                        "abgelaufen": False,
                        "referenzZeitpunktFuerAblauf": state["referenz"],
                    }
                ]
            )
        if request.method == "POST" and request.path == "/api/baustellen":
            return json_response([])
        return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")

    args = SimpleNamespace(json=True)
    with StubService(handler) as service:
        monkeypatch.setenv("STRECKEN_INFO_BASE_URL", service.base_url)
        assert commands.cmd_watch_check(args) == 0
        first = json.loads(capsys.readouterr().out)
        assert first["anzahl"] == 1
        assert [item["id"] for item in first["neu"]] == ["BZI_15178"]

        state["referenz"] = "2026-12-19T00:00:00.999999999"
        assert commands.cmd_watch_check(args) == 0
        second = json.loads(capsys.readouterr().out)
        assert second["anzahl"] == 0
        assert second["neu"] == [] and second["geaendert"] == []
