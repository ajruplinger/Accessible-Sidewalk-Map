"""HTTP tests against real PostGIS, plus RouteService and formatting tests that need no database.

Only tests marked `integration` need Docker. Node numbers refer to the drawing in PLAN.md 6.5.
"""

import logging
from collections.abc import Iterator
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from fixtures.small_network import EDGES, NODES

import app.main as main
from app.api.geojson import network_collection
from app.api.network import parse_bbox
from app.config import Settings
from app.routing.astar import route as find_route
from app.routing.crossings import mark_crossings
from app.routing.edge_cost import Profile
from app.routing.geo import LatLon
from app.routing.graph import Edge, Graph, Node
from app.services.route_service import NoRouteError, OutsideAreaError, RouteService

NODE_1 = "43.07,-89.4"
NODE_3 = "43.07,-89.398"
NODE_1_BOX = "-89.4004,43.0698,-89.3996,43.0702"
MAX_SNAP_M = 500.0


@pytest.fixture(scope="module")
def client(postgis_database: str) -> Iterator[TestClient]:
    """Start the real app, including its startup graph load, against the seeded database."""
    with TestClient(main.create_app(Settings(database_url=postgis_database))) as test_client:
        yield test_client


def error_of(client: TestClient, path: str, params: dict[str, object], status: int) -> str:
    """Check that a request fails with this status in the shared error shape; return the message."""
    response = client.get(path, params=params)
    assert response.status_code == status, response.text
    assert set(response.json()) == {"error"}
    return response.json()["error"]


# --- GET /api/places ---


@pytest.mark.integration
def test_places_returns_the_contract_shape(client: TestClient) -> None:
    """Each place has exactly the four documented fields, with lat and lon the right way round."""
    response = client.get("/api/places", params={"q": "memorial"})
    assert response.status_code == 200
    assert response.json() == [{"id": 2, "name": "Memorial Union", "lat": 43.071, "lon": -89.398}]


@pytest.mark.integration
@pytest.mark.parametrize(
    ("query", "names"),
    [
        ("union", ["Union South", "Memorial Union"]),
        ("college lib", ["Helen C. White Hall"]),
        ("bascum hall", ["Bascom Hall"]),  # no substring match, so the fuzzy search answers
        ("hogwarts", []),
    ],
)
def test_places_searches_substrings_then_spelling(
    client: TestClient, query: str, names: list[str]
) -> None:
    """Names and aliases match by substring, and typos still find something."""
    response = client.get("/api/places", params={"q": query})
    assert [place["name"] for place in response.json()] == names


@pytest.mark.integration
@pytest.mark.parametrize("params", [{}, {"q": "x"}, {"q": "x" * 101}, {"q": "uni\x00on"}])
def test_places_rejects_bad_queries(client: TestClient, params: dict[str, object]) -> None:
    """Missing, short, long and NUL-containing queries are the client's mistake, not a crash."""
    error_of(client, "/api/places", params, 400)


# --- GET /api/route ---


@pytest.mark.integration
def test_route_by_coordinates(client: TestClient) -> None:
    """The URL uses lat,lon while the GeoJSON answer uses lon,lat. The default is standard."""
    response = client.get("/api/route", params={"from": NODE_1, "to": NODE_3})
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "Feature"
    assert body["geometry"] == {
        "type": "LineString",
        "coordinates": [[-89.4, 43.07], [-89.399, 43.07], [-89.398, 43.07]],
    }
    properties = body["properties"]
    assert properties.pop("distance_m") == pytest.approx(162.5, abs=1)
    assert properties == {
        "profile": "standard",
        "est_minutes": 2.1,
        "warnings": [],
        "node_count": 3,
    }


@pytest.mark.integration
def test_route_by_place_depends_on_the_profile(client: TestClient) -> None:
    """Walking takes the stairs directly; the wheelchair route goes around them."""
    params: dict[str, object] = {"fromPlace": 1, "toPlace": 2}
    walking = client.get("/api/route", params=params).json()
    wheelchair = client.get("/api/route", params={**params, "profile": "wheelchair"}).json()
    assert walking["properties"]["node_count"] == 2
    assert wheelchair["properties"]["node_count"] == 4
    assert wheelchair["properties"]["profile"] == "wheelchair"


@pytest.mark.integration
def test_route_can_mix_a_place_and_coordinates(client: TestClient) -> None:
    """Each end is chosen independently, such as a search result to a map click."""
    response = client.get("/api/route", params={"fromPlace": 1, "to": NODE_3})
    assert response.status_code == 200
    assert response.json()["properties"]["node_count"] == 3


@pytest.mark.integration
def test_route_explains_why_a_wheelchair_cannot_get_there(client: TestClient) -> None:
    """Bascom Hall (node 10) can only be reached by stairs."""
    message = error_of(
        client, "/api/route", {"fromPlace": 1, "toPlace": 4, "profile": "wheelchair"}, 404
    )
    assert message == "No wheelchair-accessible path found. The only connection uses stairs."


@pytest.mark.integration
@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({}, "from or fromPlace"),
        ({"from": NODE_1}, "to or toPlace"),
        ({"from": NODE_1, "fromPlace": 1, "to": NODE_3}, "from or fromPlace"),
        ({"from": NODE_1, "to": NODE_3, "toPlace": 2}, "to or toPlace"),
        ({"from": "somewhere", "to": NODE_3}, "from: coordinate must be written as 'lat,lon'"),
        ({"from": NODE_1, "to": "91,-89.4"}, "to: latitude"),
        ({"from": NODE_1, "to": "nan,-89.4"}, "to: latitude"),
        ({"fromPlace": "one", "toPlace": 2}, "fromPlace"),
        ({"from": NODE_1, "to": NODE_3, "profile": "bike"}, "profile"),
        ({"from": "43.08,-89.4", "to": NODE_3}, "The start is outside the mapped area"),
        ({"from": NODE_1, "to": "43.08,-89.4"}, "The end is outside the mapped area"),
    ],
)
def test_route_rejects_bad_input(
    client: TestClient, params: dict[str, object], message: str
) -> None:
    """Every kind of unusable request is a 400 that says which part is wrong."""
    assert message in error_of(client, "/api/route", params, 400)


@pytest.mark.integration
@pytest.mark.parametrize("place_id", [0, 999, 10**30])
def test_route_reports_unknown_places(client: TestClient, place_id: int) -> None:
    """An id with no place is a 404, even one too large for the database's integer type."""
    message = error_of(client, "/api/route", {"fromPlace": place_id, "toPlace": 2}, 404)
    assert str(place_id) in message


# --- GET /api/network ---


@pytest.mark.integration
def test_network_reports_edges_in_the_box(client: TestClient) -> None:
    """Around node 1 there are two sidewalks and, for a wheelchair, blocked stairs."""
    response = client.get("/api/network", params={"bbox": NODE_1_BOX, "profile": "wheelchair"})
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "FeatureCollection"
    assert [feature["properties"]["id"] for feature in body["features"]] == [1, 3, 7]
    assert body["features"][2] == {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [[-89.4, 43.07], [-89.398, 43.071]]},
        "properties": {
            "id": 7,
            "status": "blocked",
            "highway": "steps",
            "footway": None,
            "surface": None,
            "notes": ["stairs"],
        },
    }


@pytest.mark.integration
def test_network_defaults_to_the_standard_profile(client: TestClient) -> None:
    """The same stairs are fine for a walker."""
    body = client.get("/api/network", params={"bbox": NODE_1_BOX}).json()
    assert [feature["properties"]["status"] for feature in body["features"]] == ["ok"] * 3


@pytest.mark.integration
@pytest.mark.parametrize("params", [{}, {"bbox": "bad"}, {"bbox": "-89.5,43,-89.2,43.1"}])
def test_network_rejects_a_bad_box(client: TestClient, params: dict[str, object]) -> None:
    """Missing, malformed and oversized boxes are all 400s. `parse_bbox` has more cases below."""
    assert "bbox" in error_of(client, "/api/network", params, 400)


# --- Startup without a usable network ---


@pytest.mark.integration
def test_empty_database_starts_with_a_warning_and_answers_503(
    postgis_database: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Before the first import the server runs, and says the network isn't loaded."""
    # Empty copies of the tables in another schema leave the shared fixture rows alone. The URL's
    # search_path makes this app find the copies first.
    with psycopg.connect(postgis_database, autocommit=True) as connection:
        connection.execute("CREATE SCHEMA empty_network")
        connection.execute("CREATE TABLE empty_network.nodes (LIKE public.nodes)")
        connection.execute("CREATE TABLE empty_network.edges (LIKE public.edges)")
    url = f"{postgis_database}?options=-csearch_path%3Dempty_network,public"
    try:
        with (
            caplog.at_level(logging.WARNING),
            TestClient(main.create_app(Settings(database_url=url))) as client,
        ):
            assert client.get("/health").status_code == 200
            error_of(client, "/api/route", {"from": NODE_1, "to": NODE_3}, 503)
            error_of(client, "/api/network", {"bbox": NODE_1_BOX}, 503)
    finally:
        with psycopg.connect(postgis_database, autocommit=True) as connection:
            connection.execute("DROP SCHEMA empty_network CASCADE")
    assert "network tables are empty" in caplog.text


def test_failed_load_keeps_the_server_up(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """If the graph can't be read, the cause is logged and routing answers 503."""

    class BrokenPool:
        """A pool whose database is unreachable."""

        def connection(self) -> None:
            """Fail the way a query would."""
            raise psycopg.OperationalError("database is down")

        def close(self) -> None:
            """Accept shutdown."""

    monkeypatch.setattr(main, "create_pool", lambda database_url: BrokenPool())
    with TestClient(main.create_app()) as client:
        assert client.get("/health").status_code == 200
        error_of(client, "/api/route", {"from": NODE_1, "to": NODE_3}, 503)
        error_of(client, "/api/network", {"bbox": NODE_1_BOX}, 503)
    assert "database is down" in caplog.text


# --- The built frontend ---


def test_frontend_is_served_without_hiding_the_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The site answers at "/", while API paths, right or wrong, still answer in JSON."""
    (tmp_path / "index.html").write_text("<h1>Sidewalks</h1>")
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path)
    client = TestClient(main.create_app())
    assert "Sidewalks" in client.get("/").text
    assert client.get("/health").json() == {"status": "UP"}
    error_of(client, "/api/places", {"q": "x"}, 400)
    assert error_of(client, "/api/missing", {}, 404) == "Not Found"


def test_app_starts_without_a_built_frontend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """In development and CI there is no dist folder, and that isn't an error."""
    monkeypatch.setattr(main, "FRONTEND_DIST", tmp_path / "missing")
    client = TestClient(main.create_app())
    assert client.get("/health").status_code == 200
    error_of(client, "/", {}, 404)


# --- RouteService (no database) ---


class FakeNetwork:
    """Stands in for NetworkRepository, returning node ids in an order the test chooses."""

    def __init__(self, *node_ids: int) -> None:
        """Remember the ids to return from every lookup."""
        self._node_ids = list(node_ids)

    def nearest_nodes(self, point: LatLon, k: int) -> list[int]:
        """Return the first k prepared ids, whatever the point."""
        return self._node_ids[:k]


class DegreesNetwork:
    """Ranks nodes by distance in degrees, as PostGIS does."""

    def __init__(self, nodes: tuple[Node, ...], max_results: int = 10) -> None:
        """Keep the nodes to rank. `max_results` can hide all but the closest ones."""
        self._nodes = nodes
        self._max_results = max_results

    def nearest_nodes(self, point: LatLon, k: int) -> list[int]:
        """Return the k closest ids, treating degrees as flat units."""
        ranked = sorted(
            self._nodes,
            key=lambda n: (n.pos.lat - point.lat) ** 2 + (n.pos.lon - point.lon) ** 2,
        )
        return [node.id for node in ranked[: min(k, self._max_results)]]


def path_edge(edge_id: int, source: Node, target: Node, length_m: float, highway: str) -> Edge:
    """Build a straight edge between two nodes."""
    return Edge(
        edge_id, None, source.id, target.id, (source.pos, target.pos), length_m, highway=highway
    )


def test_snapping_prefers_the_main_component() -> None:
    """A closer node on a disconnected fragment is passed over for one that leads somewhere."""
    fragment = Node(50, LatLon(43.0701, -89.4000))
    graph = Graph.build([*NODES, fragment], EDGES)
    service = RouteService(graph, DegreesNetwork((*NODES, fragment)), MAX_SNAP_M)
    route = service.route(LatLon(43.0701, -89.4), LatLon(43.07, -89.398), Profile.STANDARD)
    assert route.node_path == (1, 2, 3)


def test_snapping_falls_back_to_a_fragment() -> None:
    """If every nearby node is on a fragment, the nearest is used and routing decides."""
    fragment = Node(50, LatLon(43.0701, -89.4000))
    graph = Graph.build([*NODES, fragment], EDGES)
    service = RouteService(graph, FakeNetwork(50), MAX_SNAP_M)
    assert service.route(fragment.pos, fragment.pos, Profile.STANDARD).node_path == (50,)


def test_snapping_picks_the_nearest_node_in_meters() -> None:
    """East-west degrees are shorter in Madison, so the closest in degrees can be farther away."""
    north = Node(1, LatLon(43.0710, -89.4000))  # 0.0010 degrees away, 111 m
    east = Node(2, LatLon(43.0700, -89.3988))  # 0.0012 degrees away, 97 m
    graph = Graph.build([north, east], [path_edge(1, north, east, 150, "footway")])
    service = RouteService(graph, DegreesNetwork((north, east)), MAX_SNAP_M)
    point = LatLon(43.07, -89.4)
    assert service.route(point, point, Profile.STANDARD).node_path == (2,)


@pytest.mark.parametrize(("lon", "allowed"), [(-89.4061, True), (-89.4062, False)])
def test_snap_limit_is_measured_in_meters(lon: float, allowed: bool) -> None:
    """500 m west of node 1 is about 0.00615 degrees: far more than 500 m would be northward."""
    service = RouteService(Graph.build(NODES, EDGES), DegreesNetwork(NODES), MAX_SNAP_M)
    if allowed:
        service.route(LatLon(43.07, lon), NODES[0].pos, Profile.STANDARD)
    else:
        with pytest.raises(OutsideAreaError, match=r"^The start .*\(nearest walkway is 504 m"):
            service.route(LatLon(43.07, lon), NODES[0].pos, Profile.STANDARD)


def test_nodes_missing_from_the_graph_are_ignored() -> None:
    """Rows imported after startup don't crash snapping; they just can't be used yet."""
    graph = Graph.build(NODES, EDGES)
    point = NODES[0].pos
    route = RouteService(graph, FakeNetwork(777, 1), MAX_SNAP_M).route(
        point, point, Profile.STANDARD
    )
    assert route.node_path == (1,)
    with pytest.raises(OutsideAreaError, match="No mapped walkway"):
        RouteService(graph, FakeNetwork(777), MAX_SNAP_M).route(point, point, Profile.STANDARD)


@pytest.mark.parametrize("profile", list(Profile))
def test_disconnected_points_have_no_route_for_anyone(profile: Profile) -> None:
    """When even walkers can't get there, the message doesn't blame accessibility."""
    a, b = Node(1, LatLon(43.07, -89.4)), Node(2, LatLon(43.08, -89.4))
    # Offering both nodes to both ends would snap them to the same main component.
    network = DegreesNetwork((a, b), max_results=1)
    service = RouteService(Graph.build([a, b], []), network, MAX_SNAP_M)
    with pytest.raises(NoRouteError, match="^No walking route connects these two places.$"):
        service.route(a.pos, b.pos, profile)


def test_failure_lists_each_obstacle_once_in_route_order() -> None:
    """Two staircases and a crossing with a raised curb give two reasons, not three."""
    a = Node(1, LatLon(43.0700, -89.4))
    b = Node(2, LatLon(43.0710, -89.4), kerb="raised")
    c = Node(3, LatLon(43.0720, -89.4))
    d = Node(4, LatLon(43.0730, -89.4))
    crossing = Edge(2, None, 2, 3, (b.pos, c.pos), 112, highway="footway", footway="crossing")
    edges = [path_edge(1, a, b, 112, "steps"), crossing, path_edge(3, c, d, 112, "steps")]
    nodes = (a, b, c, d)
    service = RouteService(Graph.build(nodes, edges), DegreesNetwork(nodes), MAX_SNAP_M)
    with pytest.raises(NoRouteError, match="uses stairs and a raised curb with no ramp.$"):
        service.route(a.pos, d.pos, Profile.WHEELCHAIR)


def test_failure_describes_the_edge_a_walker_would_take() -> None:
    """With two blocked edges between the same nodes, only the cheaper one is reported."""
    a, b = Node(1, LatLon(43.07, -89.4)), Node(2, LatLon(43.071, -89.4))
    steep = Edge(1, None, 1, 2, (a.pos, b.pos), 300, highway="footway", incline="12%")
    edges = [steep, path_edge(2, a, b, 112, "steps")]
    service = RouteService(Graph.build([a, b], edges), DegreesNetwork((a, b)), MAX_SNAP_M)
    with pytest.raises(NoRouteError, match="uses stairs.$"):
        service.route(a.pos, b.pos, Profile.WHEELCHAIR)


# --- Parsing and formatting (no database) ---


def test_parse_bbox_accepts_the_largest_allowed_box() -> None:
    """-89.3 minus -89.5 is slightly over 0.2 in floating point, but it's still a valid box."""
    assert parse_bbox("-89.5, 43.0, -89.3, 43.2") == (-89.5, 43.0, -89.3, 43.2)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "must be written as"),
        ("-89.4,43.07,-89.3", "must be written as"),
        ("-89.4,43.07,-89.3,43.08,1", "must be written as"),
        ("-89.3,43.07,-89.4,43.08", "minimums must be below maximums"),
        ("-89.4,43.07,-89.4,43.08", "minimums must be below maximums"),
        ("-181,43.07,-180.9,43.08", "minimums must be below maximums"),
        ("nan,43.07,-89.3,43.08", "minimums must be below maximums"),
        ("-89.5,43.07,-89.29,43.08", "at most 0.2 degrees"),
        ("-89.4,43.0,-89.3,43.21", "at most 0.2 degrees"),
    ],
)
def test_parse_bbox_rejects_bad_boxes(text: str, message: str) -> None:
    """Each unusable box gets a message saying what to fix."""
    with pytest.raises(ValueError, match=message):
        parse_bbox(text)


def test_network_collection_skips_edges_the_graph_does_not_know() -> None:
    """An edge imported after startup is left out instead of causing a server error."""
    graph = Graph.build(NODES[:2], EDGES[:1])
    features = network_collection(EDGES[:2], graph, Profile.STANDARD).features
    assert [feature.properties.id for feature in features] == [1]


def split_crossing(far_kerb: str | None) -> tuple[list[Node], list[Edge]]:
    """Build one crossing the way the importer does: curb, road, curb, cut in two at the road."""
    nodes = [
        Node(1, LatLon(43.0700, -89.4), kerb="lowered"),
        Node(2, LatLon(43.0701, -89.4)),
        Node(3, LatLon(43.0702, -89.4), kerb=far_kerb),
    ]
    edges = [
        Edge(i, 7, a.id, b.id, (a.pos, b.pos), 11.2, highway="footway", footway="crossing")
        for i, (a, b) in enumerate(pairwise(nodes), start=1)
    ]
    return nodes, edges


def test_map_judges_whole_crossings_like_routes_do() -> None:
    """The map gets its edges from the database, which can't see past each edge's own ends."""
    nodes, edges = split_crossing("lowered")
    graph = Graph.build(nodes, mark_crossings(nodes, edges))
    features = network_collection(edges, graph, Profile.WHEELCHAIR).features
    assert [(f.properties.status, f.properties.notes) for f in features] == [("ok", [])] * 2
    result = find_route(graph, 1, 3, Profile.WHEELCHAIR)
    assert result is not None
    assert result.warnings == ()


def test_map_still_blocks_a_raised_curb() -> None:
    """Only the piece at the raised curb is blocked; the other one says something is unknown."""
    nodes, edges = split_crossing("raised")
    graph = Graph.build(nodes, mark_crossings(nodes, edges))
    features = network_collection(edges, graph, Profile.WHEELCHAIR).features
    assert [(f.properties.status, f.properties.notes) for f in features] == [
        ("caution", ["curb ramp unknown"]),
        ("blocked", ["a raised curb with no ramp"]),
    ]
    assert find_route(graph, 1, 3, Profile.WHEELCHAIR) is None


def test_map_ignores_a_graph_edge_whose_id_was_reused() -> None:
    """After a re-import, the same id can be a different edge, whose verdict must not be shown."""
    nodes, edges = split_crossing("lowered")
    graph = Graph.build(nodes, mark_crossings(nodes, edges))
    reimported = replace(edges[0], osm_way_id=8)
    unknown_id = replace(edges[1], id=99)
    features = network_collection([reimported, unknown_id], graph, Profile.WHEELCHAIR).features
    assert [f.properties.notes for f in features] == [["curb ramp unknown"]] * 2


@pytest.mark.integration
def test_map_and_route_agree_on_a_crossing_from_the_database(postgis_database: str) -> None:
    """The edges the map reads really do match the copies the graph loaded at startup."""
    # A crossing far from the drawn network, committed so the app can see it.
    with psycopg.connect(postgis_database) as connection:
        connection.execute(
            """INSERT INTO nodes (id, geom, kerb) VALUES
               (801, ST_SetSRID(ST_MakePoint(-89.3801234, 43.0800123), 4326), 'lowered'),
               (802, ST_SetSRID(ST_MakePoint(-89.3801567, 43.0800789), 4326), NULL),
               (803, ST_SetSRID(ST_MakePoint(-89.3801891, 43.0801457), 4326), 'flush')"""
        )
        connection.execute(
            """INSERT INTO edges (id, osm_way_id, source, target, geom, length_m, highway, footway)
               SELECT a.id, 700, a.id, b.id, ST_MakeLine(a.geom, b.geom),
                      ST_Length(ST_MakeLine(a.geom, b.geom)::geography), 'footway', 'crossing'
               FROM nodes a JOIN nodes b ON b.id = a.id + 1 WHERE a.id IN (801, 802)"""
        )
    try:
        app = main.create_app(Settings(database_url=postgis_database))
        with TestClient(app) as client:
            box = {"bbox": "-89.381,43.079,-89.379,43.081", "profile": "wheelchair"}
            features = client.get("/api/network", params=box).json()["features"]
            # Not /api/route: its snapping would skip this small fragment for the main network.
            route = find_route(app.state.graph, 801, 803, Profile.WHEELCHAIR)
    finally:
        with psycopg.connect(postgis_database) as connection:
            connection.execute("DELETE FROM edges WHERE osm_way_id = 700")
            connection.execute("DELETE FROM nodes WHERE id BETWEEN 801 AND 803")
    assert [f["properties"]["status"] for f in features] == ["ok", "ok"]
    assert route is not None
    assert route.warnings == ()
