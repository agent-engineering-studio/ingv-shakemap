"""Run the benchmark of known earthquakes.

    uv run python -m benchmarks.run            # the tables
    uv run python -m benchmarks.run --check    # CI: the gates, and nothing moved
    uv run python -m benchmarks.run --record   # write results.json again

``--check`` fails when a reader of the library is off the records by a factor
of 2 at more than 5 stations in 100, when a wrong reader passes, or when any
number differs from ``results.json``: a change in what the library reads at
Amatrice must be a decision, not an accident.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from benchmarks.bench import READERS, RESULTS, RIGHT, Quake, against_stations, load
from ingv_shakemap import places, shaking_facts

#: The gate: this share of the stations within a factor of 2 of the record.
GATE = 0.95
#: The radius the place facts count stations in. A choice of the benchmark.
RADIUS_KM = 20.0

_KEPT = (
    "pga_g",
    "pga_low_g",
    "pga_high_g",
    "sigma_ln_pga",
    "pgv_cm_s",
    "mmi",
    "sigma_mmi",
)


def place_rows(quake: Quake) -> dict[str, Any]:
    by_code = {p.istat: p for p in places()}
    found = {}
    for code in quake.places:
        place = by_code[code]
        facts = shaking_facts(
            quake.grid,
            place.longitude,
            place.latitude,
            uncertainty=quake.uncertainty,
            stations=quake.stations,
            radius_km=RADIUS_KM,
            info=quake.info,
            place=place,
        )
        row = {"name": place.name, **{k: facts[k] for k in _KEPT}}
        near = facts["nearest_station"]
        row["nearest_station"] = None if near is None else near["id"]
        row["nearest_station_km"] = None if near is None else near["distance_km"]
        row["recorded_pga_g"] = None if near is None else near["recorded_pga_g"]
        row["stations_within_20_km"] = facts["stations_within"]["count"]
        found[code] = row
    return found


def compute() -> dict[str, Any]:
    found: dict[str, Any] = {}
    for quake in load():
        found[quake.id] = {
            "name": quake.name,
            "map_version": quake.info.version,
            "map_status": quake.info.map_status,
            "readers": {name: against_stations(quake, r) for name, r in READERS.items()},
            "places": place_rows(quake),
        }
    return found


def gates(results: dict[str, Any]) -> list[str]:
    """What is wrong, as sentences. Empty: every gate holds."""
    wrong = []
    for event, result in results.items():
        for name, stats in result["readers"].items():
            passes = stats["within_factor_2"] >= GATE
            if name in RIGHT and not passes:
                wrong.append(
                    f"{event}: {name} is within a factor of 2 at {stats['within_factor_2']:.0%} "
                    f"of the stations, under {GATE:.0%}"
                )
            if name not in RIGHT and passes:
                wrong.append(f"{event}: the wrong reader {name!r} passes the gate")
    return wrong


def text(results: dict[str, Any]) -> str:
    lines = []
    for event, result in results.items():
        lines.append(f"{result['name']} (event {event}, map version {result['map_version']})")
        lines.append(
            f"  {'reader':<16} {'stations':>8} {'typical':>8} {'map/record':>10} "
            f"{'within x2':>10} {'in range':>9}"
        )
        for name, s in result["readers"].items():
            lines.append(
                f"  {name:<16} {s['stations']:>8} {'x' + format(s['median_factor'], '.2f'):>8} "
                f"{s['median_ratio']:>10.2f} {s['within_factor_2']:>10.0%} "
                f"{s['within_stated_range']:>9.0%}"
            )
        for row in result["places"].values():
            lines.append(
                f"  {row['name']:<22} {row['pga_g']:.4f} g "
                f"({row['pga_low_g']:.4f} to {row['pga_high_g']:.4f}), intensity {row['mmi']}, "
                f"nearest record {row['nearest_station_km']} km"
            )
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail on a gate or a changed number")
    parser.add_argument("--record", action="store_true", help="write results.json again")
    args = parser.parse_args(argv)
    results = compute()
    print(text(results))
    wrong = gates(results)
    for line in wrong:
        print(f"GATE: {line}", file=sys.stderr)
    if args.record:
        RESULTS.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", "utf-8")
        print(f"written {RESULTS}")
        return 1 if wrong else 0
    if args.check:
        frozen = json.loads(RESULTS.read_text(encoding="utf-8"))
        if frozen != results:
            for event in results:
                if frozen.get(event) != results[event]:
                    print(f"CHANGED: event {event} differs from results.json", file=sys.stderr)
            return 1
        return 1 if wrong else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
