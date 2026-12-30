"""Plan a route between two points: snap them to the network, run A*, and explain failures.

This is the layer between the web and the algorithm. It knows nothing about HTTP: it raises its own
exceptions, and each caller (the route endpoint, and later the Ask box) decides how to show them.
"""

from app.network.repository import NetworkRepository
from app.routing.astar import RouteResult
from app.routing.astar import route as find_route
from app.routing.edge_cost import Profile, assess
from app.routing.geo import LatLon, haversine
from app.routing.graph import Arc, Graph

SNAP_CANDIDATES = 10


class RouteError(Exception):
    """A route couldn't be planned. The message is written for the person using the app."""


class OutsideAreaError(RouteError):
    """A requested point is too far from any mapped walkway."""


class NoRouteError(RouteError):
    """The points are on the map, but nothing this traveler can use connects them."""


class RouteService:
    """Plans routes over the graph that was loaded at startup."""

    def __init__(self, graph: Graph, network: NetworkRepository, max_snap_m: float) -> None:
        """Keep the shared graph, plus the repository whose spatial index finds nearby nodes."""
        self._graph = graph
        self._network = network
        self._max_snap_m = max_snap_m

    def route(self, from_: LatLon, to: LatLon, profile: Profile) -> RouteResult:
        """Return the cheapest route, or raise OutsideAreaError or NoRouteError."""
        start = self._snap(from_, "start")
        goal = self._snap(to, "end")
        result = find_route(self._graph, start, goal, profile)
        if result is None:
            raise NoRouteError(self._explain_failure(start, goal, profile))
        return result

    def _snap(self, point: LatLon, label: str) -> int:
        """Return the graph node to use for a point. `label` names the point in error messages.

        Nodes in the main component win over closer ones outside it, because a route from a small
        disconnected fragment would nearly always fail.
        """
        # The database could hold nodes the graph doesn't, if data was re-imported since startup.
        candidates = [
            node_id
            for node_id in self._network.nearest_nodes(point, SNAP_CANDIDATES)
            if node_id in self._graph
        ]
        if not candidates:
            raise OutsideAreaError(f"No mapped walkway was found near the {label}.")

        # The database ranks nodes by distance in degrees, so rank them again in meters.
        candidates.sort(key=lambda node_id: self._distance_m(point, node_id))
        chosen = next(
            (node_id for node_id in candidates if self._graph.in_main_component(node_id)),
            candidates[0],
        )
        distance_m = self._distance_m(point, chosen)
        if distance_m > self._max_snap_m:
            raise OutsideAreaError(
                f"The {label} is outside the mapped area "
                f"(nearest walkway is {distance_m:.0f} m away)."
            )
        return chosen

    def _distance_m(self, point: LatLon, node_id: int) -> float:
        """Return the straight-line distance in meters from a point to a graph node."""
        return haversine(point, self._graph.node(node_id).pos)

    def _explain_failure(self, start: int, goal: int, profile: Profile) -> str:
        """Say why A* found nothing, naming the obstacles if only accessibility is in the way."""
        if profile is Profile.WHEELCHAIR:
            walking = find_route(self._graph, start, goal, Profile.STANDARD)
            if walking is not None:
                reasons = " and ".join(self._block_reasons(walking.node_path))
                return f"No wheelchair-accessible path found. The only connection uses {reasons}."
        return "No walking route connects these two places."

    def _block_reasons(self, node_path: tuple[int, ...]) -> list[str]:
        """List what blocks a wheelchair along a walking route, without repeats, in route order."""
        reasons: list[str] = []
        # Zipping a path with itself shifted by one gives each step: (1,2,3) -> (1,2), (2,3).
        for from_id, to_id in zip(node_path, node_path[1:], strict=False):
            arc = self._walking_arc(from_id, to_id)
            verdict = assess(
                arc.edge, self._graph.node(from_id), self._graph.node(to_id), Profile.WHEELCHAIR
            )
            reasons.extend(verdict.block_reasons)
        return list(dict.fromkeys(reasons))  # dict keys are unique and keep insertion order

    def _walking_arc(self, from_id: int, to_id: int) -> Arc:
        """Return the arc a walking route took between two neighbors.

        Two nodes can be joined by several edges, such as stairs beside a ramp. A* always takes the
        cheapest one, so picking the cheapest again recovers its choice.
        """
        from_node, to_node = self._graph.node(from_id), self._graph.node(to_id)

        def walking_cost(arc: Arc) -> float:
            """Weighted length for a walker. The STANDARD profile never blocks an edge."""
            verdict = assess(arc.edge, from_node, to_node, Profile.STANDARD)
            return arc.edge.length_m * verdict.factor

        parallel = [arc for arc in self._graph.arcs_from(from_id) if arc.to_id == to_id]
        return min(parallel, key=walking_cost)
