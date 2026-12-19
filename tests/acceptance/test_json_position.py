from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from support import (
    StubService,
    fixtures_handler,
    parse_single_json,
    run_tool,
    run_tty,
)

COMMANDS = [
    pytest.param(["stoerungen", "--limit", "2"], id="stoerungen"),
    pytest.param(["baustellen", "Stuttgart", "--limit", "2"], id="baustellen"),
    pytest.param(["suche", "2800", "--limit", "2"], id="suche"),
    pytest.param(["detail", "BZI_36074"], id="detail"),
    pytest.param(["status"], id="status"),
    pytest.param(["watch", "list"], id="watch-list"),
    pytest.param(["watch", "check"], id="watch-check"),
    pytest.param(["config", "show"], id="config-show"),
    pytest.param(["config", "set", "--region", "suedwest"], id="config-set"),
]


def _with_json_before(args: list[str]) -> list[str]:
    return ["--json", *args]


def _with_json_after(args: list[str]) -> list[str]:
    return [args[0], *args[1:], "--json"]


@pytest.mark.parametrize("args", COMMANDS)
def test_json_vor_und_nach_unterkommando_im_tty_und_pipe(tmp_path, args):
    with StubService(fixtures_handler) as service:
        for label, command in (
            ("vor", _with_json_before(args)),
            ("nach", _with_json_after(args)),
        ):
            home_tty = tmp_path / f"{label}-tty"
            code, text = run_tty(command, service.base_url, home_tty)
            assert code == 0, f"{label} tty Exit {code}\n{text}"
            assert "Traceback (most recent call last)" not in text, text
            data = parse_single_json(text)
            assert isinstance(data, dict), f"{label} tty: {data!r}"

            home_pipe = tmp_path / f"{label}-pipe"
            proc = run_tool(command, service.base_url, home_pipe)
            assert proc.returncode == 0, f"{label} pipe Exit {proc.returncode}\n{proc.stdout}\n{proc.stderr}"
            pipe_data = parse_single_json(proc.stdout)
            assert isinstance(pipe_data, dict), f"{label} pipe: {pipe_data!r}"
