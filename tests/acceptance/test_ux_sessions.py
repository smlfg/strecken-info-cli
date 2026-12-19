from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from support import REPO_ROOT, ensure_harness_path, run_tty

ensure_harness_path()
from fake_server import FakeServer  # noqa: E402
from ux_spec import parse  # noqa: E402


def _spec():
    return parse(REPO_ROOT / "docs" / "UX.md")


def _assert_clean(code: int | None, text: str, expected: list[str]) -> None:
    assert code == 0, f"Exit {code}, Ausgabe:\n{text}"
    assert "Traceback (most recent call last)" not in text, text
    for line in expected:
        assert line in text, f"erwartete Ausgabe fehlt: {line!r}\n{text}"


def test_ux_session_installation_und_datenstand(tmp_path):
    spec = _spec()
    with FakeServer(spec, REPO_ROOT) as server:
        code, text = run_tty(["status"], server.base_url, tmp_path / "home")
        _assert_clean(
            code,
            text,
            ["Revision: 4024715", "Aktive Störungen: 8", "Aktive Baustellen: 12"],
        )
        paths = [(request.method, request.path) for request in server.requests]
        assert ("GET", "/api/websocket") in paths, paths
        assert ("POST", "/api/stoerungen") in paths, paths
        assert ("POST", "/api/baustellen") in paths, paths


def test_ux_session_stoerungen_suedwest_limit(tmp_path):
    spec = _spec()
    with FakeServer(spec, REPO_ROOT) as server:
        code, text = run_tty(
            ["stoerungen", "--region", "suedwest", "--limit", "5"],
            server.base_url,
            tmp_path / "home",
        )
        _assert_clean(
            code,
            text,
            [
                "5 Störungen",
                "BZI_35991",
                "BZI_36065",
                "BZI_36067",
                "BZI_36070",
                "BZI_36074",
            ],
        )
        assert "BZI_15178" not in text, text
        assert any(request.path == "/api/stoerungen" for request in server.requests)


def test_ux_session_baustellen_stuttgart(tmp_path):
    spec = _spec()
    with FakeServer(spec, REPO_ROOT) as server:
        code, text = run_tty(
            ["baustellen", "Stuttgart", "--limit", "5"],
            server.base_url,
            tmp_path / "home",
        )
        _assert_clean(
            code,
            text,
            [
                "2 Baustellen",
                "72720.1",
                "72720.2",
                "Stuttgart-Bad Cannstatt",
            ],
        )
        assert any(request.path == "/api/baustellen" for request in server.requests)


def test_ux_session_suche_strecke_2800(tmp_path):
    spec = _spec()
    with FakeServer(spec, REPO_ROOT) as server:
        code, text = run_tty(["suche", "2800"], server.base_url, tmp_path / "home")
        _assert_clean(
            code,
            text,
            [
                "Störungen: 2",
                "BZI_15178",
                "BZI_35853",
                "Baustellen: 4",
                "73744.1",
                "73744.2",
                "73744.3",
                "73744.4",
            ],
        )
        paths = [request.path for request in server.requests]
        assert "/api/stoerungen" in paths, paths
        assert "/api/baustellen" in paths, paths


def test_ux_session_detail_stoerung(tmp_path):
    spec = _spec()
    with FakeServer(spec, REPO_ROOT) as server:
        code, text = run_tty(
            ["detail", "BZI_36074"], server.base_url, tmp_path / "home"
        )
        _assert_clean(
            code,
            text,
            [
                "BZI_36074",
                "Personenunfall zwischen Freudenstadt Hbf und Schopfloch.",
                "Strecke: 4880",
                "SCHWER",
            ],
        )
        assert any(request.path == "/api/stoerungen" for request in server.requests)
