"""The shaking as data: what a tool, a page or a model can quote.

Every function returns a plain ``dict`` (JSON-ready) whose numbers carry
their unit in the key (``_g``, ``_cm_s``, ``_km``), the map they come from
(event, version, status) and the rule that goes with every answer:

    A ShakeMap estimates the shaking of the ground. It is not a measure of
    damage, and not an alert.

A language model may word these facts; it never computes them.
:func:`ingv_shakemap.check.check_text` checks a text against them, and
:func:`describe` writes one without a model.

* :func:`shaking_facts`: what a point felt in one earthquake, and how far to
  trust it.
* :func:`history_facts`: the same point in several earthquakes, ranked.
* :func:`revision_facts`: what changed between two versions of a map, at
  your points.
* :class:`Facts`: the same, fetching what it needs from INGV.
* :func:`place_facts`: the municipalities a name matches, with their source.
* :func:`parse_time`: a time written in ISO 8601, as the methods of
  :class:`Facts` take it.
* :data:`ANSWER_RULES`: the rules for whoever words an answer from these facts.

The three functions are pure. :func:`revision_facts` is checked on pairs of
grids built for the tests: INGV serves only the current version of a map, so
no real pair of versions was at hand when it was written. Keep the versions
you download (:mod:`ingv_shakemap.store`) and you will have one.
"""

from __future__ import annotations

import asyncio
import math
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from ingv_shakemap.client import IngvClient
from ingv_shakemap.events import Event
from ingv_shakemap.grid import ShakeGrid
from ingv_shakemap.places import Place, find_place
from ingv_shakemap.products import ShakeMapInfo, Station
from ingv_shakemap.store import ShakeMapStore, fetch
from ingv_shakemap.trust import distance_km, nearest_stations, recording, trust_at

#: Where INGV publishes the maps. The site states no licence of its own
#: (checked on 28 November 2026): credit INGV, as for its catalogue.
SOURCE = "INGV ShakeMap (https://shakemap.ingv.it), © INGV: credit INGV"

RULE = (
    "A ShakeMap estimates the shaking of the ground from the stations and a model: "
    "it is not a measure of damage, and not an alert. After an earthquake follow the "
    "Dipartimento della Protezione Civile and your municipality."
)

RULE_IT = (
    "Una ShakeMap stima lo scuotimento del suolo dalle stazioni e da un modello: "
    "non misura i danni e non è un'allerta. Dopo un terremoto valgono le indicazioni "
    "del Dipartimento della Protezione Civile e del Comune."
)

#: The share of cases the range ``pga_low_g``..``pga_high_g`` holds: one
#: standard deviation of a normal distribution, either side.
RANGE_PCT = 68

#: Where the municipalities and the positions of their towns come from.
PLACES_SOURCE = "GeoNames (https://www.geonames.org/), CC BY 4.0"

ANSWER_RULES = f"""\
Earthquakes of the INGV catalogue and the ground shaking of INGV's ShakeMaps
(Italy): peak ground acceleration (PGA), peak velocity (PGV) and intensity at
a place, with how far the value can be trusted.

Rules for every answer:
- Quote numbers only from the facts these functions return, with their
  units. PGA is in g (`pga_g`). INGV's files are in percent of g: 48.6 %g is
  0.486 g. Never mix the two.
- A value comes with a range (`pga_low_g` to `pga_high_g`, 68 % of the
  cases) and with the distance of the nearest station that recorded. Say
  both: far from a station the map is a model, not a measurement.
- Say the version and the status of the map. `automatic` means no
  seismologist reviewed it; maps are revised for days, sometimes years.
- `in_map: false` and `shakemap: false` mean not computed. That is never
  zero shaking.
- A municipality is read at one point, its town: not over its territory.
- {RULE}
- This is not a risk assessment: no damage, no landslides, no forecast.
- Before answering in words, pass your text and the facts to `check_facts`.
"""
"""The rules for wording an answer from these facts.

Meant for whoever builds an assistant, or a tool server, on the functions of
this library (:func:`place_facts`, :meth:`Facts.events`,
:meth:`Facts.shaking`, :meth:`Facts.history`, :meth:`Facts.revision`,
:func:`ingv_shakemap.check.check_facts`): give it to the model as its
instructions. It contains :data:`RULE`.
"""

_AUTOMATIC = "The map is automatic: no seismologist has reviewed it."
_OUTSIDE = "The point is outside the map: INGV computed no shaking there. That is not zero shaking."


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None or not math.isfinite(value) else round(value, digits)


def stamp(time: datetime | None) -> str | None:
    """A time as ISO 8601, to the second."""
    return None if time is None else time.isoformat(timespec="seconds")


def parse_time(text: str | datetime) -> datetime:
    """A time written in ISO 8601, as an aware ``datetime``.

    A date alone is midnight; a time without a zone is UTC; a trailing ``Z``
    is UTC. A ``datetime`` is returned as it is, made UTC when naive.

    Raises:
        ValueError: ``text`` is not a date or a time in ISO 8601.
    """
    if isinstance(text, datetime):
        at = text
    else:
        try:
            at = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"not a date or a time in ISO 8601: {text!r}") from exc
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def place_facts(name: str, *, limit: int = 5) -> dict[str, Any]:
    """The Italian municipalities a name matches, as facts with their source.

    ``name``: a name, a part of one, or an ISTAT code; "Castro (LE)" picks the
    province. Each place has the ``longitude`` and ``latitude`` of its town,
    which :meth:`Facts.shaking` and :meth:`Facts.history` take. Answers
    ``{"places": [...], "source": ..., "notes": [...]}``; an empty
    ``places`` when nothing matches.
    """
    return {
        "places": [asdict(p) for p in find_place(name, limit=limit)],
        "source": PLACES_SOURCE,
        "notes": ["The position is the town that is the seat of the municipality."],
    }


def _event(grid: ShakeGrid, longitude: float, latitude: float) -> dict[str, Any]:
    ev = grid.event
    away = None
    if ev.longitude is not None and ev.latitude is not None:
        away = round(distance_km(longitude, latitude, ev.longitude, ev.latitude), 1)
    return {
        "id": ev.id,
        "description": ev.description,
        "magnitude": _round(ev.magnitude, 1),
        "depth_km": _round(ev.depth_km, 1),
        "time": stamp(ev.time),
        "epicentre_km": away,
    }


def _map(grid: ShakeGrid, info: ShakeMapInfo | None) -> dict[str, Any]:
    found: dict[str, Any] = {
        "version": grid.version,
        "status": grid.map_status,
        "processed": stamp(grid.process_time),
    }
    if info is not None:
        runs = [r for r in info.history if r.time is not None]
        found["runs"] = len(info.history)
        found["first_run"] = stamp(min(r.time for r in runs if r.time)) if runs else None
        found["last_run"] = stamp(max(r.time for r in runs if r.time)) if runs else None
    return found


def _station(station: Station, km: float) -> dict[str, Any]:
    return {
        "id": station.id,
        "name": station.name,
        "distance_km": round(km, 1),
        "recorded_pga_g": _round(station.pga_g, 4),
    }


def shaking_facts(
    grid: ShakeGrid,
    longitude: float,
    latitude: float,
    *,
    uncertainty: ShakeGrid | None = None,
    stations: Sequence[Station] | None = None,
    radius_km: float | None = None,
    info: ShakeMapInfo | None = None,
    place: Place | None = None,
) -> dict[str, Any]:
    """What a point felt in the earthquake of ``grid``, and how far to trust it.

    The values are those of the nearest grid point. ``uncertainty``,
    ``stations`` and ``info`` are the other products of the same map: what
    cannot be said without one is ``None``. ``radius_km`` asks how many
    recording stations are within it (no default). Outside the map
    ``in_map`` is false and every value is ``None``: not computed, which is
    not zero.
    """
    found: dict[str, Any] = {
        "event": _event(grid, longitude, latitude),
        "place": None if place is None else asdict(place),
        "longitude": longitude,
        "latitude": latitude,
        "in_map": False,
        "pga_g": None,
        "pga_low_g": None,
        "pga_high_g": None,
        "sigma_ln_pga": None,
        "range_pct": None,
        "pgv_cm_s": None,
        "mmi": None,
        "sigma_mmi": None,
        "nearest_station": None,
        "stations_within": None,
        "stations_recording": None if stations is None else len(recording(stations)),
        "map": _map(grid, info),
        "source": SOURCE,
        "notes": [],
        "rule": RULE,
    }
    notes: list[str] = found["notes"]
    if grid.map_status == "automatic":
        notes.append(_AUTOMATIC)
    trust = trust_at(
        grid, longitude, latitude, uncertainty=uncertainty, stations=stations, radius_km=radius_km
    )
    if trust is None:
        notes.append(_OUTSIDE)
        return found
    pgv = grid.pgv_cm_s(longitude, latitude) if "PGV" in grid.fields else None
    found.update(
        in_map=True,
        pga_g=_round(trust.pga_g, 4),
        pga_low_g=_round(trust.pga_low_g, 4),
        pga_high_g=_round(trust.pga_high_g, 4),
        sigma_ln_pga=_round(trust.sigma_ln_pga, 2),
        range_pct=None if trust.sigma_ln_pga is None else RANGE_PCT,
        pgv_cm_s=_round(pgv, 2),
        mmi=_round(trust.mmi, 1),
        sigma_mmi=_round(trust.sigma_mmi, 2),
    )
    if trust.nearest_station is not None and trust.nearest_station_km is not None:
        found["nearest_station"] = _station(trust.nearest_station, trust.nearest_station_km)
    if trust.stations_within is not None and radius_km is not None:
        found["stations_within"] = {"radius_km": radius_km, "count": trust.stations_within}
    if uncertainty is None:
        notes.append("No uncertainty grid was given: the range of the value is not known.")
    elif trust.sigma_ln_pga is None:
        notes.append("The uncertainty grid has no value here: the range is not known.")
    if stations is None:
        notes.append("No station list was given: how near a station recorded is not known.")
    elif trust.nearest_station is None:
        notes.append("No station recorded a peak acceleration: the map is the model alone.")
    if place is not None:
        notes.append(
            "The value is read at the town that is the seat of the municipality, "
            "not over its whole territory."
        )
    return found


def _brief(facts: dict[str, Any]) -> dict[str, Any]:
    return {
        "event": facts["event"],
        "in_map": facts["in_map"],
        "pga_g": facts["pga_g"],
        "pga_low_g": facts["pga_low_g"],
        "pga_high_g": facts["pga_high_g"],
        "range_pct": facts["range_pct"],
        "pgv_cm_s": facts["pgv_cm_s"],
        "mmi": facts["mmi"],
        "nearest_station_km": (facts["nearest_station"] or {}).get("distance_km"),
        "map": {"version": facts["map"]["version"], "status": facts["map"]["status"]},
        "rank": None,
    }


def history_facts(shakings: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """The same point in several earthquakes: each one's shaking, ranked by PGA.

    ``shakings`` are answers of :func:`shaking_facts` for one point. The
    events come back newest first; ``rank`` 1 is the strongest PGA at the
    point, and an event whose map does not reach the point has no rank. The
    list holds only the earthquakes you passed: it is not every earthquake
    the place ever felt (INGV has a ShakeMap for the stronger events only).
    """
    given = list(shakings)
    where = {(f["longitude"], f["latitude"]) for f in given}
    if len(where) > 1:
        raise ValueError("history_facts compares one point: the shakings are of several")
    events = [_brief(f) for f in given]
    events.sort(key=lambda e: e["event"]["time"] or "", reverse=True)
    ranked = sorted((e for e in events if e["pga_g"] is not None), key=lambda e: -e["pga_g"])
    for i, e in enumerate(ranked, start=1):
        e["rank"] = i
    first = given[0] if given else None
    return {
        "place": None if first is None else first["place"],
        "longitude": None if first is None else first["longitude"],
        "latitude": None if first is None else first["latitude"],
        "count": len(events),
        "in_map": len(ranked),
        "strongest": ranked[0]["event"]["id"] if ranked else None,
        "events": events,
        "source": SOURCE,
        "notes": [
            "Only the earthquakes listed are compared: not every earthquake the place felt. "
            "INGV has a ShakeMap for the stronger events only.",
        ],
        "rule": RULE,
    }


def _version(grid: ShakeGrid) -> dict[str, Any]:
    return {
        "version": grid.version,
        "status": grid.map_status,
        "processed": stamp(grid.process_time),
    }


def revision_facts[K](
    old: ShakeGrid,
    new: ShakeGrid,
    points: Sequence[tuple[K, float, float]],
    min_pga_g: float,
    *,
    limit: int = 20,
) -> dict[str, Any]:
    """What changed at your points between two versions of the map of one event.

    ``points`` are ``(key, longitude, latitude)``; ``min_pga_g`` is the
    threshold you act on (no default). Says how many points were at or above
    it before and after, which entered and which left, and the ``limit``
    largest changes (by ratio, either way). A point one of the two maps does
    not reach is counted apart, never as zero.
    """
    if old.event.id and new.event.id and old.event.id != new.event.id:
        raise ValueError(f"two different events: {old.event.id!r} and {new.event.id!r}")
    if limit < 0:
        raise ValueError("limit must be 0 or more")
    lons = [p[1] for p in points]
    lats = [p[2] for p in points]
    before = old.sample_g("PGA", lons, lats)
    after = new.sample_g("PGA", lons, lats)
    entered: list[K] = []
    left: list[K] = []
    changes: list[tuple[float, dict[str, Any]]] = []
    above_before = above_after = missing = same = 0
    for (key, _, _), b, a in zip(points, before, after, strict=True):
        if math.isnan(b) or math.isnan(a):
            missing += 1
            continue
        was, now = bool(b >= min_pga_g), bool(a >= min_pga_g)
        above_before += was
        above_after += now
        if now and not was:
            entered.append(key)
        if was and not now:
            left.append(key)
        if a == b:
            same += 1
            continue
        ratio = a / b if b > 0 and a > 0 else None
        size = abs(math.log(ratio)) if ratio is not None else math.inf
        changes.append(
            (
                size,
                {
                    "key": key,
                    "old_pga_g": _round(float(b), 4),
                    "new_pga_g": _round(float(a), 4),
                    "ratio": _round(ratio, 2),
                },
            )
        )
    changes.sort(key=lambda c: -c[0])
    notes = []
    if old.version == new.version:
        notes.append("The two grids state the same version.")
    if missing:
        notes.append(f"{missing} points are outside one of the two maps: they are not compared.")
    return {
        "event": {"id": new.event.id or old.event.id, "description": new.event.description},
        "old": _version(old),
        "new": _version(new),
        "min_pga_g": min_pga_g,
        "points": len(points),
        "compared": len(points) - missing,
        "not_in_both_maps": missing,
        "unchanged": same,
        "changed": len(changes),
        "above_before": above_before,
        "above_after": above_after,
        "entered": entered,
        "left": left,
        "largest_changes": [c for _, c in changes[:limit]],
        "source": SOURCE,
        "notes": notes,
        "rule": RULE,
    }


def _g(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") if value < 0.01 else f"{value:.3f}"


def describe(facts: dict[str, Any], *, language: Literal["en", "it"] = "en") -> str:
    """An answer of :func:`shaking_facts` in words, written by code: no model.

    Every number in it is a fact as written, so
    :func:`ingv_shakemap.check.check_text` finds no fault in it.
    """
    if language not in ("en", "it"):
        raise ValueError(f"unknown language {language!r}: en or it")
    it = language == "it"
    ev = facts["event"]
    name = (facts["place"] or {}).get("name") or (
        f"{facts['latitude']:.4f}, {facts['longitude']:.4f}"
    )
    quake = ev["description"] or ev["id"]
    if ev["magnitude"] is not None:
        quake = f"{quake} (M {ev['magnitude']})"
    if not facts["in_map"]:
        return (
            f"{name}: il punto è fuori dalla ShakeMap di {quake}. INGV non vi ha calcolato "
            f"lo scuotimento: non vuol dire scuotimento nullo. {RULE_IT}"
            if it
            else f"{name}: the point is outside the ShakeMap of {quake}. INGV computed no "
            f"shaking there, which is not zero shaking. {RULE}"
        )
    parts = []
    pga = f"{_g(facts['pga_g'])} g"
    if it:
        parts.append(f"{name}, {quake}: accelerazione di picco stimata {pga}")
    else:
        parts.append(f"{name}, {quake}: estimated peak acceleration {pga}")
    if facts["pga_low_g"] is not None:
        low, high = _g(facts["pga_low_g"]), _g(facts["pga_high_g"])
        parts[-1] += (
            f" ({facts['range_pct']} % dei casi tra {low} g e {high} g)"
            if it
            else f" ({facts['range_pct']} % of the cases between {low} g and {high} g)"
        )
    if facts["mmi"] is not None:
        parts[-1] += f", intensità {facts['mmi']}" if it else f", intensity {facts['mmi']}"
    parts[-1] += "."
    near = facts["nearest_station"]
    if near is not None:
        parts.append(
            f"La stazione più vicina che ha registrato è a {near['distance_km']} km."
            if it
            else f"The nearest station that recorded is {near['distance_km']} km away."
        )
    elif facts["stations_recording"] == 0:
        parts.append(
            "Nessuna stazione ha registrato: la mappa è il solo modello."
            if it
            else "No station recorded: the map is the model alone."
        )
    version, status = facts["map"]["version"], facts["map"]["status"]
    if version is not None:
        state = ""
        if status == "automatic":
            state = ", automatica, non rivista" if it else ", automatic, not reviewed"
        parts.append(
            f"Mappa INGV versione {version}{state}."
            if it
            else f"INGV map version {version}{state}."
        )
    parts.append(RULE_IT if it else RULE)
    return " ".join(parts)


@dataclass(frozen=True, slots=True)
class _Bundle:
    version: int
    grid: ShakeGrid
    uncertainty: ShakeGrid | None
    stations: list[Station] | None
    info: ShakeMapInfo | None


def _summary(event: Event, longitude: float | None, latitude: float | None) -> dict[str, Any]:
    away = None
    if longitude is not None and latitude is not None:
        away = round(distance_km(longitude, latitude, event.longitude, event.latitude), 1)
    return {
        "id": event.id,
        "time": stamp(event.time),
        "magnitude": event.magnitude,
        "magnitude_type": event.magnitude_type,
        "depth_km": event.depth_km,
        "place": event.place,
        "longitude": event.longitude,
        "latitude": event.latitude,
        "epicentre_km": away,
    }


def _box(longitude: float, latitude: float, km: float) -> tuple[float, float, float, float]:
    dlat = km / 111.0
    dlon = km / (111.0 * max(0.1, math.cos(math.radians(latitude))))
    return (longitude - dlon, latitude - dlat, longitude + dlon, latitude + dlat)


class Facts:
    """The facts, fetching from INGV what they need.

    ``store`` keeps every version downloaded (:class:`ingv_shakemap.store.ShakeMapStore`):
    a map already on disk is not downloaded again, and two versions of one
    event make :meth:`revision` possible. The last ``keep`` maps parsed stay
    in memory.
    """

    def __init__(
        self, client: IngvClient, *, store: ShakeMapStore | None = None, keep: int = 4
    ) -> None:
        self._client = client
        self._store = store if store is not None else ShakeMapStore()
        self._keep = keep
        self._parsed: OrderedDict[tuple[str, int], _Bundle] = OrderedDict()

    @property
    def store(self) -> ShakeMapStore:
        return self._store

    async def _bundle(self, event_id: str, version: int | None = None) -> _Bundle | None:
        if version is None:
            version = await fetch(self._client, self._store, event_id)
            if version is None:
                return None
        key = (str(event_id), version)
        if key in self._parsed:
            self._parsed.move_to_end(key)
            return self._parsed[key]

        def load() -> _Bundle | None:
            grid = self._store.grid(event_id, version)
            if grid is None:
                return None
            return _Bundle(
                version=version,
                grid=grid,
                uncertainty=self._store.grid(event_id, version, "uncertainty.xml"),
                stations=self._store.stations(event_id, version),
                info=self._store.info(event_id, version),
            )

        bundle = await asyncio.to_thread(load)
        if bundle is not None:
            self._parsed[key] = bundle
            while len(self._parsed) > self._keep:
                self._parsed.popitem(last=False)
        return bundle

    async def events(
        self,
        start: datetime | str,
        end: datetime | str,
        *,
        min_magnitude: float,
        longitude: float | None = None,
        latitude: float | None = None,
        within_km: float | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """The earthquakes of the INGV catalogue in a window, newest first.

        With a position and ``within_km``, only those whose epicentre is
        within that distance. Not every event has a ShakeMap: INGV computes
        one for the stronger ones. ``start`` and ``end`` may be written in
        ISO 8601 (:func:`parse_time`).

        Raises:
            ValueError: a time is not ISO 8601, or ``end`` comes before ``start``.
        """
        start, end = parse_time(start), parse_time(end)
        around = longitude is not None and latitude is not None and within_km is not None
        if around:
            assert longitude is not None and latitude is not None and within_km is not None
            found = await self._client.events(
                start, end, bbox=_box(longitude, latitude, within_km), min_magnitude=min_magnitude
            )
            found = [
                e
                for e in found
                if distance_km(longitude, latitude, e.longitude, e.latitude) <= within_km
            ]
        else:
            found = await self._client.events(start, end, min_magnitude=min_magnitude)
        if limit is not None:
            found = found[:limit]
        return {
            "start": stamp(start),
            "end": stamp(end),
            "min_magnitude": min_magnitude,
            "within_km": within_km if around else None,
            "count": len(found),
            "events": [_summary(e, longitude, latitude) for e in found],
            "source": "INGV FDSN event service (https://webservices.ingv.it), CC BY 4.0",
        }

    async def shaking(
        self,
        event_id: str,
        longitude: float,
        latitude: float,
        *,
        radius_km: float | None = None,
        place: Place | None = None,
    ) -> dict[str, Any]:
        """What a point felt in an earthquake (:func:`shaking_facts`), from INGV.

        ``shakemap`` is false, with no values, when INGV published no
        ShakeMap for the event.
        """
        bundle = await self._bundle(event_id)
        if bundle is None:
            return {
                "event": {"id": str(event_id)},
                "shakemap": False,
                "notes": [
                    "INGV published no ShakeMap for this event: it computes one for the "
                    "stronger earthquakes. No map is not no shaking."
                ],
                "source": SOURCE,
                "rule": RULE,
            }
        facts = shaking_facts(
            bundle.grid,
            longitude,
            latitude,
            uncertainty=bundle.uncertainty,
            stations=bundle.stations,
            radius_km=radius_km,
            info=bundle.info,
            place=place,
        )
        return {"shakemap": True, **facts}

    async def stations_near(
        self, event_id: str, longitude: float, latitude: float, radius_km: float
    ) -> dict[str, Any]:
        """The stations that recorded within ``radius_km`` of a point, the nearest first.

        Each with its position, its distance and the peak acceleration it
        recorded, in g: the measurements behind the map around the point.
        """
        bundle = await self._bundle(event_id)
        stations = [] if bundle is None or bundle.stations is None else bundle.stations
        found = [
            {
                **_station(station, km),
                "longitude": station.longitude,
                "latitude": station.latitude,
            }
            for km, station in nearest_stations(stations, longitude, latitude)
            if km <= radius_km
        ]
        return {
            "event": {"id": str(event_id)},
            "shakemap": bundle is not None,
            "longitude": longitude,
            "latitude": latitude,
            "radius_km": radius_km,
            "count": len(found),
            "stations": found,
            "source": SOURCE,
        }

    async def history(
        self,
        longitude: float,
        latitude: float,
        *,
        start: datetime | str,
        end: datetime | str,
        min_magnitude: float,
        within_km: float,
        limit: int = 5,
        radius_km: float | None = None,
        place: Place | None = None,
    ) -> dict[str, Any]:
        """A point in the earthquakes around it (:func:`history_facts`), from INGV.

        Takes the ``limit`` strongest events of the window whose epicentre is
        within ``within_km``, and reads each one's ShakeMap at the point. A
        map is 5 to 18 MB: the first call for an event downloads it, the
        next ones read it from the store. ``start`` and ``end`` may be
        written in ISO 8601 (:func:`parse_time`).
        """
        start, end = parse_time(start), parse_time(end)
        listed = await self.events(
            start,
            end,
            min_magnitude=min_magnitude,
            longitude=longitude,
            latitude=latitude,
            within_km=within_km,
        )
        strongest = sorted(listed["events"], key=lambda e: -e["magnitude"])[:limit]
        shakings = []
        without = []
        for event in strongest:
            bundle = await self._bundle(event["id"])
            if bundle is None:
                without.append(event["id"])
                continue
            shakings.append(
                shaking_facts(
                    bundle.grid,
                    longitude,
                    latitude,
                    uncertainty=bundle.uncertainty,
                    stations=bundle.stations,
                    radius_km=radius_km,
                    info=bundle.info,
                    place=place,
                )
            )
        found = history_facts(shakings)
        found.update(
            place=None if place is None else asdict(place),
            longitude=longitude,
            latitude=latitude,
            window={
                "start": stamp(start),
                "end": stamp(end),
                "min_magnitude": min_magnitude,
                "within_km": within_km,
                "events_in_catalogue": listed["count"],
                "limit": limit,
            },
            without_shakemap=without,
        )
        return found

    async def revision[K](
        self,
        event_id: str,
        points: Sequence[tuple[K, float, float]],
        min_pga_g: float,
        *,
        limit: int = 20,
    ) -> dict[str, Any]:
        """What changed between the two newest versions held of an event's map.

        Downloads the current version first. With fewer than two versions in
        the store there is nothing to compare, and the answer says so:
        INGV serves only the current one.
        """
        await fetch(self._client, self._store, event_id)
        held = self._store.versions(event_id)
        if len(held) < 2:
            return {
                "event": {"id": str(event_id)},
                "versions_held": held,
                "compared": None,
                "notes": [
                    "Fewer than two versions of this map are in the store: nothing to "
                    "compare. INGV serves only the current version; keep each one you "
                    "download and the next revision can be compared."
                ],
                "source": SOURCE,
                "rule": RULE,
            }
        old = await self._bundle(event_id, held[-2])
        new = await self._bundle(event_id, held[-1])
        assert old is not None and new is not None
        found = revision_facts(old.grid, new.grid, points, min_pga_g, limit=limit)
        found["versions_held"] = held
        return found


__all__ = [
    "ANSWER_RULES",
    "PLACES_SOURCE",
    "RANGE_PCT",
    "RULE",
    "RULE_IT",
    "SOURCE",
    "Facts",
    "describe",
    "history_facts",
    "parse_time",
    "place_facts",
    "revision_facts",
    "shaking_facts",
    "stamp",
]
