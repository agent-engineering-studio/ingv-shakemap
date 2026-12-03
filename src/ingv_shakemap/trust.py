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

The numbers are INGV's; what to make of them is yours. For a caller that
needs one scale across the Limen libraries, :attr:`Trust.reliability` puts
them in a :class:`limen_common.Reliability`: the score is ``e^-sigma`` (the
low end of the 68 % range as a share of the value: 1 with no spread, 0.58
with sigma 0.55), the 68 % range is kept as a field of :class:`Trust`, and
without an uncertainty grid the reliability is *not measured*, never a
neutral guess.

:func:`sample_pga` reads the PGA at many points with the same companions:
the sigma, the map's status and version, and ``estimated=False``, so a
reader can tell a map from a model estimate (:mod:`ingv_shakemap.estimate`)
and discount an automatic map.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from limen_common.geo import EARTH_RADIUS_M, Point, haversine_m
from limen_common.reliability import Reliability

from ingv_shakemap.grid import ShakeGrid
from ingv_shakemap.products import Station

#: Mean radius of the Earth in km (IUGG), :data:`limen_common.geo.EARTH_RADIUS_M`.
EARTH_RADIUS_KM = EARTH_RADIUS_M / 1000.0


def distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance between two positions, in km (:func:`limen_common.haversine_m`)."""
    return haversine_m(Point(lon1, lat1), Point(lon2, lat2)) / 1000.0


def reliability_of(sigma_ln_pga: float | None, *reasons: str) -> Reliability:
    """``e^-sigma`` as a :class:`~limen_common.Reliability`; not measured without a sigma."""
    if sigma_ln_pga is None or not math.isfinite(sigma_ln_pga) or sigma_ln_pga < 0:
        return Reliability.not_measured("no uncertainty for this PGA", *reasons)
    return Reliability.of(math.exp(-sigma_ln_pga), *reasons)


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

    @property
    def reliability(self) -> Reliability:
        """The trust on the scale every Limen library shares (see the module)."""
        reasons = []
        if self.pga_low_g is not None and self.pga_high_g is not None:
            reasons.append(f"68% range {self.pga_low_g:.3g} to {self.pga_high_g:.3g} g")
        if self.map_status is not None:
            reasons.append(f"map {self.map_status}")
        if self.nearest_station_km is not None:
            reasons.append(f"nearest recording station {self.nearest_station_km:.1f} km")
        return reliability_of(self.sigma_ln_pga, *reasons)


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


@dataclass(frozen=True, slots=True)
class PgaValue:
    """A peak ground acceleration with what it comes from.

    From a map (:func:`sample_pga`): ``estimated`` is false and the map's
    status and version are set. From a model
    (:func:`ingv_shakemap.estimate.estimate_pga`): ``estimated`` is true,
    ``model`` names the ground-motion model and the map fields are ``None``.
    The two are never mixed: a caller sees which one it holds.
    """

    #: In g.
    pga_g: float
    #: Standard deviation of ln(PGA); ``None`` when not known.
    sigma_ln_pga: float | None
    estimated: bool
    map_status: str | None = None
    map_version: str | None = None
    model: str | None = None

    @property
    def pga_low_g(self) -> float | None:
        """The low end of the 68 % range, in g."""
        return None if self.sigma_ln_pga is None else self.pga_g / math.exp(self.sigma_ln_pga)

    @property
    def pga_high_g(self) -> float | None:
        """The high end of the 68 % range, in g."""
        return None if self.sigma_ln_pga is None else self.pga_g * math.exp(self.sigma_ln_pga)

    @property
    def reliability(self) -> Reliability:
        """``e^-sigma`` on the shared scale; not measured without a sigma."""
        reasons = []
        if self.estimated:
            reasons.append(f"estimated by {self.model}, no map")
        elif self.map_status is not None:
            reasons.append(f"map {self.map_status}")
        return reliability_of(self.sigma_ln_pga, *reasons)


def sample_pga[K](
    grid: ShakeGrid,
    points: Sequence[tuple[K, float, float]],
    *,
    uncertainty: ShakeGrid | None = None,
    method: Literal["nearest", "bilinear"] = "nearest",
) -> list[tuple[K, PgaValue | None]]:
    """``(key, PgaValue)`` for each ``(key, longitude, latitude)``, in input order.

    The value is ``None`` outside the grid. The sigma is read from
    ``uncertainty`` (``STDPGA``, ln g) at the same points; ``None`` without
    it or outside it. Raises :class:`GridError` if the grid has no PGA in g
    or percent of g.
    """
    if not points:
        return []
    lons = np.fromiter((p[1] for p in points), dtype=float, count=len(points))
    lats = np.fromiter((p[2] for p in points), dtype=float, count=len(points))
    pga = grid.sample_g("PGA", lons, lats, method=method)
    if uncertainty is not None and "STDPGA" in uncertainty.fields:
        sigma = uncertainty.sample("STDPGA", lons, lats, method=method)
    else:
        sigma = np.full(len(points), np.nan)
    out: list[tuple[K, PgaValue | None]] = []
    for i, point in enumerate(points):
        value, spread = float(pga[i]), float(sigma[i])
        out.append(
            (
                point[0],
                None
                if not math.isfinite(value)
                else PgaValue(
                    pga_g=value,
                    sigma_ln_pga=spread if math.isfinite(spread) else None,
                    estimated=False,
                    map_status=grid.map_status,
                    map_version=grid.version,
                ),
            )
        )
    return out


__all__ = [
    "EARTH_RADIUS_KM",
    "PgaValue",
    "Trust",
    "distance_km",
    "nearest_stations",
    "recording",
    "reliability_of",
    "sample_pga",
    "trust_at",
]
