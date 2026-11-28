from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeIngv, as_version, make_grid_xml, product

from ingv_shakemap import (
    Facts,
    ShakeGrid,
    ShakeMapStore,
    check_text,
    describe,
    find_place,
    history_facts,
    parse_grid,
    parse_info,
    parse_stations,
    revision_facts,
    shaking_facts,
)
from ingv_shakemap.facts import RANGE_PCT, RULE, RULE_IT, SOURCE, stamp

AMATRICE = find_place("Amatrice")[0]
BOLOGNA = find_place("Bologna")[0]


def real(event_id: str, place: Any = AMATRICE, **kw: Any) -> dict[str, Any]:
    return shaking_facts(
        parse_grid(product(event_id, "grid.xml")),
        place.longitude,
        place.latitude,
        uncertainty=parse_grid(product(event_id, "uncertainty.xml")),
        stations=parse_stations(json.loads(product(event_id, "stationlist.json"))),
        info=parse_info(json.loads(product(event_id, "info.json"))),
        place=place,
        **kw,
    )


def test_shaking_at_amatrice_on_24_august_2016() -> None:
    f = real("7073641", radius_km=20)
    assert f["event"] == {
        "id": "7073641",
        "description": "1 km W Accumoli (RI)",
        "magnitude": 6.0,
        "depth_km": 8.1,
        "time": "2016-08-24T01:36:32+00:00",
        "epicentre_km": 9.4,
    }
    assert f["place"]["istat"] == "057002" and f["in_map"] is True
    assert (f["pga_g"], f["pga_low_g"], f["pga_high_g"]) == (0.4858, 0.2811, 0.8397)
    assert (f["sigma_ln_pga"], f["range_pct"]) == (0.55, RANGE_PCT) and RANGE_PCT == 68
    assert (f["pgv_cm_s"], f["mmi"], f["sigma_mmi"]) == (29.88, 8.5, 0.54)
    assert f["nearest_station"] == {
        "id": "IT.AMT",
        "name": "AMT",
        "distance_km": 1.0,
        "recorded_pga_g": 0.8678,
    }
    assert f["stations_within"] == {"radius_km": 20, "count": 7}
    assert f["stations_recording"] == 29
    assert f["map"]["version"] == "1" and f["map"]["status"] == "automatic"
    assert f["map"]["runs"] == 1 and f["map"]["first_run"] == f["map"]["last_run"]
    assert f["source"] == SOURCE and f["rule"] == RULE
    assert any("automatic" in n for n in f["notes"])
    assert any("seat of the municipality" in n for n in f["notes"])
    json.dumps(f)  # plain data


def test_the_map_of_a_revised_event_says_its_runs() -> None:
    f = real("47606532", find_place("Ustica")[0])
    assert f["map"] == {
        "version": "5",
        "status": "automatic",
        "processed": "2026-11-18T02:13:48+00:00",
        "runs": 5,
        "first_run": "2026-10-23T11:48:22+00:00",
        "last_run": "2026-11-18T02:13:11+00:00",
    }
    assert f["stations_within"] is None  # no radius asked


def test_outside_the_map_nothing_is_computed_and_that_is_not_zero() -> None:
    f = real("7073641", BOLOGNA, radius_km=20)
    assert f["in_map"] is False and f["event"]["epicentre_km"] == 251.3
    for key in ("pga_g", "pga_low_g", "pga_high_g", "pgv_cm_s", "mmi", "nearest_station"):
        assert f[key] is None
    assert any("not zero" in n for n in f["notes"])
    assert "not zero" in describe(f) and "non vuol dire" in describe(f, language="it")


def test_what_is_missing_is_none_and_said() -> None:
    grid = parse_grid(make_grid_xml(with_event=False).replace(b'map_status="automatic"', b""))
    f = shaking_facts(grid, 14.03, 38.98)
    assert f["pga_g"] == 0.23 and f["pga_low_g"] is None and f["range_pct"] is None
    assert f["nearest_station"] is None and f["stations_recording"] is None
    assert f["event"]["epicentre_km"] is None and f["place"] is None
    assert "runs" not in f["map"]
    assert len(f["notes"]) == 2 and "uncertainty" in f["notes"][0] and "station" in f["notes"][1]
    # An uncertainty grid that has no STDPGA, and stations that recorded nothing.
    stations = parse_stations(json.loads(product("7073641", "stationlist.json")))
    mute = [dataclasses.replace(s, pga_g=None) for s in stations]
    f = shaking_facts(grid, 14.03, 38.98, uncertainty=grid, stations=mute, radius_km=10)
    assert f["stations_recording"] == 0 and f["stations_within"] == {"radius_km": 10, "count": 0}
    assert any("no value here" in n for n in f["notes"])
    assert any("model alone" in n for n in f["notes"])
    assert "model alone" in describe(f) and "solo modello" in describe(f, language="it")
    # No PGV column.
    no_pgv = parse_grid(make_grid_xml().replace(b'name="PGV"', b'name="XXX"'))
    assert shaking_facts(no_pgv, 14.03, 38.98)["pgv_cm_s"] is None


def test_an_info_without_dated_runs() -> None:
    info = parse_info(json.loads(product("7073641", "info.json")))
    grid = parse_grid(make_grid_xml())
    blank = dataclasses.replace(info, history=())
    assert shaking_facts(grid, 14.0, 39.0, info=blank)["map"]["first_run"] is None


@pytest.mark.parametrize("event", ["7073641", "8863681", "1895389", "772691", "47606532"])
@pytest.mark.parametrize("language", ["en", "it"])
def test_describe_quotes_only_facts(event: str, language: Any) -> None:
    place = {"772691": "Mirandola", "47606532": "Ustica"}.get(event, "Amatrice")
    f = real(event, find_place(place)[0], radius_km=20)
    text = describe(f, language=language)
    assert check_text(text, f) == []
    assert (RULE_IT if language == "it" else RULE) in text
    assert place in text


def test_describe_in_words() -> None:
    f = real("7073641", radius_km=20)
    assert describe(f).startswith(
        "Amatrice, 1 km W Accumoli (RI) (M 6.0): estimated peak acceleration 0.486 g "
        "(68 % of the cases between 0.281 g and 0.840 g), intensity 8.5. "
        "The nearest station that recorded is 1.0 km away. "
        "INGV map version 1, automatic, not reviewed."
    )
    small = real("47606532", find_place("Palermo")[0])
    assert "0.0025 g" in describe(small)
    bare = shaking_facts(parse_grid(make_grid_xml(with_event=False)), 14.03, 38.98)
    bare["map"]["version"] = None
    assert describe(bare).startswith("38.9800, 14.0300, 47606532: estimated peak acceleration")
    with pytest.raises(ValueError, match="unknown language"):
        describe(f, language="fr")  # type: ignore[arg-type]


def test_history_ranks_one_point_across_earthquakes() -> None:
    h = history_facts(real(e) for e in ("1895389", "7073641", "8863681"))
    assert [e["event"]["id"] for e in h["events"]] == ["8863681", "7073641", "1895389"]
    assert [e["rank"] for e in h["events"]] == [2, 1, 3]
    assert [e["pga_g"] for e in h["events"]] == [0.4517, 0.4858, 0.0475]
    assert h["strongest"] == "7073641" and (h["count"], h["in_map"]) == (3, 3)
    assert h["place"]["name"] == "Amatrice" and h["rule"] == RULE
    assert h["events"][0]["nearest_station_km"] == 0.4
    assert h["events"][0]["map"] == {"version": "3", "status": "automatic"}


def test_history_without_a_map_has_no_rank_and_one_point_only() -> None:
    h = history_facts([real("7073641", BOLOGNA), real("772691", BOLOGNA)])
    assert [(e["event"]["id"], e["rank"]) for e in h["events"]] == [("7073641", None),
                                                                    ("772691", 1)]  # fmt: skip
    assert h["in_map"] == 1 and h["strongest"] == "772691"
    empty = history_facts([])
    assert empty["count"] == 0 and empty["strongest"] is None and empty["place"] is None
    with pytest.raises(ValueError, match="one point"):
        history_facts([real("7073641"), real("7073641", BOLOGNA)])


def _pair(scale: float = 0.5) -> tuple[ShakeGrid, ShakeGrid]:
    new = parse_grid(make_grid_xml())
    values = new.values.copy()
    column = new.fields["PGA"].index
    values[:, 2:, column] *= scale  # the two eastern columns
    old = dataclasses.replace(new, values=values, version="3")
    return old, new


def test_revision_says_what_entered_left_and_changed() -> None:
    old, new = _pair()
    # PGA (percent of g) = 10*row + col: (0,1)=1, (0,3)=3, (1,2)=12, (2,3)=23, outside.
    points = [
        ("same", 14.01, 39.0),
        ("small", 14.03, 39.0),
        ("enters", 14.02, 38.99),
        ("stays", 14.03, 38.98),
        ("outside", 15.0, 39.0),
    ]
    r = revision_facts(old, new, points, 0.1)
    assert (r["points"], r["compared"], r["not_in_both_maps"]) == (5, 4, 1)
    assert (r["unchanged"], r["changed"]) == (1, 3)
    assert (r["above_before"], r["above_after"]) == (1, 2)
    assert r["entered"] == ["enters"] and r["left"] == []
    assert r["largest_changes"] == [
        {"key": "small", "old_pga_g": 0.015, "new_pga_g": 0.03, "ratio": 2.0},
        {"key": "enters", "old_pga_g": 0.06, "new_pga_g": 0.12, "ratio": 2.0},
        {"key": "stays", "old_pga_g": 0.115, "new_pga_g": 0.23, "ratio": 2.0},
    ]
    assert r["old"]["version"] == "3" and r["new"]["version"] == "4"
    assert r["event"]["id"] == "47606532" and r["min_pga_g"] == 0.1
    assert r["notes"] == ["1 points are outside one of the two maps: they are not compared."]
    assert revision_facts(old, new, points, 0.1, limit=1)["largest_changes"][0]["key"] == "small"
    # The other way round, the point leaves.
    back = revision_facts(new, old, points, 0.1)
    assert back["left"] == ["enters"] and back["entered"] == []
    assert back["largest_changes"][0]["ratio"] == 0.5


def test_revision_edge_cases() -> None:
    old, new = _pair()
    same = revision_facts(new, new, [("a", 14.0, 39.0)], 0.1)
    assert same["changed"] == 0 and same["notes"] == ["The two grids state the same version."]
    assert revision_facts(old, new, [], 0.1)["points"] == 0
    # From zero the ratio has no value: the change is listed first, without one.
    zero = revision_facts(dataclasses.replace(old, values=old.values * 0), new,
                          [("a", 14.03, 38.98), ("b", 14.0, 39.0)], 0.1)  # fmt: skip
    assert zero["largest_changes"] == [
        {"key": "a", "old_pga_g": 0.0, "new_pga_g": 0.23, "ratio": None}
    ]
    other = dataclasses.replace(old, event=dataclasses.replace(old.event, id="1"))
    with pytest.raises(ValueError, match="two different events"):
        revision_facts(other, new, [], 0.1)
    with pytest.raises(ValueError, match="limit"):
        revision_facts(old, new, [], 0.1, limit=-1)


def test_stamp() -> None:
    assert stamp(None) is None
    assert stamp(datetime(2026, 1, 2, 3, 4, 5, 999, tzinfo=UTC)) == "2026-01-02T03:04:05+00:00"


START, END = datetime(2009, 1, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC)


async def test_facts_shaking_downloads_once_and_reads_from_the_store(tmp_path: Path) -> None:
    ingv = FakeIngv()
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path))
        assert facts.store.root == tmp_path
        f = await facts.shaking("7073641", AMATRICE.longitude, AMATRICE.latitude,
                                radius_km=20, place=AMATRICE)  # fmt: skip
        assert f == {"shakemap": True, **real("7073641", radius_km=20)}
        asked = len(ingv.seen)
        again = await facts.shaking("7073641", BOLOGNA.longitude, BOLOGNA.latitude)
        assert again["in_map"] is False
        assert len(ingv.seen) == asked + 1  # info.json only
        # Another Facts on the same store: nothing but info.json.
        other = Facts(client, store=ShakeMapStore(tmp_path))
        await other.shaking("7073641", AMATRICE.longitude, AMATRICE.latitude)
        assert len(ingv.seen) == asked + 2


async def test_facts_without_a_shakemap_says_so(tmp_path: Path) -> None:
    ingv = FakeIngv(without=("7073641",))
    async with ingv.client() as client:
        f = await Facts(client, store=ShakeMapStore(tmp_path)).shaking("7073641", 13.3, 42.6)
    assert f["shakemap"] is False and "pga_g" not in f
    assert "No map is not no shaking" in f["notes"][0] and f["rule"] == RULE


async def test_facts_keep_only_the_last_maps_parsed(tmp_path: Path) -> None:
    ingv = FakeIngv()
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path), keep=1)
        await facts.shaking("7073641", 13.3, 42.6)
        await facts.shaking("8863681", 13.3, 42.6)
        assert list(facts._parsed) == [("8863681", 3)]
        await facts.shaking("8863681", 13.3, 42.6)
        assert list(facts._parsed) == [("8863681", 3)]
        assert await facts._bundle("8863681", 99) is None  # a version not held


async def test_facts_events_in_a_window_and_around_a_point(tmp_path: Path) -> None:
    ingv = FakeIngv()
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path))
        everything = await facts.events(START, END, min_magnitude=5.0)
        assert [e["id"] for e in everything["events"]] == [
            "47606532", "8863681", "7073641", "772691", "1895389",
        ]  # fmt: skip
        assert everything["within_km"] is None and everything["events"][0]["epicentre_km"] is None
        near = await facts.events(START, END, min_magnitude=5.0, longitude=AMATRICE.longitude,
                                  latitude=AMATRICE.latitude, within_km=60)  # fmt: skip
        assert [(e["id"], e["epicentre_km"]) for e in near["events"]] == [
            ("8863681", 27.3), ("7073641", 9.4), ("1895389", 32.4),
        ]  # fmt: skip
        assert near["count"] == 3 and near["within_km"] == 60
        one = await facts.events(START, END, min_magnitude=5.0, limit=1)
        assert one["count"] == 1
        none = await facts.events(START, END, min_magnitude=7.0)
        assert none["events"] == [] and none["count"] == 0


async def test_facts_history_reads_the_strongest_around(tmp_path: Path) -> None:
    ingv = FakeIngv(without=("1895389",))
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path))
        h = await facts.history(
            AMATRICE.longitude, AMATRICE.latitude, start=START, end=END, min_magnitude=5.5,
            within_km=60, limit=3, radius_km=20, place=AMATRICE,
        )  # fmt: skip
    assert [(e["event"]["id"], e["rank"]) for e in h["events"]] == [("8863681", 2), ("7073641", 1)]
    assert h["without_shakemap"] == ["1895389"] and h["place"]["name"] == "Amatrice"
    assert h["window"] == {
        "start": "2009-01-01T00:00:00+00:00",
        "end": "2026-12-01T00:00:00+00:00",
        "min_magnitude": 5.5,
        "within_km": 60,
        "events_in_catalogue": 3,
        "limit": 3,
    }


async def test_facts_history_takes_the_strongest_first_and_may_find_none(tmp_path: Path) -> None:
    ingv = FakeIngv()
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path))
        h = await facts.history(13.3, 42.6, start=START, end=END, min_magnitude=5.5,
                                within_km=60, limit=1)  # fmt: skip
        assert [e["event"]["id"] for e in h["events"]] == ["8863681"]  # the Mw 6.5
        empty = await facts.history(9.0, 45.0, start=START, end=END, min_magnitude=5.5,
                                    within_km=10)  # fmt: skip
    assert empty["count"] == 0 and (empty["longitude"], empty["latitude"]) == (9.0, 45.0)
    assert empty["place"] is None and empty["without_shakemap"] == []


async def test_facts_revision_needs_two_versions_in_the_store(tmp_path: Path) -> None:
    ingv = FakeIngv()
    points = [("Ustica", 13.1929, 38.7099), ("Palermo", 13.3636, 38.1166)]
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path))
        for name, content in as_version("47606532", 4, 0.5).items():
            ingv.replaced[("47606532", name)] = content
        first = await facts.revision("47606532", points, 0.01)
        assert first["compared"] is None and first["versions_held"] == [4]
        assert "INGV serves only the current version" in first["notes"][0]
        ingv.replaced.clear()
        r = await facts.revision("47606532", points, 0.01)
    assert r["versions_held"] == [4, 5]
    assert (r["old"]["version"], r["new"]["version"]) == ("4", "5")
    assert r["entered"] == ["Ustica"] and r["left"] == []
    assert r["largest_changes"][0] == {
        "key": "Ustica", "old_pga_g": 0.0071, "new_pga_g": 0.0142, "ratio": 2.0,
    }  # fmt: skip


async def test_facts_stations_near_a_point(tmp_path: Path) -> None:
    ingv = FakeIngv(without=("1895389",))
    async with ingv.client() as client:
        facts = Facts(client, store=ShakeMapStore(tmp_path))
        near = await facts.stations_near("7073641", AMATRICE.longitude, AMATRICE.latitude, 20)
        none = await facts.stations_near("1895389", AMATRICE.longitude, AMATRICE.latitude, 20)
    assert near["count"] == 7 and near["shakemap"] is True and near["radius_km"] == 20
    assert near["stations"][0] == {
        "id": "IT.AMT",
        "name": "AMT",
        "distance_km": 1.0,
        "recorded_pga_g": 0.8678,
        "longitude": 13.286176,
        "latitude": 42.63246,
    }
    assert [s["distance_km"] for s in near["stations"]] == sorted(
        s["distance_km"] for s in near["stations"]
    )
    assert none["shakemap"] is False and none["stations"] == []
