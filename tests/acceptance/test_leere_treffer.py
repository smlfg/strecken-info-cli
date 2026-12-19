from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from support import (
    LIST_PATHS,
    Request,
    Response,
    StubService,
    combined_output,
    fixtures_handler,
    hermetic_home,
    json_response,
    parse_single_json,
    run_tool,
)


def _empty_handler(request: Request) -> Response:
    if request.method == "GET" and request.path == "/api/websocket":
        return fixtures_handler(request)
    if request.method == "POST" and request.path in LIST_PATHS:
        return json_response([])
    return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")


def _hint_handler(request: Request) -> Response:
    if request.method == "GET" and request.path == "/api/websocket":
        return fixtures_handler(request)
    if request.method == "POST" and request.path in LIST_PATHS:
        return json_response(
            {
                "hinweis": "zu viele Treffer - bitte Suche einschränken",
                "fehler": "zu viele Treffer",
            }
        )
    return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")


def _next_step_present(output: str) -> bool:
    return (
        "Nächster Schritt" in output
        or "N\\u00e4chster Schritt" in output
        or "naechster_schritt" in output
    )


def _assert_no_zero_claim(output: str) -> None:
    assert re.search(r'"anzahl"\s*:\s*0\b', output) is None, output
    try:
        data = json.loads(output)
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, dict):
        assert data.get("anzahl") != 0, output


COMMANDS = [
    pytest.param(["stoerungen", "--json"], id="stoerungen"),
    pytest.param(["baustellen", "--json"], id="baustellen"),
    pytest.param(["suche", "Stuttgart", "--json"], id="suche"),
]


@pytest.mark.parametrize("args", COMMANDS)
def test_echte_leere_quelle_ergibt_exit0_und_anzahl_0(tmp_path, args):
    home = hermetic_home(tmp_path)
    with StubService(_empty_handler) as service:
        proc = run_tool(args, service.base_url, home)
    assert proc.returncode == 0, proc.stderr
    assert "Traceback (most recent call last)" not in combined_output(proc)
    data = parse_single_json(proc.stdout)
    assert data.get("anzahl") == 0, data
    if args[0] == "suche":
        assert data.get("stoerungen", {}).get("anzahl") == 0, data
        assert data.get("baustellen", {}).get("anzahl") == 0, data


def test_watch_echte_leere_quelle_ergibt_exit0_und_anzahl_0(tmp_path):
    home = hermetic_home(tmp_path)
    with StubService(_empty_handler) as service:
        add = run_tool(
            ["watch", "add", "Stuttgart", "--region", "suedwest"],
            service.base_url,
            home,
        )
        assert add.returncode == 0, combined_output(add)
        proc = run_tool(["watch", "check", "--json"], service.base_url, home)
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data.get("anzahl") == 0, data


@pytest.mark.parametrize("args", COMMANDS)
def test_quellhinweis_im_200_body_ist_fehler_keine_leere_liste(tmp_path, args):
    home = hermetic_home(tmp_path)
    with StubService(_hint_handler) as service:
        proc = run_tool(args, service.base_url, home)
    output = combined_output(proc)
    assert proc.returncode not in (0, None), output
    assert "Traceback (most recent call last)" not in output, output
    _assert_no_zero_claim(output)
    assert _next_step_present(output), output
    assert "zu viele treffer" in output.casefold() or "einschränken" in output.casefold(), output


def test_watch_quellhinweis_ist_fehler_und_nie_keine_neuen(tmp_path):
    home = hermetic_home(tmp_path)
    with StubService(_empty_handler) as setup_service:
        add = run_tool(
            ["watch", "add", "Stuttgart", "--region", "suedwest"],
            setup_service.base_url,
            home,
        )
        assert add.returncode == 0, combined_output(add)
    with StubService(_hint_handler) as service:
        proc = run_tool(["watch", "check", "--json"], service.base_url, home)
    output = combined_output(proc)
    assert proc.returncode not in (0, None), output
    assert "Traceback (most recent call last)" not in output, output
    _assert_no_zero_claim(output)
    assert "keine neuen" not in output.casefold(), output
    assert _next_step_present(output), output


INVALID_FILTERS = [
    pytest.param(
        ["stoerungen", "--region", "mars", "--json"],
        ["mitte", "nord", "ost", "sued", "suedost", "suedwest", "west"],
        id="region",
    ),
    pytest.param(
        ["baustellen", "--schwere", "extrem", "--json"],
        ["leicht", "mittel", "schwer"],
        id="schwere",
    ),
    pytest.param(
        ["stoerungen", "--limit", "0", "--json"],
        ["limit"],
        id="limit-0",
    ),
    pytest.param(
        ["stoerungen", "--stunden", "0", "--json"],
        ["stunden"],
        id="stunden-0",
    ),
    pytest.param(
        ["baustellen", "--strecke", "abc", "--json"],
        ["strecke"],
        id="strecke",
    ),
    pytest.param(
        ["suche", "--json"],
        [],
        id="suche-ohne-begriff",
    ),
]


@pytest.mark.parametrize("args,allowed", INVALID_FILTERS)
def test_ungueltiger_filterwert_ergibt_exit2_mit_erlaubten_werten(
    tmp_path, args, allowed
):
    home = hermetic_home(tmp_path)
    with StubService(fixtures_handler) as service:
        proc = run_tool(args, service.base_url, home)
    output = combined_output(proc)
    assert proc.returncode == 2, f"Exit {proc.returncode}\n{output}"
    assert "Traceback (most recent call last)" not in output, output
    _assert_no_zero_claim(output)
    lowered = output.casefold()
    for token in allowed:
        assert token in lowered, f"erlaubter Wert {token!r} fehlt\n{output}"
