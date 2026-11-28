# Benchmark

Five earthquakes whose shaking is known, read by the library and read wrong
on purpose. It runs offline in CI on every change:

```sh
make benchmark                                # the gates, and nothing moved
uv run python -m benchmarks.run               # the tables
uv run python -m benchmarks.faithful          # the faithfulness set
```

## The earthquakes

Each is a window of the ShakeMap INGV published (grid, uncertainty, stations,
`info.json`), downloaded on 28 November 2026 and cropped by
`tools/crop_shakemap.py` into `maps/<event id>/`. The rows are copied as INGV
wrote them, character by character; a whole grid is 5 to 18 MB, the five
windows together 832 kB.

- **L'Aquila, 6 April 2009, Mw 6.1** (event 1895389, map version 1): 11
  stations recorded in the window.
- **Emilia, 20 May 2012, Mw 5.8** (772691, version 1): 5 stations.
- **Accumoli and Amatrice, 24 August 2016, Mw 6.0** (7073641, version 1): 28
  stations.
- **Norcia, 30 October 2016, Mw 6.5** (8863681, version 3): 63 stations.
- **Southern Tyrrhenian Sea, 23 October 2026, Mw 5.5** (47606532, version
  5): 12 stations.

All five maps say `map_status="automatic"`: none was reviewed by a
seismologist, the oldest included.

## The map against the stations

A ShakeMap states the shaking everywhere; a station states it where it is.
`benchmarks.run` reads the map at each of the 119 stations that recorded a
peak acceleration and compares the two, with four readers: the two the
library offers (`nearest`, `bilinear`) and two that are wrong on purpose.

**Is the file read right?** Yes for the library: all 119 stations are within
a factor of 2 of their record, with both readers, on all five earthquakes.
The gate in CI is 95 in 100.

- *Percent of g taken for g* (the unit trap): the map reads 98 to 139 times
  the record. No station within a factor of 2.
- *Rows taken from the south* (the order trap): within a factor of 2 at 91 %
  of the stations at L'Aquila, 41 % at Norcia, 18 % at Amatrice, none in
  Emilia and in the Tyrrhenian. At L'Aquila it almost passes: 10 stations of
  11. A wrong row order does not always look wrong, which is why `parse_grid`
  checks it on the file instead of trusting a test like this one.

**How far is the map from a record, at the record's own place?** Not zero.
The typical distance (the median, as a factor) is ×1.05 at L'Aquila, ×1.07 in
Emilia, ×1.14 at Norcia, ×1.21 at Amatrice and ×1.39 in the Tyrrhenian, where
the map reads 39 % above the records at the typical station. The largest
gaps are at the strongest records: AMT (Amatrice) recorded 0.868 g and the
map says 0.514 g there; AQV (L'Aquila) 0.657 g against 0.421 g; MZ24 (Norcia)
1.022 g against 0.644 g. The map is a smooth surface through scattered
records, and a grid point 900 m wide is not the instrument.

**Does the stated range hold?** At 83 to 100 % of the stations the record is
inside the 68 % range the uncertainty grid states (`pga / e^sigma` to
`pga * e^sigma`). The range is not narrow at a station: sigma is 0.38 to 0.55
there, against 0.65 to 0.69 where no station is near.

### What this does not show

The stations are the data the map was built on. This is not an independent
test of INGV's map: it tests that the library reads the file, and it measures
how far a grid point is from an instrument. Whether the map is right
*between* stations cannot be measured from these files: there is no record
there to compare with.

## What the library reads at known towns

`results.json` freezes what `shaking_facts` reads at 17 town-and-earthquake
pairs. `--check` fails if any number moves: a change in what the library
reads at Amatrice must be a decision, not an accident. Some of them:

- **Amatrice, 24 August 2016**: 0.486 g (0.281 to 0.840), intensity 8.5. The
  nearest record is 1.0 km away, and it is 0.868 g.
- **Amatrice, 30 October 2016**: 0.452 g (0.310 to 0.658), intensity 8.9.
  The two ranges overlap almost entirely: these maps do not settle which
  earthquake shook the town more.
- **Finale Emilia, 20 May 2012**: 0.275 g (0.143 to 0.529). The nearest
  record is 19.0 km away: the widest range of the set, almost a factor of 4.
- **Mirandola, same earthquake**: 0.248 g (0.155 to 0.396), a record 1.0 km
  away.
- **L'Aquila, 6 April 2009**: 0.304 g (0.177 to 0.521), a record 0.6 km away.
- **Ustica, 23 October 2026**: 0.0142 g (0.0087 to 0.0231), 85 km from the
  epicentre.

The towns are points (the seat of the municipality), not territories.

## The faithfulness set

`faithful.json` holds six questions, the tool that answers each, and answers
written by hand: one faithful, one with known faults. `--check` fails when
`check_text` does not find exactly the faults written in `expect`. With the
sentences the library writes by itself there are 21 texts, 13 written by hand
and 8 by `describe`: 21 of 21 score as written. It tests the checker, not a
model.

The faults it knows: a number that is in no fact (**invented**), a fact of
another unit (**unit**: `48.6 g` for 48.6 %g, or `0.486 %g` for 0.486 g), a
number near a fact but not its rounding (**rounded**). For the questions
about one place it also checks the sentence the library writes by itself
(`describe`), in English and in Italian.

Two limits, both stated in the code:

- the check knows that a number is a fact of the right unit, not that it is
  said of the right thing. "Intensity 9" passes at Amatrice because 9.4 km is
  a fact; the hand answers had to be written around this;
- **no model answered these questions.** Asking one costs money and needs an
  API key: it is done only after an explicit yes.

The `revision` question compares the map of the benchmark with a copy of it
changed by code. INGV serves only the current version of a map, so no real
pair of versions was at hand: `revision_facts` is tested, not yet measured on
a real revision.
