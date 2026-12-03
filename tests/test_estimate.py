from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest
from conftest import make_grid_xml

from ingv_shakemap import (
    Event,
    PgaValue,
    bindi_2011_pga,
    estimate_pga,
    estimate_points,
    parse_grid,
    sample_pga,
)
from ingv_shakemap.estimate import MODEL

_EVENT = Event("1", datetime(2026, 10, 23, tzinfo=UTC), 6.0, "Mw", 13.0, 42.0, 10.0, None)


def test_bindi_2011_by_hand() -> None:
    # M 6, 10 km, rock, no mechanism:
    # FM = 3.672 - 0.262 * -0.75 - 0.0707 * 0.5625 = 3.82874
    # R = sqrt(100 + 10.322^2) = 14.3714
    # FD = (-1.94 + 0.413) * log10(14.3714) - 0.000134 * 13.3714 = -1.76934
    # 10^2.05940 = 114.67 cm/s2 = 0.11693 g
    median, sigma = bindi_2011_pga(6.0, 10.0)
    assert median == pytest.approx(0.11693, rel=1e-3)
    assert sigma == pytest.approx(0.337 * math.log(10))


def test_site_and_mechanism_terms_are_powers_of_ten() -> None:
    rock, _ = bindi_2011_pga(5.0, 20.0)
    soft, _ = bindi_2011_pga(5.0, 20.0, site_class="C")
    reverse, _ = bindi_2011_pga(5.0, 20.0, mechanism="reverse")
    assert soft / rock == pytest.approx(10**0.240)
    assert reverse / rock == pytest.approx(10**0.105)


def test_shaking_falls_with_distance_and_saturates_above_the_hinge() -> None:
    near, _ = bindi_2011_pga(5.5, 5.0)
    far, _ = bindi_2011_pga(5.5, 50.0)
    assert near > far > 0
    # Above Mw 6.75 the magnitude term is flat; only the distance term grows.
    assert bindi_2011_pga(7.2, 0.0)[0] > bindi_2011_pga(6.75, 0.0)[0]


@pytest.mark.parametrize(
    ("magnitude", "km", "kw"),
    [(0, 1, {}), (5, -1, {}), (math.nan, 1, {}), (5, 1, {"site_class": "Z"}),
     (5, 1, {"mechanism": "oblique"})],
)  # fmt: skip
def test_bad_inputs_are_refused(magnitude: float, km: float, kw: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        bindi_2011_pga(magnitude, km, **kw)  # type: ignore[arg-type]


def test_an_estimate_says_it_is_one() -> None:
    e = estimate_pga(_EVENT, 13.0, 42.0)
    assert e.value.estimated and e.value.model == MODEL
    assert e.value.map_status is None and e.value.map_version is None
    assert e.distance_km == 0 and e.in_range and e.site_class == "A"
    assert e.value.pga_low_g is not None and e.value.pga_low_g < e.value.pga_g
    rel = e.value.reliability
    assert rel.measured and rel.score == pytest.approx(math.exp(-0.337 * math.log(10)))
    assert "no map" in rel.reasons[0]


def test_out_of_the_data_is_flagged_not_hidden() -> None:
    small = Event("2", _EVENT.time, 3.0, "ML", 13.0, 42.0, 5.0, None)
    assert not estimate_pga(small, 13.0, 42.0).in_range
    assert not estimate_pga(_EVENT, 13.0, 45.0).in_range  # 333 km


def test_estimate_points_keeps_keys_and_order() -> None:
    out = estimate_points(_EVENT, [("b", 13.1, 42.0), ("a", 13.0, 42.0)])
    assert [k for k, _ in out] == ["b", "a"]
    assert out[1][1].value.pga_g > out[0][1].value.pga_g


def test_sample_pga_carries_status_version_and_sigma() -> None:
    grid = parse_grid(make_grid_xml())
    sigma = parse_grid(make_grid_xml(pga_units="ln(g)").replace(b'name="PGA"', b'name="STDPGA"'))
    out = sample_pga(grid, [("in", 14.03, 38.98), ("out", 0.0, 0.0)], uncertainty=sigma)
    key, value = out[0]
    assert key == "in" and isinstance(value, PgaValue)
    assert value.pga_g == pytest.approx(0.23) and value.sigma_ln_pga == 23
    assert not value.estimated and value.model is None
    assert value.map_status == grid.map_status and value.map_version == grid.version
    assert out[1] == ("out", None)


def test_sample_pga_without_uncertainty_is_not_measured() -> None:
    grid = parse_grid(make_grid_xml())
    assert sample_pga(grid, []) == []
    [(_, value)] = sample_pga(grid, [("in", 14.03, 38.98)])
    assert value is not None and value.sigma_ln_pga is None
    assert value.pga_low_g is None and value.pga_high_g is None
    assert not value.reliability.measured
