# Examples

## Notebooks

Four notebooks, in order, in
[`notebooks/`](https://github.com/agent-engineering-studio/ingv-shakemap/tree/main/notebooks).
The first three run offline, on the windows of INGV's maps kept in
`benchmarks/maps`; the fourth needs the network.

1. [`01_what_a_town_felt.ipynb`](https://github.com/agent-engineering-studio/ingv-shakemap/blob/main/notebooks/01_what_a_town_felt.ipynb):
   Amatrice on 24 August 2016. The value at the town, the unit trap (percent
   of g), the towns above a threshold.
2. [`02_how_far_to_trust.ipynb`](https://github.com/agent-engineering-studio/ingv-shakemap/blob/main/notebooks/02_how_far_to_trust.ipynb):
   the range from the uncertainty grid (in ln g), the nearest station,
   Mirandola against Finale Emilia, the map against 119 records.
3. [`03_the_same_town_in_three_earthquakes.ipynb`](https://github.com/agent-engineering-studio/ingv-shakemap/blob/main/notebooks/03_the_same_town_in_three_earthquakes.ipynb):
   Amatrice in 2009 and twice in 2016, ranked; the facts as a sentence, and a
   sentence checked against the facts.
4. [`04_live_from_ingv.ipynb`](https://github.com/agent-engineering-studio/ingv-shakemap/blob/main/notebooks/04_live_from_ingv.ipynb):
   the catalogue and a map from INGV now, and the store that keeps every
   version (network, about 12 MB).

```sh
make notebooks        # Jupyter in a container, on http://localhost:8890
make notebooks-run    # run them all again here and save the results
```

The saved outputs are from 28 November 2026. CI runs the first three on every
change.

## The page for a municipality

One municipality, one earthquake: the shaking INGV's ShakeMap estimates at the
town, how far the value can be trusted (its range, the nearest station that
recorded, the version of the map), and the same town in the strongest
earthquakes around it. In Italian, for the technical office of a public body.
No damage, no landslides, no risk, no alert, and no text written by a model.

```sh
make app        # here, on http://127.0.0.1:3010 (needs uv and curl)
make app-up     # in a container, on http://localhost:3010
```

The settings (the name of the body, the municipality it opens on, which
earthquakes it lists) are environment variables: see
[`app/README.md`](https://github.com/agent-engineering-studio/ingv-shakemap/blob/main/app/README.md).
The first time a municipality is opened the page downloads the map of each
earthquake listed, 5 to 18 MB each; after that it reads from disk.

## The command line

```sh
ingv-shakemap places Amatrice
ingv-shakemap events --days 30 --min-magnitude 4
ingv-shakemap shaking 7073641 --place Amatrice --radius-km 20
ingv-shakemap shaking 7073641 --place Amatrice --text it
ingv-shakemap history --place Amatrice --since 2009-01-01 --min-magnitude 5.5 --within-km 60
ingv-shakemap fetch 7073641 8863681
ingv-shakemap versions
ingv-shakemap revision 47606532 --place Ustica --place Palermo --min-pga-g 0.004
ingv-shakemap check answer.txt --facts facts.json
```

Every command prints JSON; `shaking --text` prints the sentence of
`describe`. `check` exits 2 when the text has a fault, so it can gate a
script.
