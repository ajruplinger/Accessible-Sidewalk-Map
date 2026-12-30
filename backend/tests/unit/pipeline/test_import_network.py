"""Turning Overpass JSON into network rows, without a database."""

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline import import_network
from pipeline.common import OverpassJson, PipelineError, load_overpass
from pipeline.import_network import NetworkRows, build_rows, replace_network

# A sidewalk 1-2-3-4 with a bend at 2, and a crossing 3-5-6 with a lowered kerb at 5.
SAMPLE: OverpassJson = {
    "elements": [
        {"type": "node", "id": 1, "lat": 43.07, "lon": -89.4},
        {"type": "node", "id": 2, "lat": 43.0701, "lon": -89.3995},
        {"type": "node", "id": 3, "lat": 43.07, "lon": -89.399},
        {"type": "node", "id": 4, "lat": 43.07, "lon": -89.398},
        {
            "type": "node",
            "id": 5,
            "lat": 43.0705,
            "lon": -89.399,
            "tags": {"kerb": "lowered", "barrier": "kerb", "tactile_paving": "yes"},
        },
        {"type": "node", "id": 6, "lat": 43.071, "lon": -89.399},
        {
            "type": "way",
            "id": 100,
            "nodes": [1, 2, 3, 4],
            "tags": {"highway": "footway", "surface": "concrete", "incline": "4%", "lit": "yes"},
        },
        {
            "type": "way",
            "id": 101,
            "nodes": [3, 5, 6],
            "tags": {
                "highway": "footway",
                "footway": "crossing",
                "crossing": "marked",
                "wheelchair": "yes",
                "lit": "no",
            },
        },
    ]
}


def two_node_way(node_tags: dict[str, str], way_tags: dict[str, str]) -> OverpassJson:
    """Build the smallest valid response, for testing how single tags are converted."""
    return {
        "elements": [
            {"type": "node", "id": 1, "lat": 43.07, "lon": -89.4, "tags": node_tags},
            {"type": "node", "id": 2, "lat": 43.08, "lon": -89.4},
            {"type": "way", "id": 100, "nodes": [1, 2], "tags": way_tags},
        ]
    }


def test_dry_run_on_cached_sample(tmp_path: Path) -> None:
    """The real path from a cache file to rows: no download and no database."""
    cache_path = tmp_path / "network.json"
    cache_path.write_text(json.dumps(SAMPLE), encoding="utf-8")
    rows = build_rows(load_overpass(import_network.QUERY_PATH, cache_path, refresh=False))

    # Node 2 is only a bend, so it is part of an edge's shape and not a vertex.
    assert [node.id for node in rows.nodes] == [1, 3, 4, 5, 6]
    assert [(edge.osm_way_id, edge.source, edge.target) for edge in rows.edges] == [
        (100, 1, 3),
        (100, 3, 4),
        (101, 3, 5),
        (101, 5, 6),
    ]


def test_wkt_is_longitude_first_and_keeps_shape_points() -> None:
    assert build_rows(SAMPLE).edges[0].wkt == (
        "LINESTRING(-89.4000000 43.0700000, -89.3995000 43.0701000, -89.3990000 43.0700000)"
    )


def test_way_tags_are_copied_to_every_piece() -> None:
    first, second, crossing, _ = build_rows(SAMPLE).edges
    for edge in (first, second):
        assert (edge.highway, edge.surface, edge.incline) == ("footway", "concrete", "4%")
        assert (edge.lit, edge.footway, edge.crossing) == (True, None, None)
    assert (crossing.footway, crossing.crossing, crossing.wheelchair) == (
        "crossing",
        "marked",
        "yes",
    )
    assert crossing.lit is False


def test_node_tags_are_kept_on_vertices() -> None:
    nodes = {node.id: node for node in build_rows(SAMPLE).nodes}
    assert (nodes[5].kerb, nodes[5].barrier, nodes[5].tactile_paving) == ("lowered", "kerb", True)
    assert (nodes[5].lon, nodes[5].lat) == (-89.399, 43.0705)
    assert (nodes[1].kerb, nodes[1].barrier, nodes[1].tactile_paving) == (None, None, None)


@pytest.mark.parametrize(
    "tags", [{"kerb": "raised"}, {"barrier": "bollard"}, {"highway": "crossing"}]
)
def test_accessibility_points_become_vertices(tags: dict[str, str]) -> None:
    sample = json.loads(json.dumps(SAMPLE))
    sample["elements"][1]["tags"] = tags  # the bend, node 2
    assert 2 in [node.id for node in build_rows(sample).nodes]


@pytest.mark.parametrize(
    ("raw", "stored"), [("raised", "raised"), ("flush", "flush"), ("yes", None), ("unknown", None)]
)
def test_vague_kerb_values_are_stored_as_unknown(raw: str, stored: str | None) -> None:
    assert build_rows(two_node_way({"kerb": raw}, {})).nodes[0].kerb == stored


@pytest.mark.parametrize(("raw", "stored"), [("yes", True), ("no", False), ("limited", None)])
def test_lit_becomes_a_bool(raw: str, stored: bool | None) -> None:
    assert build_rows(two_node_way({}, {"lit": raw})).edges[0].lit is stored


@pytest.mark.parametrize(("raw", "stored"), [("yes", True), ("no", False), ("maybe", None)])
def test_island_tag_is_read_from_ways_and_nodes(raw: str, stored: bool | None) -> None:
    on_way = build_rows(two_node_way({}, {"crossing:island": raw}))
    assert (on_way.edges[0].crossing_island, on_way.nodes[0].crossing_island) == (stored, None)
    on_node = build_rows(two_node_way({"crossing:island": raw}, {}))
    assert (on_node.edges[0].crossing_island, on_node.nodes[0].crossing_island) == (None, stored)


def test_missing_node_is_an_error_instead_of_a_wrong_shape() -> None:
    sample: dict[str, Any] = {"elements": SAMPLE["elements"][1:]}
    with pytest.raises(PipelineError, match="Way 100 uses node 1"):
        build_rows(sample)


def test_empty_download_never_reaches_the_database() -> None:
    assert build_rows({"elements": []}) == NetworkRows([], [])
    with pytest.raises(PipelineError, match="keeping the existing data"):
        replace_network(None, NetworkRows([], []))  # type: ignore[arg-type]


def test_main_exits_with_a_readable_message(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object) -> OverpassJson:
        raise PipelineError("Overpass is down")

    monkeypatch.setattr(import_network, "load_overpass", fail)
    with pytest.raises(SystemExit, match="Overpass is down"):
        import_network.main([])
