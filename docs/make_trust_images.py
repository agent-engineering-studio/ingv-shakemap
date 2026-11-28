"""Draw the two figures about trust, from the maps of the benchmark.

    uv run --group docs python docs/make_trust_images.py

``records-<lang>.png``: the map read at every station that recorded, against
the record. ``amatrice-<lang>.png``: the town of Amatrice in three
earthquakes, each with its 68 % range. English for the documentation, Italian
for the article of the Open Data column. Offline: the data is in
``benchmarks/maps``.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from benchmarks.bench import load  # noqa: E402
from ingv_shakemap import find_place, history_facts, shaking_facts  # noqa: E402
from ingv_shakemap.trust import recording  # noqa: E402

OUT = ROOT / "docs" / "images"
INK, BLUE, RED = "#17324d", "#0066cc", "#d1344c"

TEXT = {
    "en": {
        "names": {
            "1895389": "L'Aquila 2009",
            "772691": "Emilia 2012",
            "7073641": "Amatrice 2016",
            "8863681": "Norcia 2016",
            "47606532": "Tyrrhenian 2026",
        },
        "x": "recorded by the station (g)",
        "y": "read on the map at the station (g)",
        "title": "INGV's ShakeMap against the records of {n} stations",
        "equal": "map = record",
        "twice": "twice, half",
        "amt": "AMT, Amatrice:\n0.868 g recorded,\n0.514 g on the map",
        "town": "Amatrice in three earthquakes: the estimate and its 68 % range",
        "axis": "peak ground acceleration at the town (g)",
        "source": "Data: INGV ShakeMap, read with ingv-shakemap.",
    },
    "it": {
        "names": {
            "1895389": "L'Aquila 2009",
            "772691": "Emilia 2012",
            "7073641": "Amatrice 2016",
            "8863681": "Norcia 2016",
            "47606532": "Tirreno 2026",
        },
        "x": "registrato dalla stazione (g)",
        "y": "letto sulla mappa nel punto della stazione (g)",
        "title": "La ShakeMap di INGV contro le registrazioni di {n} stazioni",
        "equal": "mappa = registrazione",
        "twice": "il doppio, la metà",
        "amt": "AMT, Amatrice:\n0,868 g registrati,\n0,514 g sulla mappa",
        "town": "Amatrice in tre terremoti: la stima e l'intervallo al 68 %",
        "axis": "accelerazione di picco nel centro abitato (g)",
        "source": "Dati: ShakeMap INGV, letti con ingv-shakemap.",
    },
}


def records(lang: str) -> None:
    t = TEXT[lang]
    fig, ax = plt.subplots(figsize=(7, 6.4), dpi=150)
    total = 0
    amt = None
    for quake in load():
        stations = recording(quake.stations)
        read = quake.grid.sample_g(
            "PGA", [s.longitude for s in stations], [s.latitude for s in stations]
        )
        pairs = [
            (s.pga_g, float(v), s.id)
            for s, v in zip(stations, read, strict=True)
            if s.pga_g is not None and not math.isnan(v)
        ]
        total += len(pairs)
        if quake.id == "7073641":
            amt = next(p for p in pairs if p[2] == "IT.AMT")
        ax.loglog(
            [p[0] for p in pairs],
            [p[1] for p in pairs],
            "o",
            markersize=5,
            alpha=0.75,
            label=f"{t['names'][quake.id]} ({len(pairs)})",
        )
    line = [8e-4, 1.6]
    ax.loglog(line, line, "-", color=INK, linewidth=1, label=t["equal"])
    ax.loglog(line, [2 * v for v in line], ":", color=INK, linewidth=0.9, label=t["twice"])
    ax.loglog(line, [v / 2 for v in line], ":", color=INK, linewidth=0.9)
    if amt is not None:
        ax.annotate(
            t["amt"],
            (amt[0], amt[1]),
            xytext=(0.012, 0.45),
            fontsize=9,
            color=INK,
            arrowprops={"arrowstyle": "->", "color": INK, "linewidth": 0.8},
        )
    ax.set_xlim(line)
    ax.set_ylim(line)
    ax.set_xlabel(t["x"])
    ax.set_ylabel(t["y"])
    ax.set_title(t["title"].format(n=total), fontsize=11)
    ax.legend(fontsize=8, loc="lower right")
    ax.grid(True, which="major", linewidth=0.3, alpha=0.5)
    fig.text(0.01, 0.01, t["source"], fontsize=7, color="#5c6f82")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(OUT / f"records-{lang}.png")
    plt.close(fig)


def amatrice(lang: str) -> None:
    t = TEXT[lang]
    place = find_place("Amatrice")[0]
    quakes = {q.id: q for q in load()}
    history = history_facts(
        shaking_facts(
            quakes[e].grid,
            place.longitude,
            place.latitude,
            uncertainty=quakes[e].uncertainty,
            stations=quakes[e].stations,
            place=place,
        )
        for e in ("1895389", "7073641", "8863681")
    )
    events = history["events"][::-1]
    fig, ax = plt.subplots(figsize=(7.5, 2.9), dpi=150)
    comma = (lambda v: f"{v:.3f}".replace(".", ",")) if lang == "it" else (lambda v: f"{v:.3f}")
    for i, e in enumerate(events):
        ax.plot([e["pga_low_g"], e["pga_high_g"]], [i, i], color=INK, linewidth=2)
        ax.plot(e["pga_g"], i, "o", color=BLUE, markersize=10)
        ax.annotate(
            f"{comma(e['pga_g'])} g",
            (e["pga_g"], i),
            xytext=(0, 9),
            textcoords="offset points",
            ha="center",
            fontsize=8,
            color=INK,
        )
    labels = [
        f"{t['names'].get(e['event']['id'], '')}\n{e['event']['time'][:10]}, M {e['event']['magnitude']}"
        for e in events
    ]
    ax.set_yticks(range(len(events)), labels, fontsize=8)
    ax.set_ylim(-0.6, len(events) - 0.3)
    ax.set_xlim(0, 0.9)
    ax.set_xlabel(t["axis"], fontsize=9)
    ax.set_title(t["town"], fontsize=10)
    ax.grid(True, axis="x", linewidth=0.3, alpha=0.5)
    fig.text(0.01, 0.01, t["source"], fontsize=7, color="#5c6f82")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(OUT / f"amatrice-{lang}.png")
    plt.close(fig)


def main() -> int:
    for lang in TEXT:
        records(lang)
        amatrice(lang)
    for path in sorted(OUT.glob("*-??.png")):
        print(f"{path.relative_to(ROOT)}: {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
