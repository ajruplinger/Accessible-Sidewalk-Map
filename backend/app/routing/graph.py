"""The walking network: immutable value types and the in-memory Graph the router searches."""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum, auto

from app.routing.geo import LatLon


@dataclass(frozen=True)
class Node:
    """A graph vertex and the accessibility tags attached to its OSM point."""

    id: int
    pos: LatLon
    kerb: str | None = None
    tactile_paving: bool | None = None
    barrier: str | None = None
    # OSM's crossing:island: whether the crossing over this road point has a traffic island.
    crossing_island: bool | None = None


class CrossingCurbs(Enum):
    """What is known about the curbs of a whole crossing, which may span several edges."""

    ALL_PASSABLE = auto()
    SOME_PASSABLE = auto()  # at least one curb is known to be passable, but not all of them
    NONE_PASSABLE = auto()  # no curb is known to be passable: usually there is no data at all


@dataclass(frozen=True)
class Edge:
    """A directed-shape street segment that connects two graph vertices."""

    id: int
    osm_way_id: int | None
    source: int
    target: int
    coords: tuple[LatLon, ...]
    length_m: float
    highway: str | None = None
    footway: str | None = None
    surface: str | None = None
    incline: str | None = None
    wheelchair: str | None = None
    crossing: str | None = None
    lit: bool | None = None
    # The same tag on the crossing itself. Mappers use either place, so check both.
    crossing_island: bool | None = None
    # Not from the database: `crossings.mark_crossings` works it out when the graph is loaded.
    crossing_curbs: CrossingCurbs | None = None

    @property
    def is_steps(self) -> bool:
        """Whether this edge is a staircase."""
        return self.highway == "steps"

    @property
    def is_crossing(self) -> bool:
        """Whether this edge crosses a road, under either of the two OSM tagging styles."""
        return self.footway == "crossing" or self.crossing is not None


@dataclass(frozen=True)
class Arc:
    """An edge viewed in a particular direction during graph traversal."""

    edge: Edge
    from_id: int
    to_id: int

    def coords(self) -> tuple[LatLon, ...]:
        """Return the edge shape ordered from this arc's start to its end."""
        if self.from_id == self.edge.source and self.to_id == self.edge.target:
            return self.edge.coords
        return tuple(reversed(self.edge.coords))


class Graph:
    """A read-only walking network, stored as adjacency lists.

    Build it once with `Graph.build`. Nothing changes it afterwards, so many requests can search
    the same instance at the same time without locking.
    """

    def __init__(
        self,
        nodes: dict[int, Node],
        adjacency: dict[int, tuple[Arc, ...]],
        main_component: frozenset[int],
        edge_count: int,
    ) -> None:
        """Store already-prepared data. Callers should use `Graph.build` instead."""
        self._nodes = nodes
        self._adjacency = adjacency
        self._main_component = main_component
        self._edge_count = edge_count

    @classmethod
    def build(cls, nodes: Iterable[Node], edges: Iterable[Edge]) -> "Graph":
        """Index nodes and edges for routing.

        Each edge becomes two arcs because pedestrians can walk both ways. Self-loops never help
        reach anywhere, and an edge with a missing endpoint leads nowhere, so both are skipped.
        """
        nodes_by_id = {node.id: node for node in nodes}
        arcs: dict[int, list[Arc]] = {node_id: [] for node_id in nodes_by_id}
        edge_count = 0
        for edge in edges:
            if edge.source == edge.target:
                continue
            if edge.source not in nodes_by_id or edge.target not in nodes_by_id:
                continue
            arcs[edge.source].append(Arc(edge, edge.source, edge.target))
            arcs[edge.target].append(Arc(edge, edge.target, edge.source))
            edge_count += 1

        adjacency = {node_id: tuple(node_arcs) for node_id, node_arcs in arcs.items()}
        return cls(nodes_by_id, adjacency, _largest_component(adjacency), edge_count)

    def __contains__(self, node_id: object) -> bool:
        """Support `node_id in graph`."""
        return node_id in self._nodes

    @property
    def node_count(self) -> int:
        """How many nodes the graph holds."""
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        """How many usable edges the graph holds, counting each one once, not per direction."""
        return self._edge_count

    def node(self, node_id: int) -> Node:
        """Return a node, raising KeyError if the id is unknown."""
        return self._nodes[node_id]

    def arcs_from(self, node_id: int) -> tuple[Arc, ...]:
        """Return the arcs leaving a node: empty if it is isolated or unknown."""
        return self._adjacency.get(node_id, ())

    def in_main_component(self, node_id: int) -> bool:
        """Whether a node belongs to the largest connected piece of the network.

        OSM data contains small disconnected fragments. Snapping a click onto one of those would
        make every route fail, so callers prefer nodes for which this is True.
        """
        return node_id in self._main_component


def _largest_component(adjacency: dict[int, tuple[Arc, ...]]) -> frozenset[int]:
    """Find the largest connected component by running BFS from each unvisited node.

    If two components tie for largest, the one discovered first wins.
    """
    visited: set[int] = set()
    largest: set[int] = set()
    for start in adjacency:
        if start in visited:
            continue
        component = {start}
        queue = deque([start])
        while queue:
            for arc in adjacency[queue.popleft()]:
                if arc.to_id not in component:
                    component.add(arc.to_id)
                    queue.append(arc.to_id)
        visited |= component
        if len(component) > len(largest):
            largest = component
    return frozenset(largest)
