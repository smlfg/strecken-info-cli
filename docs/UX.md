# UX-Spec: strecken-info

`strecken-info` zeigt die offizielle DB-InfraGO-Infrastruktur-Lage von
strecken-info.de im Terminal: aktuelle Störungen, Baustellen, Totalsperrungen
und Streckenruhen im deutschen Schienennetz. Read-only, kein Login.

Die Datums-Env `STRECKEN_INFO_HEUTE=JJJJ-MM-TT` ist nur für deterministische Tests
gedacht; Menschen nutzen die menschliche Form (z. B. `strecken-info stoerungen`).

## Meta

```ux-meta
{"tool": "strecken-info",
 "install": "pipx install git+https://github.com/smlfg/strecken-info-cli",
 "base_url_env": "STRECKEN_INFO_BASE_URL",
 "env": {"STRECKEN_INFO_HEUTE": "2026-12-19"}}
```

## Sitzungen

### Installation und Datenstand

Die erste Sitzung installiert das Werkzeug per pipx und fragt den aktuellen
Datenstand ab. Es gibt keinen Login.

```ux-session
$ pipx install git+https://github.com/smlfg/strecken-info-cli
< strecken-info
$ strecken-info status
< Revision: 4024715
< Aktive Störungen: 8
< Aktive Baustellen: 12
! exit 0
```

### Aktuelle Störungen in Südwest

Regionen werden als kurze Namen getippt (`suedwest`, auch `südwest` funktioniert).
`--limit 5` liefert die fünf Störungen im Regionalbereich Südwest.

```ux-session
$ strecken-info stoerungen --region suedwest --limit 5
< 5 Störungen
< BZI_35991
< BZI_36065
< BZI_36067
< BZI_36070
< BZI_36074
! exit 0
```

### Baustellen nach Ort suchen

Der Suchbegriff ist positional und wird case-insensitive auf Bahnhofs-/Ortsnamen
(`langname`, `ril100`), Arbeiten und weitere Felder angewendet.

```ux-session
$ strecken-info baustellen Stuttgart --limit 5
< 2 Baustellen
< 72720.1
< 72720.2
< Stuttgart-Bad Cannstatt
! exit 0
```

### Kombinierte Suche nach Streckennummer

`suche` durchsucht Störungen und Baustellen gemeinsam, hier nach Strecke 2800.

```ux-session
$ strecken-info suche 2800
< Störungen: 2
< BZI_15178
< BZI_35853
< Baustellen: 4
< 73744.1
< 73744.2
< 73744.3
< 73744.4
! exit 0
```

### Detailansicht einer Störung

`detail` zeigt Volltext, Zeiten, Abschnitte, Verkehrsarten und Wirkungen.

```ux-session
$ strecken-info detail BZI_36074
< BZI_36074
< Personenunfall zwischen Freudenstadt Hbf und Schopfloch.
< Strecke: 4880
< SCHWER
! exit 0
```

## Lesende Routen

Der Fake-Server bedient den WebSocket-Fallback per `GET /api/websocket` mit HTTP 200
JSON und die drei Listen-Endpunkte per `POST`. Live wird für die Revision
`wss://strecken-info.de/api/websocket` genutzt; alle Antworten sind
`application/json;charset=UTF-8`.

```ux-routes
[{"method":"GET","path":"/api/websocket","response":"tests/fixtures/ux/websocket.json","status":200,"content_type":"application/json;charset=UTF-8"},
 {"method":"POST","path":"/api/stoerungen","response":"tests/fixtures/ux/stoerungen.json","status":200,"content_type":"application/json;charset=UTF-8"},
 {"method":"POST","path":"/api/baustellen","response":"tests/fixtures/ux/baustellen.json","status":200,"content_type":"application/json;charset=UTF-8"},
 {"method":"POST","path":"/api/streckenruhen","response":"tests/fixtures/ux/streckenruhen.json","status":200,"content_type":"application/json;charset=UTF-8"}]
```

## Schreibende Aktionen

Das Tool ist vollständig read-only (kein Login, keine schreibenden Requests an den
Dienst). Es gibt daher keine `ux-formsteps` und keine Bestätigungsfrage `[j/N]`.
`watch` und `config` speichern nur lokal in einer Datei mit Rechten 0600.
