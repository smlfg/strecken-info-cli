from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "harness"
FIXTURES_UX = REPO_ROOT / "tests" / "fixtures" / "ux"
LIST_PATHS = ("/api/stoerungen", "/api/baustellen", "/api/streckenruhen")
FIXTURE_FILES = {
    "/api/stoerungen": "stoerungen.json",
    "/api/baustellen": "baustellen.json",
    "/api/streckenruhen": "streckenruhen.json",
}


def ensure_harness_path() -> None:
    if str(HARNESS_DIR) not in sys.path:
        sys.path.insert(0, str(HARNESS_DIR))


def tool_command(args: list[str] | tuple[str, ...] = ()) -> list[str]:
    return [sys.executable, "-m", "strecken_info", *args]


def build_env(home: Path, base_url: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    home.mkdir(parents=True, exist_ok=True)
    for relative in (".config", ".local/share", ".cache"):
        (home / relative).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for name in list(env):
        if name.startswith("STRECKEN_INFO_"):
            env.pop(name, None)
    py_paths = [str(HARNESS_DIR), str(REPO_ROOT / "src"), str(REPO_ROOT)]
    existing = env.get("PYTHONPATH")
    if existing:
        py_paths.append(existing)
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "PYTHONPATH": os.pathsep.join(py_paths),
            "STRECKEN_INFO_BASE_URL": base_url,
            "STRECKEN_INFO_HEUTE": "2026-12-19",
            "PYTHONUNBUFFERED": "1",
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "ACCEPTANCE_SANDBOX": "1",
            "ACCEPTANCE_NET_LOG": str(home / "net.log"),
        }
    )
    if extra:
        env.update(extra)
    return env


def run_tool(
    args: list[str],
    base_url: str,
    home: Path,
    extra_env: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        tool_command(args),
        cwd=str(REPO_ROOT),
        env=build_env(home, base_url, extra_env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )


def run_tty(
    args: list[str],
    base_url: str,
    home: Path,
    extra_env: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> tuple[int | None, str]:
    ensure_harness_path()
    from ux_session import PtySession, strip_ansi

    proc = PtySession(
        tool_command(args),
        env=build_env(home, base_url, extra_env),
        cwd=REPO_ROOT,
    )
    code = proc.wait_exit(timeout)
    text = strip_ansi(proc.transcript)
    proc.close()
    return code, text


def combined_output(proc: subprocess.CompletedProcess) -> str:
    return f"{proc.stdout}\n{proc.stderr}"


def parse_single_json(text: str) -> dict:
    data = json.loads(text.strip())
    assert isinstance(data, dict), f"JSON ist kein Objekt: {type(data)!r}"
    return data


@dataclass
class Request:
    method: str
    path: str
    query: str
    headers: dict[str, str]
    body: bytes

    @property
    def json(self) -> object:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    @property
    def query_values(self) -> dict[str, list[str]]:
        return parse_qs(self.query, keep_blank_values=True)


@dataclass
class Response:
    status: int = 200
    content_type: str = "application/json;charset=UTF-8"
    body: bytes = b"[]"
    headers: dict[str, str] = field(default_factory=dict)


def json_response(data: object, status: int = 200, content_type: str = "application/json;charset=UTF-8") -> Response:
    return Response(
        status=status,
        content_type=content_type,
        body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
    )


def fixture_json(name: str) -> object:
    return json.loads((FIXTURES_UX / name).read_text(encoding="utf-8"))


def fixtures_handler(request: Request) -> Response:
    if request.method == "GET" and request.path == "/api/websocket":
        return Response(
            status=200,
            content_type="application/json;charset=UTF-8",
            body=(FIXTURES_UX / "websocket.json").read_bytes(),
        )
    if request.method == "POST" and request.path in FIXTURE_FILES:
        return Response(
            status=200,
            content_type="application/json;charset=UTF-8",
            body=(FIXTURES_UX / FIXTURE_FILES[request.path]).read_bytes(),
        )
    return Response(
        status=404,
        content_type="text/html;charset=UTF-8",
        body=b"<html><body>Error 404</body></html>",
    )


def error_handler(
    status: int,
    content_type: str,
    body: bytes,
    paths: tuple[str, ...] = LIST_PATHS,
    headers: dict[str, str] | None = None,
) -> Callable[[Request], Response]:
    def handler(request: Request) -> Response:
        if request.method == "GET" and request.path == "/api/websocket":
            return fixtures_handler(request)
        if request.method == "POST" and request.path in paths:
            return Response(
                status=status,
                content_type=content_type,
                body=body,
                headers=dict(headers or {}),
            )
        return Response(
            status=404,
            content_type="text/html;charset=UTF-8",
            body=b"<html><body>Error 404</body></html>",
        )

    return handler


class StubService:
    def __init__(self, handler: Callable[[Request], Response]):
        self.handler = handler
        self.requests: list[Request] = []
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.base_url = ""

    def __enter__(self) -> "StubService":
        service = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def _dispatch(self) -> None:
                parsed = urlsplit(self.path)
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    length = 0
                body = self.rfile.read(length) if length > 0 else b""
                request = Request(
                    method=self.command.upper(),
                    path=parsed.path,
                    query=parsed.query,
                    headers={key.lower(): value for key, value in self.headers.items()},
                    body=body,
                )
                service.requests.append(request)
                try:
                    response = service.handler(request)
                except Exception as exc:
                    response = Response(
                        status=500,
                        content_type="text/plain;charset=UTF-8",
                        body=f"stub error: {exc}".encode("utf-8"),
                    )
                payload = response.body
                self.send_response(response.status)
                headers = {
                    "Content-Type": response.content_type,
                    "Content-Length": str(len(payload)),
                    **response.headers,
                }
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                if self.command != "HEAD":
                    try:
                        self.wfile.write(payload)
                    except BrokenPipeError:
                        pass

            do_GET = _dispatch
            do_POST = _dispatch
            do_HEAD = _dispatch
            do_PUT = _dispatch
            do_DELETE = _dispatch

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True
        self.base_url = f"http://127.0.0.1:{self._httpd.server_address[1]}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


def hermetic_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    return home
