# Anforderungen: strecken-info-cli

## Zweck

`strecken-info` bringt die offizielle DB-InfraGO-Infrastruktur-Lage von
strecken-info.de ins Terminal: aktuelle Störungen, Baustellen,
Totalsperrungen und Streckenruhen im deutschen Schienennetz – lesend, ohne
Login, mit lesbarer Ausgabe für Menschen und JSON für Agenten/Pipes.

## Nutzer-Aufgaben

1. **Lage rund um einen Ort prüfen**: „Gibt es gerade Störungen rund um
   Stuttgart?“ – Suche per Bahnhofs-/Ortsname (auch Umlaute/Teiltreffer), nicht
   per RIL100-Code.
2. **Baustellen mit Totalsperrung auf einer Strecke finden**: „Welche
   Baustellen mit Totalsperrung betreffen Strecke 2800?“ – Filter nach
   Streckennummer, Region, Schwere und `--nur-totalsperrung`.
3. **Region beobachten**: „Melde neue Störungen in Südwest“ – gespeicherte
   Watch-Suchen prüfen neue oder geänderte Störungen/Baustellen seit dem
   letzten Aufruf.
4. **Einzelnen Eintrag nachlesen**: `detail` zeigt Volltext, betroffene
   Abschnitte, Zeiten, Verkehrsarten und Wirkungen einer Störungs- oder
   Baustellen-ID.
5. **Datenstand prüfen**: `status` nennt Revision, Datenstände, Bauplanung und
   Anzahl aktiver Störungen/Baustellen.
6. **Standardwerte setzen**: `config` speichert Standard-Region, -Ort oder
   -Strecke lokal (0600, kein Login).

## Nachfrage

Quelle: Demand-Gate vom 19.12.2026 (`demand.md` der Tagesroutine), ergänzt um
die Live-Erkundung derselben Routine.

- Aktive GitHub-Ökosystem-Projekte zu strecken-info.de:
  - `AdriDevelopsThings/strecken-info-bot` (★8, 06/2026)
  - `AdriDevelopsThings/strecken-info-rs` (06/2026)
  - `PPPAAP1/strecken-info-export` (★1, 09/2026)
  - `PPPAAP1/gtfs-merging-and-fusion` (★1, 09/2026)
- Lücke: 0 CLI auf GitHub/PyPI/npm (`strecken-info`/`strecken-info-cli` 404),
  0 MCP auf Glama/Smithery.
- Ergänzt `smlfg/db-fahrplan-cli` um die offizielle DB-InfraGO-
  Infrastruktur-Lage.

## Datenquelle

- Basis-URL: `https://strecken-info.de`, überschreibbar per
  `STRECKEN_INFO_BASE_URL` (Fake-Server in Tests).
- Revision/Datenstand: live WebSocket `wss://strecken-info.de/api/websocket`
  (RFC6455 mit Python-Standardbibliothek, Text-Frame
  `{"type":"HANDSHAKE","revision":null}`, Ping-Frames mit Pong beantworten).
  Für `http://`-Basis-URLs (Fake-Server) zuerst `GET <basis>/api/websocket`;
  HTTP 200 JSON mit `revision` wird direkt genutzt, sonst `ws://`-Verbindung.
- Listen: `POST <basis>/api/stoerungen`, `POST <basis>/api/baustellen`,
  `POST <basis>/api/streckenruhen` mit JSON-Body
  `{"revision": <int>, "filter": {...}}`. Neue Revision nach HTTP 400
  `invalid_request` einmal nachholen und wiederholen.
- Antworten live: HTTP 200, `Content-Type: application/json;charset=UTF-8`,
  JSON-Liste. Echte Live-Header und Mitschnitte liegen in
  `scratch/live/`; gekürzte Fixtures in `tests/fixtures/ux/`.
- Robuste Fehlerbehandlung: HTTP-Status zuerst prüfen, dann Inhaltstyp und
  JSON-Form. 404/410/Redirects auf die Suche und 200 mit HTML statt JSON sind
  „nicht gefunden“ (Exit 1) mit nächstem Schritt. Quellhinweise im 200-Body
  (z. B. „zu viele Treffer“, „Suche einschränken“) sind Fehler, nie eine leere
  Trefferliste. Ungültige Filterwerte sind Usage-Fehler (Exit 2).

## Grenzen

- Inoffizielles, privates Werkzeug; keine offizielle DB-/InfraGO-API-Zusage,
  keine Verfügbarkeits- oder Korrektheitsgarantie.
- Nur lesend: kein Login, keine Schreibaktionen, keine Konten. Live wurden nur
  lesende Anfragen (GET bzw. die lesenden POST-Abfragen des Portals) getestet.
- Datenquelle kann sich ohne Vorankündigung ändern (Header, Felder, Endpunkte).
- Keine echten Personendaten, keine Secrets; Fixtures sind anonymisiert auf
  `.invalid`/öffentliche Bahnhofsnamen.
- Standard-Region/-Ort/-Strecke und Watches liegen nur lokal in Dateien mit
  Rechten 0600; keine Cloud-Synchronisation, keine Push-Benachrichtigungen.
- Lizenz: MIT (Copyright smlfg).
