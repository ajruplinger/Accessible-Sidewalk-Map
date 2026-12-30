"""Import searchable named buildings and stadiums: `python -m pipeline.import_places [--refresh]`.

Nicknames such as "College Library" are not in OpenStreetMap, so they come from `aliases.json`.
"""

import json
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TypedDict

import psycopg

from pipeline.common import (
    CACHE_DIR,
    OverpassJson,
    PipelineError,
    load_overpass,
    parse_refresh,
    run_in_database,
)

QUERY_PATH = Path(__file__).with_name("places_query.overpassql")
ALIASES_PATH = Path(__file__).with_name("aliases.json")
CACHE_PATH = CACHE_DIR / "places.json"


class AliasEntry(TypedDict):
    """One object in `aliases.json`."""

    name: str
    aliases: list[str]


@dataclass(frozen=True)
class PlaceRow:
    """One row for the `places` table."""

    osm_id: int
    name: str
    lon: float
    lat: float
    aliases: tuple[str, ...] = ()


def build_place_rows(overpass_json: OverpassJson) -> list[PlaceRow]:
    """Convert named buildings and stadiums into rows, using the center Overpass computed."""
    return [
        PlaceRow(
            osm_id=element["id"],
            name=element["tags"]["name"],
            lon=element["center"]["lon"],
            lat=element["center"]["lat"],
        )
        for element in overpass_json["elements"]
    ]


def apply_aliases(
    rows: list[PlaceRow], entries: list[AliasEntry]
) -> tuple[list[PlaceRow], list[str]]:
    """Return rows with aliases added, plus every alias entry name that matches no place."""
    aliases_by_name = {entry["name"]: tuple(entry["aliases"]) for entry in entries}
    place_names = {row.name for row in rows}
    with_aliases = [replace(row, aliases=aliases_by_name.get(row.name, ())) for row in rows]
    unmatched = [name for name in aliases_by_name if name not in place_names]
    return with_aliases, unmatched


def replace_places(connection: psycopg.Connection, rows: list[PlaceRow]) -> int:
    """Replace all places with `rows` and return the new count. The caller owns the transaction."""
    if not rows:
        raise PipelineError("The download contains no named places; keeping the existing data.")

    with connection.cursor() as cursor:
        cursor.execute("TRUNCATE places RESTART IDENTITY")
        # psycopg turns a Python list into a PostgreSQL array, but not a tuple.
        # As always in PostGIS, longitude (x) comes before latitude (y).
        cursor.executemany(
            """INSERT INTO places (osm_id, name, aliases, geom)
               VALUES (%(osm_id)s, %(name)s, %(aliases)s,
                       ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326))""",
            [{**asdict(row), "aliases": list(row.aliases)} for row in rows],
        )
    return len(rows)


def main(argv: list[str] | None = None) -> None:
    """Download or read the cache, import places and report aliases that need fixing."""
    refresh = parse_refresh("Import named buildings and stadiums from OpenStreetMap.", argv)
    entries: list[AliasEntry] = json.loads(ALIASES_PATH.read_text(encoding="utf-8"))
    try:
        places = build_place_rows(load_overpass(QUERY_PATH, CACHE_PATH, refresh))
        rows, unmatched = apply_aliases(places, entries)
        count = run_in_database(lambda connection: replace_places(connection, rows))
    except PipelineError as error:
        sys.exit(str(error))  # prints to stderr and exits with status 1
    for name in unmatched:
        print(f'WARNING: aliases.json entry "{name}" matches no place')
    print(f"Imported {count} places")


if __name__ == "__main__":
    main()
