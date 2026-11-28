"""How far the shaking read at a point can be trusted.

Pure: nothing here does I/O.

A ShakeMap is not a measurement everywhere. It is exact where a station
recorded, and a ground-motion model between the stations, corrected by them.
INGV says how uncertain each grid point is in ``uncertainty.xml``, and which
stations it used in ``stationlist.json``. :func:`trust_at` puts the three
together for one point, as numbers:

* the value, and the range that holds it 68 times out of 100. ``STDPGA`` is
  the standard deviation of the **natural logarithm** of the PGA (its unit is
  ``ln(g)``, not g), so the range is ``pga / e^sigma`` to ``pga * e^sigma``:
  0.486 g with sigma 0.55 is 0.28 to 0.84 g. Subtracting 0.55 from 0.486
  would give a negative acceleration;
* the nearest station that recorded a peak acceleration, and how far it is;
* how many such stations are within a radius you choose (there is no default:
  how near is near enough depends on what you do with the number);
* the version and the status of the map: ``automatic`` until a seismologist
  reviews it, and revised as records arrive.

There is no label here ("reliable", "poor"): a label needs a threshold, and a
threshold needs a use. The numbers are INGV's; what to make of them is yours.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ingv_shakemap.grid import ShakeGrid
from ingv_shakemap.products import Station

#: Mean radius of the Earth in km (IUGG).
EARTH_RADIUS_KM = 6371.0088


def distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance between two positions, in km (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def recording(stations: Sequence[Station]) -> list[Station]:
    """The stations that recorded a usable peak acceleration."""
    return [s for s in stations if s.pga_g is not None]


def nearest_stations(
    stations: Sequence[Station], longitude: float, latitude: float
) -> list[tuple[float, Station]]:
    """``(km, station)`` of the stations that recorded, the nearest first."""
    found = [
        (distance_km(longitude, latitude, s.longitude, s.latitude), s) for s in recording(stations)
    ]
    found.sort(key=lambda f: f[0])
    return found


@dataclass(frozen=True, slots=True)
class Trust:
    """The shaking at one point, with what says how far to trust it."""

    longitude: float
    latitude: float
    #: Peak ground acceleration at the nearest grid point, in g.
    pga_g: float
    #: Standard deviation of ln(PGA) there; ``None`` without an uncertainty grid.
    sigma_ln_pga: float | None
    #: The range that holds the PGA 68 times out of 100, in g.
    pga_low_g: float | None
    pga_high_g: float | None
    mmi: float | None
    #: Standard deviation of the intensity, in intensity units.
    sigma_mmi: float | None
    #: The nearest station that recorded; ``None`` without a station list.
    nearest_station: Station | None
    nearest_station_km: float | None
    #: The radius asked for, and the stations that recorded within it.
    radius_km: float | None
    stations_within: int | None
    map_version: str | None
    #: ``automatic`` until a seismologist reviews the map.
    map_status: str | None

    @property
    def factor(self) -> float | None:
        """``e^sigma``: the PGA is within this factor, up or down, 68 times out of 100."""
        return None if self.sigma_ln_pga is None else math.exp(self.sigma_ln_pga)


def _value(grid: ShakeGrid | None, name: str, longitude: float, latitude: float) -> float | None:
    if grid is None or name not in grid.fields:
        return None
    value = grid.value_at(name, longitude, latitude)
    return None if value is None or not math.isfinite(value) else value


def trust_at(
    grid: ShakeGrid,
    longitude: float,
    latitude: float,
    *,
    uncertainty: ShakeGrid | None = None,
    stations: Sequence[Station] | None = None,
    radius_km: float | None = None,
) -> Trust | None:
    """The shaking at a position and how far to trust it; ``None`` outside the grid.

    ``uncertainty`` is the grid of ``uncertainty.xml`` (:meth:`IngvClient.uncertainty`),
    ``stations`` the list of ``stationlist.json`` (:meth:`IngvClient.stations`).
    Each is optional: what cannot be computed without it is ``None``, never a
    guess. ``radius_km`` asks how many recording stations are within it.
    """
    pga = grid.pga_g(longitude, latitude)
    if pga is None:
        return None
    sigma = _value(uncertainty, "STDPGA", longitude, latitude)
    near = None if stations is None else nearest_stations(stations, longitude, latitude)
    within = None
    if near is not None and radius_km is not None:
        within = sum(1 for km, _ in near if km <= radius_km)
    return Trust(
        longitude=longitude,
        latitude=latitude,
        pga_g=pga,
        sigma_ln_pga=sigma,
        pga_low_g=None if sigma is None else pga / math.exp(sigma),
        pga_high_g=None if sigma is None else pga * math.exp(sigma),
        mmi=_value(grid, "MMI", longitude, latitude),
        sigma_mmi=_value(uncertainty, "STDMMI", longitude, latitude),
        nearest_station=near[0][1] if near else None,
        nearest_station_km=near[0][0] if near else None,
        radius_km=radius_km,
        stations_within=within,
        map_version=grid.version,
        map_status=grid.map_status,
    )


__all__ = [
    "EARTH_RADIUS_KM",
    "Trust",
    "distance_km",
    "nearest_stations",
    "recording",
    "trust_at",
]
