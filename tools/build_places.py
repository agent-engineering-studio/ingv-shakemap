"""Build ``src/ingv_shakemap/data/comuni.csv.gz`` from the GeoNames dump of Italy.

    curl -O https://download.geonames.org/export/dump/IT.zip && unzip IT.zip
    uv run python tools/build_places.py IT.txt

GeoNames (https://www.geonames.org/, CC BY 4.0) lists every Italian
municipality as an ``ADM3`` feature whose ``admin3`` code is the ISTAT code.
The point kept is the town that is the seat of the municipality (``PPLA3``,
``PPLA2``, ``PPLA`` or ``PPLC`` with the same code) when GeoNames has one,
otherwise the point of the ``ADM3`` itself.
"""

from __future__ import annotations

import csv
import gzip
import io
import sys
from pathlib import Path

OUT = Path(__file__).parent.parent / "src" / "ingv_shakemap" / "data" / "comuni.csv.gz"
SEATS = {"PPLC": 0, "PPLA": 1, "PPLA2": 2, "PPLA3": 3}

#: GeoNames admin1 code of Italy -> the region, as ISTAT spells it.
REGIONS = {
    "01": "Abruzzo",
    "02": "Basilicata",
    "03": "Calabria",
    "04": "Campania",
    "05": "Emilia-Romagna",
    "06": "Friuli-Venezia Giulia",
    "07": "Lazio",
    "08": "Liguria",
    "09": "Lombardia",
    "10": "Marche",
    "11": "Molise",
    "12": "Piemonte",
    "13": "Puglia",
    "14": "Sardegna",
    "15": "Sicilia",
    "16": "Toscana",
    "17": "Trentino-Alto Adige",
    "18": "Umbria",
    "19": "Valle d'Aosta",
    "20": "Veneto",
}


def main(argv: list[str]) -> int:
    lines = Path(argv[1]).read_text(encoding="utf-8").splitlines()
    rows = [line.split("\t") for line in lines]
    seats: dict[str, tuple[int, str, str]] = {}
    for r in rows:
        if r[7] in SEATS and r[12]:
            found = (SEATS[r[7]], r[5], r[4])
            if r[12] not in seats or found[0] < seats[r[12]][0]:
                seats[r[12]] = found
    out = []
    for r in rows:
        if r[7] != "ADM3" or not r[12]:
            continue
        _, lon, lat = seats.get(r[12], (9, r[5], r[4]))
        out.append(
            (r[12], r[1], r[11], REGIONS[r[10]], f"{float(lon):.4f}", f"{float(lat):.4f}", r[14])
        )
    out.sort()
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(("istat", "name", "province", "region", "longitude", "latitude", "population"))
    writer.writerows(out)
    # mtime=0: the same input gives the same bytes.
    with OUT.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
        f.write(text.getvalue().encode("utf-8"))
    print(f"{len(out)} municipalities, {OUT.stat().st_size} bytes, in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
