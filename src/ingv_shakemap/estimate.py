"""An estimate of the PGA when INGV published no ShakeMap.

Pure: nothing here does I/O.

An event with no ShakeMap (a small one, or a large one in its first minutes)
answers 404, and :meth:`IngvClient.shakemap` gives ``None``. A reader that
needs a number anyway (co-seismic landslides, say) can ask for an
**estimate** from magnitude and distance with a published Italian
ground-motion model: Bindi et al. (2011), "Ground motion prediction
equations derived from the Italian strong motion database", Bulletin of
Earthquake Engineering 9, 1899-1920 (ITA10), with the coefficients of the
OpenQuake implementation (``BindiEtAl2011``)::

    log10 PGA[cm/s2] = e1 + FM(M) + FD(R, M) + FS + Fsof
    FD = (c1 + c2 (M - 5)) log10(sqrt(R^2 + h^2)) - c3 (sqrt(R^2 + h^2) - 1)
    FM = b1 (M - 6.75) + b2 (M - 6.75)^2   for M <= 6.75, else 0

Every estimate is a :class:`~ingv_shakemap.trust.PgaValue` with
``estimated=True`` and the model's sigma (0.337 in log10, 0.776 in ln), so
it is never mistaken for, nor mixed with, a map.

What the model needs and this module approximates, said here once:

* the magnitude is the catalogue's, whatever its type; the model was fit on
  moment magnitude (INGV gives ML for most small events);
* the distance is the Joyner-Boore distance to the fault; with a point
  source it is the **epicentral** distance, which is close for small events
  and too long near a large rupture (the estimate is then low);
* the site is a class of EC8 (A rock to E), not a measured Vs30; the caller
  chooses it, rock (A) when it does not know.

``in_range`` is false outside the data the model was fit on (Mw 4 to 6.9,
up to 200 km): the number is then an extrapolation, and says so.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from ingv_shakemap.events import Event
from ingv_shakemap.trust import PgaValue, distance_km

#: The model's name, as it goes in :attr:`PgaValue.model`.
MODEL: Final = "Bindi et al. 2011 (ITA10)"

#: Standard gravity, m/s2.
G: Final = 9.80665

SiteClass = Literal["A", "B", "C", "D", "E"]
Mechanism = Literal["normal", "reverse", "strike-slip"]


@dataclass(frozen=True, slots=True)
class _Coeffs:
    e1: float
    c1: float
    c2: float
    h: float
    c3: float
    b1: float
    b2: float
    site: dict[str, float]
    mechanism: dict[str, float]
    sigma_log10: float


#: The PGA row of BindiEtAl2011 in OpenQuake (hazardlib/gsim/bindi_2011.py).
PGA_COEFFS: Final = _Coeffs(
    e1=3.672,
    c1=-1.940,
    c2=0.413,
    h=10.322,
    c3=0.000134,
    b1=-0.262,
    b2=-0.0707,
    site={"A": 0.0, "B": 0.162, "C": 0.240, "D": 0.105, "E": 0.570},
    mechanism={"normal": -0.0503, "reverse": 0.105, "strike-slip": -0.0544},
    sigma_log10=0.337,
)
M_HINGE: Final = 6.75
M_REF: Final = 5.0
R_REF: Final = 1.0
#: The data the model was fit on.
MAGNITUDE_RANGE: Final = (4.0, 6.9)
MAX_DISTANCE_KM: Final = 200.0


@dataclass(frozen=True, slots=True)
class Estimate:
    """An estimated PGA at one point, with what it was estimated from."""

    value: PgaValue
    magnitude: float
    distance_km: float
    site_class: SiteClass
    mechanism: Mechanism | None
    #: False outside Mw 4-6.9 or beyond 200 km: an extrapolation.
    in_range: bool


def bindi_2011_pga(
    magnitude: float,
    distance_km: float,
    *,
    site_class: SiteClass = "A",
    mechanism: Mechanism | None = None,
) -> tuple[float, float]:
    """``(median PGA in g, sigma of ln PGA)`` from Bindi et al. (2011).

    ``distance_km`` is the Joyner-Boore distance (epicentral for a point
    source). ``mechanism`` ``None`` is "unspecified" (no term). Raises
    ``ValueError`` for a magnitude or distance that is not a finite number
    from 0 up, or an unknown class.
    """
    if not (math.isfinite(magnitude) and magnitude > 0):
        raise ValueError(f"a magnitude above 0, got {magnitude}")
    if not (math.isfinite(distance_km) and distance_km >= 0):
        raise ValueError(f"a distance from 0 up, got {distance_km}")
    c = PGA_COEFFS
    if site_class not in c.site:
        raise ValueError(f"site class A to E, got {site_class!r}")
    if mechanism is not None and mechanism not in c.mechanism:
        raise ValueError(f"mechanism normal, reverse or strike-slip, got {mechanism!r}")
    dm = magnitude - M_HINGE
    fm = c.e1 + (c.b1 * dm + c.b2 * dm**2 if magnitude <= M_HINGE else 0.0)
    r = math.hypot(distance_km, c.h)
    fd = (c.c1 + c.c2 * (magnitude - M_REF)) * math.log10(r / R_REF) - c.c3 * (r - R_REF)
    fs = c.site[site_class]
    fsof = 0.0 if mechanism is None else c.mechanism[mechanism]
    cm_s2 = 10.0 ** (fm + fd + fs + fsof)
    return cm_s2 / 100.0 / G, c.sigma_log10 * math.log(10.0)


def estimate_pga(
    event: Event,
    longitude: float,
    latitude: float,
    *,
    site_class: SiteClass = "A",
    mechanism: Mechanism | None = None,
) -> Estimate:
    """The PGA an event gives at a position by the model, never from a map."""
    km = distance_km(event.longitude, event.latitude, longitude, latitude)
    median, sigma = bindi_2011_pga(event.magnitude, km, site_class=site_class, mechanism=mechanism)
    low, high = MAGNITUDE_RANGE
    return Estimate(
        value=PgaValue(pga_g=median, sigma_ln_pga=sigma, estimated=True, model=MODEL),
        magnitude=event.magnitude,
        distance_km=km,
        site_class=site_class,
        mechanism=mechanism,
        in_range=low <= event.magnitude <= high and km <= MAX_DISTANCE_KM,
    )


def estimate_points[K](
    event: Event,
    points: Sequence[tuple[K, float, float]],
    *,
    site_class: SiteClass = "A",
    mechanism: Mechanism | None = None,
) -> list[tuple[K, Estimate]]:
    """``(key, Estimate)`` for each ``(key, longitude, latitude)``, in input order."""
    return [
        (key, estimate_pga(event, lon, lat, site_class=site_class, mechanism=mechanism))
        for key, lon, lat in points
    ]


__all__ = [
    "MAGNITUDE_RANGE",
    "MAX_DISTANCE_KM",
    "MODEL",
    "PGA_COEFFS",
    "Estimate",
    "Mechanism",
    "SiteClass",
    "bindi_2011_pga",
    "estimate_pga",
    "estimate_points",
]
