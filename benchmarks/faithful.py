"""How faithfully a text quotes the facts: numbers invented, in the wrong unit, rounded.

    uv run python -m benchmarks.faithful            # the table
    uv run python -m benchmarks.faithful --check    # CI: the hand answers score as written
    uv run python -m benchmarks.faithful --facts ID # the facts of one case, as JSON

**The set** (``faithful.json``): questions, the tool that answers each, and
answers written by hand, one faithful and one with known faults. The facts
are computed by the library on the maps of the benchmark when the set runs,
so a change in a number shows here. ``--check`` fails when
:func:`ingv_shakemap.check.check_text` does not find exactly the faults
written in ``expect``: it tests the checker, not a model. It also checks that
the note the library writes by itself (:func:`ingv_shakemap.facts.describe`)
has no fault, in both languages.

**A model's answers** are not here. Asking a model costs money and needs an
API key: it is done only after an explicit yes, and its answers are then
added to the set with ``by`` naming the model.

The ``revision`` case compares the map of the benchmark with a copy of it
changed by code (see ``_older``): INGV serves only the current version of a
map, so no real pair of versions was at hand.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Any

from benchmarks.bench import Quake, load
from ingv_shakemap import (
    ShakeGrid,
    check_text,
    describe,
    history_facts,
    places,
    revision_facts,
    shaking_facts,
)

HERE = Path(__file__).parent


def _shaking(quake: Quake, istat: str, radius_km: float | None) -> dict[str, Any]:
    place = next(p for p in places() if p.istat == istat)
    return shaking_facts(
        quake.grid,
        place.longitude,
        place.latitude,
        uncertainty=quake.uncertainty,
        stations=quake.stations,
        radius_km=radius_km,
        info=quake.info,
        place=place,
    )


def _older(grid: ShakeGrid, factor: float, east_of: float) -> ShakeGrid:
    """``grid`` as an invented earlier version: the PGA east of a meridian times ``factor``."""
    lons, _ = grid.points()
    values = grid.values.copy()
    column = grid.fields["PGA"].index
    values[:, :, column] = values[:, :, column] * (1 + (factor - 1) * (lons >= east_of))
    return dataclasses.replace(grid, values=values, version="4")


def facts(case: dict[str, Any], quakes: dict[str, Quake]) -> dict[str, Any]:
    args = case["args"]
    if case["tool"] == "shaking":
        return _shaking(quakes[args["event"]], args["istat"], args.get("radius_km"))
    if case["tool"] == "history":
        return history_facts(
            _shaking(quakes[e], args["istat"], args.get("radius_km")) for e in args["events"]
        )
    if case["tool"] == "revision":
        new = quakes[args["event"]].grid
        old = _older(new, args["factor"], args["east_of"])
        by_code = {p.istat: p for p in places()}
        points = [
            (by_code[c].name, by_code[c].longitude, by_code[c].latitude) for c in args["places"]
        ]
        return revision_facts(old, new, points, args["min_pga_g"])
    raise ValueError(f"unknown tool {case['tool']!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if a hand answer scores wrong")
    parser.add_argument("--facts", metavar="ID", help="print the facts of one case and stop")
    args = parser.parse_args(argv)
    cases = json.loads((HERE / "faithful.json").read_text(encoding="utf-8"))["cases"]
    quakes = {q.id: q for q in load()}
    if args.facts:
        case = next(c for c in cases if c["id"] == args.facts)
        print(json.dumps(facts(case, quakes), indent=2, ensure_ascii=False))
        return 0
    wrong = 0
    total = 0
    for case in cases:
        found = facts(case, quakes)
        print(f"{case['id']}: {case['question']}")
        answers = list(case["answers"])
        if case["tool"] == "shaking":
            answers += [
                {"by": f"describe, {lang}", "text": describe(found, language=lang), "expect": []}
                for lang in ("en", "it")
            ]
        for answer in answers:
            total += 1
            got = [
                [m.text, m.fault]
                for m in check_text(answer["text"], found, question=case["question"])
            ]
            ok = got == answer["expect"]
            wrong += not ok
            faults = ", ".join(f"{t} ({f})" for t, f in got) or "no fault"
            print(f"  {'✓' if ok else '✗'} {answer['by']:<16} {faults}")
            if not ok:
                print(f"      expected: {answer['expect']}")
    print(f"\n{total - wrong} of {total} answers scored as expected")
    return 1 if args.check and wrong else 0


if __name__ == "__main__":
    sys.exit(main())
