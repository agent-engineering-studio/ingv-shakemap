"""The Italian municipalities by name, with the point of their town.

    from ingv_shakemap import find_place

    amatrice = find_place("Amatrice")[0]
    grid.pga_g(amatrice.longitude, amatrice.latitude)

The list is bundled (150 kB, read on the first call): 7,896 municipalities
with their ISTAT code, from GeoNames (https://www.geonames.org/, CC BY 4.0),
built by ``tools/build_places.py``.

The limit to keep in mind: a municipality is here **one point**, the town
that is its seat. Amatrice has 69 hamlets over 174 km²; the shaking read at
this point is the shaking of the town, not of its whole territory.
"""

from __future__ import annotations

import csv
import gzip
import io
import unicodedata
from dataclasses import dataclass
from functools import cache
from importlib import resources


@dataclass(frozen=True, slots=True)
class Place:
    """One Italian municipality, as the point of its town."""

    #: The ISTAT code, six digits (``"057002"``).
    istat: str
    name: str
    #: The province, as its two letters (``"RI"``).
    province: str
    region: str
    longitude: float
    latitude: float
    population: int | None


def _key(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(plain.lower().replace("'", " ").replace("-", " ").split())


@cache
def places() -> tuple[Place, ...]:
    """Every municipality of the bundled list, by ISTAT code."""
    raw = resources.files("ingv_shakemap").joinpath("data/comuni.csv.gz").read_bytes()
    rows = csv.DictReader(io.StringIO(gzip.decompress(raw).decode("utf-8")))
    return tuple(
        Place(
            istat=r["istat"],
            name=r["name"],
            province=r["province"],
            region=r["region"],
            longitude=float(r["longitude"]),
            latitude=float(r["latitude"]),
            population=int(r["population"]) if r["population"] not in ("", "0") else None,
        )
        for r in rows
    )


def find_place(text: str, *, limit: int = 10) -> list[Place]:
    """The municipalities that ``text`` names: an ISTAT code, a name or a part of one.

    A name that matches exactly comes first, then the names that start with
    ``text``, then those that contain it; the more populous first within each.
    Accents, case, apostrophes and hyphens do not count. A name may be
    followed by the province: ``"Castro (LE)"`` or ``"Castro LE"``.
    """
    wanted = text.strip()
    if wanted.isdigit():
        return [p for p in places() if p.istat == wanted.zfill(6)][:limit]
    province = None
    words = wanted.replace("(", " ").replace(")", " ").split()
    if len(words) > 1 and len(words[-1]) == 2 and words[-1].isupper():
        province, wanted = words[-1], " ".join(words[:-1])
    key = _key(wanted)
    if not key:
        return []
    found: list[tuple[int, int, Place]] = []
    for p in places():
        if province is not None and p.province != province:
            continue
        name = _key(p.name)
        rank = 0 if name == key else 1 if name.startswith(key) else 2 if key in name else None
        if rank is not None:
            found.append((rank, -(p.population or 0), p))
    found.sort(key=lambda f: f[:2])
    return [p for _, _, p in found[:limit]]


__all__ = ["Place", "find_place", "places"]
