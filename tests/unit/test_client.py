from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import sys
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ACCEPTANCE = REPO_ROOT / "tests" / "acceptance"
if str(ACCEPTANCE) not in sys.path:
    sys.path.insert(0, str(ACCEPTANCE))

from support import (  # noqa: E402
    Request,
    Response,
    StubService,
    fixture_json,
    fixtures_handler,
    json_response,
)

from strecken_info.client import Client  # noqa: E402
from strecken_info.errors import ContentError, NotFoundError, SourceError  # noqa: E402
from strecken_info.filters import build_filter  # noqa: E402


def test_metadata_and_lists_gegen_fixtures():
    with StubService(fixtures_handler) as service:
        client = Client(service.base_url)
        meta = client.get_metadata()
        assert meta["revision"] == 4024715
        assert meta["stoerungenDatenstand"] == "2026-12-19T09:13:59.132983"
        assert meta["baustellenDatenstand"] == "2026-12-18T15:19:29.894911"
        assert meta["endeBauplanung"] == "2027-12-11"

        stoerungen = list(client.iter_entries("stoerungen", build_filter()))
        baustellen = list(client.iter_entries("baustellen", build_filter()))
        ruhen = list(client.iter_entries("streckenruhen", build_filter()))

        assert len(stoerungen) == len(fixture_json("stoerungen.json")) == 8
        assert len(baustellen) == len(fixture_json("baustellen.json")) == 12
        assert ruhen == []

        methods = [(request.method, request.path) for request in service.requests]
        assert ("GET", "/api/websocket") in methods
        for path in ("/api/stoerungen", "/api/baustellen", "/api/streckenruhen"):
            assert ("POST", path) in methods
        post = next(r for r in service.requests if r.path == "/api/stoerungen")
        assert post.json["revision"] == 4024715
        flt = post.json["filter"]
        assert flt["regionalbereiche"] == [
            "MITTE",
            "NORD",
            "OST",
            "SUED",
            "SUEDOST",
            "SUEDWEST",
            "WEST",
        ]
        assert flt["zeitraum"] == {"type": "ROLLIEREND", "stunden": 24}
        assert flt["baustellenNurTotalsperrung"] is False
        assert flt["streckennummern"] == []


def test_folgeseiten_werden_mit_seite_nummer_geladen():
    pages = [[{"key": "A_1"}], [{"key": "A_2"}], [{"key": "A_3"}]]
    seen: list[dict] = []

    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path == "/api/stoerungen":
            body = request.json
            seen.append(body)
            seite = int(body.get("seite", 1))
            return json_response(
                {
                    "eintraege": pages[seite - 1] if seite <= len(pages) else [],
                    "seite": seite,
                    "weitere": seite < len(pages),
                }
            )
        return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")

    with StubService(handler) as service:
        client = Client(service.base_url)
        entries = list(client.iter_entries("stoerungen", build_filter()))
    assert [entry["key"] for entry in entries] == ["A_1", "A_2", "A_3"]
    assert "seite" not in seen[0]
    assert seen[1]["seite"] == 2
    assert seen[2]["seite"] == 3


def test_ungueltige_revision_wird_einmal_nachgeholt():
    state = {"revision": 100, "gets": 0}

    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            state["gets"] += 1
            return json_response({"revision": state["revision"], "type": "HANDSHAKE"})
        if request.method == "POST" and request.path == "/api/stoerungen":
            revision = request.json.get("revision")
            if revision == 100:
                state["revision"] = 101
                return json_response({"error": "invalid_request"}, status=400)
            return json_response([{"key": "BZI_1", "revision": revision}])
        return Response(404, "text/plain;charset=UTF-8", b"")

    with StubService(handler) as service:
        client = Client(service.base_url)
        result = client.fetch_page("stoerungen", build_filter())
    assert state["gets"] == 2
    assert result.entries == [{"key": "BZI_1", "revision": 101}]


def test_dauerhaft_ungueltige_revision_endet_mit_fehler():
    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            return json_response({"revision": 100})
        if request.method == "POST" and request.path == "/api/stoerungen":
            return json_response({"error": "invalid_request"}, status=400)
        return Response(404, "text/plain;charset=UTF-8", b"")

    with StubService(handler) as service:
        client = Client(service.base_url)
        with pytest.raises(ContentError) as excinfo:
            client.fetch_page("stoerungen", build_filter())
    assert excinfo.value.exit_code == 1
    assert "nicht gefunden" in str(excinfo.value).casefold()
    gets = sum(1 for r in service.requests if r.path == "/api/websocket")
    posts = sum(1 for r in service.requests if r.path == "/api/stoerungen")
    assert gets == 2 and posts == 2


@pytest.mark.parametrize(
    "status,content_type,body,headers",
    [
        (404, "text/html;charset=UTF-8", b"<html>404</html>", {}),
        (410, "text/html;charset=UTF-8", b"<html>410</html>", {}),
        (302, "text/html;charset=UTF-8", b"<html>302</html>", {"Location": "/"}),
        (200, "text/html;charset=UTF-8", b"<html>Fehler</html>", {}),
    ],
)
def test_fehlerformen_sind_not_found(status, content_type, body, headers):
    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path == "/api/stoerungen":
            return Response(status=status, content_type=content_type, body=body, headers=headers)
        return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")

    with StubService(handler) as service:
        client = Client(service.base_url)
        with pytest.raises(NotFoundError) as excinfo:
            client.fetch_page("stoerungen", build_filter())
    assert excinfo.value.exit_code == 1
    assert "nicht gefunden" in str(excinfo.value).casefold()


def test_quellhinweis_im_200_body_ist_content_fehler():
    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path == "/api/stoerungen":
            return json_response(
                {"hinweis": "zu viele Treffer - bitte Suche einschränken", "fehler": "zu viele Treffer"}
            )
        return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")

    with StubService(handler) as service:
        client = Client(service.base_url)
        with pytest.raises(ContentError) as excinfo:
            client.fetch_page("stoerungen", build_filter())
    assert excinfo.value.exit_code == 1
    assert "zu viele treffer" in str(excinfo.value).casefold()
    assert "einschränken" in excinfo.value.next_step.casefold()


def test_kaputtes_json_ist_content_fehler():
    def handler(request: Request):
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path == "/api/stoerungen":
            return Response(200, "application/json;charset=UTF-8", b"{kaputt")
        return Response(404, "text/html;charset=UTF-8", b"<html>404</html>")

    with StubService(handler) as service:
        client = Client(service.base_url)
        with pytest.raises(ContentError) as excinfo:
            client.fetch_page("stoerungen", build_filter())
    assert excinfo.value.exit_code == 1


def test_netzfehler_ergibt_source_error_exit3():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    client = Client(f"http://127.0.0.1:{port}", timeout=0.4)
    with pytest.raises(SourceError) as excinfo:
        client.fetch_page("stoerungen", build_filter())
    assert excinfo.value.exit_code == 3


def _read_client_frame(conn: socket.socket) -> tuple[int, bytes]:
    header = conn.recv(2)
    while len(header) < 2:
        header += conn.recv(2 - len(header))
    opcode = header[0] & 0x0F
    masked = bool(header[1] & 0x80)
    length = header[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", conn.recv(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", conn.recv(8))[0]
    mask = conn.recv(4) if masked else b"\x00\x00\x00\x00"
    payload = b""
    while len(payload) < length:
        payload += conn.recv(length - len(payload))
    if masked:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


def _send_server_frame(conn: socket.socket, opcode: int, payload: bytes) -> None:
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    conn.sendall(bytes(header) + payload)


def test_websocket_fallback_rfc6455_mit_ping_und_pong():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    port = listener.getsockname()[1]
    received: dict[str, object] = {}
    errors: list[BaseException] = []

    def handle(conn: socket.socket) -> None:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
        request_text = data.decode("latin-1", "replace")
        if "Upgrade: websocket" not in request_text:
            conn.sendall(
                b"HTTP/1.1 404 Not Found\r\nContent-Type: text/plain;charset=UTF-8\r\n"
                b"Content-Length: 0\r\nConnection: close\r\n\r\n"
            )
            conn.close()
            return
        headers = {}
        for line in request_text.split("\r\n")[1:]:
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        key = headers["sec-websocket-key"]
        accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        ).decode()
        conn.sendall(
            (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
            ).encode()
        )
        opcode, payload = _read_client_frame(conn)
        received["handshake_opcode"] = opcode
        received["handshake"] = json.loads(payload.decode())
        _send_server_frame(conn, 9, b"ping-data")
        opcode, payload = _read_client_frame(conn)
        received["pong_opcode"] = opcode
        received["pong"] = payload
        _send_server_frame(
            conn,
            1,
            json.dumps(
                {
                    "type": "HANDSHAKE",
                    "revision": 987654,
                    "stoerungenDatenstand": "2026-12-19T00:00:00",
                    "baustellenDatenstand": "2026-12-18T00:00:00",
                    "endeBauplanung": "2027-01-01",
                }
            ).encode(),
        )
        conn.close()

    def serve() -> None:
        try:
            for _ in range(2):
                conn, _addr = listener.accept()
                handle(conn)
        except BaseException as exc:  # pragma: no cover - Fehler sichtbar machen
            errors.append(exc)
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        client = Client(f"http://127.0.0.1:{port}", timeout=3.0)
        meta = client.get_metadata()
    finally:
        thread.join(timeout=5)
    assert not errors, errors
    assert received["handshake_opcode"] == 1
    assert received["handshake"] == {"type": "HANDSHAKE", "revision": None}
    assert received["pong_opcode"] == 10
    assert received["pong"] == b"ping-data"
    assert meta["revision"] == 987654
    assert meta["endeBauplanung"] == "2027-01-01"
