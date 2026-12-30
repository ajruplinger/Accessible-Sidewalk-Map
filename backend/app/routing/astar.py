"""A* search: find the cheapest path through the graph for a profile."""

import heapq
from collections.abc import Iterable
from dataclasses import dataclass

from app.routing.edge_cost import Profile, assess, cost
from app.routing.geo import LatLon, haversine
from app.routing.graph import Arc, Graph

# Shrinks the straight-line estimate slightly so it stays an underestimate. See `route`.
HEURISTIC_SCALE = 0.99


@dataclass(frozen=True)
class RouteResult:
    """A finished route, ready to be formatted for the API."""

    node_path: tuple[int, ...]
    coords: tuple[LatLon, ...]
    distance_m: float  # real length on the ground
    cost: float  # length weighted by accessibility factors: what the search minimized
    est_minutes: float
    warnings: tuple[str, ...]
    profile: Profile


def route(graph: Graph, start: int, goal: int, profile: Profile) -> RouteResult | None:
    """Return the cheapest route between two nodes, or None if there isn't one.

    A* always expands the node with the smallest f = g + h, where g is the cost of the best path
    found to that node so far and h estimates the cost still to go. Here h is the straight-line
    distance to the goal times 0.99.

    The route is guaranteed cheapest because h never overestimates (it is "admissible"): no path
    is shorter than a straight line, and every edge costs at least its length because all factors
    are >= 1. The 0.99 is a safety margin. `haversine` assumes a spherical Earth while PostGIS
    measures edge lengths on an ellipsoid, and the two can disagree by about 0.5%.

    h is also "consistent": moving along an edge never lowers h by more than that edge costs. That
    is what makes it safe to close a node the first time it is popped and never revisit it.
    """
    if start not in graph or goal not in graph:
        return None

    goal_pos = graph.node(goal).pos

    def estimate(node_id: int) -> float:
        """Lower bound on the cost from a node to the goal."""
        return haversine(graph.node(node_id).pos, goal_pos) * HEURISTIC_SCALE

    best_cost = {start: 0.0}
    arrived_by: dict[int, Arc] = {}
    closed: set[int] = set()
    # Entries are (f, node id). Tuples compare left to right, so the smallest f comes out first.
    frontier = [(estimate(start), start)]

    while frontier:
        _, current = heapq.heappop(frontier)
        if current == goal:
            return _build_result(graph, start, _walk_back(arrived_by, start, goal), profile)
        # heapq can't update an entry's priority, so finding a cheaper path pushes a second entry.
        # The better one pops first, and stale ones are skipped here ("lazy deletion").
        if current in closed:
            continue
        closed.add(current)

        for arc in graph.arcs_from(current):
            if arc.to_id in closed:
                continue
            arc_cost = cost(arc.edge, graph.node(current), graph.node(arc.to_id), profile)
            if arc_cost is None:
                continue
            new_cost = best_cost[current] + arc_cost
            if new_cost < best_cost.get(arc.to_id, float("inf")):
                best_cost[arc.to_id] = new_cost
                arrived_by[arc.to_id] = arc
                heapq.heappush(frontier, (new_cost + estimate(arc.to_id), arc.to_id))

    return None


def _walk_back(arrived_by: dict[int, Arc], start: int, goal: int) -> list[Arc]:
    """Recover the path by following each node's incoming arc from the goal to the start."""
    path = []
    current = goal
    while current != start:
        arc = arrived_by[current]
        path.append(arc)
        current = arc.from_id
    path.reverse()
    return path


def _build_result(graph: Graph, start: int, path: list[Arc], profile: Profile) -> RouteResult:
    """Summarize the arcs of a path. An empty path means the start is already the goal."""
    distance_m = 0.0
    total_cost = 0.0
    warnings: list[str] = []
    for arc in path:
        verdict = assess(arc.edge, graph.node(arc.from_id), graph.node(arc.to_id), profile)
        distance_m += arc.edge.length_m
        total_cost += arc.edge.length_m * verdict.factor
        warnings.extend(verdict.warnings)

    return RouteResult(
        node_path=(start, *(arc.to_id for arc in path)),
        coords=_join_coords(graph.node(start).pos, path),
        distance_m=distance_m,
        cost=total_cost,
        est_minutes=distance_m / profile.speed_mps / 60,
        warnings=_unique(warnings),
        profile=profile,
    )


def _join_coords(start: LatLon, path: list[Arc]) -> tuple[LatLon, ...]:
    """Chain the arcs' shapes into one line, without repeating the point where two arcs meet."""
    coords = [start]
    for arc in path:
        for point in arc.coords():
            if point != coords[-1]:
                coords.append(point)
    return tuple(coords)


def _unique(items: Iterable[str]) -> tuple[str, ...]:
    """Drop repeats while keeping first-seen order, which dict keys preserve (sets don't)."""
    return tuple(dict.fromkeys(items))
