"""Unterkommandos und Text-/JSON-Ausgabe."""

from __future__ import annotations

import json
import sys
from typing import Any

from .client import Client
from .errors import ContentError, NotFoundError, UsageError
from .filters import (
    build_filter,
    enrich,
    matches_region,
    matches_schwere,
    matches_search,
    matches_strecke,
    matches_totalsperrung,
    normalize_region,
)
from .store import load_config


def json_mode(args: Any) -> bool:
    return bool(getattr(args, "json", False)) or not sys.stdout.isatty()


def emit_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _unique(values: list[Any]) -> list[Any]:
    result: list[Any] = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


def _short_text(text: str, limit: int = 220) -> str:
    collapsed = " ".join(part.strip() for part in text.splitlines() if part.strip())
    if len(collapsed) > limit:
        return collapsed[: limit - 1].rstrip() + "…"
    return collapsed


def _section_pairs(entry: dict[str, Any]) -> list[tuple[str, str, Any]]:
    pairs: list[tuple[str, str, Any]] = []
    for abschnitt in entry.get("abschnitte") or []:
        if not isinstance(abschnitt, dict):
            continue
        von = abschnitt.get("von") if isinstance(abschnitt.get("von"), dict) else {}
        bis = abschnitt.get("bis") if isinstance(abschnitt.get("bis"), dict) else {}
        pairs.append(
            (
                str(von.get("langname") or von.get("ril100") or "?"),
                str(bis.get("langname") or bis.get("ril100") or "?"),
                abschnitt.get("streckennummer"),
            )
        )
    return pairs


def format_stoerung_block(entry: dict[str, Any]) -> list[str]:
    ident = entry.get("key") or entry.get("id") or "?"
    schwere = str(entry.get("gleisEinschraenkung") or entry.get("schwere") or "")
    cause = str(entry.get("cause") or "")
    subcause = str(entry.get("subcause") or "")
    head = f"{ident}  {schwere}  {cause}".rstrip()
    if subcause:
        head += f" / {subcause}"
    lines = [head]
    text = str(entry.get("text") or "")
    if text.strip():
        lines.append(f"  {_short_text(text)}")
    for von, bis, strecke in _unique(_section_pairs(entry)):
        line = f"  Abschnitt: {von} – {bis}"
        if strecke is not None:
            line += f" (Strecke {strecke})"
        lines.append(line)
    orte: list[str] = []
    for stelle in entry.get("betriebsstellen") or []:
        if isinstance(stelle, dict):
            name = stelle.get("langname") or stelle.get("ril100")
            if name:
                orte.append(str(name))
    if orte:
        lines.append("  Orte: " + ", ".join(_unique(orte)))
    zeitraum = entry.get("zeitraum") if isinstance(entry.get("zeitraum"), dict) else {}
    beginn = zeitraum.get("beginn")
    ende = zeitraum.get("ende")
    if beginn or ende:
        lines.append(f"  Zeitraum: {beginn or '?'} – {ende or '?'}")
    return lines


def format_stoerungen_text(treffer: list[dict[str, Any]]) -> str:
    lines = [f"{len(treffer)} Störungen"]
    for entry in treffer:
        lines.append("")
        lines.extend(format_stoerung_block(entry))
    return "\n".join(lines)


def resolve_query_defaults(args: Any) -> tuple[str | None, int | None, str | None]:
    config = load_config()
    region = getattr(args, "region", None)
    if region is None and config.get("region"):
        try:
            region = normalize_region(config["region"])
        except ValueError:
            region = None
    strecke = getattr(args, "strecke", None)
    if strecke is None and config.get("strecke") is not None:
        try:
            candidate = int(config["strecke"])
        except (TypeError, ValueError):
            candidate = 0
        if candidate > 0:
            strecke = candidate
    suche = getattr(args, "suche", None)
    if not suche and config.get("ort"):
        suche = config["ort"]
    return region, strecke, suche


def collect_entries(
    client: Client,
    art: str,
    *,
    suche: str | None = None,
    region: str | None = None,
    strecke: int | None = None,
    schwere: str | None = None,
    stunden: int = 24,
    limit: int | None = 20,
    nur_totalsperrung: bool = False,
) -> list[dict[str, Any]]:
    kind = "stoerungen" if art == "stoerung" else "baustellen"
    filter_obj = build_filter(
        region=region,
        strecke=strecke,
        stunden=stunden,
        nur_totalsperrung=nur_totalsperrung,
    )
    treffer: list[dict[str, Any]] = []
    for entry in client.iter_entries(kind, filter_obj):
        if art == "stoerung":
            if not matches_region(entry, art, region):
                continue
            if not matches_strecke(entry, art, strecke):
                continue
            if not matches_schwere(entry, schwere):
                continue
            if not matches_search(entry, art, suche):
                continue
        else:
            if nur_totalsperrung and not matches_totalsperrung(entry):
                continue
            if not matches_region(entry, art, region):
                continue
            if not matches_strecke(entry, art, strecke):
                continue
            if not matches_schwere(entry, schwere):
                continue
            if not matches_search(entry, art, suche):
                continue
        treffer.append(enrich(entry, art))
        if limit is not None and len(treffer) >= limit:
            break
    return treffer


def cmd_stoerungen(args: Any) -> int:
    region, strecke, suche = resolve_query_defaults(args)
    client = Client()
    treffer = collect_entries(
        client,
        "stoerung",
        suche=suche,
        region=region,
        strecke=strecke,
        schwere=args.schwere,
        stunden=args.stunden,
        limit=args.limit,
    )
    data = {"typ": "stoerungen", "anzahl": len(treffer), "treffer": treffer}
    if json_mode(args):
        emit_json(data)
    else:
        print(format_stoerungen_text(treffer))
    return 0


def format_baustelle_block(entry: dict[str, Any]) -> list[str]:
    ident = entry.get("baustellenID") or entry.get("id") or "?"
    schwere = str(entry.get("gleisEinschraenkung") or entry.get("schwere") or "")
    wirkung = str(entry.get("wirkung") or "")
    head = f"{ident}  {schwere}  {wirkung}".rstrip()
    lines = [head]
    von = entry.get("langnameVon") or entry.get("ril100Von") or ""
    bis = entry.get("langnameBis") or entry.get("ril100Bis") or ""
    if von or bis:
        lines.append(f"  Ort: {von or '?'} – {bis or '?'}")
    arbeiten = str(entry.get("arbeiten") or "")
    if arbeiten:
        lines.append(f"  Arbeiten: {arbeiten}")
    strecken = entry.get("streckennummern") or []
    if strecken:
        lines.append("  Strecke: " + ", ".join(str(num) for num in strecken))
    zeitraum = entry.get("zeitraum") if isinstance(entry.get("zeitraum"), dict) else {}
    beginn = zeitraum.get("beginn")
    ende = zeitraum.get("ende")
    if beginn or ende:
        lines.append(f"  Zeitraum: {beginn or '?'} – {ende or '?'}")
    return lines


def format_baustellen_text(treffer: list[dict[str, Any]]) -> str:
    lines = [f"{len(treffer)} Baustellen"]
    for entry in treffer:
        lines.append("")
        lines.extend(format_baustelle_block(entry))
    return "\n".join(lines)


def cmd_baustellen(args: Any) -> int:
    region, strecke, suche = resolve_query_defaults(args)
    client = Client()
    treffer = collect_entries(
        client,
        "baustelle",
        suche=suche,
        region=region,
        strecke=strecke,
        schwere=args.schwere,
        stunden=args.stunden,
        limit=args.limit,
        nur_totalsperrung=bool(args.nur_totalsperrung),
    )
    data = {"typ": "baustellen", "anzahl": len(treffer), "treffer": treffer}
    if json_mode(args):
        emit_json(data)
    else:
        print(format_baustellen_text(treffer))
    return 0


def cmd_suche(args: Any) -> int:
    config = load_config()
    region = args.region
    if region is None and config.get("region"):
        try:
            region = normalize_region(config["region"])
        except ValueError:
            region = None
    client = Client()
    stoerungen = collect_entries(
        client,
        "stoerung",
        suche=args.begriff,
        region=region,
        stunden=args.stunden,
        limit=args.limit,
    )
    baustellen = collect_entries(
        client,
        "baustelle",
        suche=args.begriff,
        region=region,
        stunden=args.stunden,
        limit=args.limit,
    )
    data = {
        "typ": "suche",
        "begriff": args.begriff,
        "anzahl": len(stoerungen) + len(baustellen),
        "stoerungen": {"anzahl": len(stoerungen), "treffer": stoerungen},
        "baustellen": {"anzahl": len(baustellen), "treffer": baustellen},
    }
    if json_mode(args):
        emit_json(data)
    else:
        lines = [f"Störungen: {len(stoerungen)}"]
        for entry in stoerungen:
            lines += format_stoerung_block(entry)
        lines.append(f"Baustellen: {len(baustellen)}")
        for entry in baustellen:
            lines += format_baustelle_block(entry)
        print("\n".join(lines))
    return 0


def _unique_verkehrsarten(entry: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for wirkung in entry.get("wirkungenMitVerkehrsarten") or []:
        if isinstance(wirkung, dict):
            for art in wirkung.get("verkehrsarten") or []:
                if str(art) not in values:
                    values.append(str(art))
    return values


def _format_wirkungen(entry: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for wirkung in entry.get("wirkungenMitVerkehrsarten") or []:
        if not isinstance(wirkung, dict):
            continue
        name = str(wirkung.get("wirkung") or "?")
        arten = wirkung.get("verkehrsarten") or []
        suffix = f" ({', '.join(str(art) for art in arten)})" if arten else ""
        lines.append(f"  {name}{suffix}")
    return lines


def format_detail_text(entry: dict[str, Any], art: str, kennung: str) -> str:
    ident = entry.get("id") or kennung
    lines = [str(ident)]
    if art == "stoerung":
        text = str(entry.get("text") or "").strip()
        if text:
            lines.append(text)
        cause = str(entry.get("cause") or "")
        subcause = str(entry.get("subcause") or "")
        if cause or subcause:
            cause_line = cause + (f" / {subcause}" if subcause else "")
            lines.append(f"Ursache: {cause_line}")
        numbers = entry.get("streckennummern")
        if numbers is None:
            numbers = []
            for abschnitt in entry.get("abschnitte") or []:
                if isinstance(abschnitt, dict) and abschnitt.get("streckennummer") is not None:
                    numbers.append(abschnitt["streckennummer"])
        unique_numbers = sorted({int(num) for num in numbers if str(num).isdigit()})
        lines.append("Strecke: " + (", ".join(str(num) for num in unique_numbers) or "-"))
        lines.append(f"Schwere: {entry.get('gleisEinschraenkung') or entry.get('schwere') or '-'}")
        lines.append("Abschnitte:")
        pairs = _section_pairs(entry)
        if pairs:
            for von, bis, strecke in pairs:
                suffix = f" [Strecke {strecke}]" if strecke is not None else ""
                lines.append(f"  {von} – {bis}{suffix}")
        else:
            lines.append("  keine")
        zeitraum = entry.get("zeitraum") if isinstance(entry.get("zeitraum"), dict) else {}
        lines.append(f"Zeitraum: {zeitraum.get('beginn') or '?'} – {zeitraum.get('ende') or '?'}")
        arten = _unique_verkehrsarten(entry)
        lines.append("Verkehrsarten: " + (", ".join(arten) or "-"))
        lines.append("Wirkungen:")
        wirkungen = _format_wirkungen(entry)
        lines.extend(wirkungen or ["  keine"])
        orte: list[str] = []
        for stelle in entry.get("betriebsstellen") or []:
            if isinstance(stelle, dict):
                name = stelle.get("langname") or stelle.get("ril100")
                if name and str(name) not in orte:
                    orte.append(str(name))
        if orte:
            lines.append("Betriebsstellen: " + ", ".join(orte))
    else:
        lines.append("Art: Baustelle")
        lines.append(f"Arbeiten: {entry.get('arbeiten') or '-'}")
        lines.append(f"Wirkung: {entry.get('wirkung') or '-'}")
        strecken = entry.get("streckennummern") or []
        lines.append("Strecke: " + (", ".join(str(num) for num in strecken) or "-"))
        lines.append(f"Schwere: {entry.get('gleisEinschraenkung') or entry.get('schwere') or '-'}")
        von = entry.get("langnameVon") or entry.get("ril100Von") or "?"
        bis = entry.get("langnameBis") or entry.get("ril100Bis") or "?"
        lines.append("Abschnitte:")
        lines.append(f"  {von} – {bis}")
        if entry.get("richtung"):
            lines.append(f"Richtung: {entry.get('richtung')}")
        zeitraum = entry.get("zeitraum") if isinstance(entry.get("zeitraum"), dict) else {}
        lines.append(f"Zeitraum: {zeitraum.get('beginn') or '?'} – {zeitraum.get('ende') or '?'}")
        lines.append("Verkehrsarten: -")
        lines.append("Wirkungen:")
        lines.append(f"  {entry.get('wirkung') or '-'}")
    return "\n".join(lines)


def _find_detail(client: Client, kennung: str) -> tuple[dict[str, Any], str]:
    ident = str(kennung).strip()
    arts: list[str]
    if ident.upper().startswith("BZI_"):
        arts = ["stoerung"]
    else:
        arts = ["baustelle"]
    for art in arts:
        kind = "stoerungen" if art == "stoerung" else "baustellen"
        for raw in client.iter_entries(kind, build_filter(stunden=24)):
            if art == "stoerung":
                key = str(raw.get("key") or "")
                if key.casefold() == ident.casefold():
                    return enrich(raw, art), art
            else:
                key = str(raw.get("baustellenID") or "")
                if key.casefold() == ident.casefold():
                    return enrich(raw, art), art
    raise NotFoundError(
        f"ID {ident} nicht gefunden.",
        "Gültige IDs mit strecken-info stoerungen oder strecken-info baustellen anzeigen.",
    )


def cmd_detail(args: Any) -> int:
    client = Client()
    entry, art = _find_detail(client, args.kennung)
    data = {"typ": "detail", "id": entry.get("id"), "art": art, "eintrag": entry}
    if json_mode(args):
        emit_json(data)
    else:
        print(format_detail_text(entry, art, args.kennung))
    return 0


def format_status_text(data: dict[str, Any]) -> str:
    return "\n".join(
        [
            f"Revision: {data.get('revision')}",
            f"Störungen-Datenstand: {data.get('stoerungenDatenstand') or '-'}",
            f"Baustellen-Datenstand: {data.get('baustellenDatenstand') or '-'}",
            f"Bauplanung bis: {data.get('endeBauplanung') or '-'}",
            f"Aktive Störungen: {data.get('aktiveStoerungen')}",
            f"Aktive Baustellen: {data.get('aktiveBaustellen')}",
        ]
    )


def cmd_status(args: Any) -> int:
    client = Client()
    meta = client.get_metadata()
    filter_obj = build_filter()
    aktive_stoerungen = sum(1 for _ in client.iter_entries("stoerungen", filter_obj))
    aktive_baustellen = sum(1 for _ in client.iter_entries("baustellen", filter_obj))
    data = {
        "typ": "status",
        "revision": int(meta["revision"]),
        "stoerungenDatenstand": meta.get("stoerungenDatenstand"),
        "baustellenDatenstand": meta.get("baustellenDatenstand"),
        "endeBauplanung": meta.get("endeBauplanung"),
        "aktiveStoerungen": aktive_stoerungen,
        "aktiveBaustellen": aktive_baustellen,
    }
    if json_mode(args):
        emit_json(data)
    else:
        print(format_status_text(data))
    return 0
