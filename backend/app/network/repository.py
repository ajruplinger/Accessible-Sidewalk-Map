"""SQL queries for the pedestrian network, returned as routing value types.

PostGIS stores points as (lon, lat) while our Python code uses LatLon(lat, lon). This module is
where the two meet, so callers never have to think about the database's order.
"""

from collections.abc import Mapping
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.routing.geo import LatLon
from app.routing.graph import Edge, Node

_WKT_PREFIX = "LINESTRING("
_WKT_SUFFIX = ")"

_SELECT_NODES = """
    SELECT id, ST_Y(geom) AS lat, ST_X(geom) AS lon, kerb, tactile_paving, barrier,
           crossing_island
    FROM nodes
    ORDER BY id
"""

_SELECT_EDGES = """
    SELECT id, osm_way_id, source, target, ST_AsText(geom) AS wkt, length_m,
           highway, footway, surface, incline, wheelchair, crossing, lit, crossing_island
    FROM edges
    ORDER BY id
"""

# `<->` is PostGIS's distance operator. ORDER BY ... LIMIT with it lets the GiST index hand back
# rows nearest first, instead of measuring the distance to every node and sorting.
# ST_MakePoint takes x then y, which means lon then lat.
_SELECT_NEAREST_NODES = """
    SELECT id
    FROM nodes
    ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)
    LIMIT %(k)s
"""

# `&&` means "bounding boxes overlap", which the GiST index can answer directly.
# Ordering by id makes the result repeatable when the limit cuts it short.
_SELECT_EDGES_IN_BBOX = """
    SELECT id, osm_way_id, source, target, ST_AsText(geom) AS wkt, length_m,
           highway, footway, surface, incline, wheelchair, crossing, lit, crossing_island
    FROM edges
    WHERE geom && ST_MakeEnvelope(%(min_lon)s, %(min_lat)s, %(max_lon)s, %(max_lat)s, 4326)
    ORDER BY id
    LIMIT %(limit)s
"""


class NetworkRepository:
    """Reads nodes and edges, borrowing a pooled connection for each query."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Keep the shared pool; no connection is used until a method is called."""
        self._pool = pool

    def find_all_nodes(self) -> list[Node]:
        """Return every graph vertex, for building the in-memory graph at startup."""
        return [_to_node(row) for row in self._fetch_all(_SELECT_NODES)]

    def find_all_edges(self) -> list[Edge]:
        """Return every edge with its full shape, for building the in-memory graph."""
        return [_to_edge(row) for row in self._fetch_all(_SELECT_EDGES)]

    def nearest_nodes(self, point: LatLon, k: int) -> list[int]:
        """Return the ids of up to `k` nodes, nearest to `point` first.

        "Nearest" is measured in degrees, not meters. A degree of longitude is shorter than a
        degree of latitude in Madison, so nodes at similar distances can come back slightly out
        of order. Callers that need a distance in meters should compute it themselves.
        """
        rows = self._fetch_all(_SELECT_NEAREST_NODES, {"lon": point.lon, "lat": point.lat, "k": k})
        return [row["id"] for row in rows]

    def edges_in_bbox(
        self, min_lon: float, min_lat: float, max_lon: float, max_lat: float, limit: int
    ) -> list[Edge]:
        """Return up to `limit` edges whose bounding boxes overlap the given box.

        A diagonal edge can match when only its bounding box, not the line itself, touches the
        area. That's fine for drawing a map: at worst it draws one extra line just off screen.
        """
        rows = self._fetch_all(
            _SELECT_EDGES_IN_BBOX,
            {
                "min_lon": min_lon,
                "min_lat": min_lat,
                "max_lon": max_lon,
                "max_lat": max_lat,
                "limit": limit,
            },
        )
        return [_to_edge(row) for row in rows]

    def _fetch_all(self, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """Run one query and return its rows as column-name dictionaries."""
        with self._pool.connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                return cursor.execute(sql, params).fetchall()


def parse_linestring(wkt: str) -> tuple[LatLon, ...]:
    """Convert WKT such as `LINESTRING(-89.4 43.07,-89.399 43.07)` to coordinates.

    WKT (well-known text) writes each point as "lon lat", so the two numbers are swapped here.
    Raises ValueError for anything that isn't a two-dimensional, non-empty LINESTRING.
    """
    if not (wkt.startswith(_WKT_PREFIX) and wkt.endswith(_WKT_SUFFIX)):
        raise ValueError(f"expected a WKT LINESTRING, got {wkt!r}")
    coords = []
    for point_text in wkt[len(_WKT_PREFIX) : -len(_WKT_SUFFIX)].split(","):
        lon_text, lat_text = point_text.split()
        coords.append(LatLon(lat=float(lat_text), lon=float(lon_text)))
    return tuple(coords)


def _to_node(row: Mapping[str, Any]) -> Node:
    """Build a Node from one `nodes` row."""
    return Node(
        id=row["id"],
        pos=LatLon(lat=row["lat"], lon=row["lon"]),
        kerb=row["kerb"],
        tactile_paving=row["tactile_paving"],
        barrier=row["barrier"],
        crossing_island=row["crossing_island"],
    )


def _to_edge(row: Mapping[str, Any]) -> Edge:
    """Build an Edge from one `edges` row."""
    return Edge(
        id=row["id"],
        osm_way_id=row["osm_way_id"],
        source=row["source"],
        target=row["target"],
        coords=parse_linestring(row["wkt"]),
        length_m=row["length_m"],
        highway=row["highway"],
        footway=row["footway"],
        surface=row["surface"],
        incline=row["incline"],
        wheelchair=row["wheelchair"],
        crossing=row["crossing"],
        lit=row["lit"],
        crossing_island=row["crossing_island"],
    )
