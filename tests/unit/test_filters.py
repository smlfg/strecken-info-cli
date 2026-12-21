from __future__ import annotations

import pytest

from strecken_info.filters import (
    build_filter,
    enrich,
    matches_region,
    matches_schwere,
    matches_search,
    matches_strecke,
    matches_totalsperrung,
    matches_zeitraum,
    normalize_region,
    normalize_schwere,
    normalize_text,
)

STOERUNG = {
    "key": "BZI_1",
    "cause": "Störung an Signalanlagen",
    "subcause": "Stellwerkstörung",
    "text": "Ausfall zwischen München Hbf und Freising.",
    "wirkungenMitVerkehrsarten": [{"wirkung": "AUSFALL", "verkehrsarten": ["SPNV"]}],
    "gleisEinschraenkung": "SCHWER",
    "abschnitte": [
        {
            "von": {"ril100": "MH", "langname": "München Hbf"},
            "bis": {"ril100": "MFR", "langname": "Freising"},
            "streckennummer": 5500,
        }
    ],
    "regionalbereiche": ["SUED", "SUEDOST"],
}

BAUSTELLE = {
    "baustellenID": "42.1",
    "streckennummern": [2800],
    "regionen": ["WEST"],
    "wirkung": "TOTALSPERRUNG",
    "gleisEinschraenkung": "MITTEL",
    "arbeiten": "Brückenprüfung",
    "langnameVon": "Hagen-Halden",
    "langnameBis": "Hohenlimburg",
    "ril100Von": "EHGH",
    "ril100Bis": "EHOG",
}


@pytest.mark.parametrize(
    "value,expected",
    [
        ("suedwest", "suedwest"),
        ("Südwest", "suedwest"),
        ("SÜD", "sued"),
        ("suedost", "suedost"),
        ("südost", "suedost"),
        ("MITTE", "mitte"),
    ],
)
def test_region_aliase(value, expected):
    assert normalize_region(value) == expected


def test_ungueltige_region_nennt_erlaubte_werte():
    with pytest.raises(ValueError) as excinfo:
        normalize_region("mars")
    message = str(excinfo.value)
    for token in ("mitte", "nord", "ost", "sued", "suedost", "suedwest", "west"):
        assert token in message


def test_schwere_werte():
    assert normalize_schwere("Schwer") == "schwer"
    with pytest.raises(ValueError) as excinfo:
        normalize_schwere("extrem")
    for token in ("leicht", "mittel", "schwer"):
        assert token in str(excinfo.value)


def test_umlaute_werden_gleich_behandelt():
    assert normalize_text("München") == normalize_text("Muenchen")
    assert normalize_text("Straße") == normalize_text("Strasse")


def test_suche_nach_ort_umlaut_und_teil():
    assert matches_search(STOERUNG, "stoerung", "München")
    assert matches_search(STOERUNG, "stoerung", "muenchen")
    assert matches_search(STOERUNG, "stoerung", "freising")
    assert matches_search(STOERUNG, "stoerung", "signalanlagen")
    assert not matches_search(STOERUNG, "stoerung", "Stuttgart")


def test_numerische_suche_trifft_streckennummer_exakt():
    assert matches_search(STOERUNG, "stoerung", "5500")
    assert not matches_search(STOERUNG, "stoerung", "550")
    assert matches_search(BAUSTELLE, "baustelle", "2800")
    assert not matches_search(BAUSTELLE, "baustelle", "28")


def test_region_strecke_schwere_totalsperrung():
    assert matches_region(STOERUNG, "stoerung", "sued")
    assert not matches_region(STOERUNG, "stoerung", "nord")
    assert matches_region(BAUSTELLE, "baustelle", "west")
    assert matches_strecke(STOERUNG, "stoerung", 5500)
    assert matches_strecke(BAUSTELLE, "baustelle", 2800)
    assert not matches_strecke(BAUSTELLE, "baustelle", 2801)
    assert matches_schwere(STOERUNG, "schwer")
    assert not matches_schwere(STOERUNG, "leicht")
    assert matches_totalsperrung(BAUSTELLE)
    assert not matches_totalsperrung(STOERUNG)


def test_enrich_ergaenzt_id_und_schwere():
    stoerung = enrich(STOERUNG, "stoerung")
    assert stoerung["id"] == "BZI_1"
    assert stoerung["schwere"] == "SCHWER"
    assert stoerung["key"] == "BZI_1"
    baustelle = enrich(BAUSTELLE, "baustelle")
    assert baustelle["id"] == "42.1"
    assert baustelle["schwere"] == "MITTEL"
    assert baustelle["baustellenID"] == "42.1"


def test_build_filter_region_und_strecke():
    flt = build_filter(region="suedwest", strecke=2800, stunden=48, nur_totalsperrung=True)
    assert flt["regionalbereiche"] == ["SUEDWEST"]
    assert flt["streckennummern"] == [2800]
    assert flt["zeitraum"] == {"type": "ROLLIEREND", "stunden": 48}
    assert flt["baustellenNurTotalsperrung"] is True


def test_zeitraum_filtert_abgelaufen_und_future_start(monkeypatch):
    monkeypatch.setenv("STRECKEN_INFO_HEUTE", "2026-12-19")
    future = dict(STOERUNG, zeitraum={
        "beginn": "2026-12-19T06:00:00",
        "ende": "2026-12-19T08:00:00",
    })
    assert matches_zeitraum(future, stunden=24)
    assert not matches_zeitraum(future, stunden=1)
    expired = dict(STOERUNG, zeitraum={
        "beginn": "2026-12-18T10:00:00",
        "ende": "2026-12-18T20:00:00",
    })
    assert not matches_zeitraum(expired, stunden=24)
    active = dict(STOERUNG, zeitraum={
        "beginn": "2026-12-18T20:00:00",
        "ende": "2026-12-19T00:30:00",
    })
    assert matches_zeitraum(active, stunden=1)
