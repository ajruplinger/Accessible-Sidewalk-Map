"""Turn routing results into the GeoJSON shapes the map draws.

GeoJSON writes positions as (lon, lat) and our LatLon is (lat, lon). The swap happens only here.
"""

from collections.abc import Iterable
from dataclasses import replace

from app.api.schemas import (
    FeatureCollection,
    LineStringGeometry,
    NetworkFeature,
    NetworkProperties,
    RouteFeature,
    RouteProperties,
)
from app.routing.astar import RouteResult
from app.routing.edge_cost import Profile, assess
from app.routing.geo import LatLon
from app.routing.graph import Edge, Graph


def route_feature(result: RouteResult) -> RouteFeature:
    """Format a route as one line plus the summary shown beside the map."""
    return RouteFeature(
        type="Feature",
        geometry=_line(result.coords),
        properties=RouteProperties(
            profile=result.profile.value,
            # OSM positions aren't accurate to the millimeter, so more decimals would mislead.
            distance_m=round(result.distance_m, 1),
            est_minutes=round(result.est_minutes, 1),
            warnings=list(result.warnings),
            node_count=len(result.node_path),
        ),
    )


def network_collection(edges: Iterable[Edge], graph: Graph, profile: Profile) -> FeatureCollection:
    """Format edges with the same verdict the router uses, so the map and routes always agree.

    The verdict needs the nodes' curb tags, which come from the graph. An edge whose nodes aren't
    in the graph (data re-imported since startup) is skipped, since routes can't use it either.
    """
    return FeatureCollection(
        type="FeatureCollection",
        features=[
            _network_feature(edge, graph, profile)
            for edge in edges
            if edge.source in graph and edge.target in graph
        ],
    )


def _network_feature(edge: Edge, graph: Graph, profile: Profile) -> NetworkFeature:
    """Format one edge, listing what blocks it before what merely makes it harder."""
    verdict = assess(
        _as_routed(edge, graph), graph.node(edge.source), graph.node(edge.target), profile
    )
    return NetworkFeature(
        type="Feature",
        geometry=_line(edge.coords),
        properties=NetworkProperties(
            id=edge.id,
            status=verdict.status,
            highway=edge.highway,
            footway=edge.footway,
            surface=edge.surface,
            notes=[*verdict.block_reasons, *verdict.warnings],
        ),
    )


def _as_routed(edge: Edge, graph: Graph) -> Edge:
    """Return the graph's copy of a crossing edge, which knows about the whole crossing's curbs.

    Edges read from the database only know their own two ends. If the graph has no identical edge,
    because the data was re-imported since startup and ids now mean something else, the database
    edge is judged by its own two ends instead. Restart the app after an import to avoid that.
    """
    if edge.is_crossing:
        for arc in graph.arcs_from(edge.source):
            if arc.edge.id == edge.id and replace(arc.edge, crossing_curbs=None) == edge:
                return arc.edge
    return edge


def _line(coords: Iterable[LatLon]) -> LineStringGeometry:
    """Build a GeoJSON line, swapping each point to (lon, lat)."""
    return LineStringGeometry(
        type="LineString", coordinates=[(point.lon, point.lat) for point in coords]
    )
