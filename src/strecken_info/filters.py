"""Filterwerte, API-Filterobjekt und clientseitige Trefferprüfung."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from typing import Any

ALL_REGION_NAMES = ["mitte", "nord", "ost", "sued", "suedost", "suedwest", "west"]

_REGION_ALIASES = {
    "mitte": "mitte",
    "nord": "nord",
    "ost": "ost",
    "sued": "sued",
    "süd": "sued",
    "suedost": "suedost",
    "südost": "suedost",
    "suedwest": "suedwest",
    "südwest": "suedwest",
    "west": "west",
}

REGION_API = {
    "mitte": "MITTE",
    "nord": "NORD",
    "ost": "OST",
    "sued": "SUED",
    "suedost": "SUEDOST",
    "suedwest": "SUEDWEST",
    "west": "WEST",
}

SCHWERE_VALUES = ["leicht", "mittel", "schwer"]

_UMlAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def normalize_region(value: str) -> str:
    key = str(value).strip().lower()
    if key in _REGION_ALIASES:
        return _REGION_ALIASES[key]
    allowed = ", ".join(ALL_REGION_NAMES)
    raise ValueError(
        f"Ungültige Region {value!r}. Erlaubte Werte: {allowed} "
        "(auch süd, südost, südwest)."
    )


def normalize_schwere(value: str) -> str:
    key = str(value).strip().lower()
    if key in SCHWERE_VALUES:
        return key
    allowed = ", ".join(SCHWERE_VALUES)
    raise ValueError(f"Ungültige Schwere {value!r}. Erlaubte Werte: {allowed}.")


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).casefold().translate(_UMlAUTE)


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def reference_now() -> datetime:
    raw = os.environ.get("STRECKEN_INFO_HEUTE")
    if raw:
        try:
            return datetime.strptime(raw.strip(), "%Y-%m-%d")
        except ValueError:
            pass
    return datetime.now()


def matches_zeitraum(
    entry: dict[str, Any],
    stunden: int = 24,
    now: datetime | None = None,
    *,
    start_window: bool = True,
) -> bool:
    if now is None:
        now = reference_now()
    zeitraum = entry.get("zeitraum")
    if not isinstance(zeitraum, dict):
        return True
    ende = _parse_timestamp(zeitraum.get("ende"))
    if ende is not None and ende < now:
        return False
    if ende is None and entry.get("abgelaufen") is True:
        return False
    beginn = _parse_timestamp(zeitraum.get("beginn"))
    if start_window and beginn is not None:
        if beginn > now + timedelta(hours=int(stunden)):
            return False
    return True


def build_filter(
    region: str | None = None,
    strecke: int | None = None,
    stunden: int = 24,
    nur_totalsperrung: bool = False,
) -> dict[str, Any]:
    if region:
        regionalbereiche = [REGION_API[region]]
    else:
        regionalbereiche = [REGION_API[name] for name in ALL_REGION_NAMES]
    return {
        "baustellenAktiv": True,
        "baustellenNurTotalsperrung": bool(nur_totalsperrung),
        "betriebsstellen": [],
        "regionalbereiche": regionalbereiche,
        "stoerungenAktiv": True,
        "streckennummern": [int(strecke)] if strecke is not None else [],
        "streckenruhenAktiv": True,
        "wirkungsdauer": 0,
        "zeitraum": {"type": "ROLLIEREND", "stunden": int(stunden)},
    }


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _numbers_from(value: Any) -> list[int]:
    numbers: list[int] = []
    if isinstance(value, list):
        for item in value:
            number = _to_int(item)
            if number is not None:
                numbers.append(number)
    else:
        number = _to_int(value)
        if number is not None:
            numbers.append(number)
    return numbers


def streckennummern(entry: dict[str, Any], art: str) -> list[int]:
    numbers: list[int] = []
    if art == "stoerung":
        for key in ("streckennummern", "strecken"):
            numbers.extend(_numbers_from(entry.get(key)))
        for abschnitt in entry.get("abschnitte") or []:
            if isinstance(abschnitt, dict):
                number = _to_int(abschnitt.get("streckennummer"))
                if number is not None:
                    numbers.append(number)
    else:
        numbers.extend(_numbers_from(entry.get("streckennummern")))
        for abschnitt in entry.get("abschnitte") or []:
            if isinstance(abschnitt, dict):
                number = _to_int(abschnitt.get("streckennummer"))
                if number is not None:
                    numbers.append(number)
    return numbers


def _search_texts(entry: dict[str, Any], art: str) -> list[str]:
    texts: list[str] = []

    def add(value: Any) -> None:
        if value is not None and value != "":
            texts.append(str(value))

    if art == "stoerung":
        for key in ("key", "cause", "subcause", "text"):
            add(entry.get(key))
        for wirkung in entry.get("wirkungenMitVerkehrsarten") or []:
            if isinstance(wirkung, dict):
                add(wirkung.get("wirkung"))
        for stelle in entry.get("betriebsstellen") or []:
            if isinstance(stelle, dict):
                add(stelle.get("langname"))
                add(stelle.get("ril100"))
        for abschnitt in entry.get("abschnitte") or []:
            if not isinstance(abschnitt, dict):
                continue
            for seite in ("von", "bis"):
                punkt = abschnitt.get(seite)
                if isinstance(punkt, dict):
                    add(punkt.get("langname"))
                    add(punkt.get("ril100"))
            add(abschnitt.get("streckennummer"))
    else:
        for key in ("baustellenID", "langnameVon", "langnameBis", "ril100Von", "ril100Bis", "arbeiten", "wirkung"):
            add(entry.get(key))
        for nummer in entry.get("streckennummern") or []:
            add(nummer)
    return texts


def matches_search(entry: dict[str, Any], art: str, query: str | None) -> bool:
    if query is None:
        return True
    raw_query = str(query).strip()
    if not raw_query:
        return True
    norm_query = normalize_text(raw_query)
    numeric = bool(re.fullmatch(r"\d+", raw_query))

    if numeric:
        target = int(raw_query)
        if target in streckennummern(entry, art):
            return True

    haystack = " \n ".join(normalize_text(text) for text in _search_texts(entry, art))
    if numeric:
        # Numerische Suche trifft zusätzlich Streckennummern und Textzahlen.
        if re.search(rf"(?<!\d){re.escape(raw_query)}(?!\d)", haystack):
            return True
        return False
    return norm_query in haystack


def matches_region(entry: dict[str, Any], art: str, region: str | None) -> bool:
    if not region:
        return True
    api = REGION_API[region]
    field = "regionalbereiche" if art == "stoerung" else "regionen"
    values = entry.get(field) or []
    if art == "stoerung" and not values:
        values = entry.get("regionen") or []
    return any(str(value).upper() == api for value in values)


def matches_strecke(entry: dict[str, Any], art: str, strecke: int | None) -> bool:
    if strecke is None:
        return True
    return int(strecke) in streckennummern(entry, art)


def matches_schwere(entry: dict[str, Any], schwere: str | None) -> bool:
    if not schwere:
        return True
    value = entry.get("gleisEinschraenkung")
    if value is None:
        value = entry.get("schwere")
    return str(value or "").upper() == schwere.upper()


def matches_totalsperrung(entry: dict[str, Any]) -> bool:
    return str(entry.get("wirkung") or "").upper() == "TOTALSPERRUNG"


def enrich(entry: dict[str, Any], art: str) -> dict[str, Any]:
    data = dict(entry)
    if art == "stoerung":
        data["id"] = entry.get("key")
        data["schwere"] = entry.get("gleisEinschraenkung")
    else:
        data["id"] = entry.get("baustellenID")
        data["schwere"] = entry.get("gleisEinschraenkung")
    return data
