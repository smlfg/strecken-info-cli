from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ACCEPTANCE = REPO_ROOT / "tests" / "acceptance"
if str(ACCEPTANCE) not in sys.path:
    sys.path.insert(0, str(ACCEPTANCE))

from support import (  # noqa: E402
    StubService,
    combined_output,
    fixtures_handler,
    run_tool,
    run_tty,
)

from strecken_info import cli, commands  # noqa: E402

SUBCOMMANDS = ["stoerungen", "baustellen", "suche", "detail", "status", "watch", "config"]


def _closed_port() -> int:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    return port


def test_version_und_help_mit_exit0(tmp_path):
    base = f"http://127.0.0.1:{_closed_port()}"
    version = run_tool(["--version"], base, tmp_path / "home")
    assert version.returncode == 0
    assert version.stdout.strip() == "strecken-info 0.1.0"
    for args in (["--help"], *([sub, "--help"] for sub in SUBCOMMANDS)):
        proc = run_tool(list(args), base, tmp_path / "home")
        assert proc.returncode == 0, f"{args}: {combined_output(proc)}"
        assert "Traceback (most recent call last)" not in combined_output(proc)


@pytest.mark.parametrize(
    "args",
    [
        ["--json", "stoerungen", "--region", "mars"],
        ["stoerungen", "--region", "mars", "--json"],
        ["--json", "baustellen", "--schwere", "extrem"],
        ["--json", "stoerungen", "--limit", "0"],
        ["--json", "stoerungen", "--stunden", "0"],
        ["--json", "baustellen", "--strecke", "abc"],
        ["--json", "unbekannt"],
        ["--json", "detail"],
    ],
)
def test_usage_fehler_mit_json_genau_ein_objekt(tmp_path, args):
    base = f"http://127.0.0.1:{_closed_port()}"
    proc = run_tool(args, base, tmp_path / "home")
    output = combined_output(proc)
    assert proc.returncode == 2, f"{args}: Exit {proc.returncode}\n{output}"
    assert "Traceback (most recent call last)" not in output
    data = json.loads(proc.stdout.strip())
    assert set(data) == {"fehler", "naechster_schritt"}
    assert data["fehler"] and data["naechster_schritt"]
    assert proc.stderr.strip() == ""
    assert '"anzahl"' not in output


def test_usage_fehler_mit_json_im_tty(tmp_path):
    base = f"http://127.0.0.1:{_closed_port()}"
    code, text = run_tty(
        ["--json", "stoerungen", "--region", "mars"], base, tmp_path / "home"
    )
    assert code == 2
    assert "Traceback (most recent call last)" not in text
    data = json.loads(text.strip())
    assert data["fehler"] and data["naechster_schritt"]


def test_netzfehler_exit3_ohne_traceback(tmp_path):
    base = f"http://127.0.0.1:{_closed_port()}"
    proc = run_tool(["status", "--json"], base, tmp_path / "home")
    output = combined_output(proc)
    assert proc.returncode == 3, output
    assert "Traceback (most recent call last)" not in output
    data = json.loads(proc.stdout.strip())
    assert data["fehler"] and data["naechster_schritt"]
    assert proc.stderr.strip() == ""


def test_detail_nicht_gefunden_mit_json_auf_stdout(tmp_path):
    with StubService(fixtures_handler) as service:
        proc = run_tool(
            ["detail", "BZI_99999999", "--json"], service.base_url, tmp_path / "home"
        )
    assert proc.returncode == 1
    assert "Traceback (most recent call last)" not in combined_output(proc)
    data = json.loads(proc.stdout.strip())
    assert set(data) == {"fehler", "naechster_schritt"}
    assert "nicht gefunden" in data["fehler"].casefold()
    assert data["naechster_schritt"]
    assert proc.stderr.strip() == ""


def test_strg_c_und_eof_ohne_traceback(monkeypatch, capsys):
    class InterruptingClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_metadata(self, force: bool = False):
            raise KeyboardInterrupt

    monkeypatch.setattr(commands, "Client", InterruptingClient)
    assert cli.main(["status"]) == 130
    err = capsys.readouterr().err
    assert "Abgebrochen." in err
    assert "Traceback" not in err

    class EofClient:
        def __init__(self, *args, **kwargs):
            pass

        def get_metadata(self, force: bool = False):
            raise EOFError

    monkeypatch.setattr(commands, "Client", EofClient)
    assert cli.main(["status"]) == 2
    err = capsys.readouterr().err
    assert "Eingabe abgebrochen." in err
    assert "Traceback" not in err
