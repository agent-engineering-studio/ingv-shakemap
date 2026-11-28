from __future__ import annotations


def make_grid_xml(
    *,
    nlon: int = 4,
    nlat: int = 3,
    lon_min: float = 14.0,
    lat_max: float = 39.0,
    step: float = 0.01,
    pga_units: str = "%g",
    order: str = "north-west",
    rows_override: int | None = None,
    with_event: bool = True,
) -> bytes:
    """A small ShakeMap grid: PGA = 10*row + col (in pga_units), MMI = row + 2, PGV = col."""
    lat_min = lat_max - (nlat - 1) * step
    lon_max = lon_min + (nlon - 1) * step
    lines = []
    lats = range(nlat) if order != "south-first" else reversed(range(nlat))
    for r in lats:
        for c in range(nlon):
            lines.append(
                f"{lon_min + c * step:.4f} {lat_max - r * step:.4f} {r + 2} {10 * r + c} {c}"
            )
    if rows_override is not None:
        lines = lines[:rows_override]
    event = (
        '<event event_id="47606532" magnitude="5.5" depth="8.8" lat="38.7938" lon="14.1717" '
        'event_timestamp="2026-10-23T10:19:15" event_description="Tirreno Meridionale [Mare]" />'
        if with_event
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<shakemap_grid xmlns="http://earthquake.usgs.gov/eqcenter/shakemap" '
        'event_id="47606532" shakemap_version="4" process_timestamp="2026-10-25T02:06:34" '
        'map_status="automatic">'
        f"{event}"
        f'<grid_specification lon_min="{lon_min}" lat_min="{lat_min}" lon_max="{lon_max}" '
        f'lat_max="{lat_max}" nlon="{nlon}" nlat="{nlat}"/>'
        '<grid_field index="1" name="LON" units="dd" />'
        '<grid_field index="2" name="LAT" units="dd" />'
        '<grid_field index="3" name="MMI" units="intensity" />'
        f'<grid_field index="4" name="PGA" units="{pga_units}" />'
        '<grid_field index="5" name="PGV" units="cm/s" />'
        "<grid_data>\n" + "\n".join(lines) + "\n</grid_data></shakemap_grid>"
    ).encode()


# --- The real maps of the benchmark (benchmarks/maps), for the tests that
# --- read the library on what INGV published.

import gzip  # noqa: E402
import json  # noqa: E402
from functools import cache  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import httpx  # noqa: E402

from ingv_shakemap import IngvClient  # noqa: E402

MAPS = Path(__file__).parent.parent / "benchmarks" / "maps"

#: The earthquakes of the benchmark, as the FDSN service would list them.
QUAKES = {
    "1895389": ("2009-04-06T01:32:40", 6.1, 13.38, 42.342, 8.3, "2 km SW L'Aquila (AQ)"),
    "772691": ("2012-05-20T02:03:50", 5.8, 11.2635, 44.8955, 9.5, "7 km NW Finale Emilia (MO)"),
    "7073641": ("2016-08-24T01:36:32", 6.0, 13.2335, 42.6983, 8.1, "1 km W Accumoli (RI)"),
    "8863681": ("2016-10-30T06:40:17", 6.5, 13.1092, 42.8303, 10.0, "4 km NE Norcia (PG)"),
    "47606532": ("2026-10-23T10:19:15", 5.5, 14.1717, 38.7938, 8.8, "Tirreno Meridionale [Mare]"),
}


@cache
def product(event_id: str, name: str) -> bytes:
    """One product of a benchmark map, as INGV would serve it (not gzipped)."""
    folder = MAPS / event_id
    if name == "info.json":
        return (folder / name).read_bytes()
    return gzip.decompress((folder / f"{name}.gz").read_bytes())


def catalogue(ids: tuple[str, ...] = tuple(QUAKES)) -> dict[str, Any]:
    features: list[dict[str, Any]] = []
    for event_id in ids:
        time, mag, lon, lat, depth, place = QUAKES[event_id]
        features.append(
            {
                "properties": {
                    "eventId": int(event_id),
                    "time": time,
                    "mag": mag,
                    "magType": "Mw",
                    "place": place,
                },
                "geometry": {"coordinates": [lon, lat, depth]},
            }
        )
    features.sort(key=lambda f: f["properties"]["time"], reverse=True)
    return {"type": "FeatureCollection", "features": features}


class FakeIngv:
    """INGV for the tests: the catalogue and the products of the benchmark maps."""

    def __init__(self, *, without: tuple[str, ...] = ()) -> None:
        self.seen: list[str] = []
        #: Event ids whose ShakeMap answers 404.
        self.without = set(without)
        #: ``{(event id, name): bytes}`` served instead of the benchmark's.
        self.replaced: dict[tuple[str, str], bytes] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.seen.append(url)
        if "fdsnws" in url:
            params = request.url.params
            box = [float(params[k]) for k in ("minlongitude", "minlatitude", "maxlongitude")]
            north = float(params["maxlatitude"])
            low = float(params.get("minmagnitude", "0"))
            found = catalogue()
            found["features"] = [
                f
                for f in found["features"]
                if box[0] <= f["geometry"]["coordinates"][0] <= box[2]
                and box[1] <= f["geometry"]["coordinates"][1] <= north
                and f["properties"]["mag"] >= low
                and params["starttime"] <= f["properties"]["time"] < params["endtime"]
            ]
            if not found["features"]:
                return httpx.Response(204)
            return httpx.Response(200, json=found)
        parts = url.split("/")
        event_id, name = parts[-4], parts[-1]
        if event_id in self.without or event_id not in QUAKES:
            return httpx.Response(404)
        if (event_id, name) in self.replaced:
            return httpx.Response(200, content=self.replaced[(event_id, name)])
        return httpx.Response(200, content=product(event_id, name))

    def client(self) -> IngvClient:
        return IngvClient(httpx.AsyncClient(transport=httpx.MockTransport(self)))


def as_version(event_id: str, version: int, scale: float = 1.0) -> dict[str, bytes]:
    """The products of a benchmark map, restated as another version, PGA times ``scale``."""
    info = json.loads(product(event_id, "info.json"))
    info["processing"]["shakemap_versions"]["map_version"] = version
    grid = product(event_id, "grid.xml").decode()
    head, _, rest = grid.partition("<grid_data>\n")
    data, _, tail = rest.partition("\n</grid_data>")
    import re

    head = re.sub(r'shakemap_version="\d+"', f'shakemap_version="{version}"', head)
    rows = []
    for line in data.splitlines():
        cells = line.split()
        cells[3] = repr(float(cells[3]) * scale)
        rows.append(" ".join(cells))
    grid = head + "<grid_data>\n" + "\n".join(rows) + "\n</grid_data>" + tail
    return {"info.json": json.dumps(info).encode(), "grid.xml": grid.encode()}
