"""Crop the products of a ShakeMap to a window, for the benchmark and the tests.

    uv run python tools/crop_shakemap.py FOLDER EVENT_ID WEST SOUTH EAST NORTH

``FOLDER`` holds ``<id>-grid.xml``, ``<id>-uncertainty.xml``,
``<id>-stationlist.json`` and ``<id>-info.json`` as INGV serves them. A whole
grid is 5 to 18 MB; a window of it is a few hundred kB. Written to
``benchmarks/maps/<id>/``, gzipped.

The rows kept are copied as INGV wrote them, character by character: only
the columns named in ``KEEP`` stay, and the header is rewritten for the
window. No value is parsed and printed again.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path
from typing import Any

OUT = Path(__file__).parent.parent / "benchmarks" / "maps"
KEEP = {
    "grid.xml": ("LON", "LAT", "MMI", "PGA", "PGV"),
    "uncertainty.xml": ("LON", "LAT", "STDMMI", "STDPGA", "STDPGV"),
}
_FIELD = re.compile(r'<grid_field index="(\d+)" name="(\w+)" units="([^"]*)"\s*/>')
_SPEC = re.compile(r"<grid_specification [^>]*/>")


def _gz(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0: the same input gives the same bytes.
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
        f.write(content)


def crop_grid(xml: str, name: str, box: tuple[float, float, float, float]) -> str:
    west, south, east, north = box
    head, _, rest = xml.partition("<grid_data>")
    data, _, tail = rest.partition("</grid_data>")
    fields = {m.group(2): (int(m.group(1)) - 1, m.group(3)) for m in _FIELD.finditer(head)}
    keep = [n for n in KEEP[name] if n in fields]
    i_lon, i_lat = fields["LON"][0], fields["LAT"][0]
    rows, lons, lats = [], [], []
    for line in data.strip().splitlines():
        cells = line.split()
        lon, lat = float(cells[i_lon]), float(cells[i_lat])
        if west <= lon <= east and south <= lat <= north:
            rows.append(" ".join(cells[fields[n][0]] for n in keep))
            lons.append(lon)
            lats.append(lat)
    nlon = len(set(lons))
    nlat = len(set(lats))
    if nlon * nlat != len(rows):
        raise SystemExit(f"{name}: the window is not a rectangle of the grid")
    spec = (
        f'<grid_specification lon_min="{min(lons)}" lat_min="{min(lats)}" '
        f'lon_max="{max(lons)}" lat_max="{max(lats)}" nlon="{nlon}" nlat="{nlat}" />'
    )
    head = _SPEC.sub(spec, head)
    head = _FIELD.sub("", head).rstrip() + "\n"
    for i, n in enumerate(keep, start=1):
        head += f'<grid_field index="{i}" name="{n}" units="{fields[n][1]}" />\n'
    return head + "<grid_data>\n" + "\n".join(rows) + "\n</grid_data>" + tail


def crop_stations(
    payload: dict[str, Any], box: tuple[float, float, float, float]
) -> dict[str, Any]:
    west, south, east, north = box
    kept = []
    for feature in payload["features"]:
        lon, lat = feature["geometry"]["coordinates"][:2]
        if west <= lon <= east and south <= lat <= north:
            props = {k: v for k, v in feature["properties"].items() if k != "channels"}
            kept.append({**feature, "properties": props})
    return {**payload, "features": kept}


def main(argv: list[str]) -> int:
    folder, event = Path(argv[1]), argv[2]
    box = (float(argv[3]), float(argv[4]), float(argv[5]), float(argv[6]))
    out = OUT / event
    for name in KEEP:
        xml = (folder / f"{event}-{name}").read_text(encoding="utf-8")
        _gz(out / f"{name}.gz", crop_grid(xml, name, box).encode("utf-8"))
    stations = json.loads((folder / f"{event}-stationlist.json").read_text(encoding="utf-8"))
    cropped = crop_stations(stations, box)
    _gz(out / "stationlist.json.gz", json.dumps(cropped, separators=(",", ":")).encode("utf-8"))
    (out / "info.json").write_bytes((folder / f"{event}-info.json").read_bytes())
    sizes = {p.name: p.stat().st_size for p in sorted(out.iterdir())}
    print(event, len(cropped["features"]), "stations", sizes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
