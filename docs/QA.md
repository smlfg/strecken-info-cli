# Pflicht-QA: strecken-info-cli

- Datum: 2026-12-20, Nachprüfung 2026-12-21
- Version: 0.1.0
- Commit: `eab9130` (pipx-Installation von `git+https://github.com/smlfg/strecken-info-cli`, `direct_url` commit `eab913036a7ca9648d4caeec7ac0169096ee55af`)
- Prüfung: frische Installation per pipx, Live-Aufrufe nur lesend gegen `https://strecken-info.de`, zusätzlich komplett gegen `tests/harness/fake_server.py` mit den `ux-routes`, Pseudo-Terminal über `script -qc`, isolierte `HOME`/`XDG_CONFIG_HOME` unter `scratch/qa/`.
- Nicht anwendbar: Login/Logout, schreibende Aktionen und Bestätigungsfrage (Tool ist read-only, kein Login; UX09 = SKIP).

## Prüftabelle

| Prüfung | Befehl | Erwartet | Ergebnis | Beleg (gekürzt) |
|---|---|---|---|---|
| Frische pipx-Installation | `pipx install git+https://github.com/smlfg/strecken-info-cli` | Exit 0, Paket und Befehl installiert | OK | `scratch/qa/pipx-install.log`: `installed package strecken-info-cli 0.1.0`, `- strecken-info`; `direct_url.json` Commit `eab9130` |
| Befehl nur aus pipx-PATH | `PATH=$PWD/scratch/pipx/bin:$PATH command -v strecken-info` | Pfad unter `scratch/pipx/bin` | OK | `/home/box/cli-daily/strecken-info-cli/scratch/pipx/bin/strecken-info` |
| Version | `strecken-info --version` | Exit 0, `strecken-info 0.1.0` | OK | `strecken-info 0.1.0` |
| Hilfe | `strecken-info --help` und `--help` für alle 7 Unterkommandos inkl. watch/config-Subaktionen | Exit 0, verständliche Hilfe | OK | 15/15 `rc=0` |
| README-Schnellstart: status im TTY | `script -qc "strecken-info status"` | Exit 0, lesbarer Text, kein JSON/Traceback | OK | `Revision: 4030607`, `Aktive Störungen: 28`, `Aktive Baustellen: 1032` (`scratch/qa/readme-live/01_status.log`) |
| README-Schnellstart: Störungen Südwest | `strecken-info stoerungen --region suedwest --limit 5` | Exit 0, höchstens 5, Text | OK | `4 Störungen`, `BZI_35991 SCHWER ...` (`02_stoerungen.log`) |
| README-Schnellstart: Baustellen Stuttgart | `strecken-info baustellen Stuttgart --limit 5` | Exit 0, 5 Treffer, Text | OK | `5 Baustellen`, `72720.1 LEICHT ... Stuttgart-Bad Cannstatt` (`03_baustellen.log`) |
| README-Schnellstart: Suche 2800 | `strecken-info suche 2800` | Exit 0, kombinierte Ausgabe | OK | `Störungen: 2` (`BZI_15178`, `BZI_35853`), `Baustellen: 0` (live aktuell keine Baustelle auf 2800) (`04_suche.log`) |
| README-Schnellstart: Detail 72720.1 | `strecken-info detail 72720.1` | Exit 0, Detailansicht | OK (nach Fix 64b2b76) | Exit 0: `72720.1`, `Art: Baustelle`, `Strecke: 4711`, `Schwere: LEICHT`; README/UX nutzen die stabile Baustellen-ID plus Hinweis auf `stoerungen`/`baustellen` (`scratch/qa/live-fix/05_detail_fix.log`) |
| README-Beispielblock | 12 Befehle aus „Befehle und Beispiele“ (stoerungen, baustellen, suche, detail 72720.1, watch add/list/check/remove, config set/show/reset) | Exit 0 | OK | alle 12 `rc=0`; `detail 72720.1` liefert Baustelle |
| Fake-Server mit ux-routes | `STRECKEN_INFO_BASE_URL=http://127.0.0.1:<port>` + 5 README-Schnellstart-Befehle im TTY | Exit 0, nur lokale Requests, Text | OK | 5/5 Exit 0; 13 Requests nur an `127.0.0.1` (`GET /api/websocket`, `POST /api/stoerungen` und `/api/baustellen`); `scratch/qa/fake_readme.json`, `scratch/qa/fake/*.log` |
| Datenstand und Anzahlen | `strecken-info status --json`, danach `stoerungen/baustellen --limit 5000 --json` | Revision int, Datenstände, Anzahlen == Listen | OK | Revision `4030467`; `aktiveStoerungen 28 == 28`, `aktiveBaustellen 1033 == 1033` |
| Region-Filter (alle 7 × 2 Befehle) | `stoerungen/baustellen --region {mitte,nord,ost,sued,suedost,suedwest,west} --limit 5000 --json` | JEDER Treffer gehört zur gewählten Region | OK | 14/14 ohne Verstoß; z. B. west `S 12 / B 136`, suedwest `S 4 / B 190`, mitte `S 4 / B 126` |
| Region-Aliase | `--region südwest`, `SÜD`, `Südost`, `SuedWest` | akzeptiert, gleiche Menge wie kanonischer Name | OK | `südwest=suedwest 4=4`, `SÜD=sued 4=4`, `Südost=suedost 2=2`, `SuedWest=suedwest 4=4` |
| Strecken-Filter | `stoerungen/baustellen --strecke NR --limit 5000 --json` für 4000, 6107, 1740, 6185, 2800 | JEDER Treffer enthält die Strecke; Menge == Baseline-Teilmenge | OK | 4000: B 75=75; 6107: B 37=37; 1740: S 1=1 / B 35=35; 6185: B 23=23; 2800: S 2, B 0 (live aktuell 0 Baustellen auf 2800) |
| Schwere-Filter | `stoerungen/baustellen --schwere {leicht,mittel,schwer} --limit 5000 --json` | JEDER Treffer passt; Menge == Baseline-Teilmenge | OK | S leicht 15, mittel 0, schwer 9; B leicht 851, mittel 0, schwer 185; jeweils 0 Verstöße |
| Filter vor Limit | `--schwere leicht --limit 5` (beide), `suche Stuttgart --limit 2`, `baustellen --limit 25` | genau N passende, eindeutige Treffer | OK | S 5/5 passend; B 5/5 passend; suche max 2 je Kategorie; 25 eindeutige Baustellen |
| Nur Totalsperrung | `baustellen --nur-totalsperrung --limit 5000 --json` | alle Treffer `wirkung == TOTALSPERRUNG` | OK | 185 Treffer, 0 Verstöße; `--limit 5` liefert 5 passende |
| Kombinierter Filter | `baustellen --nur-totalsperrung --strecke 4000 --limit 5000 --json` | alle Treffer TOTALSPERRUNG und Strecke 4000 | OK | 21 Treffer, 0 Verstöße; `--limit 2` -> 2 eindeutige (`41EF8.1`, `41EF8.11`) |
| Suchbegriffe und Orte | `stoerungen/baustellen TERM --limit 5000 --json` für Bad Berleburg, Kißlegg, Kisslegg, Waghäusel, Waghaeusel, Stuttgart/stuttgart/STUTTGART, München, Muenchen, Köln, Koeln, Saarbrücken, Saarbruecken, Freiburg, Hamburg | JEDER Treffer enthält den Suchbegriff | OK | Bad Berleburg 1; Kißlegg/Kisslegg 1=1; Waghäusel/Waghaeusel 1=1; Stuttgart 6 (case-insensitiv); München/Muenchen 32=32; Köln/Koeln 2=2; Saarbrücken/Saarbruecken 0=0; Freiburg 5; Hamburg 8; 0 Verstöße |
| Kombinierte Suche | `suche Stuttgart`, `suche 2800`, `suche Freiburg`, jeweils mit `--limit` | Struktur `stoerungen`/`baustellen`, `anzahl` == Summe, alle Treffer passen | OK | Stuttgart S0/B6; 2800 S2/B0; Freiburg S0/B5; `--limit 2` max 2 je Kategorie |
| Echte leere Treffer | `stoerungen` / `baustellen` / `suche` mit `GIBT_ES_NICHT_XYZ_123 --json` | Exit 0, `anzahl` 0 | OK | alle drei Exit 0, `anzahl: 0` |
| Ungültige Filterwerte | `--region mars`, `--schwere extrem`, `--limit 0`, `--stunden 0`, `--strecke abc`, `--strecke 0`, `suche` ohne Argument, `watch remove 0`, `config set --region mars` | Exit 2, erlaubte Werte, JSON-Fehler | OK | alle Exit 2; z. B. `Ungültige Region 'mars'. Erlaubte Werte: mitte, nord, ost, sued, suedost, suedwest, west` |
| Netzfehler falsche Basis-URL | `STRECKEN_INFO_BASE_URL=http://127.0.0.1:1` / `not-a-url` / `ftp://127.0.0.1/x` + `status --json` | Exit 3, nächster Schritt, kein Traceback | OK | alle Exit 3; `"naechster_schritt": "Netzverbindung prüfen und STRECKEN_INFO_BASE_URL kontrollieren..."`; kein Traceback |
| JSON-Fehler laut INTERFACE auf stdout | `strecken-info stoerungen --region mars --json`; `strecken-info detail BZI_99999999 --json` | `INTERFACE.md`: genau ein JSON-Objekt auf stdout, auch bei Usage-Fehlern | OK (nach Fix 5e073a4) | Exit 2 bzw. 1; je genau ein JSON-Objekt mit `fehler`/`naechster_schritt` auf stdout, stderr leer (`scratch/qa/evidence-json-stdout-fix.txt`) |
| Detail aktuelle Einträge | `detail BZI_10290`, `detail 40237.1` im TTY | Exit 0; ID, Text/Ursache, Strecke, Schwere, Abschnitte, Zeitraum, Verkehrsarten, Wirkungen | OK | Störung: `Strecke: 2871`, `Schwere: SCHWER`; Baustelle: `Art: Baustelle`, `Arbeiten: Gleiserneuerung...`, `Schwere: LEICHT` |
| Detail unbekannte ID | `detail BZI_99999999 --json` | Exit 1, „nicht gefunden“, nächster Schritt, kein Traceback | OK | Exit 1; `ID BZI_99999999 nicht gefunden.` + `Gültige IDs mit strecken-info stoerungen oder strecken-info baustellen anzeigen.` |
| `--json` vor und nach Unterkommando | je `--json <cmd>` und `<cmd> --json` für status, stoerungen, baustellen, suche, detail, watch, config; Pipe und TTY | genau ein JSON-Objekt, Exit 0 | OK | 14/14 Pipe parsebar; TTY status/stoerungen liefern JSON |
| Watch anlegen/auflisten/entfernen | `watch add`, `watch list`, `watch remove 1`, `watch remove 99`; `watch.json` | Exit 0, Datei 0600, unbekannte ID idempotent | OK | Watch 1 gespeichert/gelistet/entfernt; `watch remove 99` Exit 0; `watch.json` Modus `0o600` |
| Watch check: Störungen | `watch add BZI_15178 --typ stoerungen`; danach 3× `watch check --json` | Unveränderter Eintrag nur beim 1. Lauf neu, danach 0 neue/geänderte | OK (nach Fix ba80992) | Lauf 1 `neu [BZI_15178]` (`anzahl 1`); Lauf 2 und 3 `anzahl 0`, `neu []`, `geaendert []`; volatile `referenzZeitpunktFuerAblauf` ist aus der Signatur entfernt (`scratch/qa/evidence-watch-fix.txt`) |
| Watch check: Baustellen | `watch add --region west --typ baustellen`; 2× `watch check --json` | Lauf 1 neu, Lauf 2 keine neuen/geänderten | OK | Lauf 1 `neu 126`, Lauf 2 `anzahl 0` |
| Config | `config set --region west --ort ...`, `config show`, `config reset`; Defaults für Region+Ort, Region+Strecke, Strecke 4000; Datei 0600 | Defaults greifen, 0600, Reset idempotent | OK | Standard (west + Bad Berleburg) -> 1 Störung passend; Region + `--strecke 4000` -> 75 passend; Strecke-Default 4000 -> 75 passend; `config.json` Modus `0o600` |
| Zeitfenster Baustellen | `baustellen --stunden 1/24/48 --limit 5000 --json` | alle Treffer `ende >= jetzt`, `beginn <= jetzt+N`; N wirkt | OK | 702 / 1033 / 1131 Treffer, 0 abgelaufen, 0 zu spät (2. Lauf 798 / 1033 / 1118) |
| Zeitfenster Störungen | `stoerungen --stunden 1/24/48 --limit 5000 --json` | keine abgelaufenen Treffer; N wirkt | OK (nach Fix 1fd5fd3) | live je 20 Treffer für 1/24/48, 0 mit `ende < jetzt`, 0 mit `abgelaufen: true` (Quelle 23, 3 abgelaufene verworfen; aktuell keine Störung mit Start nach jetzt+1h); N-Wirkung durch Test mit Zukunftstermin belegt (`scratch/qa/evidence-stunden-fix.txt`) |
| Terminal-Bedienbarkeit | `script -qc` für status, stoerungen, detail unbekannt, `--help` | Text statt JSON, Fehler mit nächstem Schritt, kein Traceback, korrekte Exit-Codes | OK | status/stoerungen Text; Fehler Exit 1 + `Nächster Schritt:`; `--help` Exit 0; kein Traceback |
| Testsuite | `scratch/venv/bin/pytest -q` | grün | OK | `136 passed, 23 warnings in 88.50s` (`scratch/pytest-s6.txt`) |
| Statische Regeln | `.github/workflows`, Lizenz, Fixtures/Secrets | kein Workflow, MIT (Copyright smlfg), keine Secrets/echten Personendaten | OK | `.github` nicht vorhanden; `LICENSE` MIT Copyright 2026 smlfg; Fixtures nur öffentliche Bahnhofsnamen, keine Mails/Tokens |

Zählung: 37 OK / 37 gesamt, 0 FAIL (4 Befunde aus S5 nach Fix und Live-Nachprüfung geschlossen).

## Offene FAILs

Keine. Die vier Befunde aus S5 wurden mit `64b2b76`, `1fd5fd3`, `ba80992` und `5e073a4` behoben, live nachgeprüft und in der Tabelle auf `OK (nach Fix …)` gesetzt.

## Hinweise (keine FAILs)

- Während der Live-Prüfungen kam es vereinzelt zu TLS-Handshake-Timeouts gegen `strecken-info.de` (Exit 3 mit `Nächster Schritt`, kein Traceback); Wiederholungen waren erfolgreich. Das ist Umgebung/Quelle, kein Tool-Fehler.
- Die UX-Gates aus Schritt 5 (`ux_check.py`, `ux_session.py`) sind laut `docs/UX-GATE.md` PASS; Login/Logout sind mangels Login nicht anwendbar.
- Live-Daten ändern sich laufend; alle Mengenangaben sind Momentaufnahmen vom 2026-12-20.
