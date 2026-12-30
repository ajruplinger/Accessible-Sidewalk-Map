"""Splitting OSM ways into graph edges, using small made-up node ids."""

from pipeline.split_ways import EdgeSpec, Way, split_ways


def pieces(edges: list[EdgeSpec]) -> list[tuple[int, ...]]:
    """Return only the node ids of each edge, which is what most tests compare."""
    return [edge.node_ids for edge in edges]


def test_way_without_intersections_is_one_edge() -> None:
    edges = split_ways([Way(10, (1, 2, 3, 4))])
    assert edges == [EdgeSpec(10, (1, 2, 3, 4))]
    assert (edges[0].source, edges[0].target) == (1, 4)


def test_t_intersection_splits_only_the_through_way() -> None:
    edges = split_ways([Way(10, (1, 2, 3)), Way(11, (2, 4))])
    assert edges == [EdgeSpec(10, (1, 2)), EdgeSpec(10, (2, 3)), EdgeSpec(11, (2, 4))]


def test_plus_intersection_splits_both_ways() -> None:
    edges = split_ways([Way(10, (1, 5, 2)), Way(11, (3, 5, 4))])
    assert pieces(edges) == [(1, 5), (5, 2), (3, 5), (5, 4)]


def test_ways_joined_end_to_end_are_not_split_further() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 3)), Way(11, (3, 4, 5))])) == [(1, 2, 3), (3, 4, 5)]


def test_closed_loop_is_cut_in_half() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 3, 4, 1))])) == [(1, 2, 3), (3, 4, 1)]


def test_smallest_loop_becomes_two_parallel_edges() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 1))])) == [(1, 2), (2, 1)]


def test_loop_inside_a_way_is_cut_in_half() -> None:
    """A path that runs up to a loop, around it and back to the same point (a lollipop)."""
    assert pieces(split_ways([Way(10, (1, 2, 3, 4, 2))])) == [(1, 2), (2, 3, 4), (4, 2)]


def test_crossing_sharing_a_node_splits_the_sidewalk() -> None:
    sidewalk = Way(10, (1, 2, 3))
    crossing = Way(11, (2, 8, 9))
    assert pieces(split_ways([sidewalk, crossing])) == [(1, 2), (2, 3), (2, 8, 9)]


def test_kerb_node_forces_a_split() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 3))], split_nodes={2})) == [(1, 2), (2, 3)]


def test_split_nodes_at_the_ends_change_nothing() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 3))], split_nodes={1, 3})) == [(1, 2, 3)]


def test_consecutive_duplicates_are_dropped_and_not_counted_as_intersections() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 2, 2, 3))])) == [(1, 2, 3)]


def test_degenerate_ways_are_dropped() -> None:
    assert split_ways([Way(10, ()), Way(11, (1,)), Way(12, (1, 1))]) == []


def test_dropped_way_does_not_split_its_neighbour() -> None:
    assert pieces(split_ways([Way(10, (1, 2, 3)), Way(11, (2, 2))])) == [(1, 2, 3)]
