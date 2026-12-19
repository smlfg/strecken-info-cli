from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from support import (
    StubService,
    combined_output,
    error_handler,
    hermetic_home,
    run_tool,
)

ERROR_FORMS = [
    pytest.param(
        404,
        "text/html;charset=UTF-8",
        b"<html><body><h1>404 Not Found</h1></body></html>",
        {},
        id="404",
    ),
    pytest.param(
        410,
        "text/html;charset=UTF-8",
        b"<html><body><h1>410 Gone</h1></body></html>",
        {},
        id="410",
    ),
    pytest.param(
        302,
        "text/html;charset=UTF-8",
        b"<html><body>302 Found</body></html>",
        {"Location": "/"},
        id="302",
    ),
    pytest.param(
        200,
        "text/html;charset=UTF-8",
        b"<html><body><h1>Fehler 404</h1><p>Suche</p></body></html>",
        {},
        id="text/html",
    ),
]


def _assert_not_found(proc, label: str) -> None:
    output = combined_output(proc)
    assert proc.returncode == 1, f"{label}: Exit {proc.returncode}\n{output}"
    assert "nicht gefunden" in output.casefold(), f"{label}: Meldung fehlt\n{output}"
    assert (
        "Nächster Schritt" in output
        or "N\\u00e4chster Schritt" in output
        or "naechster_schritt" in output
    ), f"{label}: nächster Schritt fehlt\n{output}"
    assert "Traceback (most recent call last)" not in output, f"{label}: Traceback\n{output}"


@pytest.mark.parametrize("status,content_type,body,headers", ERROR_FORMS)
def test_detail_fehlerformen_status_und_inhaltstyp(
    tmp_path, status, content_type, body, headers
):
    home = hermetic_home(tmp_path)
    handler = error_handler(status, content_type, body, headers=headers)
    with StubService(handler) as service:
        proc = run_tool(["detail", "BZI_99999"], service.base_url, home)
    _assert_not_found(proc, f"detail {status} {content_type}")


def test_detail_unbekannte_kennung_gegen_echte_fixtures(tmp_path):
    from support import fixtures_handler

    home = hermetic_home(tmp_path)
    with StubService(fixtures_handler) as service:
        proc = run_tool(["detail", "BZI_99999"], service.base_url, home)
    output = combined_output(proc)
    assert proc.returncode == 1, f"Exit {proc.returncode}\n{output}"
    assert "nicht gefunden" in output.casefold(), output
    assert "stoerungen" in output or "baustellen" in output, output
    assert "Traceback (most recent call last)" not in output, output


@pytest.mark.parametrize("status,content_type,body,headers", ERROR_FORMS)
def test_hauptabruf_stoerungen_fehlerformen(
    tmp_path, status, content_type, body, headers
):
    home = hermetic_home(tmp_path)
    handler = error_handler(status, content_type, body, headers=headers)
    with StubService(handler) as service:
        proc = run_tool(["stoerungen", "--limit", "2"], service.base_url, home)
    _assert_not_found(proc, f"stoerungen {status} {content_type}")


@pytest.mark.parametrize("status,content_type,body,headers", ERROR_FORMS)
def test_hauptabruf_baustellen_fehlerformen(
    tmp_path, status, content_type, body, headers
):
    home = hermetic_home(tmp_path)
    handler = error_handler(status, content_type, body, headers=headers)
    with StubService(handler) as service:
        proc = run_tool(["baustellen", "Stuttgart"], service.base_url, home)
    _assert_not_found(proc, f"baustellen {status} {content_type}")


@pytest.mark.parametrize("status,content_type,body,headers", ERROR_FORMS)
def test_hauptabruf_suche_fehlerformen(
    tmp_path, status, content_type, body, headers
):
    home = hermetic_home(tmp_path)
    handler = error_handler(status, content_type, body, headers=headers)
    with StubService(handler) as service:
        proc = run_tool(["suche", "2800"], service.base_url, home)
    _assert_not_found(proc, f"suche {status} {content_type}")


@pytest.mark.parametrize("status,content_type,body,headers", ERROR_FORMS)
def test_hauptabruf_status_fehlerformen(
    tmp_path, status, content_type, body, headers
):
    home = hermetic_home(tmp_path)
    handler = error_handler(status, content_type, body, headers=headers)
    with StubService(handler) as service:
        proc = run_tool(["status"], service.base_url, home)
    _assert_not_found(proc, f"status {status} {content_type}")
