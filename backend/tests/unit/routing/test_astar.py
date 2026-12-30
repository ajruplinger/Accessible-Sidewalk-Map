"""Route tests: exact paths on the hand-drawn network, and optimality on random ones."""

import math
import random

import pytest
from fixtures.small_network import EDGES, NODES

from app.routing.astar import RouteResult, route
from app.routing.crossings import mark_crossings
from app.routing.edge_cost import Profile, cost
from app.routing.geo import LatLon, haversine
from app.routing.graph import Edge, Graph, Node

STANDARD = Profile.STANDARD
WHEELCHAIR = Profile.WHEELCHAIR


@pytest.fixture(scope="module")
def network() -> Graph:
    """The hand-drawn network from PLAN.md §6.5. Safe to share because graphs are read-only."""
    return Graph.build(NODES, EDGES)


def find(graph: Graph, start: int, goal: int, profile: Profile) -> RouteResult:
    """Route between two nodes, failing the test if no route exists."""
    result = route(graph, start, goal, profile)
    assert result is not None
    return result


# --- Exact paths required by PLAN.md §6.5 ---


def test_standard_takes_the_direct_sidewalk(network: Graph) -> None:
    """Two blocks along the bottom street."""
    result = find(network, 1, 3, STANDARD)
    assert result.node_path == (1, 2, 3)
    assert result.distance_m == pytest.approx(162.5, abs=0.1)


def test_standard_takes_the_stairs(network: Graph) -> None:
    """The diagonal staircase is the shortest way for someone who can climb it."""
    assert find(network, 1, 6, STANDARD).node_path == (1, 6)


def test_wheelchair_avoids_the_stairs(network: Graph) -> None:
    """A wheelchair goes around the block instead of using edge 7."""
    result = find(network, 1, 6, WHEELCHAIR)
    assert len(result.node_path) == 4
    # Edge 7 is the only edge joining 1 and 6 directly.
    assert (1, 6) not in zip(result.node_path, result.node_path[1:], strict=False)


def test_standard_crosses_at_the_raised_curb(network: Graph) -> None:
    """A raised curb doesn't matter on foot."""
    assert find(network, 2, 5, STANDARD).node_path == (2, 5)


def test_wheelchair_avoids_the_raised_curb(network: Graph) -> None:
    """Starting at a raised curb is fine; crossing the road from it isn't."""
    result = find(network, 2, 5, WHEELCHAIR)
    assert len(result.node_path) == 4
    assert result.node_path[0] == 2
    assert result.node_path[-1] == 5


def test_standard_walks_over_gravel(network: Graph) -> None:
    """A small gravel penalty isn't worth a detour on foot."""
    result = find(network, 4, 7, STANDARD)
    assert result.node_path == (4, 7)
    assert result.cost == pytest.approx(result.distance_m * 1.2)


def test_wheelchair_detours_around_gravel(network: Graph) -> None:
    """At x3.0, 111 m of gravel costs more than 274 m of pavement."""
    result = find(network, 4, 7, WHEELCHAIR)
    assert result.node_path == (4, 5, 8, 7)
    assert result.warnings == ()
    assert result.cost == pytest.approx(result.distance_m)


def test_only_connection_uses_stairs(network: Graph) -> None:
    """Nodes 9 and 10 can be reached on foot but not in a wheelchair."""
    assert route(network, 1, 10, WHEELCHAIR) is None
    assert find(network, 1, 10, STANDARD).node_path[-1] == 10


# --- Special cases ---


@pytest.mark.parametrize("profile", list(Profile))
def test_start_equals_goal(network: Graph, profile: Profile) -> None:
    """Going nowhere is a valid route with a single point."""
    assert route(network, 1, 1, profile) == RouteResult(
        node_path=(1,),
        coords=(LatLon(43.07, -89.4),),
        distance_m=0,
        cost=0,
        est_minutes=0,
        warnings=(),
        profile=profile,
    )


@pytest.mark.parametrize("start,goal", [(99, 1), (1, 99), (99, 99)])
def test_unknown_node(network: Graph, start: int, goal: int) -> None:
    """Unknown ids give no route, even from an unknown node to itself."""
    assert route(network, start, goal, STANDARD) is None


def test_disconnected_nodes() -> None:
    """Two nodes with no edges between them have no route."""
    assert route(Graph.build(NODES, []), 1, 2, STANDARD) is None


# --- What the result reports ---


def test_coords_follow_travel_direction() -> None:
    """Shapes stored against the travel direction are flipped, and joints aren't duplicated."""
    a, bend, b, c = (LatLon(43.0, -89.0 + i / 1000) for i in range(4))
    nodes = [Node(1, a), Node(2, b), Node(3, c)]
    edges = [
        Edge(1, None, 1, 2, (a, bend, b), haversine(a, b)),
        Edge(2, None, 3, 2, (c, b), haversine(b, c)),  # drawn from 3 to 2
    ]
    graph = Graph.build(nodes, edges)
    assert find(graph, 1, 3, STANDARD).coords == (a, bend, b, c)
    assert find(graph, 3, 1, STANDARD).coords == (c, b, bend, a)


def test_est_minutes_uses_profile_speed(network: Graph) -> None:
    """The same path takes longer at wheelchair speed."""
    walking = find(network, 1, 3, STANDARD)
    rolling = find(network, 1, 3, WHEELCHAIR)
    assert walking.node_path == rolling.node_path
    assert walking.est_minutes == pytest.approx(walking.distance_m / 1.3 / 60)
    assert rolling.est_minutes == pytest.approx(rolling.distance_m / 1.0 / 60)


def test_warnings_are_unique_and_in_route_order() -> None:
    """A repeated problem is listed once, where the traveler first meets it."""
    points = [LatLon(43.0, -89.0 + i / 1000) for i in range(4)]
    nodes = [Node(i, point) for i, point in enumerate(points)]
    tags: list[tuple[str, str | None]] = [
        ("footway", "gravel"),
        ("service", None),
        ("footway", "dirt"),
    ]
    edges = [
        Edge(i, None, i, i + 1, (points[i], points[i + 1]), 100.0, highway, surface=surface)
        for i, (highway, surface) in enumerate(tags)
    ]
    result = find(Graph.build(nodes, edges), 0, 3, WHEELCHAIR)
    assert result.warnings == ("unpaved surface", "no sidewalk mapped (walks along a road)")
    assert result.distance_m == pytest.approx(300)
    assert result.cost == pytest.approx(300 + 130 + 300)


def test_parallel_edges_use_the_cheaper_one() -> None:
    """Two edges can join the same nodes; the longer paved one beats the shorter gravel one."""
    a, bend, b = LatLon(43.0, -89.0), LatLon(43.0005, -88.9995), LatLon(43.0, -88.999)
    paved_length = haversine(a, bend) + haversine(bend, b)
    edges = [
        Edge(1, None, 1, 2, (a, b), haversine(a, b), surface="gravel"),
        Edge(2, None, 1, 2, (a, bend, b), paved_length),
    ]
    result = find(Graph.build([Node(1, a), Node(2, b)], edges), 1, 2, WHEELCHAIR)
    assert result.coords == (a, bend, b)
    assert result.distance_m == pytest.approx(paved_length)
    assert result.warnings == ()


# --- Optimality ---


def random_network(rng: random.Random) -> tuple[list[Node], list[Edge]]:
    """Scatter 25 nodes over the study area and join random pairs with randomly tagged edges."""
    kerbs = [None, "raised", "lowered"]
    nodes = [
        Node(i, LatLon(rng.uniform(43.06, 43.085), rng.uniform(-89.43, -89.375)), rng.choice(kerbs))
        for i in range(25)
    ]
    edges = []
    for edge_id in range(60):
        start, end = rng.sample(nodes, 2)
        # Real paths bend, so they are at least as long as the straight line between their ends.
        length = haversine(start.pos, end.pos) * rng.uniform(1.0, 1.5)
        edges.append(
            Edge(
                edge_id,
                None,
                start.id,
                end.id,
                (start.pos, end.pos),
                length,
                highway=rng.choice(["footway", "footway", "service", "steps"]),
                footway=rng.choice([None, None, "crossing"]),
                surface=rng.choice([None, None, "gravel"]),
                incline=rng.choice([None, None, "6%", "12%"]),
            )
        )
    return nodes, edges


def cheapest_costs(
    nodes: list[Node], edges: list[Edge], start: int, profile: Profile
) -> dict[int, float]:
    """Compute every cheapest cost with Bellman-Ford: slow, but simple and heuristic-free."""
    by_id = {node.id: node for node in nodes}
    costs = {node.id: math.inf for node in nodes}
    costs[start] = 0.0
    for _ in nodes:
        for edge in edges:
            weight = cost(edge, by_id[edge.source], by_id[edge.target], profile)
            if weight is not None:
                costs[edge.target] = min(costs[edge.target], costs[edge.source] + weight)
                costs[edge.source] = min(costs[edge.source], costs[edge.target] + weight)
    return costs


@pytest.mark.parametrize("profile", list(Profile))
@pytest.mark.parametrize("seed", range(10))
def test_route_is_always_the_cheapest(seed: int, profile: Profile) -> None:
    """A* agrees with an independent algorithm about the best cost and about reachability."""
    nodes, edges = random_network(random.Random(seed))
    edges = mark_crossings(nodes, edges)
    graph = Graph.build(nodes, edges)
    expected = cheapest_costs(nodes, edges, 0, profile)
    for node in nodes:
        result = route(graph, 0, node.id, profile)
        actual = math.inf if result is None else result.cost
        assert actual == pytest.approx(expected[node.id])
