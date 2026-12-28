# strecken-info-cli

Offizielles DB-InfraGO-Portal strecken-info.de im Terminal: Live-Störungen,
Baustellen, Totalsperrungen und Streckenruhen im deutschen Schienennetz –
read-only, ohne Login.

## Schnellstart

```bash
pipx install git+https://github.com/smlfg/strecken-info-cli
strecken-info status
strecken-info stoerungen --region suedwest --limit 5
strecken-info baustellen Stuttgart --limit 5
strecken-info suche 2800
strecken-info detail 72720.1
```

Die IDs für `detail` liefert `strecken-info stoerungen` oder
`strecken-info baustellen`; `72720.1` ist ein Beispiel aus der Baustellenliste.

## Befehle und Beispiele

```bash
strecken-info stoerungen Stuttgart --limit 5
strecken-info stoerungen --strecke 2800 --schwere schwer --stunden 48
strecken-info baustellen --region suedwest --nur-totalsperrung --limit 10
strecken-info suche Stuttgart --region suedwest --limit 5
strecken-info detail 72720.1
strecken-info status
strecken-info watch add Stuttgart --region suedwest --typ beide
strecken-info watch list
strecken-info watch check
strecken-info watch remove 1
strecken-info config set --region suedwest --ort Stuttgart
strecken-info config show
strecken-info config reset
```

- `strecken-info stoerungen [SUCHE] [--region REGION] [--strecke NR] [--schwere leicht|mittel|schwer] [--stunden N] [--limit N]`
- `strecken-info baustellen [SUCHE] [--region REGION] [--strecke NR] [--nur-totalsperrung] [--schwere leicht|mittel|schwer] [--stunden N] [--limit N]`
- `strecken-info suche <ORT_ODER_STRECKE> [--region REGION] [--limit N]`
- `strecken-info detail <ID>`
- `strecken-info status`
- `strecken-info watch [add|list|check|remove] ...`
- `strecken-info config [show|set|reset] ...`

Regionen: `mitte`, `nord`, `ost`, `sued`, `suedost`, `suedwest`, `west`
(auch `süd`, `südost`, `südwest`). Schwere: `leicht`, `mittel`, `schwer`.
Orte/Bahnhöfe werden per Name gesucht (z. B. `Stuttgart`), nicht per
RIL100-Code. Filter wirken immer vor `--limit`.

`--json` funktioniert vor und nach dem Unterkommando
(`strecken-info --json status`, `strecken-info status --json`) und liefert
genau ein JSON-Objekt; ohne `--json` und außerhalb eines Terminals wird
ebenfalls JSON ausgegeben.

## Konfiguration

- `STRECKEN_INFO_BASE_URL`: Basis-URL des Dienstes (Default
  `https://strecken-info.de`; für Tests/Fake-Server überschreibbar).
- `STRECKEN_INFO_HEUTE`: nur für deterministische Tests (`JJJJ-MM-TT`).
- Standardwerte und Watches liegen unter
  `$XDG_CONFIG_HOME/strecken-info/` (`config.json`, `watch.json`, Modus 0600),
  default `~/.config/strecken-info/`. Kein Login, keine Secrets.

## Exit-Codes

- `0`: Erfolg (auch bei echten 0 Treffern / „keine neuen“)
- `1`: inhaltlicher Fehler bzw. „nicht gefunden“ (unbekannte ID, 404/410,
  Redirect, falscher Inhaltstyp, Quellhinweis im 200-Body)
- `2`: Usage/ungültiger Filterwert (nennt erlaubte Werte)
- `3`: Netz/Quelle nicht erreichbar
- `4`: Login nötig (reserviert, derzeit ungenutzt)

## Verify-Gate

Offline-Prüfung (Unit, Acceptance, Harness inkl. Selftest, PII-Guard):

```bash
python3 scripts/verify_gate.py
```

Exit 0 nur bei `overall_verdict=PASS`. Pre-Push-Hook aktivieren:

```bash
git config core.hooksPath .githooks
```

## Hinweis

Inoffizielles, read-only Werkzeug ohne Zusage von DB/InfraGO; die Daten stammen
vom öffentlichen Portal strecken-info.de und können sich ändern. Keine
Schreibaktionen, keine Konten. Lizenz: MIT (Copyright smlfg). Die
UX-Spezifikation steht in `docs/UX.md`, das Interface in `INTERFACE.md`.
