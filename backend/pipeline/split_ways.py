"""Cut OpenStreetMap ways into graph edges.

An OSM way is one drawn line and often runs straight through several intersections. A routing
graph needs a separate edge between each pair of neighbouring intersections, otherwise a route
could not turn halfway along a way. This module is pure: no database, files or network.
"""

from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Way:
    """An OSM way reduced to what splitting needs: its id and its node ids in drawing order."""

    id: int
    node_ids: tuple[int, ...]


@dataclass(frozen=True)
class EdgeSpec:
    """One piece of a way. The first and last nodes are graph vertices; the rest are just shape."""

    way_id: int
    node_ids: tuple[int, ...]

    @property
    def source(self) -> int:
        """Return the id of the vertex where this edge starts."""
        return self.node_ids[0]

    @property
    def target(self) -> int:
        """Return the id of the vertex where this edge ends."""
        return self.node_ids[-1]


def split_ways(ways: Iterable[Way], split_nodes: Collection[int] = frozenset()) -> list[EdgeSpec]:
    """Split every way at its ends, at shared nodes and at any node in `split_nodes`.

    `split_nodes` forces a vertex where no other way meets, such as a kerb, so that the
    accessibility tags on that point are kept in the graph.
    """
    cleaned = [Way(way.id, _drop_repeats(way.node_ids)) for way in ways]
    cleaned = [way for way in cleaned if len(way.node_ids) >= 2]

    # Two or more uses means ways meet here, or one way passes through the same point twice.
    uses = Counter(node_id for way in cleaned for node_id in way.node_ids)

    edges: list[EdgeSpec] = []
    for way in cleaned:
        start = 0
        last = len(way.node_ids) - 1
        for index in range(1, last + 1):
            node_id = way.node_ids[index]
            if index == last or uses[node_id] >= 2 or node_id in split_nodes:
                # Both slices include the split node, because neighbouring edges share it.
                segment = way.node_ids[start : index + 1]
                edges.extend(EdgeSpec(way.id, piece) for piece in _halve_if_loop(segment))
                start = index
    return edges


def _drop_repeats(node_ids: tuple[int, ...]) -> tuple[int, ...]:
    """Remove a node that directly follows itself, which would make a zero-length step."""
    return tuple(
        node_id
        for index, node_id in enumerate(node_ids)
        if index == 0 or node_id != node_ids[index - 1]
    )


def _halve_if_loop(segment: tuple[int, ...]) -> list[tuple[int, ...]]:
    """Cut a segment that ends where it starts into two, because the graph skips self-loops.

    A loop always has a middle node here: `[a, a]` was already reduced to `[a]` and dropped
    by the repeat clean-up.
    """
    if segment[0] != segment[-1]:
        return [segment]
    middle = len(segment) // 2
    return [segment[: middle + 1], segment[middle:]]
