"""Lokale Konfiguration (0600) unter XDG_CONFIG_HOME/strecken-info/."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

APP_DIR = "strecken-info"

_CONFI_KEYS = ("region", "ort", "strecke")


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return Path(base) / APP_DIR


def config_path() -> Path:
    return config_dir() / "config.json"


def watch_path() -> Path:
    return config_dir() / "watch.json"


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _read_json(path: Path, default: Any) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    except OSError:
        return default
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default
    return data if isinstance(data, type(default)) else default


def _write_json(path: Path, data: Any) -> None:
    directory = path.parent
    _ensure_dir(directory)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(directory))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def normalize_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    result: dict[str, Any] = {}
    region = raw.get("region")
    if isinstance(region, str) and region.strip():
        result["region"] = region.strip()
    ort = raw.get("ort")
    if isinstance(ort, str) and ort.strip():
        result["ort"] = ort.strip()
    strecke = raw.get("strecke")
    if strecke is not None:
        try:
            strecke_num = int(strecke)
        except (TypeError, ValueError):
            strecke_num = None
        if strecke_num is not None and strecke_num > 0:
            result["strecke"] = strecke_num
    return result


def load_config() -> dict[str, Any]:
    return normalize_config(_read_json(config_path(), {}))


def save_config(config: dict[str, Any]) -> Path:
    path = config_path()
    _write_json(path, normalize_config(config))
    return path


def reset_config() -> Path:
    path = config_path()
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        if path.exists():
            _write_json(path, {})
    return path


def config_view(config: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_config(config)
    return {
        "region": normalized.get("region"),
        "ort": normalized.get("ort"),
        "strecke": normalized.get("strecke"),
    }


def load_watch_store() -> dict[str, Any]:
    raw = _read_json(watch_path(), {})
    if not isinstance(raw, dict):
        raw = {}
    watches = raw.get("watches")
    if not isinstance(watches, list):
        watches = []
    staende = raw.get("staende")
    if not isinstance(staende, dict):
        staende = {}
    return {"watches": watches, "staende": staende}


def save_watch_store(store: dict[str, Any]) -> Path:
    path = watch_path()
    _write_json(path, store)
    return path
