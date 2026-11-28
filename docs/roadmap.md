# Roadmap

What this library is for, what Limen still does by itself on INGV data, and
what is open.

## Where the library stops

The library reads INGV: the catalogue, the ShakeMap of an event, the value at
a point and how far to trust it. It stops at **the peak ground acceleration
of an event at a point**. What that shaking does to a slope (how long it
stays weakened, how much less rain it then takes) is a model of the slope,
not a reading of INGV data: it belongs to limen-core, with the other
cross-domain joins. The library imports no sister library, nor Limen: a test
checks it.

## What Limen still computes on INGV data, or lacks

Limen pins this library and reads the ShakeMap of every earthquake above
magnitude 3.5 onto its 1 km grid. Read on 28 November 2026 (Limen at
`89e1932`), this is what it still does by hand or does not do:

1. **It overwrites the map.** Its object-store key is
   `shakemap/{event_id}/grid.xml`: when INGV publishes version 5, version 4
   is gone, there as at INGV. `version_key(event_id, version, name)` gives a
   key that carries the version (`47606532/v005/grid.xml`).
2. **It decides by itself whether a stored map is stale** (`_invariata` in
   `sync_job.py`). `is_newer(info, stored_version)` is that question, asked
   of `info.json` alone.
3. **A cell's shaking changes with no reason given.** When a map is revised
   Limen replaces the cells' PGA. `revision_facts(old, new, points,
   min_pga_g)` says which cells entered and left the threshold and the
   largest changes. It needs point 1 first.
4. **A cell's PGA has no range.** Limen stores one number per cell.
   `trust_at`, or `uncertainty.sample("STDPGA", lons, lats)` for many cells
   at once, gives the range and the distance of the nearest record: at
   Finale Emilia in 2012 the range is almost a factor of 4.
5. **It checks the grid's unit itself** (`leggi_griglia` imports
   `PERCENT_G`). `ShakeGrid.require_g("PGA")` is that check.
6. **Its co-seismic backtest rebuilds the grid's coordinates and the nearest
   index by hand.** `ShakeGrid.points()` and `ShakeGrid.index_of()` are those
   two computations, with parity tests against Limen's code.
7. **It stores the PGA only.** The backtest measures PGV and intensity too;
   `sample("PGV", ...)` and `sample("MMI", ...)` read them the same way.
8. **Its seismic agent words the numbers freely.** `shaking_facts` and
   `check_text` give it the numbers and check the sentence.

## What is open here

- **A real pair of versions.** `revision_facts` is tested on pairs built by
  code. INGV serves only the current version: the first revision of a map
  held in a `ShakeMapStore` gives the first real pair.
- **A model's answers in the faithfulness set.** None was asked: it costs
  money and needs an explicit yes.
- **The shaking over a territory.** A municipality is one point here, its
  town. The maximum and the mean over the municipal boundary need the ISTAT
  boundaries, which the library does not ship.
- **Between the stations.** The benchmark compares the map with the records
  it was built on. An independent check needs records the map did not use
  (felt reports, or stations added later).
- **Before 2008.** The Colfiorito earthquakes of 26 September 1997 (Mw 5.8
  and 5.6) are in the catalogue and have no ShakeMap at INGV's address: the
  page lists them and says so.
