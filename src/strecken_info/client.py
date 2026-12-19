"""HTTP-/WebSocket-Client für strecken-info.de (nur Standardbibliothek)."""

from __future__ import annotations

import base64
import json
import os
import socket
import ssl
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterator

from .errors import ContentError, NotFoundError, SourceError
from .filters import build_filter

DEFAULT_BASE_URL = "https://strecken-info.de"
DEFAULT_TIMEOUT = 20.0

ENDPOINTS = {
    "stoerungen": "/api/stoerungen",
    "baustellen": "/api/baustellen",
    "streckenruhen": "/api/streckenruhen",
}

NEXT_NETWORK = (
    "Netzverbindung prüfen und STRECKEN_INFO_BASE_URL kontrollieren, "
    "dann erneut versuchen (z. B. strecken-info status)."
)
NEXT_NOT_FOUND = (
    "Basis-URL und Dienst prüfen; bei Suchergebnissen erneut mit "
    "strecken-info stoerungen bzw. strecken-info baustellen versuchen."
)
NEXT_CONTENT_HINT = (
    "Suche einschränken (Ort, Region, Strecke oder --stunden) und erneut versuchen."
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)


@dataclass
class PageResult:
    entries: list[dict[str, Any]]
    has_more: bool = False
    page: int = 1


def _is_json_content_type(content_type: str) -> bool:
    media = (content_type or "").split(";", 1)[0].strip().lower()
    return media == "application/json" or media.endswith("+json")


def _revision_from(raw: Any) -> int | None:
    if isinstance(raw, dict):
        raw = raw.get("nummer")
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _meta_from_data(data: Any) -> dict[str, Any] | None:
    if not isinstance(data, dict):
        return None
    revision = _revision_from(data.get("revision"))
    if revision is None:
        return None
    meta = dict(data)
    meta["revision"] = revision
    for key in ("stoerungenDatenstand", "baustellenDatenstand", "endeBauplanung"):
        meta.setdefault(key, None)
    return meta


class Client:
    def __init__(self, base_url: str | None = None, timeout: float = DEFAULT_TIMEOUT):
        raw = base_url
        if raw is None:
            raw = os.environ.get("STRECKEN_INFO_BASE_URL") or DEFAULT_BASE_URL
        raw = str(raw).strip().rstrip("/")
        parsed = urllib.parse.urlsplit(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise SourceError(
                f"Ungültige Basis-URL {raw!r}. Erwartet wird http://… oder https://….", NEXT_NETWORK
            )
        self.base_url = raw
        self._parsed = parsed
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )
        self._meta: dict[str, Any] | None = None
        self._revision: int | None = None

    def _request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
    ) -> tuple[int, str, bytes]:
        url = self.base_url + path
        body = None
        headers = {"Accept": "application/json"}
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json;charset=UTF-8"
        request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                status = getattr(response, "status", response.getcode())
                content_type = response.headers.get("Content-Type", "") or ""
                payload = response.read()
                return int(status), content_type, payload
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            except Exception:
                payload = b""
            content_type = ""
            if exc.headers is not None:
                content_type = exc.headers.get("Content-Type", "") or ""
            return int(exc.code), content_type, payload
        except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise SourceError(f"Quelle nicht erreichbar: {reason}", NEXT_NETWORK) from exc

    def _get_revision_http(self) -> dict[str, Any] | None:
        status, _content_type, payload = self._request("GET", "/api/websocket")
        if status != 200:
            return None
        try:
            data = json.loads(payload.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return _meta_from_data(data)

    def get_metadata(self, force: bool = False) -> dict[str, Any]:
        if not force and self._meta is not None:
            return self._meta
        meta: dict[str, Any] | None = None
        if self._parsed.scheme == "http":
            meta = self._get_revision_http()
        if meta is None:
            meta = self._get_websocket_revision()
        self._meta = meta
        self._revision = meta["revision"]
        return meta

    def _get_websocket_revision(self, path: str = "/api/websocket") -> dict[str, Any]:
        parsed = self._parsed
        secure = parsed.scheme == "https"
        host = parsed.hostname
        if not host:
            raise SourceError("Basis-URL enthält keinen Host.", NEXT_NETWORK)
        port = parsed.port or (443 if secure else 80)
        ws_path = (parsed.path.rstrip("/") + path) or path
        default_port = 443 if secure else 80
        host_header = host if port == default_port else f"{host}:{port}"

        sock: socket.socket | None = None
        try:
            sock = socket.create_connection((host, port), timeout=self.timeout)
            if secure:
                context = ssl.create_default_context()
                sock = context.wrap_socket(sock, server_hostname=host)
            sock.settimeout(self.timeout)

            key = base64.b64encode(os.urandom(16)).decode("ascii")
            handshake = (
                f"GET {ws_path} HTTP/1.1\r\n"
                f"Host: {host_header}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                "\r\n"
            ).encode("ascii")
            sock.sendall(handshake)

            buffer = bytearray()
            header = b""
            while b"\r\n\r\n" not in header:
                chunk = sock.recv(1)
                if not chunk:
                    raise SourceError(
                        "WebSocket-Verbindung wurde vor der Antwort geschlossen.", NEXT_NETWORK
                    )
                header += chunk
                if len(header) > 65536:
                    raise SourceError("WebSocket-Antwortkopf ist zu groß.", NEXT_NETWORK)
            first_line = header.split(b"\r\n", 1)[0].decode("latin-1", "replace")
            parts = first_line.split()
            if len(parts) < 2 or parts[1] != "101":
                raise SourceError(
                    f"WebSocket-Handshake fehlgeschlagen: {first_line!r}.", NEXT_NETWORK
                )

            def recv_exact(count: int) -> bytes:
                while len(buffer) < count:
                    chunk = sock.recv(max(4096, count - len(buffer)))
                    if not chunk:
                        raise SourceError(
                            "WebSocket-Verbindung wurde unerwartet geschlossen.", NEXT_NETWORK
                        )
                    buffer.extend(chunk)
                data = bytes(buffer[:count])
                del buffer[:count]
                return data

            def send_frame(opcode: int, payload: bytes = b"") -> None:
                mask = os.urandom(4)
                length = len(payload)
                first = 0x80 | (opcode & 0x0F)
                header_bytes = bytearray([first])
                if length < 126:
                    header_bytes.append(0x80 | length)
                elif length < 65536:
                    header_bytes.append(0x80 | 126)
                    header_bytes.extend(struct.pack("!H", length))
                else:
                    header_bytes.append(0x80 | 127)
                    header_bytes.extend(struct.pack("!Q", length))
                masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
                sock.sendall(bytes(header_bytes) + mask + masked)

            def recv_frame() -> tuple[bool, int, bytes]:
                first, second = recv_exact(2)
                fin = bool(first & 0x80)
                opcode = first & 0x0F
                masked = bool(second & 0x80)
                length = second & 0x7F
                if length == 126:
                    length = struct.unpack("!H", recv_exact(2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", recv_exact(8))[0]
                mask = recv_exact(4) if masked else None
                payload = recv_exact(length) if length else b""
                if mask is not None:
                    payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
                return fin, opcode, payload

            handshake_frame = json.dumps(
                {"type": "HANDSHAKE", "revision": None}, separators=(",", ":")
            ).encode("utf-8")
            send_frame(1, handshake_frame)

            deadline = time.monotonic() + self.timeout
            fragments = bytearray()
            while time.monotonic() < deadline:
                fin, opcode, payload = recv_frame()
                if opcode == 9:
                    send_frame(10, payload)
                    continue
                if opcode == 10:
                    continue
                if opcode == 8:
                    raise SourceError(
                        "WebSocket wurde von der Quelle geschlossen.", NEXT_NETWORK
                    )
                if opcode in (1, 2):
                    fragments = bytearray(payload)
                elif opcode == 0:
                    fragments.extend(payload)
                else:
                    continue
                if not fin:
                    continue
                if opcode in (1, 2) or fragments:
                    try:
                        data = json.loads(bytes(fragments).decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        fragments.clear()
                        continue
                    fragments.clear()
                    meta = _meta_from_data(data)
                    if meta is not None:
                        return meta
            raise SourceError("Zeitüberschreitung beim Warten auf den Datenstand.", NEXT_NETWORK)
        except SourceError:
            raise
        except (OSError, ssl.SSLError, socket.timeout) as exc:
            raise SourceError(f"WebSocket-Fehler: {exc}", NEXT_NETWORK) from exc
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def fetch_page(
        self,
        kind: str,
        filter_obj: dict[str, Any],
        page: int | None = None,
    ) -> PageResult:
        if kind not in ENDPOINTS:
            raise ValueError(f"Unbekannter Endpunkt {kind!r}")
        path = ENDPOINTS[kind]
        retried = False
        while True:
            meta = self.get_metadata(force=retried and self._meta is not None)
            revision = int(meta["revision"])
            body: dict[str, Any] = {"revision": revision, "filter": filter_obj}
            if page is not None and page > 1:
                body["seite"] = page
            status, content_type, payload = self._request("POST", path, body)
            if status == 400:
                text = payload.decode("utf-8", "replace")
                if "invalid_request" in text and not retried:
                    retried = True
                    self._meta = None
                    continue
                raise ContentError(
                    f"Anfrage nicht gefunden bzw. abgelehnt (HTTP 400) für {path}: {text[:200]}",
                    NEXT_NOT_FOUND,
                )
            break

        if 300 <= status < 400:
            raise NotFoundError(
                f"Antwort nicht gefunden: Weiterleitung (HTTP {status}) für {path}.", NEXT_NOT_FOUND
            )
        if status in (404, 410):
            raise NotFoundError(
                f"Antwort nicht gefunden (HTTP {status}) für {path}.", NEXT_NOT_FOUND
            )
        if status != 200:
            raise ContentError(
                f"Unerwartete Antwort der Quelle (HTTP {status}) für {path}.", NEXT_NOT_FOUND
            )
        if not _is_json_content_type(content_type):
            raise NotFoundError(
                f"Antwort nicht gefunden: unerwarteter Inhaltstyp {content_type!r} statt JSON für {path}.",
                NEXT_NOT_FOUND,
            )
        try:
            data = json.loads(payload.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ContentError(
                f"Antwort nicht gefunden bzw. nicht lesbar (kein gültiges JSON) für {path}: {exc}",
                NEXT_NOT_FOUND,
            ) from exc

        if isinstance(data, list):
            if not all(isinstance(item, dict) for item in data):
                raise ContentError(
                    f"Antwort nicht gefunden: JSON-Liste enthält unerwartete Einträge für {path}.",
                    NEXT_NOT_FOUND,
                )
            return PageResult(entries=list(data), has_more=False, page=page or 1)
        if isinstance(data, dict):
            entries = data.get("eintraege")
            if isinstance(entries, list):
                if not all(isinstance(item, dict) for item in entries):
                    raise ContentError(
                        f"Antwort nicht gefunden: Seiteneinträge sind keine Objekte für {path}.",
                        NEXT_NOT_FOUND,
                    )
                try:
                    current_page = int(data.get("seite") or page or 1)
                except (TypeError, ValueError):
                    current_page = page or 1
                return PageResult(
                    entries=list(entries),
                    has_more=bool(data.get("weitere")),
                    page=current_page,
                )
            hints: list[str] = []
            for key in ("hinweis", "fehler", "error", "message", "meldung"):
                value = data.get(key)
                if value:
                    hints.append(str(value))
            if hints:
                raise ContentError(
                    "Quelle liefert keine Trefferliste: " + "; ".join(hints),
                    NEXT_CONTENT_HINT,
                )
            raise ContentError(
                f"Antwort nicht gefunden: unerwartetes JSON-Objekt statt Trefferliste für {path}.",
                NEXT_NOT_FOUND,
            )
        raise ContentError(
            f"Antwort nicht gefunden: unerwarteter JSON-Inhalt ({type(data).__name__}) für {path}.",
            NEXT_NOT_FOUND,
        )

    def iter_entries(
        self, kind: str, filter_obj: dict[str, Any]
    ) -> Iterator[dict[str, Any]]:
        page: int | None = None
        for _ in range(10000):
            result = self.fetch_page(kind, filter_obj, page=page)
            yield from result.entries
            if not result.has_more:
                return
            next_page = max(result.page + 1, (page or 1) + 1)
            if next_page <= (page or 1):
                next_page = (page or 1) + 1
            page = next_page
        raise ContentError(
            "Quelle meldet endlos weitere Seiten; Abbruch nach 10000 Seiten.",
            NEXT_CONTENT_HINT,
        )

    def default_filter(self) -> dict[str, Any]:
        return build_filter()
