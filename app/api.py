"""The page's small API, over the library: ``uvicorn --factory app.api:create_app``.

One municipality, one earthquake: what the town felt, how far to trust the
value, and the same town in the earthquakes before. Nothing else: no damage,
no landslides, no risk, no alert. Settings come from the environment (see
``app/README.md``).
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ingv_shakemap import (
    Facts,
    IngvClient,
    IngvError,
    Place,
    ShakeMapStore,
    __version__,
    describe,
    find_place,
    history_facts,
)
from ingv_shakemap.facts import RULE, RULE_IT, SOURCE

STATIC = Path(__file__).parent / "static"
DPC = "https://www.protezionecivile.gov.it/it/rischio/rischio-sismico/"
INGV = "https://terremoti.ingv.it/"
PLACES = "GeoNames (https://www.geonames.org/), CC BY 4.0"


class FreshStaticFiles(StaticFiles):
    """Static files the browser revalidates every time (ETag), so an update shows at once."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["cache-control"] = "no-cache"
        return response


def _number(environ: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(environ.get(name) or default)
    except ValueError:
        return default


def settings(environ: Mapping[str, str] = os.environ) -> dict[str, Any]:
    """The page's settings, each from its environment variable.

    The four numbers are choices of this page, shown on it: how far an
    epicentre may be, from what magnitude, since when, and the radius the
    stations are counted in. None is a property of the data.
    """
    code = (environ.get("INGV_SHAKEMAP_COMUNE") or "057002").zfill(6)
    return {
        "ente": environ.get("INGV_SHAKEMAP_ENTE") or "Scuotimento sismico nel Comune",
        "comune": code if find_place(code) else "057002",
        "tiles": environ.get("INGV_SHAKEMAP_TILES")
        or "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "tiles_credit": environ.get("INGV_SHAKEMAP_TILES_CREDIT")
        or '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        "within_km": _number(environ, "INGV_SHAKEMAP_WITHIN_KM", 100.0),
        "min_magnitude": _number(environ, "INGV_SHAKEMAP_MIN_MAGNITUDE", 5.0),
        "since": environ.get("INGV_SHAKEMAP_SINCE") or "1985-01-01",
        "radius_km": _number(environ, "INGV_SHAKEMAP_RADIUS_KM", 20.0),
        "limit": int(_number(environ, "INGV_SHAKEMAP_LIMIT", 6.0)),
        "data": environ.get("INGV_SHAKEMAP_DATA") or None,
    }


def create_app(facts: Facts | None = None, config: dict[str, Any] | None = None) -> Starlette:
    """The application; ``facts`` and ``config`` can be given for tests."""
    config = config or settings()
    state: dict[str, Any] = {"facts": facts, "client": None}

    def found() -> Facts:
        if state["facts"] is None:
            state["client"] = IngvClient()
            state["facts"] = Facts(
                state["client"], store=ShakeMapStore(config["data"]), keep=config["limit"]
            )
        ready: Facts = state["facts"]
        return ready

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        yield
        if state["client"] is not None:
            await state["client"].aclose()

    def place_of(request: Request) -> Place | None:
        code = str(request.path_params["code"])
        matches = find_place(code) if code.isdigit() else []
        return matches[0] if matches else None

    async def guarded(
        request: Request, call: Callable[[Request, Place], Awaitable[Any]]
    ) -> Response:
        place = place_of(request)
        if place is None:
            return JSONResponse({"error": "Comune non trovato"}, 404)
        try:
            return JSONResponse(await call(request, place))
        except (IngvError, ValueError) as exc:
            return JSONResponse({"error": "INGV non ha risposto", "detail": str(exc)}, 502)

    async def health(_request: Request) -> Response:
        return JSONResponse({"status": "ok", "version": __version__})

    async def config_route(_request: Request) -> Response:
        shown = {k: v for k, v in config.items() if k != "data"}
        return JSONResponse(
            {
                **shown,
                "rule": RULE_IT,
                "rule_en": RULE,
                "source": SOURCE,
                "places": PLACES,
                "dpc": DPC,
                "ingv": INGV,
                "version": __version__,
            }
        )

    async def find(request: Request) -> Response:
        text = request.query_params.get("q", "").strip()
        return JSONResponse(
            [asdict(p) for p in find_place(text, limit=8)] if len(text) >= 2 else []
        )

    async def comune(request: Request) -> Response:
        async def run(_r: Request, place: Place) -> Any:
            return asdict(place)

        return await guarded(request, run)

    async def earthquakes(request: Request) -> Response:
        async def run(_r: Request, place: Place) -> Any:
            listed = await found().events(
                datetime.fromisoformat(config["since"]).replace(tzinfo=UTC),
                datetime.now(UTC),
                min_magnitude=config["min_magnitude"],
                longitude=place.longitude,
                latitude=place.latitude,
                within_km=config["within_km"],
            )
            # The strongest first: those are the ones the page reads the maps of.
            listed["events"].sort(key=lambda e: -e["magnitude"])
            listed["events"] = listed["events"][: config["limit"]]
            listed["limit"] = config["limit"]
            return listed

        return await guarded(request, run)

    async def shaking_of(event: str, place: Place) -> dict[str, Any]:
        return await found().shaking(
            event, place.longitude, place.latitude, radius_km=config["radius_km"], place=place
        )

    async def shaking(request: Request) -> Response:
        async def run(r: Request, place: Place) -> Any:
            event = str(r.path_params["event"])
            answer = await shaking_of(event, place)
            if answer["shakemap"]:
                answer["text"] = describe(answer, language="it")
                near = await found().stations_near(
                    event, place.longitude, place.latitude, config["radius_km"]
                )
                answer["stations"] = near["stations"]
            return answer

        return await guarded(request, run)

    async def history(request: Request) -> Response:
        async def run(r: Request, place: Place) -> Any:
            wanted = [e for e in r.query_params.get("events", "").split(",") if e.isalnum()]
            shakings, without = [], []
            for event in wanted[: config["limit"]]:
                answer = await shaking_of(event, place)
                if answer["shakemap"]:
                    shakings.append(answer)
                else:
                    without.append(event)
            answer = history_facts(shakings)
            answer["place"] = asdict(place)
            answer["without_shakemap"] = without
            return answer

        return await guarded(request, run)

    routes = [
        Route("/api/health", health),
        Route("/api/config", config_route),
        Route("/api/find", find),
        Route("/api/comune/{code}", comune),
        Route("/api/comune/{code}/terremoti", earthquakes),
        Route("/api/comune/{code}/terremoti/{event}", shaking),
        Route("/api/comune/{code}/storia", history),
        Mount("/", FreshStaticFiles(directory=STATIC, html=True), name="static"),
    ]
    return Starlette(routes=routes, lifespan=lifespan)
