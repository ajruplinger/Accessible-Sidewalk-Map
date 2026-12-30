"""Hand-drawn graph used to check graph behavior without external data."""

import math

from app.routing.geo import LatLon
from app.routing.graph import Edge, Node

NODES = (
    Node(1, LatLon(43.0700, -89.4000)),
    Node(2, LatLon(43.0700, -89.3990), kerb="raised"),
    Node(3, LatLon(43.0700, -89.3980)),
    Node(4, LatLon(43.0710, -89.4000), kerb="lowered"),
    Node(5, LatLon(43.0710, -89.3990), kerb="lowered"),
    Node(6, LatLon(43.0710, -89.3980)),
    Node(7, LatLon(43.0720, -89.4000)),
    Node(8, LatLon(43.0720, -89.3990)),
    Node(9, LatLon(43.0730, -89.4000)),
    Node(10, LatLon(43.0730, -89.3990)),
)


def _edge(
    edge_id: int,
    source: int,
    target: int,
    highway: str = "footway",
    *,
    footway: str | None = None,
    surface: str | None = None,
    crossing: str | None = None,
) -> Edge:
    """Build a fixture edge with its great-circle distance in meters."""
    by_id = {node.id: node for node in NODES}
    start = by_id[source].pos
    end = by_id[target].pos
    lat1 = math.radians(start.lat)
    lat2 = math.radians(end.lat)
    delta_lat = lat2 - lat1
    delta_lon = math.radians(end.lon - start.lon)
    haversine_term = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    distance_m = 2 * 6_371_008.8 * math.asin(math.sqrt(haversine_term))
    return Edge(
        edge_id,
        None,
        source,
        target,
        (start, end),
        distance_m,
        highway,
        footway,
        surface,
        crossing=crossing,
    )


EDGES = (
    _edge(1, 1, 2),
    _edge(2, 2, 3),
    _edge(3, 1, 4),
    _edge(4, 4, 5, footway="crossing", crossing="marked"),
    _edge(5, 5, 6),
    _edge(6, 3, 6),
    _edge(7, 1, 6, "steps"),
    _edge(8, 2, 5, footway="crossing", crossing="marked"),
    _edge(9, 4, 7, "path", surface="gravel"),
    _edge(10, 5, 8),
    _edge(11, 7, 8),
    _edge(12, 8, 10, "steps"),
    _edge(13, 9, 10),
)
