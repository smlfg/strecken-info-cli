# Interface: strecken-info

## Aufruf

```text
strecken-info [--json] [--version] [--help] <befehl> [argumente] [--json]
```

- `--json` gilt global und darf **vor oder nach** dem Unterkommando stehen
  (auch in Unterparsern, dort `default=argparse.SUPPRESS`, damit der globale
  Wert nicht überschrieben wird). Mit `--json` steht auf stdout genau ein
  parsebares JSON-Objekt, auch bei Usage-Fehlern (Exit 2).
- Ohne `--json`: im TTY menschenlesbare Ausgabe, kein JSON, kein Traceback. Ist
  stdout kein TTY (Pipe/Agent), wird JSON ausgegeben.
- `--version` gibt `strecken-info <version>` aus, Exit 0. `--help` und
  `<befehl> --help` Exit 0.
- Kein Login. `login` existiert nicht; Exit 4 ist für „Login nötig“
  reserviert und wird derzeit nicht verwendet.

## Umgebungsvariablen

| Variable | Bedeutung | Default |
|---|---|---|
| `STRECKEN_INFO_BASE_URL` | Basis-URL des Dienstes (Fake-Server in Tests) | `https://strecken-info.de` |
| `STRECKEN_INFO_HEUTE` | Nur Tests: heutiges Datum `JJJJ-MM-TT` für deterministische Zeitfilter | Systemdatum |
| `XDG_CONFIG_HOME` | Basis für Konfigurationsdateien | `~/.config` |

Konfigurationspfade (Dateien mit Modus 0600, Verzeichnis 0700):
`$XDG_CONFIG_HOME/strecken-info/config.json` (Standardwerte) und
`$XDG_CONFIG_HOME/strecken-info/watch.json` (Watchers und letzter Stand).
Keine Secrets, keine Zugangsdaten.

## Exit-Codes

| Code | Bedeutung |
|---|---|
| 0 | Erfolg, auch bei echten 0 Treffern oder „keine neuen“ Einträgen |
| 1 | Inhaltlicher Fehler: „nicht gefunden“ (unbekannte ID, HTTP 404/410/3xx, falscher Inhaltstyp, Quellhinweis im 200-Body, kaputte Antwort), ungültige ID |
| 2 | Usage: unbekannter Befehl, fehlende/ungültige Argumente, ungültiger Filterwert (Region, Strecke, Schwere, `--limit 0`, `--stunden 0`) |
| 3 | Netz/Quelle nicht erreichbar: Verbindungsfehler, DNS, TLS, Timeout, WebSocket-Fehler |
| 4 | Login nötig (reserviert, derzeit ungenutzt) |

Fehler nennen immer den nächsten Schritt („Nächster Schritt: …“) und
niemals einen Traceback (auch nicht bei Strg+C/EOF). Mit `--json` ist die
Fehlerausgabe genau ein JSON-Objekt mit `"fehler"` und `"naechster_schritt"`.

## Regionen und Filterwerte

- `--region`: `mitte`, `nord`, `ost`, `sued` (auch `süd`), `suedost`
  (auch `südost`), `suedwest` (auch `südwest`), `west`; Groß-/Kleinschreibung
  egal. API-Werte: `MITTE`, `NORD`, `OST`, `SUED`, `SUEDOST`, `SUEDWEST`,
  `WEST`. Ohne Region werden alle sieben Regionalbereiche angefragt.
- `--strecke NR`: positive Ganzzahl (z. B. `2800`).
- `--schwere`: `leicht`, `mittel`, `schwer` (Groß-/Kleinschreibung egal).
- `--stunden N`: positive Ganzzahl, Default `24` (ROLLIEREND-Fenster).
- `--limit N`: positive Ganzzahl, Default `20`. Filter (Suchbegriff, Region,
  Strecke, Schwere, Stunden, Totalsperrung) werden **immer vor** `--limit`
  angewendet; Folgeseiten werden nachgeladen, bis N passende Treffer da sind
  oder die Quelle endet.
- Ungültiger Wert: Exit 2 mit Auflistung der erlaubten Werte, nie „0 Treffer“.

Suchbegriff (positional `SUCHE`): case-insensitive Teiltreffer, Umlaute
(`ä/ö/ü/ß` und `ae/oe/ue/ss`) gleich behandelt, über Bahnhofs-/Ortsnamen
(`langnameVon`/`langnameBis`, Abschnitte `von`/`bis` `langname`, `ril100`,
`betriebsstellen`), `arbeiten`/`text`/`cause`/`subcause`, `wirkung` und
`streckennummern`/`abschnitte.streckennummer`. Eine rein numerische Suche
trifft auch die Streckennummer exakt.

## Unterkommandos

### `stoerungen [SUCHE] [--region REGION] [--strecke NR] [--schwere leicht|mittel|schwer] [--stunden N] [--limit N]`

Aktuelle Störungen von `POST /api/stoerungen`, gefiltert nach Suchbegriff,
Region, Strecke, Schwere und Zeitfenster, auf `--limit` begrenzt.
Ohne Flags gelten gespeicherte Config-Standardwerte (Region/Ort), sofern
gesetzt; explizite Argumente überschreiben sie.

Textausgabe: erste Zeile `<N> Störungen`, danach je Eintrag ID, Schwere,
Ursache/Text, betroffene Abschnitte/Orte und Zeitraum. Keine Treffer:
`0 Störungen` (Exit 0).

JSON: `{"typ":"stoerungen","anzahl":N,"treffer":[...]}`. Jeder Treffer enthält
`id` (`key`), `schwere` (`LEICHT`/`MITTEL`/`SCHWER`) und die Originalfelder der
Quelle (u. a. `regionalbereiche`, `abschnitte`, `wirkungenMitVerkehrsarten`,
`zeitraum`, `text`, `cause`).

### `baustellen [SUCHE] [--region REGION] [--strecke NR] [--nur-totalsperrung] [--schwere leicht|mittel|schwer] [--stunden N] [--limit N]`

Baustellen von `POST /api/baustellen`. `--nur-totalsperrung` setzt
`baustellenNurTotalsperrung` und erzwingt clientseitig `wirkung == TOTALSPERRUNG`.
Suchbegriff trifft u. a. `langnameVon`, `langnameBis`, `ril100Von`,
`ril100Bis`, `arbeiten`, `wirkung`, `streckennummern`, `baustellenID`.

Textausgabe: erste Zeile `<N> Baustellen`, danach je Eintrag ID, Ort/Bahnhof,
Arbeiten, Wirkung, Zeitraum. Keine Treffer: `0 Baustellen` (Exit 0).

JSON: `{"typ":"baustellen","anzahl":N,"treffer":[...]}`. Jeder Treffer enthält
`id` (`baustellenID`), `schwere` (`LEICHT`/`MITTEL`/`SCHWER`) und die
Originalfelder der Quelle (u. a. `regionen`, `wirkung`, `streckennummern`,
`langnameVon`, `langnameBis`, `arbeiten`, `zeitraum`).

### `suche <ORT_ODER_STRECKE> [--region REGION] [--limit N] [--stunden N]`

Kombinierte Suche über Störungen und Baustellen. Der positionale Suchbegriff
ist Pflicht (fehlt er: Exit 2). `--region` filtert beide Quellen, `--limit N`
begrenzt je Kategorie.

Textausgabe:
```text
Störungen: <N>
<ID> ...
Baustellen: <N>
<ID> ...
```
Keine Treffer: `Störungen: 0` und `Baustellen: 0` (Exit 0).

JSON: `{"typ":"suche","begriff":"...","anzahl":<gesamt>,
"stoerungen":{"anzahl":N,"treffer":[...]},
"baustellen":{"anzahl":M,"treffer":[...]}}`.

### `detail <ID>`

Zeigt Volltext und alle Angaben zu einer Störungs-ID (`BZI_...`) oder
Baustellen-ID (z. B. `40237.1`): Abschnitte, Zeiten, Verkehrsarten, Wirkungen,
Schwere. Die Zuordnung erfolgt über die Listen-Endpunkte (kein separater
Detail-Endpunkt der Quelle). Unbekannte ID: Exit 1, Meldung „nicht gefunden“
mit nächstem Schritt (`strecken-info stoerungen` bzw. `strecken-info baustellen`).

Textausgabe enthält mindestens ID, Volltext/Ursache, `Strecke: <NR>`,
Schwere (`LEICHT`/`MITTEL`/`SCHWER`), Abschnitte, Zeitraum, Verkehrsarten und
Wirkungen. JSON: `{"typ":"detail","id":"...","art":"stoerung"|"baustelle","eintrag":{...}}`.

### `status`

Fragt Revision/Datenstand ab und zählt aktive Störungen und Baustellen.

Textausgabe:
```text
Revision: <int>
Störungen-Datenstand: <iso>
Baustellen-Datenstand: <iso>
Bauplanung bis: <datum>
Aktive Störungen: <N>
Aktive Baustellen: <M>
```
JSON: `{"typ":"status","revision":<int>,"stoerungenDatenstand":"...",
"baustellenDatenstand":"...","endeBauplanung":"...",
"aktiveStoerungen":N,"aktiveBaustellen":M}`.

### `watch [add|list|check|remove] ...`

Gespeicherte Suchaufträge und Vergleich mit dem letzten Stand
(`watch.json`, 0600).

- `watch add [SUCHE] [--region REGION] [--strecke NR] [--typ stoerungen|baustellen|beide]`:
  legt einen Watch an, gibt ID und gespeicherte Kriterien aus.
- `watch list`: listet gespeicherte Watches (`Keine gespeicherten Watches.`
  bei leerer Liste, Exit 0).
- `watch check` (auch Default ohne Subaktion): prüft alle Watches gegen die
  Quelle; meldet neue und geänderte Einträge seit dem letzten Stand und
  aktualisiert `watch.json`. Echte leere Quelle/keine neuen Einträge: Exit 0,
  `"anzahl": 0`. Quellhinweis im 200-Body (z. B. „zu viele Treffer“):
  Fehler-Exit ≠ 0 mit nächstem Schritt, niemals `"anzahl": 0` oder „keine neuen“.
- `watch remove <ID>`: löscht einen Watch; unbekannte ID ist idempotent
  (Exit 0 mit Hinweis).

JSON `watch check`: `{"typ":"watch","anzahl":<neu+geändert>,
"neu":[...],"geaendert":[...],"watches":[...]}`.

### `config [show|set|reset]`

- `config show` (Default): zeigt gespeicherte Standardwerte
  (`region`, `ort`, `strecke`); ohne Datei `Keine Standardwerte gespeichert.`
- `config set [--region REGION] [--ort ORT] [--strecke NR]`: mindestens ein
  Wert; validiert Region/Strecke; speichert/merged in `config.json` (0600).
- `config reset`: entfernt die gespeicherten Standardwerte (idempotent, Exit 0).

JSON: `{"typ":"config","konfiguration":{"region":...,"ort":...,"strecke":...}}`
(plus `"pfad"` bei `set`).

## Nutzerfreundlichkeit

- Bahnhöfe/Orte werden per Name gesucht und angezeigt, nie nur per RIL100-Code.
- Regionen erscheinen als kurze Namen (`mitte`, `nord`, `ost`, `sued`,
  `suedost`, `suedwest`, `west`).
- Fehler nennen den nächsten Schritt und nie einen Traceback.

## Quellprotokoll

1. Revision: bei `https://…` per `wss://<host>/api/websocket`; bei `http://…`
   zuerst `GET <basis>/api/websocket` (HTTP 200 JSON mit `revision` oder
   `{"revision":{"nummer":…}}`), sonst `ws://`-Handshake. Frame
   `{"type":"HANDSHAKE","revision":null}`, Ping (op=9) mit Pong (op=10)
   beantworten.
2. Liste: `POST <basis>/api/<typ>` mit JSON-Body
   `{"revision": <int>, "filter": {"baustellenAktiv": true,
   "baustellenNurTotalsperrung": <bool>, "betriebsstellen": [],
   "regionalbereiche": ["MITTE",...], "stoerungenAktiv": true,
   "streckennummern": [<NR>], "streckenruhenAktiv": true,
   "wirkungsdauer": 0, "zeitraum": {"type":"ROLLIEREND","stunden":<N>}}}`.
3. Antwort: `Content-Type` muss JSON sein (`application/json…`), Body eine
   JSON-Liste (oder Seitenobjekt `{"eintraege":[...],"weitere":true}`; die
   nächste Seite wird mit top-level `"seite": N+1` angefragt). Alles andere
   (HTML, text/plain, Objekt mit Hinweis/Fehler statt Liste) ist ein Fehler.
4. HTTP 404/410/3xx (Redirects nicht folgen) und falscher Inhaltstyp:
   Exit 1, „nicht gefunden“ + nächster Schritt. HTTP 400 `invalid_request`:
   Revision einmal neu holen und Request einmal wiederholen; danach Exit 1.
   Verbindungs-/Timeout-/TLS-/WebSocket-Fehler: Exit 3.
5. Leere JSON-Liste `[]` ist die einzige echte „keine Treffer“-Antwort:
   Exit 0 mit `"anzahl": 0`.
