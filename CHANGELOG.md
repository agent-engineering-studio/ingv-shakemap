# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.0] - 2026-11-29

The library is data only: the MCP server moves out of it. A single server
elsewhere calls these functions, one per tool.

### Removed

- Removed: the MCP server `ingv-shakemap-mcp` (`ingv_shakemap.mcp_server`),
  the `mcp` extra, the `ingv-shakemap mcp` subcommand, its container, its
  Makefile targets (`make up`) and its documentation page. Breaking: use the
  Python functions below.

### Added

- Added: `place_facts(name, *, limit=5)`: the municipalities a name matches,
  with their source (GeoNames, CC BY 4.0), as JSON-ready facts.
- Added: `check_facts(text, facts, *, question="")`: `check_text` as
  `{"misquotes": [...], "faithful": bool}`.
- Added: `parse_time(text)`: ISO 8601 to an aware `datetime` (UTC when no zone),
  `ValueError` otherwise. `Facts.events` and `Facts.history` take their times
  as `datetime` or ISO 8601 text.
- Added: `ANSWER_RULES`: the rules for wording an answer from the facts, for
  whoever builds an assistant or a tool server on the library.
  `PLACES_SOURCE` with it.

## [0.4.0] - 2026-11-28

### Added

- `trust_at` → `Trust`: the shaking at a point with how far to trust it. The
  68 % range from the uncertainty grid (`STDPGA` is in ln g, so the range is
  `pga / e^sigma` to `pga * e^sigma`), the nearest station that recorded and
  its distance, the recording stations within a radius the caller passes, the
  version and status of the map. No label and no default radius.
  `distance_km` and `nearest_stations` with it.
- `shaking_facts`, `history_facts`, `revision_facts` and the async `Facts`
  (`events`, `shaking`, `history`, `stations_near`, `revision`): the answers
  as plain data with the unit in each key, the map they come from and the
  rule that a ShakeMap is not a measure of damage and not an alert.
  `describe` writes them as a sentence, in English or Italian, with no model.
  `revision_facts` is tested on pairs of grids built by code: INGV serves
  only the current version of a map, so no real pair was at hand.
- `check_text` → `Misquote`: the numbers of a text that are in no fact, are a
  fact of another unit (percent of g written as g, and the reverse) or are
  wrongly rounded.
- `ShakeMapStore`, `fetch`, `version_key`, `is_newer`: every version of a map
  kept on disk under `<event>/v005/<file>`, in `$DATA_ROOT/ingv-shakemap` or
  `~/.cache/ingv-shakemap`; whether the published map is newer than the one
  held, from `info.json` alone.
- `find_place`, `places` → `Place`: the 7,896 Italian municipalities with
  their ISTAT code, as the point of their town (GeoNames, CC BY 4.0, 147 kB
  bundled, read on the first call).
- The command line `ingv-shakemap` (`places`, `events`, `shaking`, `history`,
  `fetch`, `versions`, `revision`, `check`, `mcp`).
- The MCP server `ingv-shakemap-mcp` (extra `mcp`): `find_place`, `events`,
  `shaking`, `history`, `revision`, `check`; on standard input and output or
  over HTTP on port 8774, with `GET /health`.
- A page for a public body in `app/` (Italian, Bootstrap Italia): what the
  town of a municipality felt in an earthquake, how far to trust it, and the
  same town in the strongest earthquakes around. No damage, no risk, no alert.
- `Dockerfile` and `compose.yaml`: `ingv-shakemap-ui` on 3010,
  `ingv-shakemap-notebooks` on 8890, `ingv-shakemap-mcp` on 8774. A Makefile
  with `help` and targets for the containers, the data and the notebooks.
- A benchmark of five known earthquakes in CI (`benchmarks/`): the map
  against the 119 stations that recorded, what the library reads at 17
  town-and-earthquake pairs, and a faithfulness set of hand-written answers.
- Four numbered notebooks, `llms.txt` and `llms-full.txt` on the
  documentation site, the agent skill, `publiccode.yml`.

### Changed

- `make check` also runs the benchmark.

## [0.3.0] - 2026-11-28

### Added

- `shaken_points(grid, points, min_pga_g, *, method="nearest")`: the
  `(key, PGA in g)` of the points shaken at least `min_pga_g`, in one NumPy
  call. `points` are `(key, longitude, latitude)` with the caller's own keys;
  a point outside the grid is not shaken; the threshold has no default. Moved
  from Limen (`celle_scosse`), with a parity test against Limen's code.
- `ShakeGrid.points()`: the longitude and latitude of every grid point, each
  `(nlat, nlon)` like `column`.
- `ShakeGrid.index_of(longitudes, latitudes)` → `(rows, cols, inside)`: the
  nearest grid point of many positions, the one `sample` reads (which now
  calls it), ties to even. Both replace code Limen's co-seismic backtest wrote
  by hand, with parity tests against it.
- `ShakeGrid.require_g(name="PGA")`: raises `GridError` unless the column
  exists and is in percent of g or g, to refuse a grid as soon as it is parsed.
- A test that the package imports neither a sister library nor Limen.

### Changed

- Documentation site built with [Zensical](https://zensical.org) instead of
  MkDocs Material; its configuration moved from `mkdocs.yml` to
  `zensical.toml`.

## [0.2.0] - 2026-11-04

### Added

- `ShakeGrid.sample` and `ShakeGrid.sample_g`: values at many positions in one
  NumPy call, `nearest` (the same values as `value_at`, ties to even like
  `round`) or `bilinear`; `NaN` outside the grid. On 100,000 points of a real
  grid: 10 ms against 280 ms for a loop, identical to Limen's parser.
- `IngvClient.info` / `parse_info` → `ShakeMapInfo`: the map's `info.json`
  (version, status, history of runs, GMPE, stations, peaks), a few kB to tell
  whether the 12 MB grid changed.
- `IngvClient.stations` / `parse_stations` → `Station`: the stations of
  `stationlist.json`, PGA in g, with the model's prediction. The string
  `"null"` INGV writes for a missing value is read as `None`.
- `IngvClient.uncertainty`: `uncertainty.xml` as a `ShakeGrid` (`STDPGA` in ln g).
- `IngvClient.product` and `shakemap_product_url`: any file of the map's products.
- `updated_after` on `events` and `event_query` (FDSN `updatedafter`).

## [0.1.0] - 2026-11-04

### Added

- `IngvClient`: INGV FDSN events and ShakeMap grids, async, with an injectable
  `httpx.AsyncClient`, `retries` and a `send` hook. A 204 is no events, a 404 is
  no ShakeMap, any other failure raises `IngvError`.
- `parse_grid` / `ShakeGrid`: every column of a ShakeMap 4 `grid.xml`, values at
  a point (`pga_g` in g, `pgv_cm_s`, `mmi`, `value_at`), arrays, the event and
  the map's status. The row order is checked, not assumed.
- `parse_events` / `Event`, `event_query`, `shakemap_grid_url`: the FDSN side,
  as pure functions.
- Extracted from Limen (`src/limen/integrations/ingv/`). On three real grids
  the PGA matches Limen's parser value for value.
