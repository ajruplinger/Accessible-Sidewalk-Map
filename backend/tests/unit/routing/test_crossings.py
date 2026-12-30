"""Whole-crossing curb tests. Each layout is a shape found in Madison's OpenStreetMap data.

Layouts are drawn as strings, one symbol per graph node, read from one sidewalk to the other:

    P  lowered curb      R  raised curb      ?  curb of unknown height (barrier=kerb only)
    r  meets a road      s  meets a sidewalk or path      -  nothing mapped
    K  meets a road and carries a lowered-curb tag itself

`|` after a node means the mapper started a new OSM way there.
"""

import pytest

from app.routing.astar import RouteResult, route
from app.routing.crossings import mark_crossings
from app.routing.edge_cost import Profile, assess
from app.routing.geo import LatLon, haversine
from app.routing.graph import CrossingCurbs, Edge, Graph, Node

ALL = CrossingCurbs.ALL_PASSABLE
SOME = CrossingCurbs.SOME_PASSABLE
NONE = CrossingCurbs.NONE_PASSABLE
SIDE_ROW = 1000  # ids of the nodes at the far ends of joining roads and sidewalks


def make_edge(edge_id: int, start: Node, end: Node, way: int | None, **tags: str) -> Edge:
    """Build a straight edge with its true length."""
    length = haversine(start.pos, end.pos)
    return Edge(edge_id, way, start.id, end.id, (start.pos, end.pos), length, **tags)


def draw(layout: str) -> tuple[list[Node], list[Edge]]:
    """Turn a layout into nodes 0, 1, 2... joined by crossing edges, plus the joining streets."""
    nodes: list[Node] = []
    sides: list[Node] = []
    edges: list[Edge] = []
    way = 1
    for symbol in layout:
        if symbol == "|":
            way += 1
            continue
        i = len(nodes)
        kerb = {"P": "lowered", "K": "lowered", "R": "raised"}.get(symbol)
        barrier = "kerb" if symbol in "PR?" else None
        node = Node(i, LatLon(43.07 + i / 10_000, -89.4), kerb=kerb, barrier=barrier)
        if nodes:
            edges.append(make_edge(i, nodes[-1], node, way, highway="footway", footway="crossing"))
        nodes.append(node)
        if symbol in "rKs":
            side = Node(SIDE_ROW + i, LatLon(43.07 + i / 10_000, -89.401))
            sides.append(side)
            highway = "footway" if symbol == "s" else "residential"
            edges.append(make_edge(SIDE_ROW + i, node, side, SIDE_ROW + i, highway=highway))
    return nodes + sides, edges


def verdicts(layout: str) -> list[CrossingCurbs | None]:
    """Return the verdict on each crossing piece, in drawing order."""
    return [edge.crossing_curbs for edge in mark_crossings(*draw(layout)) if edge.is_crossing]


def cross(layout: str) -> RouteResult | None:
    """Route a wheelchair from the first node of a layout to the last crossing node."""
    nodes, edges = draw(layout)
    goal = sum(node.id < SIDE_ROW for node in nodes) - 1
    return route(Graph.build(nodes, mark_crossings(nodes, edges)), 0, goal, Profile.WHEELCHAIR)


@pytest.mark.parametrize(
    "layout",
    [
        "PrP",  # by far the most common mapped crossing
        "PP",  # never split
        "P-P",  # crosses a road that wasn't imported
        "PsP",  # crosses a pedestrian street, such as State Street
        "sPrPs",  # curbs that aren't at the ends of the way
        "PrPPrP",  # a middle island: four curbs
        "PKP",  # a third curb tag on the road itself changes nothing
        "sP|rP|s",  # curb-to-curb way with a short way to the sidewalk on each side
        "Pr|P",  # two ways that meet in the middle of the road
    ],
)
def test_fully_mapped_crossing_is_clear(layout: str) -> None:
    """No warning and no penalty when every curb is known and passable."""
    assert set(verdicts(layout)) == {ALL}
    result = cross(layout)
    assert result is not None
    assert result.warnings == ()
    assert result.cost == pytest.approx(result.distance_m)


@pytest.mark.parametrize(
    "layout",
    [
        "Prs",  # one side only
        "srPs",
        "sPrs",
        "sKs",  # a tag on the road node doesn't say which side it means
        "PKs",
        "PPrs",  # two curbs, but both on the same side
        "PrrP",  # a divided road: something may be in the middle, and nobody mapped it
        "PrPrP",  # an island with only one of its two curbs mapped
        "PrsrP",
        "P-rP",  # an unexplained point next to the road
        "Pr?",  # a curb of unknown height
        "P?P",
    ],
)
def test_partly_mapped_crossing_warns_without_a_penalty(layout: str) -> None:
    """Something is known and something isn't: say so, but don't steer routes away."""
    assert set(verdicts(layout)) == {SOME}
    result = cross(layout)
    assert result is not None
    assert result.warnings == ("curb ramp unknown",)
    assert result.cost == pytest.approx(result.distance_m)


@pytest.mark.parametrize("layout", ["srs", "ss", "srrs", "s-|r-|s", "?r?"])
def test_crossing_without_curb_data_still_costs_more(layout: str) -> None:
    """Missing data is never treated as safe."""
    assert set(verdicts(layout)) == {NONE}
    result = cross(layout)
    assert result is not None
    assert result.warnings == ("curb ramp unknown",)
    assert result.cost == pytest.approx(result.distance_m * 1.5)


@pytest.mark.parametrize("layout", ["PrR", "RrP", "RrR", "Rrs", "PrRPrP", "PrPRrP", "sPrR|s", "PR"])
def test_raised_curb_blocks_every_route_over_it(layout: str) -> None:
    """Knowing the rest of the crossing never opens a way over a raised curb."""
    assert ALL not in verdicts(layout)
    assert cross(layout) is None

    nodes, edges = draw(layout)
    raised = {node.id for node in nodes if node.kerb == "raised"}
    by_id = {node.id: node for node in nodes}
    for edge in mark_crossings(nodes, edges):
        if edge.is_crossing:
            verdict = assess(edge, by_id[edge.source], by_id[edge.target], Profile.WHEELCHAIR)
            assert verdict.blocked == bool({edge.source, edge.target} & raised)


def test_crossings_that_share_a_corner_are_judged_separately() -> None:
    """A mapped crossing says nothing about the next one, even if they share its curb."""
    assert verdicts("srs|rP") == [NONE, NONE, SOME, SOME]
    nodes, edges = draw("PrP|rs")
    corner = Node(5000, LatLon(43.0702, -89.402))
    edges.append(make_edge(5000, nodes[2], corner, 9, highway="footway", footway="sidewalk"))
    marked = mark_crossings([*nodes, corner], edges)
    assert [e.crossing_curbs for e in marked if e.is_crossing] == [ALL, ALL, SOME, SOME]


def test_three_crossing_ways_at_one_point_are_not_joined() -> None:
    """Where ways branch it is unclear which ones continue each other, so none are joined."""
    nodes, edges = draw("Pr-|rP")
    branch = Node(5000, LatLon(43.0702, -89.402))
    edges.append(make_edge(5000, nodes[2], branch, 9, highway="footway", footway="crossing"))
    marked = mark_crossings([*nodes, branch], edges)
    assert [e.crossing_curbs for e in marked if e.is_crossing] == [SOME, SOME, SOME, SOME, NONE]


def test_ways_without_an_id_are_not_assumed_to_be_the_same_way() -> None:
    """The way id can be missing, and two missing ids are not a match."""
    a, b, c = (Node(i, LatLon(43.07 + i / 10_000, -89.4), kerb="lowered") for i in range(3))
    side = Node(9, LatLon(43.0701, -89.401))
    edges = [
        make_edge(1, a, b, None, footway="crossing"),
        make_edge(2, b, c, None, footway="crossing"),
        make_edge(3, b, side, None, footway="sidewalk"),
    ]
    # Joined, they would be one crossing touching three curbs; apart, each has its own two.
    unknown_c = Node(2, c.pos)
    marked = mark_crossings([a, b, unknown_c, side], edges)
    assert [edge.crossing_curbs for edge in marked] == [ALL, SOME, None]


def test_everything_else_is_left_alone() -> None:
    """Other edges, edges with a missing end and the edge order are unchanged."""
    nodes, edges = draw("PrP")
    dangling = Edge(50, 1, 0, 999, (), 1.0, footway="crossing")
    marked = mark_crossings(nodes, [dangling, *edges])
    assert [edge.id for edge in marked] == [50, *(edge.id for edge in edges)]
    assert marked[0] is dangling
    assert all(edge.crossing_curbs is None for edge in marked if not edge.is_crossing)
