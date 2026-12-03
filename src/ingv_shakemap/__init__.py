"""ingv-shakemap: INGV earthquakes and ShakeMap ground shaking, from Python."""

from importlib.metadata import version

from ingv_shakemap.check import Misquote, check_facts, check_text
from ingv_shakemap.client import IngvClient
from ingv_shakemap.errors import GridError, IngvError
from ingv_shakemap.estimate import Estimate, bindi_2011_pga, estimate_pga, estimate_points
from ingv_shakemap.events import (
    FDSN_EVENT_URL,
    ITALY,
    Event,
    event_query,
    parse_events,
    shakemap_grid_url,
    shakemap_product_url,
)
from ingv_shakemap.facts import (
    ANSWER_RULES,
    Facts,
    describe,
    history_facts,
    parse_time,
    place_facts,
    revision_facts,
    shaking_facts,
)
from ingv_shakemap.grid import GridEvent, GridField, ShakeGrid, parse_grid, shaken_points
from ingv_shakemap.places import Place, find_place, places
from ingv_shakemap.products import (
    GroundMotionSummary,
    MapRun,
    ShakeMapInfo,
    Station,
    parse_info,
    parse_stations,
)
from ingv_shakemap.store import ShakeMapStore, fetch, is_newer, version_key
from ingv_shakemap.trust import (
    PgaValue,
    Trust,
    distance_km,
    nearest_stations,
    sample_pga,
    trust_at,
)

__version__ = version("ingv-shakemap")

__all__ = [
    "ANSWER_RULES",
    "FDSN_EVENT_URL",
    "ITALY",
    "Estimate",
    "Event",
    "Facts",
    "GridError",
    "GridEvent",
    "GridField",
    "GroundMotionSummary",
    "IngvClient",
    "IngvError",
    "MapRun",
    "Misquote",
    "PgaValue",
    "Place",
    "ShakeGrid",
    "ShakeMapInfo",
    "ShakeMapStore",
    "Station",
    "Trust",
    "__version__",
    "bindi_2011_pga",
    "check_facts",
    "check_text",
    "describe",
    "distance_km",
    "estimate_pga",
    "estimate_points",
    "event_query",
    "fetch",
    "find_place",
    "history_facts",
    "is_newer",
    "nearest_stations",
    "parse_events",
    "parse_grid",
    "parse_info",
    "parse_stations",
    "parse_time",
    "place_facts",
    "places",
    "revision_facts",
    "sample_pga",
    "shakemap_grid_url",
    "shakemap_product_url",
    "shaken_points",
    "shaking_facts",
    "trust_at",
    "version_key",
]
