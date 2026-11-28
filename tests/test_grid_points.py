"""`ShakeGrid.points` and `ShakeGrid.index_of` against Limen's backtest, on fixed inputs.

The two references below are the snippets of ``valuta`` in
``src/limen/cli/backtest_cosismico.py`` at Limen commit ``89e1932``, copied
here, not imported: the library's tests do not depend on Limen.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from conftest import make_grid_xml

from ingv_shakemap import ShakeGrid, parse_grid


def _limen_punti(
    griglia: ShakeGrid,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    nlat, nlon = griglia.nlat, griglia.nlon
    cols, rows = np.meshgrid(np.arange(nlon), np.arange(nlat))
    lons = np.asarray(griglia.lon_min + cols.ravel() * griglia.lon_step, dtype=np.float64)
    lats = np.asarray(griglia.lat_max - rows.ravel() * griglia.lat_step, dtype=np.float64)
    return lons, lats


def _limen_indici(
    griglia: ShakeGrid, f_lon: npt.NDArray[np.float64], f_lat: npt.NDArray[np.float64]
) -> tuple[npt.NDArray[np.bool_], npt.NDArray[np.int_]]:
    """``dentro`` and the flat indices of the points inside, before the land mask."""
    nlat, nlon = griglia.nlat, griglia.nlon
    c = np.rint((f_lon - griglia.lon_min) / griglia.lon_step)
    r = np.rint((griglia.lat_max - f_lat) / griglia.lat_step)
    dentro = (c >= 0) & (c < nlon) & (r >= 0) & (r < nlat)
    indici = (r[dentro] * nlon + c[dentro]).astype(int)
    return dentro, indici


def _positions(n: int, seed: int) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    rng = np.random.default_rng(seed)
    return rng.uniform(13.98, 14.07, n), rng.uniform(38.94, 39.02, n)


def test_points_parity_with_limen() -> None:
    for grid in (
        parse_grid(make_grid_xml(nlon=6, nlat=5)),
        parse_grid(make_grid_xml(nlon=7, nlat=3, step=0.0083, lon_min=12.31, lat_max=42.77)),
    ):
        lons, lats = grid.points()
        ref_lons, ref_lats = _limen_punti(grid)
        assert lons.shape == lats.shape == (grid.nlat, grid.nlon)
        assert np.array_equal(lons.ravel(), ref_lons)
        assert np.array_equal(lats.ravel(), ref_lats)


def test_points_are_laid_out_as_column_and_span_bbox() -> None:
    grid = parse_grid(make_grid_xml(nlon=6, nlat=5))
    lons, lats = grid.points()
    west, south, east, north = grid.bbox
    assert (lons[0, 0], lats[0, 0]) == (west, north)
    assert (lons[-1, -1], lats[-1, -1]) == (east, south)
    # Sampling the grid on its own points gives the column back.
    assert np.array_equal(grid.sample("PGA", lons, lats), grid.column("PGA"))
    rows, cols, inside = grid.index_of(lons, lats)
    assert inside.all()
    assert np.array_equal(rows * grid.nlon + cols, np.arange(30).reshape(5, 6))


def test_index_of_parity_with_limen() -> None:
    grid = parse_grid(make_grid_xml(nlon=6, nlat=5))
    lon, lat = _positions(500, seed=287)
    rows, cols, inside = grid.index_of(lon, lat)
    dentro, indici = _limen_indici(grid, lon, lat)
    assert 0 < inside.sum() < 500
    assert np.array_equal(inside, dentro)
    assert np.array_equal(rows[inside] * grid.nlon + cols[inside], indici)
    assert (rows[~inside] == -1).all() and (cols[~inside] == -1).all()


def test_index_of_parity_with_limen_on_ties() -> None:
    grid = parse_grid(make_grid_xml(step=0.5, lon_min=0.0, lat_max=10.0))
    lon = np.array([0.25, 0.75, 1.25, -0.25, -0.26, 1.75, 1.76])
    lat = np.array([10.0, 9.75, 9.25, 10.25, 10.0, 8.75, 9.0])
    rows, cols, inside = grid.index_of(lon, lat)
    dentro, indici = _limen_indici(grid, lon, lat)
    assert np.array_equal(inside, dentro)
    assert np.array_equal(rows[inside] * grid.nlon + cols[inside], indici)
    # Half to even: 0.5 steps -> 0, 1.5 -> 2, 2.5 -> 2, as round() in value_at.
    assert cols.tolist() == [0, 2, 2, 0, -1, -1, -1]
    assert rows.tolist() == [0, 0, 2, 0, -1, -1, -1]


def test_index_of_agrees_with_sample_and_value_at() -> None:
    grid = parse_grid(make_grid_xml(nlon=6, nlat=5))
    lon, lat = _positions(400, seed=0)
    rows, cols, inside = grid.index_of(lon, lat)
    sampled = grid.sample("PGA", lon, lat)
    assert np.array_equal(np.isnan(sampled), ~inside)
    assert np.array_equal(sampled[inside], grid.column("PGA")[rows[inside], cols[inside]])
    for x, y, r, c, ok in zip(lon, lat, rows, cols, inside, strict=True):
        at = grid._index(float(x), float(y))
        assert at == ((int(r), int(c)) if ok else None)


def test_index_of_broadcasts_and_leaves_out_what_is_not_finite() -> None:
    grid = parse_grid(make_grid_xml())
    rows, cols, inside = grid.index_of(np.array([[14.0, 14.03]]), 38.98)
    assert rows.tolist() == [[2, 2]] and cols.tolist() == [[0, 3]] and inside.all()
    rows, cols, inside = grid.index_of([np.nan, np.inf, 14.0, 1e300], [39.0, 39.0, np.nan, 39.0])
    assert not inside.any() and rows.tolist() == cols.tolist() == [-1, -1, -1, -1]
