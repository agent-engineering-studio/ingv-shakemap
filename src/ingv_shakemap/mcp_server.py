"""The MCP server: INGV's earthquakes and ShakeMaps as tools an assistant can call.

    pip install "ingv-shakemap[mcp]"
    ingv-shakemap-mcp                                # on standard input and output
    ingv-shakemap-mcp --transport streamable-http    # http://127.0.0.1:8774/mcp

The tools are the methods of :class:`ingv_shakemap.facts.Facts`, and ``check``
is :func:`ingv_shakemap.check.check_text`. Every answer names the event, the
version and the status of the map it was read from. Over HTTP the endpoint is
``/mcp`` and ``GET /health`` answers ``{"status": "ok"}``. Every option also
reads its environment variable (``INGV_SHAKEMAP_MCP_TRANSPORT``, ``..._HOST``,
``..._PORT``, ``..._ALLOWED_HOSTS``).

A ShakeMap is 5 to 18 MB: the first question about an earthquake downloads
it into the store (``$DATA_ROOT/ingv-shakemap`` or ``~/.cache/ingv-shakemap``),
the next ones read it from there.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, cast

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ingv_shakemap.check import check_text
from ingv_shakemap.client import IngvClient
from ingv_shakemap.errors import IngvError
from ingv_shakemap.facts import RULE, Facts
from ingv_shakemap.places import find_place as _find_place
from ingv_shakemap.store import ShakeMapStore

#: The port of the HTTP transport, when none is given.
PORT = 8774

INSTRUCTIONS = f"""\
Earthquakes of the INGV catalogue and the ground shaking of INGV's ShakeMaps
(Italy): peak ground acceleration (PGA), peak velocity (PGV) and intensity at
a place, with how far the value can be trusted.

Rules for every answer:
- Quote numbers only from the tools, with their units. PGA is in g
  (`pga_g`). INGV's files are in percent of g: 48.6 %g is 0.486 g. Never mix
  the two.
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
- Before answering in words, you can pass your text and the facts to `check`.
"""


def create_server(
    client: IngvClient | None = None,
    *,
    store: ShakeMapStore | None = None,
) -> MCPServer[Any]:
    """The MCP server with its six tools. ``client`` and ``store`` can be given for tests."""
    from ingv_shakemap import __version__

    state: dict[str, Any] = {"client": client, "facts": None}

    def facts() -> Facts:
        if state["facts"] is None:
            if state["client"] is None:
                state["client"] = IngvClient()
            state["facts"] = Facts(state["client"], store=store)
        found: Facts = state["facts"]
        return found

    @asynccontextmanager
    async def lifespan(_: MCPServer[Any]) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if client is None and state["client"] is not None:
                await state["client"].aclose()

    server: MCPServer[Any] = MCPServer(
        name="ingv-shakemap",
        title="INGV earthquakes and ShakeMap ground shaking (Italy)",
        instructions=INSTRUCTIONS,
        website_url="https://agentengineering.it/ingv-shakemap/",
        version=__version__,
        lifespan=lifespan,
    )

    @server.tool()
    def find_place(name: str, limit: int = 5) -> dict[str, Any]:
        """The Italian municipalities a name matches, with the position of their town.

        ``name``: a name, a part of one, or an ISTAT code; "Castro (LE)" picks
        the province. Use the ``longitude`` and ``latitude`` of the answer
        with ``shaking`` and ``history``.
        """
        found = _find_place(name, limit=limit)
        return {
            "places": [asdict(p) for p in found],
            "source": "GeoNames (https://www.geonames.org/), CC BY 4.0",
            "notes": ["The position is the town that is the seat of the municipality."],
        }

    @server.tool()
    async def events(
        start: str,
        end: str,
        min_magnitude: float,
        longitude: float | None = None,
        latitude: float | None = None,
        within_km: float | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """The earthquakes of the INGV catalogue in a window, newest first.

        ``start`` and ``end``: ISO 8601 (a date alone is midnight UTC). With
        ``longitude``, ``latitude`` and ``within_km``, only those with the
        epicentre within that distance. The ``id`` of an event is what
        ``shaking`` asks for.
        """
        return await _guard(
            facts().events(
                _time(start),
                _time(end),
                min_magnitude=min_magnitude,
                longitude=longitude,
                latitude=latitude,
                within_km=within_km,
                limit=limit,
            )
        )

    @server.tool()
    async def shaking(
        event_id: str, longitude: float, latitude: float, radius_km: float | None = None
    ) -> dict[str, Any]:
        """What a point felt in an earthquake, and how far to trust it.

        Answers the PGA in g with its range, the PGV, the intensity, the
        nearest station that recorded and its distance, the stations within
        ``radius_km`` if given, and the version and status of the map.
        ``shakemap: false``: INGV has no map for the event. ``in_map:
        false``: the map does not reach the point. Neither is zero shaking.
        """
        return await _guard(facts().shaking(event_id, longitude, latitude, radius_km=radius_km))

    @server.tool()
    async def history(
        longitude: float,
        latitude: float,
        start: str,
        end: str,
        min_magnitude: float,
        within_km: float,
        limit: int = 5,
    ) -> dict[str, Any]:
        """A point in the strongest earthquakes around it, ranked by PGA.

        Takes the ``limit`` strongest events of the window with the epicentre
        within ``within_km`` and reads each ShakeMap at the point. The first
        call downloads each map (5 to 18 MB): keep ``limit`` small. Not every
        earthquake the place felt is here.
        """
        return await _guard(
            facts().history(
                longitude,
                latitude,
                start=_time(start),
                end=_time(end),
                min_magnitude=min_magnitude,
                within_km=within_km,
                limit=limit,
            )
        )

    @server.tool()
    async def revision(
        event_id: str, points: list[tuple[str, float, float]], min_pga_g: float
    ) -> dict[str, Any]:
        """What changed at your points between the two newest versions of a map.

        ``points``: ``[[name, longitude, latitude], ...]``. ``min_pga_g``: the
        threshold you act on. INGV serves only the current version: the
        comparison needs an earlier one in this server's store, and the
        answer says when there is none.
        """
        return await _guard(facts().revision(event_id, points, min_pga_g))

    @server.tool()
    def check(text: str, facts: dict[str, Any], question: str = "") -> dict[str, Any]:
        """Check a text against the facts of a tool: numbers invented, in the wrong unit, rounded.

        ``facts``: the answer of ``shaking``, ``history`` or ``revision``.
        Empty ``misquotes`` means every number is a fact of its unit; it does
        not prove the number is said of the right place.
        """
        found = check_text(text, facts, question=question)
        return {"misquotes": [asdict(m) for m in found], "faithful": not found}

    async def health(_request: Request) -> Response:
        """``GET /health`` over HTTP, for container healthchecks."""
        return JSONResponse({"status": "ok", "server": "ingv-shakemap", "version": __version__})

    # custom_route is untyped in the SDK: register the typed handler through a cast.
    route = cast(Callable[[Any], Any], server.custom_route("/health", methods=["GET"]))
    route(health)

    return server


def _time(text: str) -> datetime:
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ToolError(f"not a date or a time in ISO 8601: {text!r}") from exc
    return at if at.tzinfo else at.replace(tzinfo=UTC)


async def _guard[T](call: Awaitable[T]) -> T:
    """What the library refuses, as an error the agent can read and act on."""
    try:
        return await call
    except (IngvError, ValueError) as exc:
        raise ToolError(str(exc)) from exc


def options(
    argv: Sequence[str] | None = None, environ: Mapping[str, str] = os.environ
) -> argparse.Namespace:
    """The command line of ``ingv-shakemap-mcp``, each default from its environment variable."""
    top = argparse.ArgumentParser(
        prog="ingv-shakemap-mcp", description="INGV ShakeMaps as an MCP server."
    )
    top.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default=environ.get("INGV_SHAKEMAP_MCP_TRANSPORT", "stdio"),
        help="stdio (default) or streamable-http, served at /mcp",
    )
    top.add_argument(
        "--host",
        default=environ.get("INGV_SHAKEMAP_MCP_HOST", "127.0.0.1"),
        help="HTTP address (default 127.0.0.1; 0.0.0.0 in a container)",
    )
    top.add_argument(
        "--port", type=int, default=int(environ.get("INGV_SHAKEMAP_MCP_PORT", str(PORT)))
    )
    top.add_argument(
        "--allowed-host",
        action="append",
        default=[
            h.strip()
            for h in environ.get("INGV_SHAKEMAP_MCP_ALLOWED_HOSTS", "").split(",")
            if h.strip()
        ],
        metavar="HOST[:PORT]",
        help="accept only these Host headers (DNS rebinding protection); repeatable",
    )
    return top.parse_args(argv)


def http_options(args: argparse.Namespace) -> dict[str, Any]:
    """The keyword arguments of ``MCPServer.run`` for the HTTP transport."""
    found: dict[str, Any] = {"host": args.host, "port": args.port, "streamable_http_path": "/mcp"}
    if args.allowed_host:
        from mcp.server.transport_security import TransportSecuritySettings

        found["transport_security"] = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(args.allowed_host),
        )
    return found


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - runs a server
    """Entry point of ``ingv-shakemap-mcp``."""
    args = options(argv)
    if args.transport == "stdio":
        create_server().run("stdio")
    else:
        create_server().run("streamable-http", **http_options(args))


__all__ = ["INSTRUCTIONS", "PORT", "create_server", "http_options", "main", "options"]
