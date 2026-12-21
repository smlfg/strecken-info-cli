"""Unterkommandos und Text-/JSON-Ausgabe."""

from __future__ import annotations

import json
import sys
from typing import Any

from .client import Client
from .errors import NotFoundError, UsageError
from .filters import (
    build_filter,
    enrich,
    matches_region,
    matches_schwere,
    matches_search,
    matches_strecke,
    matches_totalsperrung,
    matches_zeitraum,
    normalize_region,
    reference_now,
)
from .store import (
    config_view,
    load_config,
    load_watch_store,
    reset_config,
    save_config,
    save_watch_store,
)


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
    now = reference_now()
    for entry in client.iter_entries(kind, filter_obj):
        if not matches_zeitraum(
            entry,
            stunden=stunden,
            now=now,
            start_window=(art == "stoerung"),
        ):
            continue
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


def _watch_typ(value: Any) -> str:
    typ = str(value or "beide").strip().lower()
    if typ not in ("stoerungen", "baustellen", "beide"):
        raise UsageError(
            f"Ungültiger Watch-Typ {value!r}. Erlaubte Werte: stoerungen, baustellen, beide.",
            "Watch mit --typ stoerungen, --typ baustellen oder --typ beide anlegen.",
        )
    return typ


def _watch_region(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return normalize_region(str(value))
    except ValueError:
        return None


def _watch_strecke(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _watch_summary(watch: dict[str, Any]) -> str:
    parts = [f"Typ {watch.get('typ') or 'beide'}"]
    if watch.get("suche"):
        parts.append(f"Suche {watch['suche']}")
    if watch.get("region"):
        parts.append(f"Region {watch['region']}")
    if watch.get("strecke"):
        parts.append(f"Strecke {watch['strecke']}")
    return ", ".join(parts)


def _watch_item_line(item: dict[str, Any]) -> str:
    art = "Störung" if item.get("art") == "stoerung" else "Baustelle"
    ident = item.get("id") or "?"
    detail = (
        item.get("cause")
        or item.get("arbeiten")
        or item.get("wirkung")
        or item.get("text")
        or ""
    )
    detail = _short_text(str(detail), 100)
    return f"{art} {ident}" + (f": {detail}" if detail else "")


def _watch_state_key(art: str, item: dict[str, Any]) -> str:
    ident = item.get("id")
    if ident is None:
        ident = json.dumps(item, sort_keys=True, ensure_ascii=False)
    return f"{art}:{ident}"


_WATCH_VOLATILE_FIELDS = ("referenzZeitpunktFuerAblauf",)


def _watch_signature(item: dict[str, Any]) -> str:
    import hashlib

    stable = {
        key: value
        for key, value in item.items()
        if key not in _WATCH_VOLATILE_FIELDS
    }
    payload = json.dumps(stable, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def cmd_watch_add(args: Any) -> int:
    store = load_watch_store()
    watches = list(store["watches"])
    ids = []
    for watch in watches:
        try:
            ids.append(int(watch.get("id")))
        except (TypeError, ValueError):
            continue
    watch_id = max(ids, default=0) + 1
    watch = {
        "id": watch_id,
        "suche": args.suche,
        "region": args.region,
        "strecke": args.strecke,
        "typ": args.typ,
    }
    watches.append(watch)
    store["watches"] = watches
    path = save_watch_store(store)
    data = {
        "typ": "watch",
        "id": watch_id,
        "watch": watch,
        "watches": watches,
        "pfad": str(path),
    }
    if json_mode(args):
        emit_json(data)
    else:
        print(f"Watch {watch_id} gespeichert: {_watch_summary(watch)}")
        print(f"Datei: {path}")
    return 0


def cmd_watch_list(args: Any) -> int:
    watches = load_watch_store()["watches"]
    data = {"typ": "watch", "anzahl": len(watches), "watches": watches}
    if json_mode(args):
        emit_json(data)
    else:
        if not watches:
            print("Keine gespeicherten Watches.")
        else:
            print(f"{len(watches)} Watches")
            for watch in watches:
                print(f"{watch.get('id')}: {_watch_summary(watch)}")
    return 0


def cmd_watch_remove(args: Any) -> int:
    store = load_watch_store()
    watches = list(store["watches"])
    keep = [watch for watch in watches if str(watch.get("id")) != str(args.kennung)]
    removed = len(keep) != len(watches)
    store["watches"] = keep
    if removed:
        save_watch_store(store)
    data = {
        "typ": "watch",
        "id": args.kennung,
        "entfernt": removed,
        "watches": keep,
    }
    if json_mode(args):
        emit_json(data)
    elif removed:
        print(f"Watch {args.kennung} entfernt.")
    else:
        print(f"Watch {args.kennung} nicht gefunden (nichts zu tun).")
    return 0


def cmd_watch_check(args: Any) -> int:
    store = load_watch_store()
    watches = list(store["watches"])
    if not watches:
        data = {"typ": "watch", "anzahl": 0, "neu": [], "geaendert": [], "watches": []}
        if json_mode(args):
            emit_json(data)
        else:
            print("Keine gespeicherten Watches.")
        return 0

    client = Client()
    neu: list[dict[str, Any]] = []
    geaendert: list[dict[str, Any]] = []
    old_staende = store.get("staende") if isinstance(store.get("staende"), dict) else {}
    new_staende: dict[str, Any] = dict(old_staende)

    for watch in watches:
        typ = _watch_typ(watch.get("typ"))
        region = _watch_region(watch.get("region"))
        strecke = _watch_strecke(watch.get("strecke"))
        suche = watch.get("suche") or None
        arts: list[str] = []
        if typ in ("stoerungen", "beide"):
            arts.append("stoerung")
        if typ in ("baustellen", "beide"):
            arts.append("baustelle")
        current: list[tuple[str, str, dict[str, Any]]] = []
        for art in arts:
            for entry in collect_entries(
                client,
                art,
                suche=suche,
                region=region,
                strecke=strecke,
                schwere=None,
                stunden=24,
                limit=None,
            ):
                item = dict(entry)
                item["art"] = art
                key = _watch_state_key(art, item)
                current.append((key, _watch_signature(item), item))

        previous_state = old_staende.get(str(watch.get("id"))) or {}
        if isinstance(previous_state, dict) and isinstance(previous_state.get("eintraege"), dict):
            previous = previous_state["eintraege"]
        elif isinstance(previous_state, dict):
            previous = previous_state
        else:
            previous = {}

        current_map: dict[str, str] = {}
        for key, signature, item in current:
            current_map[key] = signature
            if key not in previous:
                neu.append(item)
            elif previous.get(key) != signature:
                geaendert.append(item)
        new_staende[str(watch.get("id"))] = {"eintraege": current_map}

    store["staende"] = new_staende
    save_watch_store(store)

    total = len(neu) + len(geaendert)
    data = {
        "typ": "watch",
        "anzahl": total,
        "neu": neu,
        "geaendert": geaendert,
        "watches": watches,
    }
    if json_mode(args):
        emit_json(data)
    else:
        if total == 0:
            print("Keine neuen oder geänderten Einträge.")
        else:
            print(f"{total} neue oder geänderte Einträge")
            for item in neu:
                print(f"Neu: {_watch_item_line(item)}")
            for item in geaendert:
                print(f"Geändert: {_watch_item_line(item)}")
    return 0


def _config_lines(config: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    if config.get("region"):
        lines.append(f"Region: {config['region']}")
    if config.get("ort"):
        lines.append(f"Ort: {config['ort']}")
    if config.get("strecke") is not None:
        lines.append(f"Strecke: {config['strecke']}")
    return lines


def cmd_config_show(args: Any) -> int:
    config = config_view(load_config())
    data = {"typ": "config", "konfiguration": config}
    if json_mode(args):
        emit_json(data)
    else:
        lines = _config_lines(config)
        if not lines:
            print("Keine Standardwerte gespeichert.")
        else:
            print("Gespeicherte Standardwerte:")
            print("\n".join(lines))
    return 0


def cmd_config_set(args: Any) -> int:
    region = getattr(args, "region", None)
    ort = getattr(args, "ort", None)
    strecke = getattr(args, "strecke", None)
    if region is None and ort is None and strecke is None:
        raise UsageError(
            "Mindestens ein Standardwert angeben: --region, --ort oder --strecke.",
            "Beispiel: strecken-info config set --region suedwest --ort Stuttgart",
        )
    config = load_config()
    if region is not None:
        config["region"] = region
    if ort is not None:
        ort = str(ort).strip()
        if not ort:
            raise UsageError(
                "--ort darf nicht leer sein.",
                "Beispiel: strecken-info config set --ort Stuttgart",
            )
        config["ort"] = ort
    if strecke is not None:
        config["strecke"] = int(strecke)
    path = save_config(config)
    view = config_view(config)
    data = {"typ": "config", "konfiguration": view, "pfad": str(path)}
    if json_mode(args):
        emit_json(data)
    else:
        print(f"Standardwerte gespeichert: {path}")
        lines = _config_lines(view)
        if lines:
            print("\n".join(lines))
    return 0


def cmd_config_reset(args: Any) -> int:
    reset_config()
    config = config_view({})
    data = {"typ": "config", "konfiguration": config}
    if json_mode(args):
        emit_json(data)
    else:
        print("Standardwerte zurückgesetzt.")
    return 0
