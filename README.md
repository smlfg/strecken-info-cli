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
```

## Befehle

- `strecken-info stoerungen [SUCHE] [--region REGION] [--strecke NR] [--schwere leicht|mittel|schwer] [--stunden N] [--limit N]`
- `strecken-info baustellen [SUCHE] [--region REGION] [--strecke NR] [--nur-totalsperrung] [--schwere leicht|mittel|schwer] [--stunden N] [--limit N]`
- `strecken-info suche <ORT_ODER_STRECKE> [--region REGION] [--limit N]`
- `strecken-info detail <ID>`
- `strecken-info status`
- `strecken-info watch [add/list/check/remove]`
- `strecken-info config [show/set/reset]`

`--json` funktioniert vor und nach dem Unterkommando. Die Basis-URL lässt sich
über `STRECKEN_INFO_BASE_URL` überschreiben (für Tests und Fake-Server).

## Hinweis zur Vorlage

Dieses Repo basiert auf dem Projektgerüst `cli-mcp-template`; die Fabrik liegt in
[smlfg/software-factory](https://github.com/smlfg/software-factory). Die
UX-Spezifikation steht in `docs/UX.md`.
