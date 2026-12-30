# Accessible Sidewalk Map: Implementation Plan

Owner: Aaron Ruplinger · Repo: `ajruplinger/Accessible-Sidewalk-Map` · Plan version: 2 (December 2026)

This is the source of truth for building Phase 1. Every coding agent reads this file and
`AGENTS.md` before starting work. If something here is wrong or outdated (a library API, a
version), fix it in your PR and say so in the PR description.

---

## 1. What we're building

Most cities lack complete data on sidewalks, crosswalks and curb ramps, so wheelchair and stroller
routing is unreliable. This app routes pedestrians around UW–Madison and downtown Madison and, for
wheelchair users, avoids stairs, curbs without ramps, steep slopes and unpaved paths. It also shows
on a map where the data says the network is accessible, risky or blocked.

**Phase 1 (this plan):** OpenStreetMap data → PostGIS → A* routing in Python → FastAPI → React map,
plus a natural-language "Ask" box (LLM tool calling), deployed on a home server with CI/CD.

Later phases (not in this plan): Phase 2 detects sidewalks in aerial imagery (NAIP); Phase 3
detects curb ramps in street photos (Mapillary) and feeds them into routing.

**Study area:** bounding box south 43.060, west −89.430, north 43.085, east −89.375.

---

## 2. Tech stack

| Layer | Choice | Notes |
|---|---|---|
| Backend language | Python 3.12+ | Type hints everywhere; `mypy` must pass |
| Web framework | FastAPI + Uvicorn | Pydantic models for every request and response |
| Database | PostgreSQL 16 + PostGIS 3.4 (`postgis/postgis:16-3.4`) | Plus the `pg_trgm` extension for fuzzy search |
| DB access | `psycopg` 3 + `psycopg_pool`, hand-written SQL | No ORM. See ADR 0002. |
| Migrations | Alembic, migrations written as raw SQL (`op.execute`) | Alembic needs SQLAlchemy installed; we use it only for migrations |
| Config | `pydantic-settings` (env vars, `.env` in dev) | |
| Routing | A* in pure Python over an in-memory graph | `heapq`; no web or DB imports in `app/routing/` |
| Data pipeline | Python (`requests`, `psycopg`) | Lives in `backend/pipeline/`, same project as the API |
| LLM | Anthropic Messages API (`anthropic` SDK) behind an interface | Model is configurable; default `claude-haiku-5-5` |
| Frontend | React + TypeScript (Vite), `@arcgis/core` for the map | OSM basemap |
| Backend tests | pytest, `testcontainers[postgres]` (real PostGIS), FastAPI `TestClient`, `pytest-cov` | |
| Frontend tests | Vitest + React Testing Library | |
| Lint and types | `ruff`, `mypy`; `eslint`, `tsc --noEmit` | |
| CI/CD | GitHub Actions | Test on every push; publish the image on merge to `main`; update the server with a script |
| Hosting | A home server (Ubuntu, x86) running Docker Compose: db + app | Tailscale Funnel gives a public HTTPS address without a domain or open router ports |

---

## 3. Architecture

```
OpenStreetMap (Overpass API)
        │  pipeline/import_network.py, import_places.py
        ▼
PostGIS: nodes, edges, places ──startup──▶ GraphLoader ──▶ Graph (in memory, immutable)
        ▲                                                      │
        │ nearest node (KNN), bbox, place search               ▼
        └──────────── FastAPI ◀──── RouteService ◀──── astar + edge_cost
                         │  ▲
          JSON / GeoJSON │  │ HTTP
                         ▼  │
                  React + ArcGIS map
                         │ "wheelchair route from X to Y"
                         ▼
                 /api/ask ─▶ LLM (extract from, to, profile only) ─▶ PlaceResolver ─▶ RouteService
```

Key rules:

1. **The routing core is pure Python.** `app/routing/` imports only the standard library and
   itself. It never imports FastAPI, psycopg or anything from `app/api`.
2. **The graph is loaded once at startup** (FastAPI lifespan) and never mutated. After a data
   re-import, restart the app.
3. **The LLM never computes routes.** It only turns text into `{from_place, to_place, profile}`.
   Deterministic code resolves the places and routes.
4. **Controllers are thin:** validate, call a service, format. No business logic in `app/api/`.

---

## 4. Repository layout (end of Phase 1)

```
Accessible-Sidewalk-Map/
├── AGENTS.md                      # rules for coding agents (copy to CLAUDE.md too)
├── PLAN.md                        # this file
├── README.md
├── .gitignore  .env.example
├── docker-compose.yml             # dev: PostGIS only
├── .github/workflows/
│   ├── ci.yml                     # backend + frontend checks on every push/PR
│   └── deploy.yml                 # build image and push it to GHCR on main
├── infra/
│   ├── docker-compose.prod.yml    # db + app on the home server
│   ├── update.sh                  # run on the server: download a version and start it
│   ├── smoke-test.sh              # run the production containers on a laptop
│   └── README.md                  # server setup guide
├── docs/
│   ├── architecture.md
│   ├── accessibility-rules.md
│   └── decisions/                 # ADRs; Aaron writes these himself
├── eval/
│   ├── ask_questions.jsonl
│   └── run_eval.py
├── backend/
│   ├── pyproject.toml
│   ├── Dockerfile                 # multi-stage: builds frontend too, one image
│   ├── alembic.ini
│   ├── migrations/                # Alembic env + versions (raw SQL)
│   ├── app/
│   │   ├── main.py                # create_app(), lifespan, router registration, static files
│   │   ├── config.py              # Settings (pydantic-settings)
│   │   ├── db.py                  # connection pool
│   │   ├── routing/               # PURE: geo.py, graph.py, edge_cost.py, crossings.py, astar.py
│   │   ├── network/               # repository.py (SQL), loader.py (DB → Graph)
│   │   ├── places/                # repository.py, resolver.py
│   │   ├── services/route_service.py   # snap, route, explain failures
│   │   ├── ai/                    # llm.py (interface), anthropic_client.py, ask_service.py, rate_limit.py
│   │   └── api/                   # health.py, routes.py, places.py, network.py, ask.py,
│   │                              # schemas.py, errors.py, geojson.py
│   ├── pipeline/
│   │   ├── common.py              # Overpass download + cache, DB URL
│   │   ├── network_query.overpassql
│   │   ├── places_query.overpassql
│   │   ├── split_ways.py          # pure function
│   │   ├── import_network.py
│   │   ├── import_places.py
│   │   └── aliases.json
│   └── tests/
│       ├── unit/                  # no DB, no network
│       ├── integration/           # real PostGIS via testcontainers
│       ├── fixtures/
│       │   ├── small_network.py   # the hand-drawn graph in code
│       │   └── small_network.sql  # the same graph for the DB
│       └── conftest.py
└── frontend/
    ├── package.json  vite.config.ts  tsconfig.json
    └── src/
        ├── main.tsx  App.tsx
        ├── api/                   # client.ts, types.ts (mirror backend schemas)
        ├── components/            # MapView, PlannerPanel, PlaceSearch, ProfileToggle,
        │                          # RouteSummary, NetworkLegend, AskBox, ClarifyOptions
        └── __tests__/
```

The existing skeleton (`backend/app/main.py`, `backend/tests/test_health.py`,
`backend/app/routing/__init__.py`, `docker-compose.yml`, `.github/workflows/ci.yml`, README,
ADR 0001 template) stays and gets extended. Move `test_health.py` into `tests/unit/`.

---

## 5. Database schema

Four Alembic migrations, each written as raw SQL with `op.execute(...)`:

**0001 enable extensions:** `CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS pg_trgm;`

**0002 network**
```sql
CREATE TABLE nodes (
    id              BIGINT PRIMARY KEY,              -- OSM node id
    geom            geometry(Point, 4326) NOT NULL,
    kerb            TEXT,                            -- lowered|flush|raised|no|rolled|NULL (unknown)
    tactile_paving  BOOLEAN,
    barrier         TEXT
);
CREATE TABLE edges (
    id          BIGSERIAL PRIMARY KEY,
    osm_way_id  BIGINT,
    source      BIGINT NOT NULL REFERENCES nodes(id),
    target      BIGINT NOT NULL REFERENCES nodes(id),
    geom        geometry(LineString, 4326) NOT NULL,  -- runs source → target
    length_m    DOUBLE PRECISION NOT NULL,            -- ST_Length(geom::geography)
    highway TEXT, footway TEXT, surface TEXT, incline TEXT,
    wheelchair TEXT, crossing TEXT, lit BOOLEAN,
    is_steps    BOOLEAN GENERATED ALWAYS AS (highway = 'steps') STORED
);
CREATE INDEX nodes_geom_idx ON nodes USING GIST (geom);
CREATE INDEX edges_geom_idx ON edges USING GIST (geom);
CREATE INDEX edges_source_idx ON edges (source);
CREATE INDEX edges_target_idx ON edges (target);
```
Only graph vertices (intersections and tagged points) are stored as nodes. Shape points between
vertices live only inside `edges.geom`.

**0003 places**
```sql
CREATE TABLE places (
    id       SERIAL PRIMARY KEY,
    osm_id   BIGINT,
    name     TEXT NOT NULL,
    aliases  TEXT[] NOT NULL DEFAULT '{}',
    geom     geometry(Point, 4326) NOT NULL          -- building centroid
);
CREATE INDEX places_geom_idx ON places USING GIST (geom);
CREATE INDEX places_name_trgm_idx ON places USING GIN (lower(name) gin_trgm_ops);
```

**0004 crossing island**
```sql
ALTER TABLE nodes ADD COLUMN crossing_island BOOLEAN;  -- OSM crossing:island on the road point
ALTER TABLE edges ADD COLUMN crossing_island BOOLEAN;  -- the same tag on the crossing way
```
Mappers use either place, so both are stored. NULL means not tagged, or not re-imported yet.

Coordinate order warning: PostGIS, WKT and GeoJSON use **(lon, lat)**. Our Python `LatLon` and the
API's `from=`/`to=` query strings use **(lat, lon)**. Convert only in the repositories and in
`api/geojson.py`.

---

## 6. Routing core (`backend/app/routing/`, pure Python)

### 6.1 `geo.py`
- `@dataclass(frozen=True) class LatLon: lat: float; lon: float`. `__post_init__` raises
  `ValueError` unless −90 ≤ lat ≤ 90 and −180 ≤ lon ≤ 180 (and neither is NaN).
- `LatLon.parse("43.07,-89.40") -> LatLon` (lat first). Raises `ValueError` on bad input.
- `haversine(a: LatLon, b: LatLon) -> float` in meters, Earth radius `6_371_008.8`.

### 6.2 `graph.py`
- `@dataclass(frozen=True) Node(id: int, pos: LatLon, kerb: str | None, tactile_paving: bool | None, barrier: str | None, crossing_island: bool | None)`
- `@dataclass(frozen=True) Edge(id, osm_way_id, source, target, coords: tuple[LatLon, ...], length_m, highway, footway, surface, incline, wheelchair, crossing, lit, crossing_island)`
  plus the derived `crossing_curbs` (see §6.3), with properties `is_steps` (`highway == "steps"`) and `is_crossing`
  (`footway == "crossing"` or `crossing is not None`).
- `@dataclass(frozen=True) Arc(edge: Edge, from_id: int, to_id: int)` with
  `coords()` returning the edge's shape in travel direction (reversed when going target → source).
- `class Graph`, built with `Graph.build(nodes, edges)`:
  - adjacency `dict[int, tuple[Arc, ...]]`, each edge stored once per direction;
  - skips self-loops and edges whose endpoints are missing;
  - `node(id)`, `arcs_from(id)`, `__contains__`, `node_count`, `edge_count`;
  - labels connected components with BFS; `in_main_component(id)` is True for the largest one.

### 6.3 `edge_cost.py`: the accessibility rules

Two profiles: `Profile.STANDARD` (1.3 m/s) and `Profile.WHEELCHAIR` (1.0 m/s), a `str` Enum whose
values are `"standard"` and `"wheelchair"`.

`assess(edge, from_node, to_node, profile) -> Assessment(blocked: bool, factor: float, warnings: tuple[str, ...], block_reasons: tuple[str, ...])`,
plus `status` → `"blocked" | "caution" | "ok"` (caution = factor > 1 or any warning).
`cost(...) -> float | None` = `length_m * factor`, or `None` if blocked.

Factors **multiply**. All factor constants sit at the top of the module.

| Condition | STANDARD | WHEELCHAIR | Wheelchair warning / block reason |
|---|---|---|---|
| `highway=steps` | ×1.0 | blocked | "stairs" |
| `wheelchair=no` | ×1.0 | blocked | "a path marked not wheelchair accessible" |
| Crossing piece, a curb at either end is `raised` | ×1.0 | blocked | "a raised curb with no ramp" |
| Whole crossing, no curb known to be passable | ×1.0 | ×1.5 | "curb ramp unknown" |
| Whole crossing, some curbs known to be passable but not all | ×1.0 | ×1.0 | "curb ramp unknown" (warning only) |
| Whole crossing, every curb known and passable | ×1.0 | ×1.0 | |
| Unpaved surface (`gravel dirt grass sand unpaved fine_gravel ground earth mud pebblestone woodchips`) | ×1.2 | ×3.0 | "unpaved surface" |
| Incline > 8% (absolute) | ×1.0 | blocked | "an incline steeper than 8%" |
| Incline 5–8% inclusive | ×1.0 | ×2.0 | "steep incline (5–8%)" |
| Road with no sidewalk (`highway` in `residential service unclassified tertiary secondary primary living_street`) | ×1.1 | ×1.3 | "no sidewalk mapped (walks along a road)" |

For crossings, *passable* means `kerb` is `lowered`, `flush`, `no` or `rolled`. *Unknown* means the tag
is missing or has any value other than those and `raised`. A raised curb blocks every piece that
touches it, whatever the rest of the crossing is. A partly known crossing adds a warning without
raising the cost, so it is `caution` on the map but routing doesn't avoid it. STANDARD never gets
warnings.

**Whole crossings (`crossings.py`).** The importer splits a crossing at its curbs and at the road, so
one edge rarely touches both curbs. `mark_crossings(nodes, edges)` runs once when the graph is loaded
and stores the verdict on every piece as `Edge.crossing_curbs` (a derived field, not a DB column).
- Pieces belong to the same crossing if they meet and are parts of the same OSM way, or if they are
  the only two crossing pieces at a point where no sidewalk or path joins.
- Every curb counts as known and passable only if (1) no mapped curb is raised or of unknown height,
  (2) there are two passable curbs per road crossed, not counting tags on the road node itself, and
  at least two when no road is recorded, and (3) every piece touches a passable curb.
- A traffic island has two curbs of its own. If `crossing_island` is true on any piece or node of a
  crossing, it needs four passable curbs, so an unmapped island gives the warning without extra cost.
  `no` or a missing tag changes nothing, and one `yes` outweighs a `no` on the other tag.
- Exception: a crossing that ends on the island is only one half, and one of its two curbs is the
  island's, so rule (2) applies unchanged. An end is on the island if a `footway=traffic_island` way
  touches it, or if its paths total at most 30 m and lead to another crossing.
- `assess` judges a crossing edge without a verdict by its own two ends. `/api/network` therefore
  uses the graph's copy of each crossing edge.

Incline parsing: `"6%"`, `"-10 %"`, `"5°"` (convert with `tan`). Values without a number
(`up`, `down`, `yes`) are ignored.

**Invariant:** every factor ≥ 1.0. A* depends on this.

### 6.4 `astar.py`
`route(graph, start, goal, profile) -> RouteResult | None`
- Priority queue (`heapq`) on f = g + h, with lazy deletion (skip already-closed nodes).
- h = `haversine(node, goal) * 0.99`. It's admissible because every edge costs ≥ its length and no
  path is shorter than a straight line; the 0.99 absorbs the sphere vs. ellipsoid difference with
  PostGIS lengths. Put this reasoning in the docstring.
- `RouteResult(node_path, coords, distance_m, cost, est_minutes, warnings, profile)`: `distance_m`
  is real length (not weighted), `est_minutes = distance_m / speed / 60`, and warnings are
  deduplicated in route order.
- `start == goal` returns a 0 m route with one coordinate. Unknown node ids return `None`.

### 6.5 Hand-drawn test network (`tests/fixtures/`)
The same graph in `small_network.py` (Python objects) and `small_network.sql` (DB rows):

```
 43.0730   9 ------ 10
                    |  (steps, edge 12: the only way to 9/10)
 43.0720   7 ------ 8
           |gravel  |
 43.0710   4 =xing= 5 ------ 6        nodes 4,5: kerb=lowered
           |        |xing    |  \
 43.0700   1 ------ 2 ------ 3   \    node 2: kerb=raised
            \________steps (edge 7, 1 -> 6)
       -89.4000 -89.3990 -89.3980
```
Edges: 1(1-2 sidewalk) 2(2-3 sidewalk) 3(1-4 sidewalk) 4(4-5 crossing) 5(5-6 sidewalk)
6(3-6 sidewalk) 7(1-6 steps) 8(2-5 crossing) 9(4-7 path, gravel) 10(5-8 sidewalk)
11(7-8 sidewalk) 12(8-10 steps) 13(9-10 sidewalk). Edges are straight lines. Lengths come from
`haversine` in Python and `ST_Length(geom::geography)` in SQL. Places in the SQL fixture:
1 "Helen C. White Hall" (alias "College Library") near node 1; 2 "Memorial Union" (alias "union")
near node 6; 3 "Union South" (alias "union") near node 7; 4 "Bascom Hall" (alias "Bascom") near node 10.

Required routing tests (exact expected paths):
- STANDARD 1→3 = [1,2,3] (~162.5 m)
- STANDARD 1→6 = [1,6] (takes the stairs); WHEELCHAIR 1→6 has 4 nodes and doesn't use edge 7
- STANDARD 2→5 = [2,5]; WHEELCHAIR 2→5 has 4 nodes (avoids the raised curb)
- STANDARD 4→7 = [4,7]; WHEELCHAIR 4→7 = [4,5,8,7] (avoids gravel)
- WHEELCHAIR 1→10 = None; STANDARD 1→10 exists
- start == goal; unknown node; coordinates follow travel direction; est_minutes uses profile speed
- One `edge_cost` test per table row, plus "factors multiply" and "every factor ≥ 1"

---

## 7. Data pipeline (`backend/pipeline/`)

Run as modules from `backend/`: `python -m pipeline.import_network [--refresh]`, then
`python -m pipeline.import_places [--refresh]`.

**`network_query.overpassql`**
```
[out:json][timeout:180];
(
  way["highway"~"^(footway|pedestrian|path|steps|living_street|residential|service|unclassified|tertiary|secondary|primary)$"]
     ["foot"!="no"]["access"!="private"]
     (43.060,-89.430,43.085,-89.375);
);
(._;>;);
out body;
```
**`places_query.overpassql`:** `way` and `relation` with `name` and either `building` or
`leisure=stadium` in the same box, `out center tags;`. Open-air stadiums (Camp Randall) have no
`building` tag. An object matching both rules is returned once.

**`common.py`:** POSTs to `https://overpass-api.de/api/interpreter` with a `User-Agent` header and
caches raw JSON in `data/` (gitignored). It re-downloads only with `--refresh`. DB URL comes from
`DATABASE_URL`.

**`split_ways.py`** (pure, the most important test target):
`split_ways(ways, split_nodes=frozenset()) -> list[EdgeSpec]`
1. Drop consecutive duplicate nodes. Drop ways with fewer than 2 nodes.
2. Count how many times each node appears across all ways.
3. Split each way at index 0, the last index, any node used ≥ 2 times, and any node in
   `split_nodes` (the import passes nodes tagged `kerb`, `barrier` or `highway=crossing`).
4. A segment whose first node equals its last (a loop) is cut in half. `[a, a]` is dropped.

Tests: way with no intersections; T-intersection; plus-shaped intersection; closed loop; crossing
way sharing a node with a sidewalk; forced split at a kerb node; duplicate consecutive nodes;
degenerate way.

**`import_network.py`:** a pure `build_rows(overpass_json)` (tested) builds node rows (vertices
only) and edge rows (WKT `LINESTRING(lon lat, ...)`, tags, `lit` yes/no → bool). Both kinds of row
store `crossing:island` yes/no → bool. Then one transaction: `TRUNCATE edges, nodes RESTART IDENTITY CASCADE`, insert nodes, insert edges with
`ST_GeomFromText(wkt, 4326)` and `ST_Length(geom::geography)`. Print node count, edge count and km.
If the tables or columns don't exist, exit with a message telling the user to run `alembic upgrade head`.

**`import_places.py`:** a pure `build_place_rows` (tested); truncate and insert places; apply
`aliases.json` (`[{"name": ..., "aliases": [...]}]`), printing a warning for every alias entry that
matches no place. Starting aliases: Helen C. White Hall → College Library; Memorial Union →
union, Mem U; Union South → union; Wisconsin State Capitol → capitol, state capitol; Bascom Hall →
Bascom; Memorial Library → Memlib; Computer Sciences Building → CS building; Camp Randall
Stadium → Camp Randall; Kohl Center → Kohl; Chazen Museum of Art → Chazen; Van Hise Hall → Van Hise;
Grainger Hall → Grainger. Names must be checked against real OSM data after the first import.

---

## 8. Backend services

### 8.1 Network repository and loader (`app/network/`)
- `find_all_nodes()`, `find_all_edges()`: coordinates via `ST_Y/ST_X` and `ST_AsText(geom)`; parse
  WKT in a tested helper.
- `nearest_nodes(point: LatLon, k: int) -> list[int]`:
  `ORDER BY geom <-> ST_SetSRID(ST_MakePoint(lon, lat), 4326) LIMIT k`.
- `edges_in_bbox(min_lon, min_lat, max_lon, max_lat, limit)`:
  `WHERE geom && ST_MakeEnvelope(..., 4326)`.
- `load_graph(pool) -> Graph`. Mark whole crossings (§6.3) before building. Log node and edge counts. An empty DB gives an empty graph and a
  warning, not a crash.

### 8.2 Places (`app/places/`)
- Repository: `find_by_id`, `find_exact(text)` (name or any alias, case-insensitive),
  `search(text, limit)` (`ILIKE`, escaping `%`, `_` and `\`; whole name or alias matches first, then
  shorter names),
  `fuzzy(text, limit)` (`similarity()` ≥ 0.40 over name and aliases, best first).
- `PlaceResolver.resolve(text) -> Found(place) | Ambiguous(options≤5) | NotFound(text)`.
  Normalize first: lowercase, trim, collapse spaces, strip trailing punctuation, drop a leading
  "the ". Try exact → substring → fuzzy, stopping at the first that returns anything. One result is
  Found; several are Ambiguous ("union" matches two buildings).

### 8.3 RouteService (`app/services/route_service.py`)
`route(from_: LatLon, to: LatLon, profile) -> RouteResult`
- Snap each point: take the 10 nearest nodes and pick the first in the main component (fall back
  to the first in the graph). If it's more than `max_snap_m` (500) away, raise `OutsideAreaError`
  ("The start is outside the mapped area (nearest walkway is 812 m away).").
- Run A*. On failure raise `NoRouteError`. For WHEELCHAIR, run STANDARD and gather the block reasons
  on that path: "No wheelchair-accessible path found. The only connection uses stairs."

---

## 9. API contract

Base path `/api`, except `/health`. All errors: `{"error": "<human-readable message>"}`. Override
FastAPI's default 422 validation response to return **400** in this shape. Every endpoint has
Pydantic response models so `/docs` is complete.

| Method | Path | Success | Errors |
|---|---|---|---|
| GET | `/health` | `{"status": "UP"}` | |
| GET | `/api/places?q=union` | `[{"id", "name", "lat", "lon"}]` (≤ 10; substring, else fuzzy) | 400 if `q` < 2 or > 100 chars |
| GET | `/api/route?from=lat,lon&to=lat,lon&profile=wheelchair` | GeoJSON Feature (below) | 400 bad input or outside area; 404 no route / unknown place; 503 graph not loaded |
| GET | `/api/route?fromPlace=1&toPlace=2&profile=standard` | same | same |
| GET | `/api/network?bbox=minLon,minLat,maxLon,maxLat&profile=wheelchair` | FeatureCollection; each feature's properties: `id, status, highway, footway, surface, notes` | 400 bad bbox or a side > 0.2° |
| POST | `/api/ask` body `{"text": "..."}` | one of the three shapes below | 400 bad JSON; 429 rate limited (`{"type":"error","message":...}`) |

`profile` defaults to `standard`. Each end takes either coordinates or a place id; both or neither
is a 400.

Route Feature:
```json
{"type": "Feature",
 "geometry": {"type": "LineString", "coordinates": [[-89.4, 43.07], [-89.399, 43.07]]},
 "properties": {"profile": "wheelchair", "distance_m": 273.6, "est_minutes": 4.6,
                "warnings": ["curb ramp unknown"], "node_count": 4}}
```
Ask responses (always HTTP 200 unless rate limited or malformed):
```json
{"type": "route", "from": {"id":1,"name":"...","lat":0,"lon":0}, "to": {...}, "profile": "wheelchair", "route": <Feature>}
{"type": "clarify", "question": "Which place did you mean by \"union\"?", "options": [{...},{...}],
 "questions": [{"field": "from", "question": "...", "options": [...]}],
 "from": null, "to": {...}, "profile": "standard"}
{"type": "error", "message": "I couldn't find a place called \"Hogwarts\"."}
```
`question`/`options` mirror the first entry of `questions`. Answering a clarification costs no
second LLM call: the frontend calls `/api/route?fromPlace=&toPlace=` directly.

---

## 10. AI layer (`app/ai/`)

- `llm.py`: `class LlmClient(Protocol): def parse(self, text: str) -> ToolCall | None`, with
  `ToolCall(from_place, to_place, profile)`. Errors raise `LlmError`.
- `anthropic_client.py`: one tool, `find_accessible_route(from_place: str, to_place: str, profile: "standard"|"wheelchair")`,
  with `tool_choice` auto. A text-only reply means "not a route request" → `None`. Timeout of 15 s.
  The API key comes from `LLM_API_KEY`; a missing key raises `LlmError` without a network call.
  System prompt rules: call the tool only for route or direction requests; correct
  the spelling of misspelled words in place names, but otherwise keep the user's name (nicknames and
  abbreviations included), dropping a leading "the"; **never choose between similarly named
  places** (pass "union", not "Memorial Union") or complete a name. The tool and parameter
  descriptions repeat the spelling rule and must agree with the prompt, and no example may be copied
  from the eval questions. Profile is wheelchair if the user mentions a
  wheelchair, accessibility, stroller, walker, mobility scooter, crutches, avoiding stairs or
  step-free; otherwise standard.
- `ask_service.py`: text (blank or > 500 chars → error, no LLM call) → `parse` (any exception →
  "Sorry, the assistant is unavailable right now. You can still choose places with the search
  boxes.") → `None` → "I can only plan walking routes between places on the UW–Madison campus and
  downtown…" → resolve both ends (NotFound → error naming the text; Ambiguous → clarify) →
  RouteService (its errors become `{"type":"error"}`). It never raises to the controller.
- `rate_limit.py`: token bucket, 10 requests/minute per client plus 500/day globally, with an
  injectable clock for tests. The client IP is the socket address, or the first `X-Forwarded-For`
  hop only when `TRUST_PROXY_HEADERS=true` (prod, behind Tailscale Funnel, which overwrites the header).
- Tests replace the LLM with a fake class; no test touches the network.

**Eval (`eval/`):** `ask_questions.jsonl` has 50+ lines
`{"category", "text", "expect": "route"|"clarify"|"error", "from", "to", "profile"}`, using place
**names**. Categories: direct, nickname, typo, profile detection, ambiguous, nonsense.
`run_eval.py` (standard library only) POSTs each question, prints a Markdown accuracy table by
category, lists failures, appends to `eval/history.csv` with a `--note`, and supports `--base-url`
and `--delay`.

---

## 11. Frontend (`frontend/`)

Vite + React + TypeScript (strict). The map is `@arcgis/core` with the OpenStreetMap basemap (if the
`osm` basemap id needs an API key, use an OSM `WebTileLayer`). In dev, `/api` proxies to
`localhost:8000`. In prod, FastAPI serves the built files.

Features:
- Click once for the start and again for the end (that routes); search boxes call `/api/places`
  with a 200 ms debounce.
- Profile toggle (Walking / Wheelchair). Changing it re-routes and recolors the network.
- Route drawn as a line, with a summary: distance, minutes, warnings list.
- "Show network" toggle: GeoJSON layer from `/api/network`, green `ok`, yellow `caution`, red
  `blocked`, with a popup showing tags and notes.
- Ask box: shows clarify options as buttons, asks each question in turn, then calls
  `/api/route?fromPlace=&toPlace=`.
- Errors shown inline. Loading states.
- The app itself must be accessible: labels on every input, keyboard reachable, visible focus,
  `aria-live` for results, color plus text for statuses, and it works at 360 px wide.
- `src/api/types.ts` mirrors §9 exactly. `src/api/client.ts` is the only place that calls `fetch`.

Tests: the API client (mock `fetch`), RouteSummary rendering, AskBox clarify flow.
`npm run lint`, `npm run typecheck`, `npm test` and `npm run build` must pass.

---

## 12. Testing and quality gates

Every PR must pass, locally and in CI:
- Backend: `ruff check .`, `ruff format --check .`, `mypy app pipeline`, `pytest` (unit +
  integration). Coverage ≥ 90% for `app/routing` and `pipeline/split_ways.py`, ≥ 80% overall.
- Frontend: lint, typecheck, test, build.
- Integration tests use one session-scoped PostGIS container (`testcontainers`, image
  `postgis/postgis:16-3.4`): run `alembic upgrade head`, load `small_network.sql`, build the app
  against it. Mark them `@pytest.mark.integration` so `pytest -m "not integration"` runs without
  Docker.
- Required integration tests: migrations apply; seed counts (10 nodes, 13 edges); KNN nearest node;
  bbox returns edges 1, 3 and 7 for the box (-89.4004, 43.0698, -89.3996, 43.0702); place exact,
  alias, substring, fuzzy ("bascum hall" → Bascom Hall) and ambiguous ("the Union"); HTTP tests for
  every endpoint including 400, 404 and the wheelchair 1→10 "stairs" message; `/api/ask` with no API
  key returns `{"type":"error"}`.

---

## 13. CI/CD and deployment

**`ci.yml`** (push + PR): a `backend` job (Python 3.12, install `.[dev]`, ruff, mypy, pytest; Docker
is available on `ubuntu-latest`) and a `frontend` job (Node LTS, `npm ci`, lint, typecheck, test,
build).

**`backend/Dockerfile`** (multi-stage): stage 1 builds the frontend with Node; stage 2 installs the
Python package and copies `frontend/dist` into the image as static files; it runs Uvicorn as a
non-root user with a `HEALTHCHECK` on `/health`. The build context is the repo root.

**Hosting.** The app runs on Aaron's home server. The first plan was an AWS EC2 instance with Caddy
for HTTPS; it changed because the home server costs nothing extra. Tailscale Funnel accepts public
HTTPS traffic for `https://<machine>.<tailnet>.ts.net` and passes it to the app on the server, so
there is no domain, no reverse proxy container and no open router port.

**`infra/docker-compose.prod.yml`:** `db` (PostGIS, named volume, no published port), `app` (GHCR
image, env from `.env`, runs `alembic upgrade head` before starting, published on
`127.0.0.1:${APP_PORT:-18430}` only), and an `importer` service under a `tools` profile that runs both
pipeline imports against `db`. All have `no-new-privileges`, a size-limited log and a memory limit
based on measurements; `app` and `importer` also drop all Linux capabilities.
- `TRUST_PROXY_HEADERS=true` is safe because only programs on the server can reach the app's port, and
  Tailscale replaces any `X-Forwarded-For` a visitor sends with their real address.
- Funnel doesn't compress, so the app does, with Starlette's `GZipMiddleware`.

**`deploy.yml`** (on push to `main`, after CI passes): build and push
`ghcr.io/<owner>/accessible-sidewalk-map:<commit hash>`. It stops there. GitHub can't reach the home
server, and a self-hosted runner on a public repo could let outside code run at home.

**`infra/update.sh [commit]`** (run on the server): download the image for the newest commit on `main`
or the given one, check out the same commit, start it and wait until it is healthy. It removes only the
image it replaced and never prunes, because other containers may run on the server.

**`infra/README.md`:** the setup guide: check the server; install Docker if missing; create `.env`;
start the app and import the map; check it privately; turn on Funnel for port 443 only, leaving existing
`tailscale serve` entries private; update, troubleshoot and turn it off.

Settings in `.env` (never committed): `DB_PASSWORD`, `LLM_API_KEY`, and optionally `LLM_MODEL` and
`APP_PORT`. GitHub needs no deployment secrets.

---

## 14. Work breakdown for parallel agents

Each workstream is one agent thread on its own branch/worktree, producing one PR (split larger work
into a few PRs). **Only touch the files your workstream owns.** If you need a change in a file you
don't own, describe it in your PR and stop; don't edit it.

### Wave 0: foundations (run first; everything depends on these)

| ID | Workstream | Owns | Done when |
|---|---|---|---|
| **W0-B** | Backend foundations | `backend/pyproject.toml`, `app/config.py`, `app/db.py`, `app/main.py`, `alembic.ini`, `backend/migrations/`, `app/api/schemas.py`, `app/api/errors.py`, `app/api/health.py`, `tests/conftest.py`, `tests/fixtures/`, `app/routing/geo.py` + `graph.py` **dataclasses only** (Node, Edge, Arc, LatLon, no algorithms), `.github/workflows/ci.yml` (backend job) | Migrations apply in a testcontainer; fixtures load; `/health` test passes; schemas match §9; CI green |
| **W0-F** | Frontend scaffold | `frontend/**` scaffold, `src/api/types.ts`, `src/api/client.ts`, frontend CI job (append to `ci.yml` after W0-B merges) | `npm run build` and tests pass; types match §9 |

### Wave 1 (parallel, after Wave 0 merges)

| ID | Workstream | Owns | Done when |
|---|---|---|---|
| **W1-R** | Routing core | `app/routing/geo.py` (haversine, parse), `graph.py` (Graph build, components), `edge_cost.py`, `astar.py`, `tests/unit/routing/` | All §6 tests pass; routing coverage ≥ 90% |
| **W1-P** | Data pipeline | `backend/pipeline/**`, `tests/unit/pipeline/` | §7 tests pass; dry run of `build_rows` on a cached sample works |
| **W1-D** | Repositories | `app/network/repository.py`, `app/places/**`, `tests/integration/test_repositories.py`, `tests/unit/places/` | §8.1–8.2 and repository integration tests pass |
| **W1-M** | Map UI | `frontend/src/components/**` (except AskBox, ClarifyOptions), `App.tsx`, styles | Works against mocked API responses; tests pass |
| **W1-O** | Deployment | `backend/Dockerfile`, `infra/**`, `.github/workflows/deploy.yml`, `.dockerignore` | Image builds locally; compose prod config validates; deploy workflow publishes an image without extra secrets |

### Wave 2 (after W1-R and W1-D)

| ID | Workstream | Owns | Done when |
|---|---|---|---|
| **W2-A** | API + RouteService | `app/services/**`, `app/network/loader.py`, `app/api/routes.py`, `places.py`, `network.py`, `geojson.py`, router registration in `main.py`, `tests/integration/test_api.py` | Every §9 endpoint except `/api/ask` works and is tested |

### Wave 3 (after W2-A)

| ID | Workstream | Owns | Done when |
|---|---|---|---|
| **W3-AI** | AI layer + eval | `app/ai/**`, `app/api/ask.py`, `tests/unit/ai/`, `eval/**` | §10 complete; fake-LLM tests pass; eval runs against a local server |
| **W3-UI** | Frontend integration | `AskBox`, `ClarifyOptions`, wiring to the real API, dev proxy | Plans a real route in the browser against the local backend |
| **W3-DOC** | Docs | `docs/architecture.md`, `docs/accessibility-rules.md`, `README.md` (not ADRs) | Docs match the code; README has run steps and placeholders for results |

### Human checkpoints (Aaron)
1. Review and merge each PR. Read its "How this works" section first.
2. After W1-P and W1-D: run the real import locally, check the data in QGIS, fix `aliases.json`
   names, and record node/edge/km counts.
3. Before W1-O goes live: set a monthly spend limit in the Claude Console, follow `infra/README.md` on
   the server, and check that existing `tailscale serve` entries are still private.
4. Before W3-AI's eval: add an LLM API key; run the eval, then record baseline accuracy and each
   improvement.
5. Write the ADRs in `docs/decisions/` in your own words: 0001 Python/FastAPI, 0002 SQL vs ORM,
   0003 the LLM never computes routes, 0004 in-memory A* in Python vs pgRouting.

---

## 15. Definition of done (Phase 1)

- The live HTTPS link plans a wheelchair route that avoids stairs, from a phone on cellular data.
- "wheelchair route from College Library to the Capitol" works; "the Union" asks which one.
- CI is green; every quality gate in §12 passes.
- The README shows real network counts, eval accuracy, an architecture diagram, a screenshot,
  limitations and OSM attribution.
