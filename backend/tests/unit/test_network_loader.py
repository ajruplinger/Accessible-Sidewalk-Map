"""Graph loading tests with a fake repository: no database, but the same path the server takes."""

from typing import cast

import pytest
from psycopg_pool import ConnectionPool

import app.network.loader as loader
from app.routing.astar import route
from app.routing.edge_cost import Profile
from app.routing.geo import LatLon, haversine
from app.routing.graph import Edge, Graph, Node


def load(monkeypatch: pytest.MonkeyPatch, nodes: list[Node], edges: list[Edge]) -> Graph:
    """Run load_graph as if the database held these rows."""

    class FakeRepository:
        """Stands in for NetworkRepository."""

        def __init__(self, pool: object) -> None:
            """Ignore the pool."""

        def find_all_nodes(self) -> list[Node]:
            """Return the test's nodes."""
            return nodes

        def find_all_edges(self) -> list[Edge]:
            """Return the test's edges."""
            return edges

    monkeypatch.setattr(loader, "NetworkRepository", FakeRepository)
    return loader.load_graph(cast(ConnectionPool, None))


def test_crossing_split_at_the_road_is_judged_as_a_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: both curbs are lowered, but each imported piece touches only one of them.

    This is the most common mapped crossing in Madison: curb, road centerline, curb.
    """
    points = [LatLon(43.07 + i / 10_000, -89.4) for i in range(3)]
    nodes = [
        Node(1, points[0], kerb="lowered"),
        Node(2, points[1]),  # where the crossing meets the road
        Node(3, points[2], kerb="lowered"),
    ]
    edges = [
        Edge(
            i,
            500,
            i,
            i + 1,
            (points[i - 1], points[i]),
            haversine(points[i - 1], points[i]),
            highway="footway",
            footway="crossing",
        )
        for i in (1, 2)
    ]
    result = route(load(monkeypatch, nodes, edges), 1, 3, Profile.WHEELCHAIR)
    assert result is not None
    assert result.warnings == ()
    assert result.cost == pytest.approx(result.distance_m)


def test_empty_network_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty database gives an empty graph instead of a crash."""
    assert load(monkeypatch, [], []).node_count == 0
