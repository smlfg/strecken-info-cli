"""Netzsperre für Unit-Tests: nur Loopback-Verbindungen sind erlaubt."""

from __future__ import annotations

import os
import socket

_ALLOWED_NAMES = {"localhost", "127.0.0.1", "::1"}


def _is_loopback(host) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip("[]").lower()
    return host in _ALLOWED_NAMES or host.startswith("127.")


if os.environ.get("STRECKEN_INFO_TEST_NET_GUARD") != "1":
    os.environ["STRECKEN_INFO_TEST_NET_GUARD"] = "1"
    _orig_getaddrinfo = socket.getaddrinfo
    _orig_connect = socket.socket.connect
    _orig_connect_ex = socket.socket.connect_ex

    def _guarded_getaddrinfo(host, *args, **kwargs):
        if not _is_loopback(host):
            raise socket.gaierror(socket.EAI_NONAME, f"Netzsperre im Test: DNS für {host!r}")
        return _orig_getaddrinfo(host, *args, **kwargs)

    def _check(address) -> None:
        if isinstance(address, tuple) and address and not _is_loopback(address[0]):
            raise ConnectionRefusedError(f"Netzsperre im Test: Verbindung zu {address[0]}")

    def _guarded_connect(self, address):
        _check(address)
        return _orig_connect(self, address)

    def _guarded_connect_ex(self, address):
        _check(address)
        return _orig_connect_ex(self, address)

    socket.getaddrinfo = _guarded_getaddrinfo
    socket.socket.connect = _guarded_connect
    socket.socket.connect_ex = _guarded_connect_ex
