"""The functions an assistant or a tool server calls, one per question."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import FakeIngv

import ingv_shakemap
from ingv_shakemap import (
    ANSWER_RULES,
    Facts,
    IngvError,
    ShakeMapStore,
    check_facts,
    parse_time,
    place_facts,
)
from ingv_shakemap.facts import PLACES_SOURCE, RULE


def facts(tmp_path: Path, without: tuple[str, ...] = ()) -> Facts:
    return Facts(FakeIngv(without=without).client(), store=ShakeMapStore(tmp_path))


def test_the_rules_for_an_answer() -> None:
    assert ingv_shakemap.ANSWER_RULES is ANSWER_RULES
    assert RULE in ANSWER_RULES and "percent of g" in ANSWER_RULES
    assert "never\n  zero shaking" in ANSWER_RULES and "68 % of the" in ANSWER_RULES
    assert "`check_facts`" in ANSWER_RULES and "tool" not in ANSWER_RULES


def test_parse_time() -> None:
    assert parse_time("2009-01-01") == datetime(2009, 1, 1, tzinfo=UTC)
    assert parse_time("2026-12-01T00:00:00Z") == datetime(2026, 12, 1, tzinfo=UTC)
    plus_one = parse_time("2016-08-24T03:36:32+01:00")
    assert plus_one.utcoffset() == timedelta(hours=1)
    assert parse_time(datetime(2016, 8, 24)) == datetime(2016, 8, 24, tzinfo=UTC)
    aware = datetime(2016, 8, 24, tzinfo=timezone(timedelta(hours=2)))
    assert parse_time(aware) is aware
    with pytest.raises(ValueError, match="ISO 8601"):
        parse_time("yesterday")


def test_place_facts() -> None:
    found = place_facts("Amatrice")
    assert found["places"][0]["istat"] == "057002"
    assert found["source"] == PLACES_SOURCE and "GeoNames" in found["source"]
    assert found["notes"] and place_facts("Zzzz no such town")["places"] == []
    assert len(place_facts("San", limit=3)["places"]) == 3


async def test_every_question_answers_with_facts(tmp_path: Path) -> None:
    f = facts(tmp_path)
    amatrice = place_facts("Amatrice")["places"][0]
    lon, lat = amatrice["longitude"], amatrice["latitude"]

    near = await f.events("2009-01-01", "2026-12-01T00:00:00Z", min_magnitude=5.5,
                          longitude=lon, latitude=lat, within_km=60, limit=50)  # fmt: skip
    assert [e["id"] for e in near["events"]] == ["8863681", "7073641", "1895389"]

    s = await f.shaking("7073641", lon, lat, radius_km=20)
    assert s["pga_g"] == 0.4858 and s["rule"] == RULE and s["map"]["status"] == "automatic"
    assert s["nearest_station"]["recorded_pga_g"] == 0.8678

    h = await f.history(lon, lat, start="2009-01-01", end="2026-12-01", min_magnitude=5.5,
                        within_km=60, limit=3)  # fmt: skip
    assert h["strongest"] == "7073641" and h["count"] == 3

    r = await f.revision("7073641", [("Amatrice", lon, lat)], 0.1)
    assert r["compared"] is None and r["versions_held"] == [1]

    wrong = f"Amatrice felt {s['pga_g'] * 100:.1f} g"  # percent of g, written as g
    c = check_facts(wrong, s)
    assert c["faithful"] is False and c["misquotes"][0]["fault"] == "unit"
    assert check_facts("Amatrice felt 0.486 g.", s, question="") == {
        "misquotes": [],
        "faithful": True,
    }


async def test_what_the_library_refuses(tmp_path: Path) -> None:
    f = facts(tmp_path)
    with pytest.raises(ValueError, match="ISO 8601"):
        await f.events("yesterday", "2026-12-01", min_magnitude=5)
    with pytest.raises(IngvError, match="end must come after start"):
        await f.events("2026-12-01", "2009-01-01", min_magnitude=5)


async def test_no_shakemap_is_an_answer_not_an_error(tmp_path: Path) -> None:
    s = await facts(tmp_path, without=("7073641",)).shaking("7073641", 13.3, 42.6)
    assert s["shakemap"] is False
