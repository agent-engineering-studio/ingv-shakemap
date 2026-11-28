"""The benchmark's data and readers: known earthquakes, read by the library and read wrong.

A ShakeMap states the shaking everywhere; a station states it where it is.
The benchmark reads the map at every station that recorded and compares the
two. It answers two questions:

* does the library read the file right? A reader that takes percent of g for
  g, or the rows from the south, is off by a factor the stations show at once;
* how far is the map from a record, at the record's own place? Not zero: the
  map is a smooth surface through scattered records, and a grid point is not
  the station.
"""

from __future__ import annotations

import gzip
import json
import math
import statistics
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ingv_shakemap import ShakeGrid, ShakeMapInfo, Station, parse_grid, parse_info, parse_stations
from ingv_shakemap.trust import recording

HERE = Path(__file__).parent
MAPS = HERE / "maps"
CASES = HERE / "cases.toml"
RESULTS = HERE / "results.json"

#: A reader: the PGA in g the map gives at many positions.
Reader = Callable[[ShakeGrid, list[float], list[float]], Any]


@dataclass(frozen=True)
class Quake:
    """One earthquake of the benchmark, with the products of its map."""

    id: str
    name: str
    window: tuple[float, float, float, float]
    places: tuple[str, ...]
    grid: ShakeGrid
    uncertainty: ShakeGrid
    stations: list[Station]
    info: ShakeMapInfo


def _gz(path: Path) -> bytes:
    return gzip.decompress(path.read_bytes())


def load(path: Path = CASES) -> list[Quake]:
    """The earthquakes of ``cases.toml``, with their maps parsed."""
    found = []
    for case in tomllib.loads(path.read_text(encoding="utf-8"))["event"]:
        folder = MAPS / case["id"]
        w, s, e, n = case["window"]
        found.append(
            Quake(
                id=case["id"],
                name=case["name"],
                window=(w, s, e, n),
                places=tuple(case["places"]),
                grid=parse_grid(_gz(folder / "grid.xml.gz")),
                uncertainty=parse_grid(_gz(folder / "uncertainty.xml.gz")),
                stations=parse_stations(json.loads(_gz(folder / "stationlist.json.gz"))),
                info=parse_info(json.loads((folder / "info.json").read_text(encoding="utf-8"))),
            )
        )
    return found


def nearest(grid: ShakeGrid, lons: list[float], lats: list[float]) -> Any:
    """The library: the nearest grid point, in g."""
    return grid.sample_g("PGA", lons, lats)


def bilinear(grid: ShakeGrid, lons: list[float], lats: list[float]) -> Any:
    """The library: interpolated between the four grid points around, in g."""
    return grid.sample_g("PGA", lons, lats, method="bilinear")


def percent_as_g(grid: ShakeGrid, lons: list[float], lats: list[float]) -> Any:
    """Wrong on purpose: the column as written, taken for g. It is percent of g."""
    return grid.sample("PGA", lons, lats)


def rows_from_south(grid: ShakeGrid, lons: list[float], lats: list[float]) -> Any:
    """Wrong on purpose: the rows taken south to north. They are north to south."""
    rows, cols, inside = grid.index_of(lons, lats)
    flipped = grid.column("PGA")[::-1] / 100.0
    out = np.full(len(lons), np.nan)
    out[inside] = flipped[rows[inside], cols[inside]]
    return out


READERS: dict[str, Reader] = {
    "nearest": nearest,
    "bilinear": bilinear,
    "percent as g": percent_as_g,
    "rows from south": rows_from_south,
}

#: The readers the library offers: these must pass. The others must fail.
RIGHT = ("nearest", "bilinear")


def against_stations(quake: Quake, reader: Reader) -> dict[str, Any]:
    """The map read by ``reader`` at every recording station, against the record."""
    stations = recording(quake.stations)
    lons = [s.longitude for s in stations]
    lats = [s.latitude for s in stations]
    read = reader(quake.grid, lons, lats)
    sigma = quake.uncertainty.sample("STDPGA", lons, lats)
    logs, within = [], 0
    for station, value, s in zip(stations, read, sigma, strict=True):
        assert station.pga_g is not None
        if math.isnan(value) or value <= 0 or station.pga_g <= 0:
            continue
        ratio = math.log(float(value) / station.pga_g)
        logs.append(ratio)
        within += bool(not math.isnan(s) and abs(ratio) <= s)
    n = len(logs)
    return {
        "stations": n,
        # The typical distance from the record, as a factor: 1.2 is 20 % off.
        "median_factor": round(math.exp(statistics.median(abs(x) for x in logs)), 2),
        # Above 1 the map reads higher than the records, below 1 lower.
        "median_ratio": round(math.exp(statistics.median(logs)), 2),
        "within_factor_2": round(sum(abs(x) <= math.log(2) for x in logs) / n, 2),
        "within_stated_range": round(within / n, 2),
    }


__all__ = [
    "CASES",
    "READERS",
    "RESULTS",
    "RIGHT",
    "Quake",
    "against_stations",
    "bilinear",
    "load",
    "nearest",
    "percent_as_g",
    "rows_from_south",
]
