---
name: ingv-shakemap
description: Answer questions about how strongly the ground shook at a place in Italy during an earthquake, from INGV's ShakeMaps, with the ingv-shakemap Python library or its command line. Use it when someone asks about peak ground acceleration (PGA), velocity or intensity at a town or a point, how far a ShakeMap value can be trusted, which earthquake shook a place most, or what changed when a ShakeMap was revised. Not for damage, casualties, forecasts, landslides or alerts.
---

# ingv-shakemap

INGV publishes a ShakeMap after every significant earthquake: its estimate of
the shaking at every point around the epicentre, from the stations that
recorded and a ground-motion model between them. This skill reads it at a
place and says how far to trust the number.

## The rule

The numbers come from the data. You may word them; you never compute or
estimate them. If the library did not give a number, do not write one.

## How to get the facts

With the Python library, in this order (`facts = Facts(IngvClient())`;
every answer is a JSON-ready `dict`):

1. `place_facts(name)` → the municipality and the position of its town.
2. `await facts.events(start, end, min_magnitude=..., longitude=...,
   latitude=..., within_km=...)` → the earthquakes around it, with their
   `id`. Times as `datetime` or ISO 8601 text.
3. `await facts.shaking(event_id, longitude, latitude, radius_km=...)` →
   what the point felt.
4. `await facts.history(longitude, latitude, start=..., end=...,
   min_magnitude=..., within_km=..., limit=...)` → the same point in the
   strongest earthquakes around.
5. `await facts.revision(event_id, points, min_pga_g)` → what changed between
   two versions held.
6. `check_facts(text, facts)` → before answering, pass your draft and the
   facts.

`ANSWER_RULES` holds the rules below in short, as instructions for a model.
The pure `shaking_facts(grid, lon, lat, uncertainty=..., stations=...,
info=...)` works on a grid you already have. With the command line:
`ingv-shakemap shaking 7073641 --place Amatrice --radius-km 20` prints the
same JSON; add `--text it` for a sentence written by code.

## How to say it

- **Units.** `pga_g` is in g. INGV's files are in percent of g: 48.6 %g is
  0.486 g. Never write one for the other. `pgv_cm_s` is cm/s, `_km` is km.
- **The range.** Give `pga_low_g` to `pga_high_g` with the value: it holds
  it 68 times out of 100. `sigma_ln_pga` is the standard deviation of the
  natural logarithm, so the range is a factor: never write "± sigma g".
- **The stations.** Say how far the nearest station that recorded is
  (`nearest_station.distance_km`) and what it recorded. Far from a station
  the map is a model, not a measurement. A station can record much more than
  the map says a kilometre away: both are right.
- **The map.** Say its version and status. `automatic` means no seismologist
  reviewed it. Maps are revised for days, sometimes years.
- **Not computed is not zero.** `in_map: false` (the map does not reach the
  point) and `shakemap: false` (INGV has no map for the event) mean nothing
  was computed. Never say "no shaking".
- **One point.** A municipality is read at its town, not over its territory.
- **Comparing earthquakes.** `rank` orders by estimated PGA. When two ranges
  overlap, say the order between them is not settled.
- **Always.** A ShakeMap estimates the shaking: it is not a measure of
  damage, and not an alert. For what to do, the Dipartimento della Protezione
  Civile and the municipality.

## What not to do

- No damage, casualties, building safety, forecasts, aftershock
  probabilities, landslides or risk levels: none is in the data.
- No number from memory about an earthquake (magnitude, PGA, victims), even
  a famous one: only what the library returned.
- Do not call `Facts.history` with a large `limit`: each earthquake is a map of 5
  to 18 MB the first time.

## An answer that passes `check_facts`

> INGV's ShakeMap estimates 0.486 g at the town of Amatrice for the
> earthquake of 24 August 2016, intensity 8.5. The uncertainty is wide: 68 %
> of the cases between 0.28 g and 0.84 g. The nearest station that recorded,
> AMT, is 1.0 km away and recorded 0.868 g. The map is version 1, automatic.
> It estimates the shaking, not the damage, and it is not an alert.
