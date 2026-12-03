from __future__ import annotations

import json
import math

import pytest
from conftest import make_grid_xml, product

from ingv_shakemap import (
    Station,
    Trust,
    distance_km,
    find_place,
    nearest_stations,
    parse_grid,
    parse_stations,
    trust_at,
)
from ingv_shakemap.trust import recording


def _station(code: str, lon: float, lat: float, pga: float | None) -> Station:
    return Station(code, "IT", code, code, None, "seismic", lon, lat, pga, None, None, None,
                   None, None)  # fmt: skip


def test_distance_is_the_great_circle() -> None:
    assert distance_km(13.0, 42.0, 13.0, 42.0) == 0
    # One degree of latitude is 111.2 km; Rome to Milan is about 477 km.
    assert distance_km(13.0, 42.0, 13.0, 43.0) == pytest.approx(111.2, abs=0.1)
    assert distance_km(12.4964, 41.9028, 9.19, 45.4642) == pytest.approx(477, abs=2)


def test_only_stations_that_recorded_count() -> None:
    stations = [
        _station("FAR", 14.2, 39.0, 0.1),
        _station("MUTE", 14.0, 39.0, None),
        _station("NEAR", 14.01, 39.0, 0.2),
    ]
    assert [s.id for s in recording(stations)] == ["FAR", "NEAR"]
    found = nearest_stations(stations, 14.0, 39.0)
    assert [s.id for _, s in found] == ["NEAR", "FAR"]
    assert found[0][0] == pytest.approx(0.86, abs=0.01)


def test_trust_puts_value_range_and_stations_together() -> None:
    grid = parse_grid(make_grid_xml())
    sigma = parse_grid(
        make_grid_xml(pga_units="ln(g)")
        .replace(b'name="PGA"', b'name="STDPGA"')
        .replace(b'name="MMI"', b'name="STDMMI"')
    )
    stations = [_station("A", 14.03, 38.98, 0.3), _station("B", 14.5, 39.0, 0.01)]
    # Row 2, column 3: PGA 23 %g, STDPGA 23 (the same test grid), MMI 4.
    t = trust_at(grid, 14.03, 38.98, uncertainty=sigma, stations=stations, radius_km=5)
    assert isinstance(t, Trust)
    assert t.pga_g == pytest.approx(0.23) and t.mmi == 4 and t.sigma_mmi == 4
    assert t.sigma_ln_pga == 23 and t.factor == pytest.approx(math.exp(23))
    assert t.pga_low_g == pytest.approx(0.23 / math.exp(23))
    assert t.nearest_station is stations[0] and t.nearest_station_km == 0
    assert (t.radius_km, t.stations_within) == (5, 1)
    assert (t.map_version, t.map_status) == ("4", "automatic")


def test_what_is_not_given_is_none_never_a_guess() -> None:
    grid = parse_grid(make_grid_xml())
    t = trust_at(grid, 14.0, 39.0)
    assert t is not None
    assert t.sigma_ln_pga is None and t.pga_low_g is None and t.pga_high_g is None
    assert t.factor is None and t.sigma_mmi is None
    assert t.nearest_station is None and t.nearest_station_km is None
    assert t.stations_within is None
    # Stations but no radius: the nearest is known, the count is not asked.
    t = trust_at(grid, 14.0, 39.0, stations=[_station("A", 14.0, 39.0, 0.1)])
    assert t is not None and t.nearest_station_km == 0 and t.stations_within is None
    # Stations that recorded nothing: no nearest, and none within any radius.
    t = trust_at(grid, 14.0, 39.0, stations=[_station("A", 14.0, 39.0, None)], radius_km=10)
    assert t is not None and t.nearest_station is None and t.stations_within == 0
    # An uncertainty grid without the column.
    t = trust_at(grid, 14.0, 39.0, uncertainty=grid)
    assert t is not None and t.sigma_ln_pga is None


def test_outside_the_grid_there_is_no_trust() -> None:
    assert trust_at(parse_grid(make_grid_xml()), 20.0, 39.0) is None


def test_amatrice_on_24_august_2016_as_ingv_published_it() -> None:
    grid = parse_grid(product("7073641", "grid.xml"))
    sigma = parse_grid(product("7073641", "uncertainty.xml"))
    stations = parse_stations(json.loads(product("7073641", "stationlist.json")))
    amatrice = find_place("Amatrice")[0]
    t = trust_at(
        grid, amatrice.longitude, amatrice.latitude, uncertainty=sigma, stations=stations,
        radius_km=20,
    )  # fmt: skip
    assert t is not None
    assert t.pga_g == pytest.approx(0.4858)
    # STDPGA is in ln(g): the range is a factor, not a difference.
    assert t.sigma_ln_pga == pytest.approx(0.5472)
    assert t.pga_low_g == pytest.approx(0.2811, abs=1e-4)
    assert t.pga_high_g == pytest.approx(0.8397, abs=1e-4)
    assert t.pga_low_g is not None and t.pga_low_g > 0
    assert t.nearest_station is not None and t.nearest_station.id == "IT.AMT"
    assert t.nearest_station_km == pytest.approx(1.0, abs=0.05)
    # The station recorded more than the map says a kilometre away.
    assert t.nearest_station.pga_g == pytest.approx(0.8678, abs=1e-4)
    assert t.stations_within == 7


def test_trust_on_the_shared_scale() -> None:
    grid = parse_grid(make_grid_xml())
    no_sigma = trust_at(grid, 14.03, 38.98)
    assert no_sigma is not None and not no_sigma.reliability.measured
    sigma = parse_grid(make_grid_xml(pga_units="ln(g)").replace(b'name="PGA"', b'name="STDPGA"'))
    t = trust_at(grid, 14.03, 38.98, uncertainty=sigma, stations=[_station("A", 14.03, 38.98, 0.3)])
    assert t is not None
    r = t.reliability
    assert r.measured and r.score == pytest.approx(math.exp(-23))
    assert any("68% range" in reason for reason in r.reasons)
    assert any("station" in reason for reason in r.reasons)
