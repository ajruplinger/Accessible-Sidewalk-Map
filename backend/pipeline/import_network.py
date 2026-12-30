"""Import the walkable street network: `python -m pipeline.import_network [--refresh]`.

`build_rows` turns raw Overpass JSON into table rows and is pure, so it is tested without a
database. `replace_network` then swaps the new rows in within a single transaction.
"""

import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import psycopg

from pipeline.common import (
    CACHE_DIR,
    OverpassJson,
    PipelineError,
    load_overpass,
    parse_refresh,
    run_in_database,
)
from pipeline.split_ways import Way, split_ways

QUERY_PATH = Path(__file__).with_name("network_query.overpassql")
CACHE_PATH = CACHE_DIR / "network.json"

# The values nodes.kerb may hold. OSM also has vague ones such as "yes" (a kerb of unknown
# height); those become NULL so routing treats them as unknown rather than as safe.
KNOWN_KERBS = frozenset({"lowered", "flush", "raised", "no", "rolled"})


@dataclass(frozen=True)
class NodeRow:
    """One row for the `nodes` table."""

    id: int
    lon: float
    lat: float
    kerb: str | None
    tactile_paving: bool | None
    barrier: str | None
    crossing_island: bool | None


@dataclass(frozen=True)
class EdgeRow:
    """One row for the `edges` table, with its shape as WKT text."""

    osm_way_id: int
    source: int
    target: int
    wkt: str
    highway: str | None
    footway: str | None
    surface: str | None
    incline: str | None
    wheelchair: str | None
    crossing: str | None
    lit: bool | None
    crossing_island: bool | None


@dataclass(frozen=True)
class NetworkRows:
    """Everything one import writes."""

    nodes: list[NodeRow]
    edges: list[EdgeRow]


@dataclass(frozen=True)
class NetworkStats:
    """What the database holds after an import."""

    node_count: int
    edge_count: int
    km: float


def build_rows(overpass_json: OverpassJson) -> NetworkRows:
    """Convert an Overpass response into rows, keeping only graph vertices as nodes."""
    elements = overpass_json["elements"]
    nodes = {element["id"]: element for element in elements if element["type"] == "node"}
    ways = {element["id"]: element for element in elements if element["type"] == "way"}

    for way_id, way in ways.items():
        missing = [node_id for node_id in way["nodes"] if node_id not in nodes]
        if missing:
            # Skipping the point would draw a straight line that doesn't exist in reality.
            raise PipelineError(
                f"Way {way_id} uses node {missing[0]}, which is not in the download. "
                "Run again with --refresh."
            )

    split_nodes = {node_id for node_id, node in nodes.items() if _is_accessibility_point(node)}
    specs = split_ways(
        (Way(way_id, tuple(way["nodes"])) for way_id, way in ways.items()), split_nodes
    )

    edge_rows: list[EdgeRow] = []
    for spec in specs:
        tags = _tags(ways[spec.way_id])
        edge_rows.append(
            EdgeRow(
                osm_way_id=spec.way_id,
                source=spec.source,
                target=spec.target,
                wkt=_linestring([nodes[node_id] for node_id in spec.node_ids]),
                highway=tags.get("highway"),
                footway=tags.get("footway"),
                surface=tags.get("surface"),
                incline=tags.get("incline"),
                wheelchair=tags.get("wheelchair"),
                crossing=tags.get("crossing"),
                lit=_yes_no(tags.get("lit")),
                crossing_island=_yes_no(tags.get("crossing:island")),
            )
        )

    vertex_ids = sorted({end for spec in specs for end in (spec.source, spec.target)})
    return NetworkRows([_node_row(nodes[node_id]) for node_id in vertex_ids], edge_rows)


def replace_network(connection: psycopg.Connection, rows: NetworkRows) -> NetworkStats:
    """Replace all network data with `rows`. The caller owns the transaction."""
    if not rows.edges:
        raise PipelineError("The download contains no walkable ways; keeping the existing data.")

    with connection.cursor() as cursor:
        cursor.execute("TRUNCATE edges, nodes RESTART IDENTITY CASCADE")
        # Nodes go first because edges.source and edges.target are foreign keys to them.
        # PostGIS points are (x, y), which means longitude before latitude.
        cursor.executemany(
            """INSERT INTO nodes (id, geom, kerb, tactile_paving, barrier, crossing_island)
               VALUES (%(id)s, ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326),
                       %(kerb)s, %(tactile_paving)s, %(barrier)s, %(crossing_island)s)""",
            [asdict(node) for node in rows.nodes],
        )
        # The ::geography cast makes ST_Length return meters. Plain 4326 geometry would
        # give a meaningless length in degrees.
        cursor.executemany(
            """INSERT INTO edges (osm_way_id, source, target, geom, length_m, highway, footway,
                                  surface, incline, wheelchair, crossing, lit,
                                  crossing_island)
               VALUES (%(osm_way_id)s, %(source)s, %(target)s,
                       ST_GeomFromText(%(wkt)s, 4326),
                       ST_Length(ST_GeomFromText(%(wkt)s, 4326)::geography),
                       %(highway)s, %(footway)s, %(surface)s, %(incline)s, %(wheelchair)s,
                       %(crossing)s, %(lit)s, %(crossing_island)s)""",
            [asdict(edge) for edge in rows.edges],
        )
        cursor.execute(
            """SELECT (SELECT count(*) FROM nodes), count(*), sum(length_m) / 1000 FROM edges"""
        )
        row = cursor.fetchone()
        assert row is not None  # an aggregate query always returns one row
        return NetworkStats(node_count=row[0], edge_count=row[1], km=row[2])


def main(argv: list[str] | None = None) -> None:
    """Download or read the cache, import the network and print a summary."""
    refresh = parse_refresh("Import the walkable network from OpenStreetMap.", argv)
    try:
        rows = build_rows(load_overpass(QUERY_PATH, CACHE_PATH, refresh))
        stats = run_in_database(lambda connection: replace_network(connection, rows))
    except PipelineError as error:
        sys.exit(str(error))  # prints to stderr and exits with status 1
    print(f"Imported {stats.node_count} nodes, {stats.edge_count} edges, {stats.km:.1f} km")


def _tags(element: OverpassJson) -> dict[str, str]:
    """Return an element's tags; Overpass omits the key when there are none."""
    tags: dict[str, str] = element.get("tags", {})
    return tags


def _is_accessibility_point(node: OverpassJson) -> bool:
    """Return whether a node must become a vertex even if no other way meets there."""
    tags = _tags(node)
    return "kerb" in tags or "barrier" in tags or tags.get("highway") == "crossing"


def _node_row(node: OverpassJson) -> NodeRow:
    """Convert one Overpass node into a table row."""
    tags = _tags(node)
    kerb = tags.get("kerb")
    return NodeRow(
        id=node["id"],
        lon=node["lon"],
        lat=node["lat"],
        kerb=kerb if kerb in KNOWN_KERBS else None,
        tactile_paving=_yes_no(tags.get("tactile_paving")),
        barrier=tags.get("barrier"),
        crossing_island=_yes_no(tags.get("crossing:island")),
    )


def _linestring(points: list[OverpassJson]) -> str:
    """Write points as WKT, longitude first. OSM stores exactly seven decimal places."""
    pairs = ", ".join(f"{point['lon']:.7f} {point['lat']:.7f}" for point in points)
    return f"LINESTRING({pairs})"


def _yes_no(value: str | None) -> bool | None:
    """Map OSM's yes/no to a bool; anything else, including no tag, is unknown."""
    return {"yes": True, "no": False}.get(value or "")


if __name__ == "__main__":
    main()
