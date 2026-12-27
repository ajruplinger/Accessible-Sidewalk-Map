"""Graph construction, adjacency and connected component tests."""

import pytest
from fixtures.small_network import EDGES, NODES

from app.routing.geo import LatLon
from app.routing.graph import Edge, Graph, Node


def make_node(node_id: int) -> Node:
    """Build a node whose exact position does not matter to the test."""
    return Node(node_id, LatLon(43.0, -89.0))


def make_edge(edge_id: int, source: int, target: int) -> Edge:
    """Build an untagged edge between two nodes."""
    return Edge(edge_id, None, source, target, (), 10.0)


def test_build_counts_nodes_and_edges() -> None:
    """Every fixture edge is counted once even though it is stored in both directions."""
    graph = Graph.build(NODES, EDGES)
    assert graph.node_count == 10
    assert graph.edge_count == 13


def test_each_edge_is_reachable_from_both_ends() -> None:
    """Pedestrian edges work in both directions and share one Edge object."""
    edge = make_edge(1, 1, 2)
    graph = Graph.build([make_node(1), make_node(2)], [edge])
    (forward,) = graph.arcs_from(1)
    (backward,) = graph.arcs_from(2)
    assert (forward.from_id, forward.to_id) == (1, 2)
    assert (backward.from_id, backward.to_id) == (2, 1)
    assert forward.edge is backward.edge is edge


def test_arcs_from_lists_every_neighbor() -> None:
    """Node 5 of the fixture touches four edges."""
    graph = Graph.build(NODES, EDGES)
    assert {arc.to_id for arc in graph.arcs_from(5)} == {2, 4, 6, 8}


def test_build_skips_self_loops_and_missing_endpoints() -> None:
    """Edges that cannot be walked between two known nodes are dropped."""
    edges = [make_edge(1, 1, 1), make_edge(2, 1, 99), make_edge(3, 99, 1), make_edge(4, 1, 2)]
    graph = Graph.build([make_node(1), make_node(2)], edges)
    assert graph.edge_count == 1
    assert [arc.edge.id for arc in graph.arcs_from(1)] == [4]


def test_node_lookup() -> None:
    """Known ids return their node; unknown ids are reported rather than guessed."""
    graph = Graph.build([make_node(1)], [])
    assert 1 in graph
    assert 2 not in graph
    assert graph.node(1) == make_node(1)
    assert graph.arcs_from(1) == ()
    assert graph.arcs_from(2) == ()
    with pytest.raises(KeyError):
        graph.node(2)


def test_main_component_is_the_largest() -> None:
    """A small fragment is excluded even when its nodes come first."""
    nodes = [make_node(node_id) for node_id in range(1, 7)]
    # Fragment 1-2, main piece 3-4-5, isolated node 6.
    graph = Graph.build(nodes, [make_edge(1, 1, 2), make_edge(2, 3, 4), make_edge(3, 4, 5)])
    assert [n for n in range(1, 7) if graph.in_main_component(n)] == [3, 4, 5]
    assert not graph.in_main_component(99)


def test_fixture_network_is_fully_connected() -> None:
    """Connectivity ignores accessibility: nodes behind stairs still belong to the network."""
    graph = Graph.build(NODES, EDGES)
    assert all(graph.in_main_component(node.id) for node in NODES)


def test_empty_graph() -> None:
    """An empty database produces a usable, empty graph."""
    graph = Graph.build([], [])
    assert graph.node_count == 0
    assert graph.edge_count == 0
    assert not graph.in_main_component(1)


def test_edge_is_steps() -> None:
    """Only highway=steps counts as stairs."""
    assert Edge(1, None, 1, 2, (), 1.0, highway="steps").is_steps
    assert not Edge(1, None, 1, 2, (), 1.0, highway="footway").is_steps


def test_edge_is_crossing() -> None:
    """Either OSM tagging style marks a crossing."""
    assert Edge(1, None, 1, 2, (), 1.0, footway="crossing").is_crossing
    assert Edge(1, None, 1, 2, (), 1.0, crossing="marked").is_crossing
    assert not Edge(1, None, 1, 2, (), 1.0, footway="sidewalk").is_crossing
