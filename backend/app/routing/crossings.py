"""Judge the curbs of whole road crossings, not of the pieces the importer cuts them into.

A crossing usually reaches us as two or more edges, because the importer splits a way wherever a
road meets it or a curb is mapped on it:

    curb ---- road ---- curb        two edges, and each one touches only one of the curbs

Judging each edge alone would call every such crossing half unknown. So before the graph is built,
this module groups the edges of each crossing, looks at all its curbs together, and writes the
verdict on every piece (`Edge.crossing_curbs`), where `edge_cost.assess` reads it.
"""

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import replace

from app.routing.edge_cost import PASSABLE_KERBS, ROAD_HIGHWAYS
from app.routing.graph import CrossingCurbs, Edge, Node

# Paths on a traffic island add up to a few meters, while a street corner's sidewalks carry on. For
# Madison's clear crossings tagged with an island, the islands have at most 14 m of paths (not
# counting ones tagged footway=traffic_island) and the corners at least 250 m.
MAX_ISLAND_PATHS_M = 30.0

# Every edge touching each node, by node id.
type EdgesByNode = dict[int, list[Edge]]


def mark_crossings(nodes: Iterable[Node], edges: Iterable[Edge]) -> list[Edge]:
    """Return the edges in the same order, with `crossing_curbs` filled in on crossing pieces."""
    nodes_by_id = {node.id: node for node in nodes}
    edges = list(edges)
    # An edge with a missing end never enters the graph, so it can't be part of a crossing.
    usable = [edge for edge in edges if edge.source in nodes_by_id and edge.target in nodes_by_id]
    edges_at: EdgesByNode = defaultdict(list)
    for edge in usable:
        edges_at[edge.source].append(edge)
        edges_at[edge.target].append(edge)

    verdicts: dict[int, CrossingCurbs] = {}  # by edge id
    for edge in usable:
        if edge.is_crossing and edge.id not in verdicts:
            pieces = _whole_crossing(edge, edges_at)
            verdict = _judge(pieces, nodes_by_id, edges_at)
            verdicts.update({piece.id: verdict for piece in pieces})
    # Edges are immutable, so `replace` makes a copy that differs in one field.
    return [
        replace(edge, crossing_curbs=verdicts[edge.id]) if edge.id in verdicts else edge
        for edge in edges
    ]


def _whole_crossing(first: Edge, edges_at: EdgesByNode) -> list[Edge]:
    """Collect every piece of the crossing that `first` belongs to, with a breadth-first search."""
    pieces = {first.id: first}
    queue = deque([first])
    while queue:
        piece = queue.popleft()
        for node_id in (piece.source, piece.target):
            for other in edges_at[node_id]:
                if other.id not in pieces and _same_crossing(piece, other, edges_at[node_id]):
                    pieces[other.id] = other
                    queue.append(other)
    return list(pieces.values())


def _same_crossing(piece: Edge, other: Edge, meeting: list[Edge]) -> bool:
    """Whether two edges that share a node are parts of one crossing.

    `meeting` is every edge at that node. Pieces of one OSM way always belong together. Mappers
    also draw one crossing as several ways, so different ways continue each other when they are
    the only two crossing pieces there and no sidewalk or path joins. Once a sidewalk joins, the
    traveler has reached a corner, and the next way is a different crossing.
    """
    if not other.is_crossing:
        return False
    if piece.osm_way_id is not None and piece.osm_way_id == other.osm_way_id:
        return True
    crossing_count = sum(edge.is_crossing for edge in meeting)
    return crossing_count == 2 and all(edge.is_crossing or _is_road(edge) for edge in meeting)


def _judge(pieces: list[Edge], nodes: dict[int, Node], edges_at: EdgesByNode) -> CrossingCurbs:
    """Decide how much is known about a crossing's curbs. Any doubt means "not all passable".

    All of these must hold for a crossing to be clear:
    1. No mapped curb is raised or of unknown height.
    2. There are two passable curbs for each road crossed (so four on a divided road), and at
       least two when no road is recorded. A crossing tagged as having an island also needs four,
       unless it ends on the island: then one of its own two curbs is the island's.
    3. Every piece touches a passable curb. This catches curbs that are all on one side.
    """
    node_ids = {node_id for piece in pieces for node_id in (piece.source, piece.target)}
    road_ids = {node_id for node_id in node_ids if any(map(_is_road, edges_at[node_id]))}
    passable_ids = {node_id for node_id in node_ids if nodes[node_id].kerb in PASSABLE_KERBS}
    if not passable_ids:
        return CrossingCurbs.NONE_PASSABLE

    # A curb tag in the middle of the road doesn't say which side it describes.
    curb_ids = passable_ids - road_ids
    no_bad_curb = not any(_is_unusable_curb(nodes[node_id]) for node_id in node_ids)
    needed = 2 * max(1, len(road_ids))
    if _has_island(pieces, nodes) and not _ends_on_island(pieces, edges_at):
        needed = max(needed, 4)  # two outer curbs and two on the island
    enough_curbs = len(curb_ids) >= needed
    every_piece_covered = all(
        piece.source in curb_ids or piece.target in curb_ids for piece in pieces
    )
    if no_bad_curb and enough_curbs and every_piece_covered:
        return CrossingCurbs.ALL_PASSABLE
    return CrossingCurbs.SOME_PASSABLE


def _has_island(pieces: list[Edge], nodes: dict[int, Node]) -> bool:
    """Whether OSM records a traffic island on this crossing, on its way or on its road node.

    One "yes" is enough, even if the other tag says "no". A missing tag proves nothing.
    """
    return any(
        piece.crossing_island
        or nodes[piece.source].crossing_island
        or nodes[piece.target].crossing_island
        for piece in pieces
    )


def _ends_on_island(pieces: list[Edge], edges_at: EdgesByNode) -> bool:
    """Whether this crossing is only one half: from the sidewalk to the island, or back.

    Mappers often draw a crossing with an island as three ways, and the middle one is a path. Its
    ends are the island's curbs, and each belongs to the half that touches it.
    """
    piece_ids = {piece.id for piece in pieces}
    node_ids = {node_id for piece in pieces for node_id in (piece.source, piece.target)}
    return any(
        any(edge.footway == "traffic_island" for edge in edges_at[node_id])
        or _is_tiny_and_enclosed(node_id, piece_ids, edges_at)
        for node_id in node_ids
    )


def _is_tiny_and_enclosed(start: int, piece_ids: set[int], edges_at: EdgesByNode) -> bool:
    """Whether the paths from a point only lead, within a few meters, to another crossing.

    This recognizes an island whose middle way is tagged as an ordinary sidewalk. A street corner
    fails the test because its sidewalk carries on down the street.
    """
    seen_nodes = {start}
    seen_edges: set[int] = set()
    queue = deque([start])
    paths_m = 0.0
    meets_other_crossing = False
    while queue:
        for edge in edges_at[queue.popleft()]:
            if edge.is_crossing or _is_road(edge) or edge.id in seen_edges:
                continue
            seen_edges.add(edge.id)
            paths_m += edge.length_m
            if paths_m > MAX_ISLAND_PATHS_M:
                return False
            for node_id in {edge.source, edge.target} - seen_nodes:
                seen_nodes.add(node_id)
                queue.append(node_id)
                meets_other_crossing |= any(
                    other.is_crossing and other.id not in piece_ids for other in edges_at[node_id]
                )
    return meets_other_crossing


def _is_road(edge: Edge) -> bool:
    """Whether an edge is a road that cars use, so a crossing meets its traffic there."""
    return edge.highway in ROAD_HIGHWAYS


def _is_unusable_curb(node: Node) -> bool:
    """Whether a curb is mapped here but isn't known to be passable.

    The importer stores vague heights such as kerb=yes as None, but barrier=kerb still shows that
    there is a curb.
    """
    return node.kerb not in PASSABLE_KERBS and (node.kerb is not None or node.barrier == "kerb")
