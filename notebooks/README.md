# Notebooks

Four notebooks, in order. The first three run offline, on the windows of
INGV's maps kept in `benchmarks/maps`; the fourth needs the network.

| | Notebook | What it shows |
|---|---|---|
| 1 | [`01_what_a_town_felt.ipynb`](01_what_a_town_felt.ipynb) | Amatrice on 24 August 2016: the value at the town, the unit trap (percent of g), the towns above a threshold |
| 2 | [`02_how_far_to_trust.ipynb`](02_how_far_to_trust.ipynb) | the range from the uncertainty grid (in ln g), the nearest station, Mirandola against Finale Emilia, the map against 119 records |
| 3 | [`03_the_same_town_in_three_earthquakes.ipynb`](03_the_same_town_in_three_earthquakes.ipynb) | Amatrice in 2009 and twice in 2016, ranked; the facts as a sentence, and a sentence checked against the facts |
| 4 | [`04_live_from_ingv.ipynb`](04_live_from_ingv.ipynb) | the catalogue and a map from INGV now, and the store that keeps every version (**network**, about 12 MB) |

```sh
make notebooks        # Jupyter in a container, on http://localhost:8890
make notebooks-run    # run them all again here and save the results
```

Without Docker: `uv run --group examples jupyter lab notebooks`.

The saved outputs are from 28 November 2026. CI runs the first three on
every change.
