"""The command line: ``ingv-shakemap``.

    ingv-shakemap places Amatrice
    ingv-shakemap events --days 30 --min-magnitude 4
    ingv-shakemap shaking 7073641 --place Amatrice --radius-km 20
    ingv-shakemap shaking 7073641 --place Amatrice --text it
    ingv-shakemap history --place Amatrice --since 2009-01-01 --min-magnitude 5.5 --within-km 60
    ingv-shakemap fetch 7073641 8863681
    ingv-shakemap versions
    ingv-shakemap revision 47606532 --place Ustica --place Palermo --min-pga-g 0.004
    ingv-shakemap check answer.txt --facts facts.json
    ingv-shakemap mcp

Every command prints JSON (``shaking --text`` prints a sentence). The maps
downloaded are kept, one folder per version, in ``--data`` (default
``$DATA_ROOT/ingv-shakemap``, or ``~/.cache/ingv-shakemap``).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ingv_shakemap.check import check_text
from ingv_shakemap.client import IngvClient
from ingv_shakemap.errors import IngvError
from ingv_shakemap.facts import Facts, describe
from ingv_shakemap.places import Place, find_place
from ingv_shakemap.store import ShakeMapStore, fetch


def _time(text: str) -> datetime:
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a date or a time in ISO 8601: {text!r}") from exc
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _where(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--place", help="a municipality: a name, 'Castro (LE)' or an ISTAT code")
    parser.add_argument("--lon", type=float, help="longitude, instead of --place")
    parser.add_argument("--lat", type=float, help="latitude, instead of --place")


def _parser() -> argparse.ArgumentParser:
    from ingv_shakemap import __version__

    top = argparse.ArgumentParser(
        prog="ingv-shakemap",
        description="INGV earthquakes and the ground shaking of its ShakeMaps, at a place.",
    )
    top.add_argument("--version", action="version", version=f"ingv-shakemap {__version__}")
    top.add_argument("--data", type=Path, help="where the maps are kept (see --help of fetch)")
    sub = top.add_subparsers(dest="command", required=True)

    p = sub.add_parser("places", help="the municipalities a name matches")
    p.add_argument("name")
    p.add_argument("--limit", type=int, default=10)

    p = sub.add_parser("events", help="the earthquakes of the INGV catalogue in a window")
    p.add_argument("--start", type=_time, help="ISO 8601; default: --days before --end")
    p.add_argument("--end", type=_time, help="ISO 8601; default: now")
    p.add_argument("--days", type=float, default=30.0, help="the window, without --start")
    p.add_argument("--min-magnitude", type=float, required=True)
    p.add_argument("--within-km", type=float, help="only epicentres this near the place")
    p.add_argument("--limit", type=int)
    _where(p)

    p = sub.add_parser(
        "shaking", help="what a place felt in an earthquake, and how far to trust it"
    )
    p.add_argument("event", help="the event id of the INGV catalogue")
    p.add_argument("--radius-km", type=float, help="count the recording stations within it")
    p.add_argument("--text", choices=("en", "it"), help="a sentence instead of JSON")
    _where(p)

    p = sub.add_parser("history", help="a place in the strongest earthquakes around it")
    p.add_argument("--since", type=_time, required=True, help="ISO 8601")
    p.add_argument("--until", type=_time, help="ISO 8601; default: now")
    p.add_argument("--min-magnitude", type=float, required=True)
    p.add_argument("--within-km", type=float, required=True, help="how far an epicentre may be")
    p.add_argument("--limit", type=int, default=5, help="how many maps to read (5 to 18 MB each)")
    p.add_argument("--radius-km", type=float)
    _where(p)

    p = sub.add_parser("fetch", help="download the current ShakeMap of events, keeping versions")
    p.add_argument("event", nargs="+")

    p = sub.add_parser("versions", help="the versions kept of each event")
    p.add_argument("event", nargs="*")

    p = sub.add_parser("revision", help="what changed between the two newest versions kept")
    p.add_argument("event")
    p.add_argument("--place", action="append", required=True, help="a municipality; repeatable")
    p.add_argument("--min-pga-g", type=float, required=True, help="the threshold you act on")

    p = sub.add_parser("check", help="check a text against facts: invented, wrong unit, rounded")
    p.add_argument("text", help="a file with the text, or - for standard input")
    p.add_argument("--facts", type=Path, required=True, help="the JSON a command printed")
    p.add_argument("--question", default="")

    sub.add_parser("mcp", help="the MCP server, on standard input and output")
    return top


def _one(name: str) -> Place:
    found = find_place(name, limit=6)
    if not found:
        raise IngvError(f"no municipality matches {name!r}")
    exact = [p for p in found if p.name.casefold() == name.strip().casefold()]
    if len(exact) == 1 or len(found) == 1:
        return (exact or found)[0]
    names = ", ".join(f"{p.name} ({p.province})" for p in found)
    raise IngvError(f"{name!r} matches several municipalities: {names}. Add the province.")


def _position(args: argparse.Namespace) -> tuple[float, float, Place | None]:
    if args.place:
        place = _one(args.place)
        return place.longitude, place.latitude, place
    if args.lon is None or args.lat is None:
        raise IngvError("give --place, or --lon and --lat")
    return args.lon, args.lat, None


async def _run(args: argparse.Namespace, client: IngvClient) -> Any:
    store = ShakeMapStore(args.data)
    facts = Facts(client, store=store)
    if args.command == "events":
        end = args.end or datetime.now(UTC)
        start = args.start or end - timedelta(days=args.days)
        lon = lat = None
        if args.place or args.lon is not None:
            lon, lat, _ = _position(args)
        return await facts.events(
            start,
            end,
            min_magnitude=args.min_magnitude,
            longitude=lon,
            latitude=lat,
            within_km=args.within_km,
            limit=args.limit,
        )
    if args.command == "shaking":
        lon, lat, place = _position(args)
        found = await facts.shaking(args.event, lon, lat, radius_km=args.radius_km, place=place)
        if args.text and found["shakemap"]:
            return describe(found, language=args.text)
        return found
    if args.command == "history":
        lon, lat, place = _position(args)
        return await facts.history(
            lon,
            lat,
            start=args.since,
            end=args.until or datetime.now(UTC),
            min_magnitude=args.min_magnitude,
            within_km=args.within_km,
            limit=args.limit,
            radius_km=args.radius_km,
            place=place,
        )
    if args.command == "fetch":
        found = {}
        for event in args.event:
            version = await fetch(client, store, event)
            found[event] = {
                "version": version,
                "versions_held": store.versions(event),
                "folder": str(store.root / event) if version is not None else None,
            }
        return found
    assert args.command == "revision"
    picked = [_one(name) for name in args.place]
    points = [(p.name, p.longitude, p.latitude) for p in picked]
    return await facts.revision(args.event, points, args.min_pga_g)


def _local(args: argparse.Namespace) -> Any:
    if args.command == "places":
        return [asdict(p) for p in find_place(args.name, limit=args.limit)]
    if args.command == "versions":
        store = ShakeMapStore(args.data)
        return {e: store.versions(e) for e in (args.event or store.events())}
    assert args.command == "check"
    text = sys.stdin.read() if args.text == "-" else Path(args.text).read_text(encoding="utf-8")
    facts = json.loads(args.facts.read_text(encoding="utf-8"))
    found = check_text(text, facts, question=args.question)
    return {"misquotes": [asdict(m) for m in found], "faithful": not found}


async def _network(args: argparse.Namespace, client: IngvClient | None) -> Any:
    if client is not None:
        return await _run(args, client)
    async with IngvClient() as own:
        return await _run(args, own)


def main(argv: Sequence[str] | None = None, *, client: IngvClient | None = None) -> int:
    """Entry point of ``ingv-shakemap``. ``client`` can be given for tests."""
    args = _parser().parse_args(argv)
    if args.command == "mcp":  # pragma: no cover - runs a server
        from ingv_shakemap.mcp_server import main as serve

        serve([])
        return 0
    try:
        if args.command in ("places", "versions", "check"):
            found = _local(args)
        else:
            found = asyncio.run(_network(args, client))
    except (IngvError, ValueError, OSError) as exc:
        print(f"ingv-shakemap: {exc}", file=sys.stderr)
        return 1
    if isinstance(found, str):
        print(found)
    else:
        print(json.dumps(found, indent=2, ensure_ascii=False))
    if args.command == "check":
        return 0 if found["faithful"] else 2
    return 0


__all__ = ["main"]
