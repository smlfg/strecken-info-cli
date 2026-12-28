#!/usr/bin/env python3
"""Fail-closed offline verification gate for strecken-info-cli.

Runs the repository's real offline layers in isolated temporary environments,
pins code identity to this checkout, and emits a machine-checkable JSON verdict.

Python 3.10+, standard library only.

Exit codes:
  0  overall_verdict == PASS
  1  overall_verdict == FAIL
  2  overall_verdict == UNKNOWN (or usage error)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import site
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1"
SCOPE = "offline"
LIVE_ENDPOINT_URL = "https://strecken-info.de"
PACKAGE_NAME = "strecken_info"

REQUIRED_CHECKS = (
    "unit_tests",
    "acceptance_tests",
    "harness_tests",
    "pii_guard",
    "code_identity",
)

PYTEST_LAYERS = {
    "unit_tests": "tests/unit",
    "acceptance_tests": "tests/acceptance",
    "harness_tests": "tests/harness",
}

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"

GIT_ENV_BLOCKLIST = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR",
    "GIT_PREFIX",
    "GIT_NAMESPACE",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)

CHECK_TIMEOUTS = {
    "unit_tests": 180,
    "acceptance_tests": 180,
    "harness_tests": 300,
    "pii_guard": 60,
    "code_identity": 30,
}

TAIL_CHARS = 4000

# Captured at import time so later HOME isolation cannot hide pytest/site-packages.
_STARTUP_SYS_PATH = [entry for entry in sys.path if entry]
try:
    _STARTUP_USER_SITE = site.getusersitepackages()
except Exception:  # noqa: BLE001 - site may be unavailable in unusual interpreters
    _STARTUP_USER_SITE = ""


def default_repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    if not path.is_file():
        return sha256_bytes(b"")
    return sha256_bytes(path.read_bytes())


def canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return sha256_bytes(encoded)


def tree_sha256(repo: Path, relative: str) -> str:
    base = repo / relative
    hasher = hashlib.sha256()
    if not base.exists():
        return hasher.hexdigest()
    if base.is_file():
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(base.read_bytes())
        hasher.update(b"\0")
        return hasher.hexdigest()
    files = sorted(p for p in base.rglob("*") if p.is_file())
    for path in files:
        rel = path.relative_to(repo).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()


def fixtures_sha256(repo: Path) -> str:
    return tree_sha256(repo, "tests/fixtures")


def harness_sha256(repo: Path) -> str:
    return tree_sha256(repo, "tests/harness")


def task_file_sha256(repo: Path) -> str:
    return sha256_file(repo / "docs" / "UX.md")


def sanitized_base_env() -> dict[str, str]:
    """Copy the caller environment and drop pytest/Python interference.

    Inherited PYTEST_ADDOPTS such as --collect-only would otherwise make pytest
    exit 0 without executing tests. PYTHON* overrides can similarly hide the
    checkout under test or skip user-site pytest after HOME isolation.
    """
    env = os.environ.copy()
    for key in GIT_ENV_BLOCKLIST:
        env.pop(key, None)
    for key in list(env):
        if key.startswith("PYTHON") or key.startswith("PYTEST"):
            env.pop(key, None)
        elif key.startswith("STRECKEN_INFO_"):
            env.pop(key, None)
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    return env


def git_env() -> dict[str, str]:
    env = sanitized_base_env()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return env


def run_git(repo: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=git_env(),
        check=False,
    )


def git_head(repo: Path) -> str | None:
    try:
        proc = run_git(repo, "rev-parse", "HEAD")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    head = (proc.stdout or "").strip()
    return head or None


def git_porcelain(repo: Path) -> str | None:
    try:
        proc = run_git(repo, "status", "--porcelain")
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout or ""


def tail(text: str, limit: int = TAIL_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[-limit:]


def pinned_pythonpath(repo: Path) -> str:
    """Put repo/src first, then interpreter paths captured at startup."""
    parts: list[str] = [str((repo / "src").resolve())]
    extras = list(_STARTUP_SYS_PATH)
    if _STARTUP_USER_SITE:
        extras.append(_STARTUP_USER_SITE)
    for entry in extras:
        if entry not in parts:
            parts.append(entry)
    return os.pathsep.join(parts)


def isolated_env(repo: Path, home: Path, tmp: Path) -> dict[str, str]:
    env = sanitized_base_env()
    env["HOME"] = str(home)
    env["TMPDIR"] = str(tmp)
    env["XDG_CONFIG_HOME"] = str(home / "xdg-config")
    env["XDG_CACHE_HOME"] = str(home / "xdg-cache")
    env["XDG_DATA_HOME"] = str(home / "xdg-data")
    env["PYTHONPATH"] = pinned_pythonpath(repo)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PIP_NO_INPUT"] = "1"
    Path(env["XDG_CONFIG_HOME"]).mkdir(parents=True, exist_ok=True)
    Path(env["XDG_CACHE_HOME"]).mkdir(parents=True, exist_ok=True)
    Path(env["XDG_DATA_HOME"]).mkdir(parents=True, exist_ok=True)
    return env


def empty_counts() -> dict[str, int]:
    return {
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "collected": 0,
        "errors": 0,
    }


def check_record(
    verdict: str,
    *,
    required: bool,
    reason: str = "",
    exit_code: int | None = None,
    duration_s: float | None = None,
    stdout_tail: str = "",
    stderr_tail: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "verdict": verdict,
        "required": required,
        "reason": reason,
    }
    if exit_code is not None:
        record["exit_code"] = exit_code
    if duration_s is not None:
        record["duration_s"] = round(duration_s, 3)
    if stdout_tail:
        record["stdout_tail"] = stdout_tail
    if stderr_tail:
        record["stderr_tail"] = stderr_tail
    if extra:
        record.update(extra)
    return record


def verdict_from_exit(code: int, *, fail_codes: set[int]) -> str:
    if code == 0:
        return PASS
    if code in fail_codes:
        return FAIL
    return UNKNOWN


def parse_junit_counts(xml_text: str) -> dict[str, int]:
    """Parse pytest junitxml into collected/passed/failed/skipped/errors.

    Raises ValueError on malformed or incomplete XML so the caller can fail closed.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"junit xml parse error: {exc}") from exc

    suites: list[ET.Element]
    if root.tag == "testsuites":
        suites = [child for child in list(root) if child.tag == "testsuite"]
        if not suites and {"tests", "failures", "errors", "skipped"} <= set(root.attrib):
            suites = [root]
    elif root.tag == "testsuite":
        suites = [root]
    else:
        raise ValueError(f"unexpected junit root element: {root.tag}")

    if not suites:
        raise ValueError("junit xml contains no testsuite")

    collected = failed = skipped = errors = 0
    for suite in suites:
        try:
            collected += int(suite.attrib.get("tests", "0"))
            failed += int(suite.attrib.get("failures", "0"))
            skipped += int(suite.attrib.get("skipped", "0"))
            errors += int(suite.attrib.get("errors", "0"))
        except ValueError as exc:
            raise ValueError(f"junit xml has non-integer counts: {exc}") from exc

    passed = collected - failed - skipped - errors
    if passed < 0:
        raise ValueError(
            "junit xml counts are inconsistent: "
            f"tests={collected} failures={failed} skipped={skipped} errors={errors}"
        )
    return {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "collected": collected,
        "errors": errors,
    }


def pytest_layer_verdict(
    *,
    exit_code: int,
    counts: dict[str, int] | None,
    parse_error: str = "",
) -> tuple[str, str]:
    """Decide a pytest layer verdict from exit code and executed counts.

    PASS requires a real execution: collected > 0, passed > 0, no failures or
    errors. Collect-only, empty collection, and all-skipped runs never PASS.
    """
    if parse_error:
        return FAIL, parse_error
    if counts is None:
        return FAIL, "pytest produced no parseable junit counts"
    collected = int(counts.get("collected", 0))
    passed = int(counts.get("passed", 0))
    failed = int(counts.get("failed", 0))
    skipped = int(counts.get("skipped", 0))
    errors = int(counts.get("errors", 0))
    if collected <= 0:
        return FAIL, "0 tests collected; empty or collect-only runs are not PASS"
    if failed > 0 or errors > 0:
        return FAIL, f"{failed} failed, {errors} errors"
    if passed <= 0:
        return FAIL, (
            f"0 tests passed (collected={collected}, skipped={skipped}); "
            "all-skipped or unexecuted layers are not PASS"
        )
    if exit_code != 0:
        if exit_code in {1, 2, 5}:
            return FAIL, f"pytest exited {exit_code}"
        return UNKNOWN, f"pytest exited {exit_code}"
    if passed + skipped + failed + errors != collected:
        return FAIL, "junit counts do not add up to collected"
    return PASS, "ok"


def run_isolated_command(
    repo: Path,
    argv: list[str],
    *,
    timeout: int,
    extra_env: dict[str, str] | None = None,
) -> tuple[str, int | None, float, str, str, str, Path | None]:
    """Run argv in a fresh temp HOME/TMPDIR.

    Returns (pending_verdict, exit_code, duration, stdout, stderr, error, workdir).
    pending_verdict is UNKNOWN when the process cannot start or times out.
    The TemporaryDirectory is cleaned by the caller via the returned workdir
    only while the context is still open; this helper waits until the process
    finishes and then returns copies of the outputs. JUnit files must be read
    by the caller through a dedicated runner.
    """
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="verify-gate-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        home.mkdir()
        tmp.mkdir()
        env = isolated_env(repo, home, tmp)
        if extra_env:
            env.update(extra_env)
        try:
            proc = subprocess.run(
                argv,
                cwd=str(repo),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            duration = time.monotonic() - started
            stdout = (
                exc.stdout.decode("utf-8", "replace")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or "")
            )
            stderr = (
                exc.stderr.decode("utf-8", "replace")
                if isinstance(exc.stderr, bytes)
                else (exc.stderr or "")
            )
            return (
                UNKNOWN,
                None,
                duration,
                tail(stdout),
                tail(stderr),
                f"timed out after {timeout}s",
                None,
            )
        except OSError as exc:
            duration = time.monotonic() - started
            return UNKNOWN, None, duration, "", str(exc), f"failed to start: {exc}", None
        duration = time.monotonic() - started
        return "", proc.returncode, duration, tail(proc.stdout or ""), tail(proc.stderr or ""), "", root
    duration = time.monotonic() - started
    return UNKNOWN, None, duration, "", "", "isolated command produced no result", None


def pytest_available(repo: Path) -> bool:
    with tempfile.TemporaryDirectory(prefix="verify-gate-pytest-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        home.mkdir()
        tmp.mkdir()
        env = isolated_env(repo, home, tmp)
        try:
            proc = subprocess.run(
                [sys.executable, "-c", "import pytest"],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return proc.returncode == 0


def run_pytest_layer(repo: Path, name: str) -> dict[str, Any]:
    rel_target = PYTEST_LAYERS[name]
    target = repo / rel_target
    counts = empty_counts()
    if not target.exists():
        return check_record(
            FAIL,
            required=True,
            reason=f"{rel_target} is missing",
            extra=counts,
        )
    if not pytest_available(repo):
        return check_record(
            UNKNOWN,
            required=True,
            reason="pytest is not importable in the isolated interpreter",
            extra=counts,
        )

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="verify-gate-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        home.mkdir()
        tmp.mkdir()
        junit_path = root / "junit.xml"
        env = isolated_env(repo, home, tmp)
        argv = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-o",
            "addopts=",
            "-o",
            f"cache_dir={tmp / 'pytest-cache'}",
            "--junitxml",
            str(junit_path),
            rel_target,
        ]
        try:
            proc = subprocess.run(
                argv,
                cwd=str(repo),
                env=env,
                capture_output=True,
                text=True,
                timeout=CHECK_TIMEOUTS[name],
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            duration = time.monotonic() - started
            stdout = (
                exc.stdout.decode("utf-8", "replace")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or "")
            )
            stderr = (
                exc.stderr.decode("utf-8", "replace")
                if isinstance(exc.stderr, bytes)
                else (exc.stderr or "")
            )
            return check_record(
                UNKNOWN,
                required=True,
                reason=f"timed out after {CHECK_TIMEOUTS[name]}s",
                duration_s=duration,
                stdout_tail=tail(stdout),
                stderr_tail=tail(stderr),
                extra=counts,
            )
        except OSError as exc:
            duration = time.monotonic() - started
            return check_record(
                UNKNOWN,
                required=True,
                reason=f"failed to start: {exc}",
                duration_s=duration,
                extra=counts,
            )

        duration = time.monotonic() - started
        stdout = tail(proc.stdout or "")
        stderr = tail(proc.stderr or "")
        combined = f"{stdout}\n{stderr}"
        if proc.returncode != 0 and "No module named pytest" in combined:
            return check_record(
                UNKNOWN,
                required=True,
                reason="pytest is not installed",
                exit_code=proc.returncode,
                duration_s=duration,
                stdout_tail=stdout,
                stderr_tail=stderr,
                extra=counts,
            )

        parse_error = ""
        parsed: dict[str, int] | None = None
        if not junit_path.is_file():
            parse_error = "pytest did not write junit xml"
        else:
            try:
                parsed = parse_junit_counts(junit_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                parse_error = str(exc)
        if parsed is not None:
            counts = parsed
        verdict, reason = pytest_layer_verdict(
            exit_code=proc.returncode,
            counts=parsed,
            parse_error=parse_error,
        )
        extra = dict(counts)
        extra["junit_parsed"] = parsed is not None and not parse_error
        return check_record(
            verdict,
            required=True,
            reason=reason,
            exit_code=proc.returncode,
            duration_s=duration,
            stdout_tail=stdout,
            stderr_tail=stderr,
            extra=extra,
        )


def run_pii_guard(repo: Path) -> dict[str, Any]:
    script = repo / "scripts" / "pii_guard.py"
    counts = empty_counts()
    if not script.is_file():
        return check_record(
            FAIL,
            required=True,
            reason="scripts/pii_guard.py is missing",
            extra=counts,
        )
    argv = [sys.executable, str(script)]
    pending, code, duration, stdout, stderr, error, _workdir = run_isolated_command(
        repo, argv, timeout=CHECK_TIMEOUTS["pii_guard"]
    )
    if pending == UNKNOWN:
        return check_record(
            UNKNOWN,
            required=True,
            reason=error,
            duration_s=duration,
            stdout_tail=stdout,
            stderr_tail=stderr,
            extra=counts,
        )
    assert code is not None
    verdict = verdict_from_exit(code, fail_codes={1, 2})
    reason = "ok" if verdict == PASS else f"pii_guard.py exited {code}"
    extra = dict(counts)
    extra["passed"] = 1 if verdict == PASS else 0
    extra["failed"] = 0 if verdict == PASS else 1
    extra["collected"] = 1
    return check_record(
        verdict,
        required=True,
        reason=reason,
        exit_code=code,
        duration_s=duration,
        stdout_tail=stdout,
        stderr_tail=stderr,
        extra=extra,
    )


def resolve_package_path(repo: Path) -> tuple[str | None, str, str]:
    """Import strecken_info with PYTHONPATH pinned to repo/src."""
    with tempfile.TemporaryDirectory(prefix="verify-gate-id-") as raw:
        root = Path(raw)
        home = root / "home"
        tmp = root / "tmp"
        cwd = root / "cwd"
        home.mkdir()
        tmp.mkdir()
        cwd.mkdir()
        env = isolated_env(repo, home, tmp)
        argv = [sys.executable]
        if sys.version_info >= (3, 11):
            argv.append("-P")
        argv.extend(
            [
                "-c",
                "import strecken_info, pathlib; "
                "p = getattr(strecken_info, '__file__', None); "
                "print('' if p is None else pathlib.Path(p).resolve())",
            ]
        )
        try:
            proc = subprocess.run(
                argv,
                cwd=str(cwd),
                env=env,
                capture_output=True,
                text=True,
                timeout=CHECK_TIMEOUTS["code_identity"],
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None, UNKNOWN, "import of strecken_info timed out"
        except OSError as exc:
            return None, UNKNOWN, f"could not start interpreter: {exc}"
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        return None, FAIL, f"strecken_info failed to import from src: {tail(err, 500)}"
    resolved = (proc.stdout or "").strip()
    if not resolved:
        return None, FAIL, "strecken_info.__file__ is missing"
    return resolved, PASS, "ok"


def path_inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def run_code_identity(
    repo: Path,
    *,
    head_before: str | None,
    porcelain_before: str | None,
    require_clean: bool,
) -> dict[str, Any]:
    started = time.monotonic()
    reasons: list[str] = []
    verdict = PASS

    head_after = git_head(repo)
    porcelain_after = git_porcelain(repo)

    drift = False
    if head_before is None or head_after is None:
        verdict = UNKNOWN
        reasons.append("git HEAD could not be read before and after the run")
    elif head_before != head_after:
        drift = True
        verdict = FAIL
        reasons.append(
            f"code_identity_drift: HEAD changed from {head_before} to {head_after}"
        )

    dirty = False
    porcelain_changed = False
    if porcelain_before is None or porcelain_after is None:
        if verdict != FAIL:
            verdict = UNKNOWN
        reasons.append("git status --porcelain could not be read")
    else:
        dirty = bool(porcelain_before.strip() or porcelain_after.strip())
        porcelain_changed = porcelain_before != porcelain_after
        if porcelain_changed:
            drift = True
            verdict = FAIL
            reasons.append(
                "code_identity_drift: git status --porcelain changed during the run"
            )

    if require_clean and dirty:
        verdict = FAIL
        reasons.append("git_dirty_runtime: worktree is dirty and --require-clean is set")

    package_path, import_verdict, import_reason = resolve_package_path(repo)
    src_root = (repo / "src").resolve()
    if import_verdict == UNKNOWN:
        if verdict != FAIL:
            verdict = UNKNOWN
        reasons.append(import_reason)
    elif import_verdict == FAIL or package_path is None:
        verdict = FAIL
        reasons.append(import_reason)
    else:
        resolved = Path(package_path)
        if not path_inside(resolved, src_root):
            verdict = FAIL
            reasons.append(f"stale import path: {resolved} is outside {src_root}")
        elif PACKAGE_NAME not in resolved.parts:
            verdict = FAIL
            reasons.append(f"unexpected package path: {resolved}")

    if verdict == PASS:
        reasons.append("ok")

    duration = time.monotonic() - started
    extra_counts = empty_counts()
    extra_counts["passed"] = 1 if verdict == PASS else 0
    extra_counts["failed"] = 0 if verdict == PASS else 1
    extra_counts["collected"] = 1
    extra_counts.update(
        {
            "target_package_path": package_path or "",
            "code_identity_drift": drift,
            "git_dirty_runtime": dirty,
            "head_before": head_before or "",
            "head_after": head_after or "",
        }
    )
    return check_record(
        verdict,
        required=True,
        reason="; ".join(reasons),
        duration_s=duration,
        extra=extra_counts,
    )


def live_endpoint_probe() -> dict[str, Any]:
    counts = empty_counts()
    return check_record(
        UNKNOWN,
        required=False,
        reason=(
            "Offline gate does not contact "
            f"{LIVE_ENDPOINT_URL}; live endpoint behavior remains UNKNOWN "
            "and is not treated as PASS."
        ),
        extra=counts,
    )


def aggregate_overall(checks: dict[str, dict[str, Any]]) -> str:
    """Return PASS only when every required check is PASS.

    Any required FAIL yields FAIL. Any required UNKNOWN (and no FAIL) yields
    UNKNOWN. Missing required checks are UNKNOWN. Non-required checks never
    upgrade a verdict to PASS. UNKNOWN never counts as PASS.
    """
    required_verdicts: list[str] = []
    for name in REQUIRED_CHECKS:
        record = checks.get(name)
        if not isinstance(record, dict) or "verdict" not in record:
            required_verdicts.append(UNKNOWN)
            continue
        required_verdicts.append(str(record["verdict"]))
    if any(v == FAIL for v in required_verdicts):
        return FAIL
    if any(v != PASS for v in required_verdicts):
        return UNKNOWN
    return PASS


def exit_code_for(overall: str) -> int:
    if overall == PASS:
        return 0
    if overall == FAIL:
        return 1
    return 2


_VOLATILE_REPORT_KEYS = {
    "result_sha256",
    "started_at",
    "finished_at",
    "duration_s",
}
_VOLATILE_CHECK_KEYS = {
    "duration_s",
    "stdout_tail",
    "stderr_tail",
    "started_at",
    "finished_at",
}


def deterministic_payload(report: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    check_names = set(REQUIRED_CHECKS) | {"live_endpoint"}
    for key, value in report.items():
        if key in _VOLATILE_REPORT_KEYS:
            continue
        if key in check_names and isinstance(value, dict):
            payload[key] = {
                ck: cv for ck, cv in value.items() if ck not in _VOLATILE_CHECK_KEYS
            }
        else:
            payload[key] = value
    return payload


def layer_skeleton(reason: str, verdict: str) -> dict[str, Any]:
    return check_record(verdict, required=True, reason=reason, extra=empty_counts())


def build_report(
    repo: Path,
    *,
    require_clean: bool,
) -> dict[str, Any]:
    started_wall = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()

    head_before = git_head(repo)
    porcelain_before = git_porcelain(repo)
    dirty_before = bool(porcelain_before.strip()) if porcelain_before is not None else False

    checks: dict[str, dict[str, Any]] = {
        "unit_tests": run_pytest_layer(repo, "unit_tests"),
        "acceptance_tests": run_pytest_layer(repo, "acceptance_tests"),
        "harness_tests": run_pytest_layer(repo, "harness_tests"),
        "pii_guard": run_pii_guard(repo),
    }
    checks["code_identity"] = run_code_identity(
        repo,
        head_before=head_before,
        porcelain_before=porcelain_before,
        require_clean=require_clean,
    )
    checks["live_endpoint"] = live_endpoint_probe()

    identity = checks["code_identity"]
    overall = aggregate_overall(checks)
    finished_wall = datetime.now(timezone.utc).isoformat()
    duration = time.monotonic() - started

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "scope": SCOPE,
        "overall_verdict": overall,
        "require_clean": require_clean,
        "product_git_commit": head_before or "",
        "git_dirty_runtime": bool(identity.get("git_dirty_runtime", dirty_before)),
        "code_identity_drift": bool(identity.get("code_identity_drift", False)),
        "target_package_path": identity.get("target_package_path", ""),
        "harness_sha256": harness_sha256(repo),
        "gate_sha256": sha256_file(Path(__file__).resolve()),
        "config_sha256": sha256_file(repo / "pyproject.toml"),
        "task_file_sha256": task_file_sha256(repo),
        "fixtures_sha256": fixtures_sha256(repo),
        "unit_tests": checks["unit_tests"],
        "acceptance_tests": checks["acceptance_tests"],
        "harness_tests": checks["harness_tests"],
        "pii_guard": checks["pii_guard"],
        "code_identity": checks["code_identity"],
        "live_endpoint": checks["live_endpoint"],
        "started_at": started_wall,
        "finished_at": finished_wall,
        "duration_s": round(duration, 3),
    }
    report["result_sha256"] = canonical_sha256(deterministic_payload(report))
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fail-closed offline verification gate (JSON verdict on stdout)."
    )
    parser.add_argument(
        "--require-clean",
        action="store_true",
        help="Fail closed when git status --porcelain is non-empty.",
    )
    parser.add_argument(
        "--report",
        metavar="PATH",
        help="Write the JSON verdict to PATH in addition to stdout.",
    )
    parser.add_argument(
        "--repo-root",
        metavar="PATH",
        help="Repository root to verify (default: parent of scripts/).",
    )
    return parser.parse_args(argv)


def emit_report(report: dict[str, Any], report_path: str | None) -> None:
    text = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    sys.stdout.write(text)
    sys.stdout.flush()
    if report_path:
        path = Path(report_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def crashed_report(repo: Path, require_clean: bool, error: str) -> dict[str, Any]:
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "scope": SCOPE,
        "overall_verdict": UNKNOWN,
        "require_clean": require_clean,
        "product_git_commit": "",
        "git_dirty_runtime": False,
        "code_identity_drift": False,
        "target_package_path": "",
        "harness_sha256": harness_sha256(repo),
        "gate_sha256": sha256_file(Path(__file__).resolve()),
        "config_sha256": sha256_file(repo / "pyproject.toml"),
        "task_file_sha256": task_file_sha256(repo),
        "fixtures_sha256": fixtures_sha256(repo),
        "unit_tests": layer_skeleton("gate crashed", UNKNOWN),
        "acceptance_tests": layer_skeleton("gate crashed", UNKNOWN),
        "harness_tests": layer_skeleton("gate crashed", UNKNOWN),
        "pii_guard": layer_skeleton("gate crashed", UNKNOWN),
        "code_identity": layer_skeleton("gate crashed", UNKNOWN),
        "live_endpoint": live_endpoint_probe(),
        "error": error,
    }
    report["result_sha256"] = canonical_sha256(deterministic_payload(report))
    return report


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo = Path(args.repo_root).resolve() if args.repo_root else default_repo_root()
    if not repo.is_dir():
        sys.stderr.write(f"verify_gate: repo root is not a directory: {repo}\n")
        return 2
    try:
        report = build_report(repo, require_clean=args.require_clean)
    except Exception as exc:  # noqa: BLE001 - fail closed with UNKNOWN
        report = crashed_report(repo, bool(args.require_clean), str(exc))
        emit_report(report, args.report)
        return 2
    emit_report(report, args.report)
    return exit_code_for(str(report["overall_verdict"]))


if __name__ == "__main__":
    sys.exit(main())
