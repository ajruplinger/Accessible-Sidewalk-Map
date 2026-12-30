# Architecture

How the Accessible Sidewalk Map is put together. The routing rules have their own page:
[accessibility-rules.md](accessibility-rules.md). Decisions and their reasons go in
[decisions/](decisions/).

## Overview

```mermaid
flowchart LR
    osm[(OpenStreetMap<br/>Overpass API)] -->|pipeline| db[(PostgreSQL + PostGIS<br/>nodes, edges, places)]
    db -->|loaded once at startup| mem[In-memory Graph]
    web[React + ArcGIS map] -->|HTTP /api| api[FastAPI]
    api --> service[RouteService]
    service --> astar[A* + accessibility rules]
    astar --> mem
    service -->|nearest nodes| db
    api -->|places, network in view| db
    api -.->|Ask box| llm[LLM<br/>extracts from, to, profile]
```

Four rules shape the code:

1. **The routing core is pure Python.** `app/routing/` imports only the standard library and
   itself, so it can be tested on a tiny hand-drawn network with no server or database.
2. **The graph is loaded once, at startup, and never changed.** After a re-import, restart the app.
3. **The LLM never computes routes.** It only turns a sentence into a start, an end and a profile.
4. **The web layer is thin.** Endpoints check input, call other code and format the result.

## Code map

| Folder | Job | Knows about |
|---|---|---|
| [`backend/app/routing/`](../backend/app/routing/) | Coordinates, graph, cost rules, whole-crossing curbs, A* | nothing else |
| [`backend/app/network/`](../backend/app/network/) | SQL for nodes and edges; builds the graph | database, routing types |
| [`backend/app/places/`](../backend/app/places/) | SQL for places; turns typed text into a place | database |
| [`backend/app/services/`](../backend/app/services/) | Plans a route: snap, search, explain failures | routing, network |
| [`backend/app/ai/`](../backend/app/ai/) | The Ask box: LLM client, service, rate limit | places, services |
| [`backend/app/api/`](../backend/app/api/) | HTTP endpoints, request and response models, GeoJSON | everything above |
| [`backend/pipeline/`](../backend/pipeline/) | Command-line import from OpenStreetMap | database |
| [`backend/migrations/`](../backend/migrations/) | Database schema (Alembic, raw SQL) | database |
| [`frontend/src/`](../frontend/src/) | The web page | the HTTP API only |
| [`eval/`](../eval/) | Measures the Ask box's accuracy | the HTTP API only |

[`backend/app/main.py`](../backend/app/main.py) wires these together. SQL is written by hand with
psycopg, and values are always passed as parameters.

## Data import

```mermaid
flowchart LR
    q["*.overpassql query"] --> o[Overpass API] --> c[backend/data/*.json<br/>cache]
    c --> n[build_rows<br/>+ split_ways] --> t1[(nodes, edges)]
    c --> p[build_place_rows<br/>+ aliases.json] --> t2[(places)]
```

The study area is the box from 43.060 to 43.085 north and −89.430 to −89.375 east: UW–Madison and
downtown Madison.

**Network** ([`import_network.py`](../backend/pipeline/import_network.py))

- Downloads walkable ways: footways, pedestrian areas, paths, stairs and ordinary streets, except
  those tagged `foot=no` or `access=private`. Cycleways are not included.
- An OpenStreetMap *way* is one drawn line that may run through many intersections.
  [`split_ways`](../backend/pipeline/split_ways.py) cuts it wherever ways share a point, and also
  at curbs, barriers and crossing points so their tags are kept. Each piece is one **edge**.
- `crossing:island` is kept from both crossing ways and road points.
- Only the ends of edges become **nodes**. The points in between are kept in the edge's shape.
- PostGIS computes each edge's length in meters (`ST_Length(geom::geography)`).

**Places** ([`import_places.py`](../backend/pipeline/import_places.py)) imports named buildings and
stadiums as points at their centers. Nicknames such as "College Library" are not in
OpenStreetMap, so they come from [`aliases.json`](../backend/pipeline/aliases.json).

Each import replaces the old rows in **one transaction**: if anything fails, the previous data
stays. Downloads are cached, and `--refresh` fetches new data.

The local import on 2026-12-30 produced **17,589 nodes, 29,626 edges, 558.2 km** of network and
**734 places**. A later download will differ a little.

## Database

```mermaid
erDiagram
    nodes ||--o{ edges : "source, target"
    nodes {
        bigint id "OSM node id"
        geometry geom "Point"
        text kerb
        boolean tactile_paving
        text barrier
        boolean crossing_island
    }
    edges {
        bigserial id
        bigint osm_way_id
        bigint source
        bigint target
        geometry geom "LineString"
        float length_m
        text highway_and_other_tags
        boolean crossing_island
    }
    places {
        serial id
        bigint osm_id
        text name
        text_array aliases
        geometry geom "Point"
    }
```

The schema is in [`backend/migrations/versions/`](../backend/migrations/versions/). PostGIS is used
for two map queries, both helped by spatial (GiST) indexes:

- **Nearest nodes** to a clicked point (`ORDER BY geom <-> point`).
- **Edges in view** for the network layer (`geom && envelope`).

The `pg_trgm` extension scores how similar two strings are, so "bascum hall" still finds Bascom
Hall.

**Coordinate order:** PostGIS, WKT and GeoJSON write **(lon, lat)**. The Python `LatLon` type and
the API's `from=` and `to=` use **(lat, lon)**. The swap happens only where data crosses that line:
the repositories, the importers and `api/geojson.py`.

## Startup

1. Open a pool of 1 to 10 database connections.
2. Read every node and edge.
3. Judge the curbs of each whole crossing
   ([`crossings.py`](../backend/app/routing/crossings.py)) and record the verdict on its pieces.
   It is not stored, so a rule change needs no migration or import.
4. Build the `Graph`: adjacency lists, with each edge usable in both directions.
5. Find the largest connected piece of the network (breadth-first search).
6. If the database is empty or unreachable, the server still starts. `/health` answers, and
   `/api/route` and `/api/network` return 503 until the data is fixed and the app restarted.

Because the graph is immutable, requests running on different threads share it without locks.

## A route request

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant S as RouteService
    participant D as PostGIS
    participant R as A* (in memory)
    B->>A: GET /api/route?from=..&to=..&profile=wheelchair
    A->>S: route(from, to, profile)
    S->>D: 10 nearest nodes, for each end
    D-->>S: node ids
    S->>R: route(graph, start, goal, profile)
    R-->>S: path, distance, minutes, warnings
    S-->>A: RouteResult
    A-->>B: GeoJSON Feature
```

**Snapping.** A clicked point is rarely exactly on the network. The service takes the 10 nearest
nodes, prefers one in the largest connected piece (so a tiny isolated fragment does not break the
route), and rejects points more than 500 m from any walkway. The walk from the point to that node
is not included in the distance.

**Search.** [`astar.py`](../backend/app/routing/astar.py) finds the path with the lowest total
`length × penalty`, skipping blocked edges.

### Why A* finds the cheapest route

A* explores first the node with the smallest *cost so far + estimated cost to go*. The estimate is
the straight-line distance to the goal, times 0.99. It never overestimates, because no path is
shorter than a straight line and every penalty factor is at least 1.0. The 0.99 covers the small
difference between the spherical distance formula in Python and PostGIS's more exact lengths.

**Failure.** If no wheelchair path exists, the service searches again as a walker and reports what
blocks a wheelchair along that walking path.

## API

Interactive documentation is at `/docs` on a running server. Errors are
`{"error": "<message>"}`, except the Ask box's rate limit, which answers
`{"type": "error", "message": "..."}`. An unexpected failure is a 500 with a general message.

| Method | Path | Returns | Errors |
|---|---|---|---|
| GET | `/health` | `{"status": "UP"}` | |
| GET | `/api/places?q=union` | up to 10 places; substring matches, else similar spellings | 400 |
| GET | `/api/route?from=lat,lon&to=lat,lon&profile=wheelchair` | GeoJSON route | 400, 404, 503 |
| GET | `/api/route?fromPlace=1&toPlace=2` | same | same |
| GET | `/api/network?bbox=minLon,minLat,maxLon,maxLat&profile=wheelchair` | GeoJSON edges with `ok`, `caution` or `blocked` | 400, 503 |
| POST | `/api/ask` | a route, a clarifying question or a message | 400, 429 |

`profile` is `standard` (default) or `wheelchair`. Each end of a route is either coordinates or a
place id. A bounding box may be at most 0.2° on a side.

## The Ask box

`POST /api/ask` takes `{"text": "wheelchair route from College Library to the Capitol"}`.

```mermaid
flowchart TD
    t[POST /api/ask] --> rl{Rate limit OK?}
    rl -- no --> e429[429 with Retry-After]
    rl -- yes --> chk{Text usable and<br/>network loaded?}
    chk -- no --> err[type: error]
    chk -- yes --> llm[LLM calls one tool:<br/>from_place, to_place, profile]
    llm -- not a route request<br/>or unavailable --> err
    llm --> res[PlaceResolver for each end]
    res -- not found --> err
    res -- several matches --> cl[type: clarify<br/>with options]
    res -- one each --> rs[RouteService]
    rs -- no route --> err
    rs --> ok[type: route]
```

The code is in [`backend/app/ai/`](../backend/app/ai/) and
[`api/ask.py`](../backend/app/api/ask.py).

- **What the model does.** It gets the user's text, a system prompt and one tool, and returns two
  place names and a profile. The prompt tells it to correct spelling, but never to guess, complete
  or choose a name: "the union" stays "union". These are instructions, not guarantees, so
  everything it returns is checked and then looked up like typed input.
- **Finding places.** [`PlaceResolver`](../backend/app/places/resolver.py) tries an exact name or
  alias, then a substring, then similar spelling (similarity of at least 0.40), and stops at the
  first that matches anything. One match is used; several become a question.
- **Answers.** A route, a question or an error message are all HTTP 200. A body that isn't a JSON
  object with `text` is a 400.
- **Failures.** Blank text or more than 500 characters is rejected without calling the model. A
  missing key, a timeout (15 s, no retries) or any API error becomes "the assistant is
  unavailable", and the search boxes keep working.
- **Rate limit.** A token bucket allows 10 requests a minute per client and 500 a day in total. It
  lives in memory, so a restart resets it. The client is the connecting IP address, or the
  `X-Forwarded-For` address when `TRUST_PROXY_HEADERS` is on.
- **Model.** `claude-haiku-5-5` by default (`LLM_MODEL`), with the key in `LLM_API_KEY`.
- **Testing.** The LLM sits behind a small interface
  ([`llm.py`](../backend/app/ai/llm.py)), so tests use a fake and never call the real API.

Accuracy is measured by [`eval/run_eval.py`](../eval/run_eval.py), which sends the 61 questions in
[`ask_questions.jsonl`](../eval/ask_questions.jsonl) to a running server. Results are in the
[README](../README.md#results).

## Frontend

React and TypeScript, built with Vite, with the ArcGIS Maps SDK and an OpenStreetMap basemap.

- [`App.tsx`](../frontend/src/App.tsx) owns the shared state: start, end, profile and whether the
  network is shown.
- [`components/AskBox.tsx`](../frontend/src/components/AskBox.tsx) sends the sentence.
  [`ClarifyOptions.tsx`](../frontend/src/components/ClarifyOptions.tsx) shows one button per
  matching place, asking about each end in turn. Once both ends are known they go to `App`, and the
  route loads from `/api/route` as if typed into the search boxes. Answering a question never calls
  the LLM again.
- [`api/client.ts`](../frontend/src/api/client.ts) is the only code that calls `fetch`.
- [`components/MapView.tsx`](../frontend/src/components/MapView.tsx) is the only code that touches
  ArcGIS. It is loaded separately because the library is large.
- Accessibility: labelled inputs, a keyboard-operable place search, live announcements for
  results, and line patterns in addition to colors.

In development, Vite serves the page and forwards `/api` to port 8000. In production, FastAPI
serves the built files itself.

## Deployment

The app is set up to run on a home Ubuntu server with Docker Compose.
[Tailscale Funnel](https://tailscale.com/kb/1223/funnel) provides the public HTTPS address, so no
router port is opened.

```mermaid
flowchart LR
    browser[Browser] -->|HTTPS| funnel[Tailscale Funnel]
    subgraph server[Home server]
        ts[tailscaled<br/>ends HTTPS] -->|HTTP on 127.0.0.1| app[app: FastAPI + built frontend]
        app --> db[(db: PostGIS)]
    end
    funnel -->|encrypted| ts
```

- **No direct access.** The app's port is published on `127.0.0.1` only, and the database has no
  published port.
- **Compression.** Funnel doesn't compress, so the app compresses its own larger responses
  (Starlette's `GZipMiddleware`). This matters for the map's network data.
- **Client addresses.** Production sets `TRUST_PROXY_HEADERS`, so the rate limit counts the address
  in `X-Forwarded-For`. That is safe here because visitors can only arrive through Tailscale, which
  discards any `X-Forwarded-For` they send and writes their real address. Programs on the server
  itself can reach the port directly, so they are trusted.
- **Releases.** After CI passes on `main`, GitHub Actions publishes an image tagged with the commit
  hash. Someone then runs [`infra/update.sh`](../infra/update.sh) on the server.
- **One app process**, because the graph and the rate limiter live in its memory.

The reasons for the manual step are in the [README](../README.md#deployment), and the setup steps
in [infra/README.md](../infra/README.md).

## Testing

| Kind | Where | Needs |
|---|---|---|
| Unit: routing, pipeline, resolver, Ask box (fake LLM), API errors | [`backend/tests/unit/`](../backend/tests/unit/) | nothing |
| Integration: migrations, SQL, endpoints | [`backend/tests/integration/`](../backend/tests/integration/) | Docker (a temporary PostGIS) |
| Frontend | next to the components in [`frontend/src/`](../frontend/src/) | nothing |

The same hand-drawn network exists as
[Python objects](../backend/tests/fixtures/small_network.py) and as
[SQL rows](../backend/tests/fixtures/small_network.sql). CI also requires at least 90% coverage of
the routing package and 80% overall.

## Trade-offs

| Choice | Gain | Cost |
|---|---|---|
| Graph in memory, A* in Python | Readable, fast to test, rules in one place | Restart after import; grows with the area; one copy per process |
| No ORM | The spatial SQL is visible and explainable | Rows are mapped to objects by hand |
| Accessibility from OpenStreetMap only | Free, open data | Gaps in the data become gaps in routing |
| Penalties instead of blocking unknowns | Routes still exist where tags are missing | A route may contain a real barrier |
