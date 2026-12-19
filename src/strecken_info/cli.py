"""Kommandozeilenoberfläche für strecken-info."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable

from . import __version__, commands
from .errors import ToolError, UsageError
from .filters import normalize_region, normalize_schwere


class ToolArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise UsageError(message, "Aufruf mit --help prüfen und gültige Werte verwenden.")


def _positive_int(option: str) -> Callable[[str], int]:
    def parse(value: str) -> int:
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise argparse.ArgumentTypeError(
                f"{option} muss eine positive Ganzzahl sein (z. B. 10)."
            )
        if number <= 0:
            raise argparse.ArgumentTypeError(
                f"{option} muss eine positive Ganzzahl sein (erlaubt: > 0)."
            )
        return number

    return parse


def _region(value: str) -> str:
    try:
        return normalize_region(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _schwere(value: str) -> str:
    try:
        return normalize_schwere(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _watch_typ(value: str) -> str:
    key = str(value).strip().lower()
    if key in ("stoerungen", "baustellen", "beide"):
        return key
    raise argparse.ArgumentTypeError(
        f"Ungültiger Watch-Typ {value!r}. Erlaubte Werte: stoerungen, baustellen, beide."
    )


def _add_json_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help=argparse.SUPPRESS,
    )


def _add_common_filter_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--region",
        type=_region,
        metavar="REGION",
        help="Regionalbereich: mitte, nord, ost, sued, suedost, suedwest, west",
    )
    parser.add_argument(
        "--strecke",
        type=_positive_int("--strecke"),
        metavar="NR",
        help="Streckennummer, z. B. 2800",
    )
    parser.add_argument(
        "--schwere",
        type=_schwere,
        metavar="SCHWERE",
        help="Schweregrad: leicht, mittel, schwer",
    )
    parser.add_argument(
        "--stunden",
        type=_positive_int("--stunden"),
        default=24,
        metavar="N",
        help="Vorschau in Stunden (Standard: 24)",
    )
    parser.add_argument(
        "--limit",
        type=_positive_int("--limit"),
        default=20,
        metavar="N",
        help="Maximale Trefferzahl (Standard: 20)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = ToolArgumentParser(
        prog="strecken-info",
        description=(
            "DB-InfraGO-Infrastruktur-Lage von strecken-info.de im Terminal: "
            "Störungen, Baustellen, Totalsperrungen und Streckenruhen (read-only)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Ausgabe als JSON (auch nach dem Unterkommando möglich)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"strecken-info {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    stoerungen = subparsers.add_parser(
        "stoerungen",
        help="Aktuelle Störungen anzeigen",
        description="Aktuelle Störungen suchen und filtern.",
    )
    stoerungen.add_argument(
        "suche",
        nargs="?",
        metavar="SUCHE",
        help="Bahnhof/Ort, Ursache, Text oder Streckennummer",
    )
    _add_common_filter_options(stoerungen)
    _add_json_option(stoerungen)
    stoerungen.set_defaults(handler=commands.cmd_stoerungen)

    baustellen = subparsers.add_parser(
        "baustellen",
        help="Baustellen anzeigen",
        description="Baustellen suchen und filtern.",
    )
    baustellen.add_argument(
        "suche",
        nargs="?",
        metavar="SUCHE",
        help="Bahnhof/Ort, Arbeiten, Wirkung oder Streckennummer",
    )
    _add_common_filter_options(baustellen)
    baustellen.add_argument(
        "--nur-totalsperrung",
        action="store_true",
        help="Nur Baustellen mit Wirkung TOTALSPERRUNG",
    )
    _add_json_option(baustellen)
    baustellen.set_defaults(handler=commands.cmd_baustellen)

    suche = subparsers.add_parser(
        "suche",
        help="Störungen und Baustellen gemeinsam durchsuchen",
        description="Kombinierte Suche über Störungen und Baustellen.",
    )
    suche.add_argument(
        "begriff",
        metavar="ORT_ODER_STRECKE",
        help="Bahnhof/Ort oder Streckennummer",
    )
    suche.add_argument(
        "--region",
        type=_region,
        metavar="REGION",
        help="Regionalbereich: mitte, nord, ost, sued, suedost, suedwest, west",
    )
    suche.add_argument(
        "--stunden",
        type=_positive_int("--stunden"),
        default=24,
        metavar="N",
        help="Vorschau in Stunden (Standard: 24)",
    )
    suche.add_argument(
        "--limit",
        type=_positive_int("--limit"),
        default=20,
        metavar="N",
        help="Maximale Trefferzahl je Kategorie (Standard: 20)",
    )
    _add_json_option(suche)
    suche.set_defaults(handler=commands.cmd_suche)

    detail = subparsers.add_parser(
        "detail",
        help="Einzelne Störung oder Baustelle nachlesen",
        description="Volltext, Abschnitte, Zeiten, Verkehrsarten und Wirkungen einer ID.",
    )
    detail.add_argument("kennung", metavar="ID", help="Störungs-ID (BZI_…) oder Baustellen-ID")
    _add_json_option(detail)
    detail.set_defaults(handler=commands.cmd_detail)

    status = subparsers.add_parser(
        "status",
        help="Datenstand und aktive Anzahl anzeigen",
        description="Revision, Datenstände und Anzahl aktiver Störungen/Baustellen.",
    )
    _add_json_option(status)
    status.set_defaults(handler=commands.cmd_status)

    watch = subparsers.add_parser(
        "watch",
        help="Gespeicherte Suchen auf Neues prüfen",
        description="Watches anlegen, anzeigen, prüfen und entfernen.",
    )
    _add_json_option(watch)
    watch_sub = watch.add_subparsers(dest="watch_action")

    watch_add = watch_sub.add_parser(
        "add", help="Watch anlegen", description="Gespeicherte Suche anlegen."
    )
    watch_add.add_argument(
        "suche",
        nargs="?",
        metavar="SUCHE",
        help="Bahnhof/Ort, Ursache, Text oder Streckennummer",
    )
    watch_add.add_argument("--region", type=_region, metavar="REGION", help="Regionalbereich")
    watch_add.add_argument(
        "--strecke", type=_positive_int("--strecke"), metavar="NR", help="Streckennummer"
    )
    watch_add.add_argument(
        "--typ",
        type=_watch_typ,
        default="beide",
        metavar="TYP",
        help="stoerungen, baustellen oder beide (Standard: beide)",
    )
    _add_json_option(watch_add)
    watch_add.set_defaults(handler=commands.cmd_watch_add)

    watch_list = watch_sub.add_parser(
        "list", help="Watches anzeigen", description="Gespeicherte Watches auflisten."
    )
    _add_json_option(watch_list)
    watch_list.set_defaults(handler=commands.cmd_watch_list)

    watch_check = watch_sub.add_parser(
        "check",
        help="Watches prüfen (Standard)",
        description="Neue oder geänderte Einträge seit dem letzten Aufruf melden.",
    )
    _add_json_option(watch_check)
    watch_check.set_defaults(handler=commands.cmd_watch_check)

    watch_remove = watch_sub.add_parser(
        "remove", help="Watch entfernen", description="Watch per ID entfernen."
    )
    watch_remove.add_argument(
        "kennung", metavar="ID", type=_positive_int("ID"), help="Watch-ID"
    )
    _add_json_option(watch_remove)
    watch_remove.set_defaults(handler=commands.cmd_watch_remove)

    watch.set_defaults(handler=commands.cmd_watch_check)

    config = subparsers.add_parser(
        "config",
        help="Standardwerte lokal speichern",
        description="Standard-Region, -Ort oder -Strecke anzeigen, setzen oder zurücksetzen.",
    )
    _add_json_option(config)
    config_sub = config.add_subparsers(dest="config_action")

    config_show = config_sub.add_parser(
        "show", help="Standardwerte anzeigen", description="Gespeicherte Standardwerte anzeigen."
    )
    _add_json_option(config_show)
    config_show.set_defaults(handler=commands.cmd_config_show)

    config_set = config_sub.add_parser(
        "set", help="Standardwerte setzen", description="Standardwerte speichern (Datei 0600)."
    )
    config_set.add_argument("--region", type=_region, metavar="REGION", help="Standard-Region")
    config_set.add_argument("--ort", metavar="ORT", help="Standard-Ort/Bahnhof")
    config_set.add_argument(
        "--strecke", type=_positive_int("--strecke"), metavar="NR", help="Standard-Streckennummer"
    )
    _add_json_option(config_set)
    config_set.set_defaults(handler=commands.cmd_config_set)

    config_reset = config_sub.add_parser(
        "reset",
        help="Standardwerte zurücksetzen",
        description="Gespeicherte Standardwerte entfernen (idempotent).",
    )
    _add_json_option(config_reset)
    config_reset.set_defaults(handler=commands.cmd_config_reset)

    config.set_defaults(handler=commands.cmd_config_show)

    return parser


def _render_error(error: ToolError, json_requested: bool) -> int:
    if json_requested or not sys.stdout.isatty():
        payload = {"fehler": error.message, "naechster_schritt": error.next_step}
        print(json.dumps(payload, ensure_ascii=False), file=sys.stderr)
    else:
        print(
            f"Fehler: {error.message}\nNächster Schritt: {error.next_step}",
            file=sys.stderr,
        )
    return error.exit_code


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    explicit_json = "--json" in argv
    parser = build_parser()
    try:
        try:
            args = parser.parse_args(argv)
        except UsageError as exc:
            return _render_error(exc, explicit_json or not sys.stdout.isatty())
        json_requested = bool(getattr(args, "json", False)) or explicit_json
        if not getattr(args, "command", None):
            parser.print_help()
            return 0
        handler = getattr(args, "handler", None)
        if handler is None:
            parser.print_help()
            return 0
        result = handler(args)
        return int(result or 0)
    except ToolError as exc:
        return _render_error(exc, explicit_json or not sys.stdout.isatty())
    except KeyboardInterrupt:
        print("Abgebrochen.", file=sys.stderr)
        return 130
    except EOFError:
        print(
            "Eingabe abgebrochen.\nNächster Schritt: Befehl erneut starten oder --help aufrufen.",
            file=sys.stderr,
        )
        return 2
    except BrokenPipeError:
        return 0
    except Exception as exc:  # noqa: BLE001 - nie Traceback im Terminal
        error = ToolError(
            f"Unerwarteter Fehler: {exc}",
            "Erneut versuchen; bleibt es dabei, --help oder die Eingaben prüfen.",
        )
        return _render_error(error, explicit_json or not sys.stdout.isatty())


if __name__ == "__main__":
    raise SystemExit(main())
