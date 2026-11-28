"""`shaken_points` against Limen's `celle_scosse`, on fixed inputs.

The reference below is Limen's code, frozen from
``src/limen/integrations/ingv/shakemap_grid.py`` at Limen commit ``89e1932``
(the file last changed in ``c5e3519``). It is copied here, not imported: the
library's tests do not depend on Limen.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pytest
from conftest import make_grid_xml

from ingv_shakemap import GridError, ShakeGrid, parse_grid, shaken_points


def _limen_celle_scosse[K](
    griglia: ShakeGrid,
    celle: Sequence[tuple[K, float, float]],
    pga_min_g: float,
) -> list[tuple[K, float]]:
    if not celle:
        return []
    lons = np.fromiter((c[1] for c in celle), dtype=float, count=len(celle))
    lats = np.fromiter((c[2] for c in celle), dtype=float, count=len(celle))
    pga = griglia.sample_g("PGA", lons, lats)
    scosse = np.flatnonzero(pga >= pga_min_g)
    return [(celle[int(i)][0], float(pga[i])) for i in scosse]


def _points(n: int, seed: int) -> list[tuple[str, float, float]]:
    """Points in and around the 6 x 5 grid, about a third of them outside."""
    rng = np.random.default_rng(seed)
    lons = rng.uniform(13.98, 14.07, n)
    lats = rng.uniform(38.94, 39.02, n)
    return [
        (f"c{i}", float(lon), float(lat))
        for i, (lon, lat) in enumerate(zip(lons, lats, strict=True))
    ]


@pytest.mark.parametrize("pga_units", ["%g", "pctg", "g"])
@pytest.mark.parametrize("min_pga_g", [0.0, 0.05, 0.11, 0.23, 0.45, 50.0])
def test_parity_with_limen_on_fixed_points(pga_units: str, min_pga_g: float) -> None:
    grid = parse_grid(make_grid_xml(nlon=6, nlat=5, pga_units=pga_units))
    points = _points(500, seed=284)
    got = shaken_points(grid, points, min_pga_g)
    assert got == _limen_celle_scosse(grid, points, min_pga_g)


def test_parity_is_not_vacuous() -> None:
    grid = parse_grid(make_grid_xml(nlon=6, nlat=5))
    points = _points(500, seed=284)
    assert 0 < len(shaken_points(grid, points, 0.23)) < len(shaken_points(grid, points, 0.0)) < 500


def test_parity_with_limen_on_ties_and_no_points() -> None:
    grid = parse_grid(make_grid_xml(step=0.5, lon_min=0.0, lat_max=10.0))
    points = [(i, x, 10.0) for i, x in enumerate((0.25, 0.75, 1.25, -0.25, -0.26))]
    assert shaken_points(grid, points, 0.0) == _limen_celle_scosse(grid, points, 0.0)
    assert shaken_points(grid, [], 0.1) == _limen_celle_scosse(grid, [], 0.1) == []


def test_keeps_points_at_or_above_the_threshold_in_input_order() -> None:
    grid = parse_grid(make_grid_xml())
    # PGA = 10*row + col percent of g: 0.23 g, 0.11 g, 0.0 g, and one outside.
    points = [("a", 14.03, 38.98), ("b", 14.01, 38.99), ("c", 14.0, 39.0), ("out", 15.0, 39.0)]
    got = shaken_points(grid, points, 0.11)
    assert [k for k, _ in got] == ["a", "b"]
    assert [v for _, v in got] == pytest.approx([0.23, 0.11])
    assert [k for k, _ in shaken_points(grid, points, 0.0)] == ["a", "b", "c"]
    assert shaken_points(grid, points, 0.5) == []


def test_bilinear_reads_between_grid_points() -> None:
    grid = parse_grid(make_grid_xml())
    points = [("mid", 14.005, 38.995)]
    ((key, pga),) = shaken_points(grid, points, 0.0, method="bilinear")
    assert key == "mid" and pga == pytest.approx(0.055)
    assert shaken_points(grid, points, 0.0) != shaken_points(grid, points, 0.0, method="bilinear")


def test_a_grid_without_pga_in_g_is_refused() -> None:
    points = [("a", 14.0, 39.0)]
    bad_units = parse_grid(make_grid_xml(pga_units="m/s2"))
    no_pga = parse_grid(make_grid_xml().replace(b'name="PGA"', b'name="XGA"'))
    with pytest.raises(GridError, match="percent of g"):
        shaken_points(bad_units, points, 0.1)
    with pytest.raises(GridError, match="no 'PGA' column"):
        shaken_points(no_pga, points, 0.1)
    with pytest.raises(GridError, match="percent of g"):
        bad_units.require_g()
    with pytest.raises(GridError, match="no 'PGA' column"):
        no_pga.require_g("PGA")
    with pytest.raises(GridError, match="percent of g"):
        parse_grid(make_grid_xml()).require_g("PGV")
    parse_grid(make_grid_xml()).require_g()
    parse_grid(make_grid_xml(pga_units="g")).require_g("PGA")
