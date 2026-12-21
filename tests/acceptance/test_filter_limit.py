from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from support import (
    Request,
    Response,
    StubService,
    fixture_json,
    fixtures_handler,
    hermetic_home,
    json_response,
    parse_single_json,
    run_tool,
)


def _paginated_server(pages_by_path: dict[str, list[list[dict]]], seen_pages: dict[str, list[int]]):
    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method != "POST" or request.path not in pages_by_path:
            return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")
        body = request.json if isinstance(request.json, dict) else {}
        raw_page = body.get("seite")
        if raw_page is None:
            query_values = request.query_values.get("seite")
            if query_values:
                raw_page = query_values[-1]
        try:
            seite = int(raw_page) if raw_page is not None else 1
        except (TypeError, ValueError):
            seite = 1
        if seite < 1:
            seite = 1
        seen_pages.setdefault(request.path, []).append(seite)
        pages = pages_by_path[request.path]
        if seite <= len(pages):
            entries = pages[seite - 1]
        else:
            entries = []
        weitere = seite < len(pages)
        return json_response({"eintraege": entries, "seite": seite, "weitere": weitere})

    return handler


def _splits(items: list, sizes: list[int]) -> list[list]:
    pages: list[list] = []
    start = 0
    for size in sizes:
        pages.append(items[start:start + size])
        start += size
    return pages


def _entry_schwere(entry: dict) -> str:
    return str(entry.get("schwere") or entry.get("gleisEinschraenkung") or "").upper()


def test_stoerungen_schwere_filter_vor_limit_ueber_seite(tmp_path):
    stoerungen = fixture_json("stoerungen.json")
    pages = _splits(stoerungen, [4, 4])
    assert sum(1 for item in pages[0] if item["gleisEinschraenkung"] == "SCHWER") < 4
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/stoerungen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["stoerungen", "--schwere", "schwer", "--limit", "4", "--json"],
            service.base_url,
            home,
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 4
    treffer = data["treffer"]
    assert len(treffer) == 4
    assert all(_entry_schwere(entry) == "SCHWER" for entry in treffer)
    ids = [entry["id"] for entry in treffer]
    assert len(set(ids)) == 4
    expected = [item["key"] for item in stoerungen if item["gleisEinschraenkung"] == "SCHWER"][:4]
    assert ids == expected
    assert 2 in seen_pages.get("/api/stoerungen", []), seen_pages
    assert max(seen_pages["/api/stoerungen"]) == 2


def test_stoerungen_ohne_filter_limit_ueber_seite(tmp_path):
    stoerungen = fixture_json("stoerungen.json")
    pages = _splits(stoerungen, [4, 4])
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/stoerungen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(["stoerungen", "--limit", "6", "--json"], service.base_url, home)
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 6
    ids = [entry["id"] for entry in data["treffer"]]
    assert len(ids) == 6
    assert len(set(ids)) == 6
    assert 2 in seen_pages.get("/api/stoerungen", []), seen_pages


def test_stoerungen_region_filter_vor_limit_ueber_seite(tmp_path):
    stoerungen = fixture_json("stoerungen.json")
    pages = _splits(stoerungen, [3, 5])
    assert (
        sum(1 for item in pages[0] if "SUEDWEST" in item.get("regionalbereiche", []))
        < 4
    )
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/stoerungen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["stoerungen", "--region", "suedwest", "--limit", "4", "--json"],
            service.base_url,
            home,
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 4
    for entry in data["treffer"]:
        regionen = [str(value).upper() for value in entry.get("regionalbereiche", [])]
        assert "SUEDWEST" in regionen, entry
    assert 2 in seen_pages.get("/api/stoerungen", []), seen_pages


def test_baustellen_nur_totalsperrung_vor_limit_ueber_seite(tmp_path):
    baustellen = fixture_json("baustellen.json")
    pages = _splits(baustellen, [6, 6])
    assert (
        sum(1 for item in pages[0] if item.get("wirkung") == "TOTALSPERRUNG") < 3
    )
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/baustellen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["baustellen", "--nur-totalsperrung", "--limit", "3", "--json"],
            service.base_url,
            home,
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 3
    treffer = data["treffer"]
    assert all(entry.get("wirkung") == "TOTALSPERRUNG" for entry in treffer), treffer
    assert [entry["id"] for entry in treffer] == ["41EF8.1", "41EF8.11", "3B54F.1"]
    assert 2 in seen_pages.get("/api/baustellen", []), seen_pages


def test_baustellen_suchbegriff_vor_limit_ueber_seite(tmp_path):
    baustellen = fixture_json("baustellen.json")
    pages = _splits(baustellen, [2, 10])
    assert not any("Hagen" in json.dumps(item, ensure_ascii=False) for item in pages[0])
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/baustellen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["baustellen", "Hagen", "--limit", "3", "--json"],
            service.base_url,
            home,
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 3
    for entry in data["treffer"]:
        assert "hagen" in json.dumps(entry, ensure_ascii=False).lower(), entry
        assert entry["id"].startswith("73744."), entry
    assert 2 in seen_pages.get("/api/baustellen", []), seen_pages


def test_baustellen_strecke_filter_vor_limit_ueber_seite(tmp_path):
    baustellen = fixture_json("baustellen.json")
    pages = _splits(baustellen, [2, 10])
    assert not any(2800 in item.get("streckennummern", []) for item in pages[0])
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/baustellen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["baustellen", "--strecke", "2800", "--limit", "3", "--json"],
            service.base_url,
            home,
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 3
    ids = [entry["id"] for entry in data["treffer"]]
    assert ids == ["73744.1", "73744.2", "73744.3"]
    assert all(2800 in entry.get("streckennummern", []) for entry in data["treffer"])
    assert 2 in seen_pages.get("/api/baustellen", []), seen_pages


def test_suche_suchbegriff_vor_limit_ueber_seite(tmp_path):
    stoerungen = fixture_json("stoerungen.json")
    baustellen = fixture_json("baustellen.json")
    pages = {
        "/api/stoerungen": _splits(stoerungen, [4, 4]),
        "/api/baustellen": _splits(baustellen, [2, 10]),
    }
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server(pages, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["suche", "Hagen", "--limit", "2", "--json"], service.base_url, home
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["stoerungen"]["anzahl"] == 0
    assert data["baustellen"]["anzahl"] == 2
    for entry in data["baustellen"]["treffer"]:
        assert "hagen" in json.dumps(entry, ensure_ascii=False).lower(), entry
    assert 2 in seen_pages.get("/api/baustellen", []), seen_pages


def test_stoerungen_zeitfenster_vor_limit_ueber_seite(tmp_path):
    expired = {
        "key": "BZI_EXPIRED",
        "gleisEinschraenkung": "LEICHT",
        "regionalbereiche": ["WEST"],
        "abgelaufen": True,
        "zeitraum": {
            "beginn": "2026-12-18T10:00:00",
            "ende": "2026-12-18T20:00:00",
        },
    }
    future = {
        "key": "BZI_FUTURE",
        "gleisEinschraenkung": "LEICHT",
        "regionalbereiche": ["WEST"],
        "abgelaufen": False,
        "zeitraum": {
            "beginn": "2026-12-19T05:00:00",
            "ende": "2026-12-19T09:00:00",
        },
    }
    valid1 = {
        "key": "BZI_VALID1",
        "gleisEinschraenkung": "LEICHT",
        "regionalbereiche": ["WEST"],
        "abgelaufen": False,
        "zeitraum": {
            "beginn": "2026-12-18T20:00:00",
            "ende": "2026-12-19T00:30:00",
        },
    }
    valid2 = {
        "key": "BZI_VALID2",
        "gleisEinschraenkung": "LEICHT",
        "regionalbereiche": ["WEST"],
        "abgelaufen": False,
        "zeitraum": {
            "beginn": "2026-12-18T21:00:00",
            "ende": "2026-12-19T00:50:00",
        },
    }
    pages = _splits([expired, future, valid1, valid2], [3, 1])
    seen_pages: dict[str, list[int]] = {}
    handler = _paginated_server({"/api/stoerungen": pages}, seen_pages)
    home = hermetic_home(tmp_path)
    with StubService(handler) as service:
        proc = run_tool(
            ["stoerungen", "--stunden", "1", "--limit", "2", "--json"],
            service.base_url,
            home,
        )
    assert proc.returncode == 0, proc.stderr
    data = parse_single_json(proc.stdout)
    assert data["anzahl"] == 2
    assert [entry["id"] for entry in data["treffer"]] == ["BZI_VALID1", "BZI_VALID2"]
    assert 2 in seen_pages.get("/api/stoerungen", []), seen_pages
