# The page for a municipality

One municipality, one earthquake: the shaking INGV's ShakeMap estimates at the
town, how far the value can be trusted (its range, the nearest station that
recorded, the version of the map), and the same town in the strongest
earthquakes around it. It is in Italian, for the technical office of a public
body.

It is deliberately narrow. No damage, no landslides, no risk, no alert, no
forecast: the wider picture is the job of
[Limen](https://github.com/agent-engineering-studio/limen). No text on the page
is written by a model: the numbers come from INGV's data through the library,
the sentence from `ingv_shakemap.describe`.

```sh
make app        # here, on http://127.0.0.1:3010 (needs uv and curl)
make app-up     # in a container, on http://localhost:3010
```

`app/vendor.sh` downloads Bootstrap Italia and Leaflet into
`app/static/vendor` once: the page serves them itself, no CDN.

## Settings

Every one is an environment variable with a default (see `.env.example`).

| Variable | Default | What it is |
|---|---|---|
| `INGV_SHAKEMAP_ENTE` | Scuotimento sismico nel Comune | the name in the header |
| `INGV_SHAKEMAP_COMUNE` | `057002` (Amatrice) | ISTAT code of the municipality the page opens on |
| `INGV_SHAKEMAP_WITHIN_KM` | `100` | how far an epicentre may be to be listed |
| `INGV_SHAKEMAP_MIN_MAGNITUDE` | `5.0` | the smallest earthquake listed |
| `INGV_SHAKEMAP_SINCE` | `1985-01-01` | the start of the list (the INGV catalogue starts in 1985) |
| `INGV_SHAKEMAP_LIMIT` | `6` | how many earthquakes are listed and read |
| `INGV_SHAKEMAP_RADIUS_KM` | `20` | the radius the recording stations are counted in |
| `INGV_SHAKEMAP_TILES`, `INGV_SHAKEMAP_TILES_CREDIT` | OpenStreetMap | the background map |
| `INGV_SHAKEMAP_DATA` | `$DATA_ROOT/ingv-shakemap` | where the maps downloaded are kept |

The four numbers are choices of the page, and it shows them. None is a
property of the data: the library has no default for them.

## What it costs

The first time a municipality is opened, the page downloads the ShakeMap of
each earthquake listed: 5 to 18 MB each, kept on disk by version. With the
default of six that is up to a minute; after that it reads from disk.

## The API

`GET /api/health`, `/api/config`, `/api/find?q=`, `/api/comune/{istat}`,
`/api/comune/{istat}/terremoti`, `/api/comune/{istat}/terremoti/{event}`,
`/api/comune/{istat}/storia?events=a,b,c`. Each answers the facts of the
library as JSON.
