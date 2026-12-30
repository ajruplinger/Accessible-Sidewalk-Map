# Accessible Sidewalk Map

Walking and wheelchair routes around the UW–Madison campus and downtown Madison, built on
OpenStreetMap.

Most cities don't have complete data on sidewalks, crosswalks and curb ramps, so wheelchair and
stroller routing is unreliable. In wheelchair mode this app avoids mapped stairs, raised curbs and
slopes over 8%, penalizes unpaved and unmapped-sidewalk stretches, and warns where the data does
not say whether there is a curb ramp.

> **Screenshot:** _placeholder, to be added._
>
> **Live demo:** _placeholder, not deployed yet._

## What it does

- Plans a route between two places (search by name or nickname) or two clicked points.
- Switches between **Walking** and **Wheelchair**, and lists warnings for the route.
- Shows the network on the map as OK, Caution or Blocked for the chosen traveler.
- **Ask box:** type "wheelchair route from College Library to the Capitol". An LLM only picks out
  the places and profile; ordinary code plans the route. It asks which one you meant when a name
  is ambiguous ("the Union").

> The Ask box follows the design in [PLAN.md](PLAN.md) §9–§11.

## How it works

```mermaid
flowchart LR
    osm[(OpenStreetMap)] -->|Python import| db[(PostGIS)]
    db -->|graph loaded at startup| api[FastAPI + A* routing]
    web[React + ArcGIS map] <-->|JSON / GeoJSON| api
    api <-.->|Ask: from, to, profile| llm[LLM]
```

The routing core is plain Python with no web or database code. Each sidewalk piece costs its
length times a penalty, or is blocked, and A* finds the cheapest path.

- [Architecture](docs/architecture.md)
- [Accessibility rules and their limits](docs/accessibility-rules.md)
- [Decision records](docs/decisions/)

**Stack:** Python 3.12, FastAPI, PostgreSQL 16 with PostGIS, React and TypeScript (Vite), ArcGIS
Maps SDK for JavaScript, Docker, GitHub Actions, AWS EC2.

## Results

| Measure | Value |
|---|---|
| Network (local import, 2026-12-30) | 17,589 nodes, 29,626 edges, 558.2 km |
| Searchable places | 734 |
| Ask box eval accuracy | _placeholder, eval not run yet_ |

## Run it locally

You need [Git](https://git-scm.com/), [Python 3.12+](https://www.python.org/downloads/),
[Node.js 22](https://nodejs.org/) and [Docker](https://docs.docker.com/get-started/get-docker/)
(running).

The database listens on port 5432, the API on 8000 and the web page on 5173. Stop anything else
that uses them.

### Windows (PowerShell)

```powershell
git clone https://github.com/ajruplinger/Accessible-Sidewalk-Map.git
cd Accessible-Sidewalk-Map
docker compose up -d

cd backend
py -3.12 -m venv .venv          # or any newer version
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
python -m pipeline.import_network
python -m pipeline.import_places
uvicorn app.main:app --reload
```

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` first.

In a second terminal, from the repo root:

```powershell
cd frontend
npm ci
npm run dev
```

### macOS / Linux

```bash
git clone https://github.com/ajruplinger/Accessible-Sidewalk-Map.git
cd Accessible-Sidewalk-Map
docker compose up -d

cd backend
python3 -m venv .venv              # must be Python 3.12 or newer
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
python -m pipeline.import_network
python -m pipeline.import_places
uvicorn app.main:app --reload
```

In a second terminal, from the repo root:

```bash
cd frontend
npm ci
npm run dev
```

### Then

Open <http://localhost:5173>. The API docs are at <http://localhost:8000/docs>.

- The database takes a few seconds to start the first time. If `alembic` cannot connect, wait and
  run it again.
- The server loads the network when it starts. Restart it after importing.
- To serve everything from port 8000 instead, run `npm run build` in `frontend/`, then start (or
  restart) `uvicorn` and open <http://localhost:8000>.
- The Ask box needs an Anthropic API key. Put `LLM_API_KEY=your-key` in a file named `.env` in the
  repo root (it is gitignored). Everything else works without it.
- To use a different database, set `DATABASE_URL`.
- `docker compose down` stops the database and keeps the data.

## Importing the data

Run these from `backend/` with the virtual environment active:

```bash
python -m pipeline.import_network    # sidewalks, paths, crossings, stairs, streets
python -m pipeline.import_places     # named buildings and stadiums, plus nicknames
```

Each downloads from the public [Overpass API](https://overpass-api.de/) and caches the result in
`backend/data/`. Add `--refresh` to download again. An import replaces the old data in one
transaction, so a failed run keeps what you had. Nicknames are in
[`backend/pipeline/aliases.json`](backend/pipeline/aliases.json), and the import warns about any
entry that matches no place.

## Tests

Backend, from `backend/`:

```bash
ruff check .
ruff format --check .
mypy app pipeline
pytest                          # all tests; integration tests need Docker running
pytest -m "not integration"     # unit tests only, no Docker
```

Integration tests start their own temporary PostGIS container, so they don't touch your data.

Frontend, from `frontend/`:

```bash
npm run lint
npm run typecheck
npm test
npm run build
```

To evaluate the Ask box against a running server, from the repo root (needs an API key; see
[PLAN.md](PLAN.md) §10):

```bash
python eval/run_eval.py
```

GitHub Actions runs the backend and frontend checks on every push and pull request.

## Deployment

One EC2 instance runs the database, the app and a Caddy HTTPS proxy with Docker Compose. Merging
to `main` deploys once CI passes and the server's secrets are set. See
[infra/README.md](infra/README.md).

## Limitations

- **Routes are only as good as OpenStreetMap.** Don't rely on a route without checking it.
- **No elevation data.** Slopes count only where a path has a numeric `incline` tag, which is
  rare. Ratios such as `1:12` and words such as `up` are ignored.
- **Most curbs are untagged**, and "curb ramp unknown" also appears on many crossings whose ramps
  *are* mapped, because of how the import splits crossings.
- A street is flagged "no sidewalk mapped" from its road type alone.
- Gates and bollards are stored but ignored. Width, surface smoothness, snow and construction are
  not considered.
- Routes go to the network point nearest a building's center, not to an accessible entrance.
- Only the area around campus and downtown is covered.
- The rules have not been tested with wheelchair users.

Details are in [the accessibility rules](docs/accessibility-rules.md).

## Roadmap

| Phase | What it does | Status |
|---|---|---|
| **1. Platform** | OpenStreetMap data in PostGIS, accessible A* routing behind FastAPI, a React map, an Ask box, deployed on AWS | in progress |
| **2. Overhead imagery** | Detect sidewalks and crosswalks in NAIP aerial imagery to find what OpenStreetMap is missing | planned |
| **3. Street imagery** | Detect curb ramps in Mapillary photos and feed them into routing | planned |

## Data and attribution

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under
the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/). The basemap tiles
are also from OpenStreetMap.
