"""Repository tests against real PostGIS, plus tests for the pure WKT parser.

The WKT tests carry no `integration` marker, so they also run without Docker.
"""

from collections.abc import Iterator

import psycopg
import pytest
from fixtures.small_network import EDGES, NODES
from psycopg_pool import ConnectionPool

from app.db import create_pool
from app.network.repository import NetworkRepository, parse_linestring
from app.places.repository import PlaceRepository
from app.places.resolver import Ambiguous, Found, NotFound, PlaceResolver
from app.routing.geo import LatLon

# Extra rows use ids from 9000 up so that cleanup can't touch the shared fixture rows.
EXTRA_ID = 9000


@pytest.fixture(scope="module")
def pool(postgis_database: str) -> Iterator[ConnectionPool]:
    """Open the same kind of pool the application uses."""
    with create_pool(postgis_database) as connection_pool:
        yield connection_pool


@pytest.fixture
def network(pool: ConnectionPool) -> NetworkRepository:
    """Build the network repository under test."""
    return NetworkRepository(pool)


@pytest.fixture
def places(pool: ConnectionPool) -> PlaceRepository:
    """Build the place repository under test."""
    return PlaceRepository(pool)


@pytest.fixture
def resolver(places: PlaceRepository) -> PlaceResolver:
    """Build a resolver backed by the real database."""
    return PlaceResolver(places)


@pytest.fixture
def curved_edge(postgis_database: str) -> Iterator[int]:
    """Add an edge with a bend and every tag set, far from the fixture network."""
    with psycopg.connect(postgis_database, autocommit=True) as connection:
        try:
            connection.execute(
                """INSERT INTO nodes (id, geom, kerb, tactile_paving, barrier,
                                      crossing_island) VALUES
                   (9000, ST_GeomFromText('POINT(-89.38 43.08)', 4326), 'flush', true, 'gate',
                    true),
                   (9001, ST_GeomFromText('POINT(-89.379 43.081)', 4326), NULL, false, NULL,
                    NULL)"""
            )
            connection.execute(
                """INSERT INTO edges (id, osm_way_id, source, target, geom, length_m, highway,
                                      footway, surface, incline, wheelchair, crossing, lit,
                                      crossing_island)
                   VALUES (9000, 77, 9000, 9001,
                           ST_GeomFromText(
                               'LINESTRING(-89.38 43.08, -89.3795 43.08, -89.379 43.081)', 4326),
                           150.5, 'footway', 'crossing', 'asphalt', '6%', 'yes', 'zebra', true,
                           false)"""
            )
            yield EXTRA_ID
        finally:
            connection.execute("DELETE FROM edges WHERE id >= %s", (EXTRA_ID,))
            connection.execute("DELETE FROM nodes WHERE id >= %s", (EXTRA_ID,))


@pytest.fixture
def extra_places(postgis_database: str) -> Iterator[None]:
    """Add places whose names contain LIKE's special characters."""
    names = ["100% Juice", "100 Juice", "A_B Lab", "AxB Lab", "C\\D Lab"]
    with psycopg.connect(postgis_database, autocommit=True) as connection:
        try:
            for offset, name in enumerate(names):
                connection.execute(
                    """INSERT INTO places (id, name, geom)
                       VALUES (%s, %s, ST_SetSRID(ST_MakePoint(-89.38, 43.08), 4326))""",
                    (EXTRA_ID + offset, name),
                )
            yield
        finally:
            connection.execute("DELETE FROM places WHERE id >= %s", (EXTRA_ID,))


@pytest.fixture
def crowded_places(postgis_database: str) -> Iterator[None]:
    """Add places with exact matches, plus enough shorter names to push them past a limit of 10."""
    rows: list[tuple[str, list[str]]] = [
        ("Wisconsin State Capitol", ["capitol", "state capitol"]),
        ("Library Mall", []),
        ("Building With a Percent Alias", ["100%"]),
        ("100% Juice", []),
        ("100 Juice", []),
    ]
    for number in range(11):
        rows.append((f"Capitol {number:02}", []))
        rows.append((f"Union {number:02}", []))
        # An exact name can only lose to a shorter name that matches through a longer alias.
        rows.append((f"Cafe {number:02}", [f"Library Mall Cafe {number:02}"]))
    with psycopg.connect(postgis_database, autocommit=True) as connection:
        try:
            for offset, (name, aliases) in enumerate(rows):
                connection.execute(
                    """INSERT INTO places (id, name, aliases, geom)
                       VALUES (%s, %s, %s, ST_SetSRID(ST_MakePoint(-89.38, 43.08), 4326))""",
                    (EXTRA_ID + offset, name, aliases),
                )
            yield
        finally:
            connection.execute("DELETE FROM places WHERE id >= %s", (EXTRA_ID,))


# --- WKT parsing (no database) ---


def test_parse_linestring_swaps_to_lat_lon() -> None:
    """WKT's "lon lat" pairs become LatLon values, and the point order is kept."""
    assert parse_linestring("LINESTRING(-89.4 43.07,-89.3995 43.0705,-89.399 43.07)") == (
        LatLon(43.07, -89.4),
        LatLon(43.0705, -89.3995),
        LatLon(43.07, -89.399),
    )


def test_parse_linestring_accepts_spaces_after_commas() -> None:
    """Both common WKT spacings are understood."""
    assert parse_linestring("LINESTRING(1 2, 3 4)") == (LatLon(2, 1), LatLon(4, 3))


@pytest.mark.parametrize(
    "wkt",
    [
        "",
        "POINT(-89.4 43.07)",
        "LINESTRING EMPTY",
        "LINESTRING()",
        "LINESTRING(-89.4 43.07",
        "LINESTRING(-89.4 43.07 260,-89.399 43.07 260)",
        "LINESTRING(west north,-89.399 43.07)",
    ],
)
def test_parse_linestring_rejects_other_input(wkt: str) -> None:
    """Unexpected geometry fails loudly instead of producing a wrong shape."""
    with pytest.raises(ValueError):
        parse_linestring(wkt)


# --- Network repository ---


@pytest.mark.integration
def test_find_all_nodes_matches_the_drawn_network(network: NetworkRepository) -> None:
    """Database rows become the same Node values as the Python copy of the fixture."""
    assert network.find_all_nodes() == list(NODES)


@pytest.mark.integration
def test_find_all_edges_matches_the_drawn_network(network: NetworkRepository) -> None:
    """Ids, endpoints and shapes match, and lengths agree within 0.5%.

    Lengths differ slightly because PostGIS measures on an ellipsoid and Python on a sphere.
    """
    edges = network.find_all_edges()
    assert [(e.id, e.source, e.target, e.coords) for e in edges] == [
        (e.id, e.source, e.target, e.coords) for e in EDGES
    ]
    assert [e.length_m for e in edges] == pytest.approx([e.length_m for e in EDGES], rel=0.005)


@pytest.mark.integration
def test_every_column_is_mapped(network: NetworkRepository, curved_edge: int) -> None:
    """Tags land in the right fields, and shape points between the vertices are kept."""
    nodes = {node.id: node for node in network.find_all_nodes()}
    assert (nodes[9000].kerb, nodes[9000].tactile_paving, nodes[9000].barrier) == (
        "flush",
        True,
        "gate",
    )
    assert nodes[9001].tactile_paving is False
    assert (nodes[9000].crossing_island, nodes[9001].crossing_island) == (True, None)

    edge = next(edge for edge in network.find_all_edges() if edge.id == curved_edge)
    assert edge.coords == (
        LatLon(43.08, -89.38),
        LatLon(43.08, -89.3795),
        LatLon(43.081, -89.379),
    )
    assert (edge.osm_way_id, edge.source, edge.target, edge.length_m) == (77, 9000, 9001, 150.5)
    assert (edge.highway, edge.footway, edge.surface) == ("footway", "crossing", "asphalt")
    assert (edge.incline, edge.wheelchair, edge.crossing, edge.lit) == ("6%", "yes", "zebra", True)
    assert edge.crossing_island is False


@pytest.mark.integration
def test_nearest_nodes_are_ordered_by_distance(network: NetworkRepository) -> None:
    """A point just off node 1 finds node 1, then its neighbors 2 and 4."""
    point = LatLon(43.0701, -89.3999)
    assert network.nearest_nodes(point, 1) == [1]
    # In degrees node 2 and node 4 are equally far from here, so their order isn't fixed.
    assert set(network.nearest_nodes(point, 3)) == {1, 2, 4}


@pytest.mark.integration
def test_nearest_nodes_returns_all_nodes_when_k_is_larger(network: NetworkRepository) -> None:
    """Asking for more nodes than exist isn't an error."""
    nearest = network.nearest_nodes(LatLon(43.0731, -89.3989), 50)
    assert nearest[0] == 10
    assert sorted(nearest) == list(range(1, 11))


@pytest.mark.integration
def test_edges_in_bbox(network: NetworkRepository) -> None:
    """A small box around node 1 returns exactly the three edges that meet there."""
    edges = network.edges_in_bbox(-89.4004, 43.0698, -89.3996, 43.0702, limit=100)
    assert [edge.id for edge in edges] == [1, 3, 7]


@pytest.mark.integration
def test_edges_in_bbox_applies_the_limit(network: NetworkRepository) -> None:
    """The limit keeps the lowest ids, so repeated calls return the same edges."""
    edges = network.edges_in_bbox(-89.4004, 43.0698, -89.3996, 43.0702, limit=2)
    assert [edge.id for edge in edges] == [1, 3]


@pytest.mark.integration
def test_edges_in_bbox_is_empty_elsewhere(network: NetworkRepository) -> None:
    """A box away from the network returns an empty list."""
    assert network.edges_in_bbox(-89.43, 43.06, -89.42, 43.065, limit=100) == []


# --- Place repository ---


@pytest.mark.integration
def test_find_by_id(places: PlaceRepository) -> None:
    """A known id returns the place in lat, lon order; an unknown id returns None."""
    place = places.find_by_id(4)
    assert place is not None
    assert (place.id, place.name, place.pos) == (4, "Bascom Hall", LatLon(43.073, -89.399))
    assert places.find_by_id(999) is None


@pytest.mark.integration
@pytest.mark.parametrize(
    ("text", "expected_ids"),
    [
        ("BASCOM hall", [4]),
        ("college LIBRARY", [1]),
        ("union", [3, 2]),  # a shared alias; "Union South" is the shorter name
        ("bascom h", []),
    ],
)
def test_find_exact(places: PlaceRepository, text: str, expected_ids: list[int]) -> None:
    """Whole names and aliases match in any case; partial text doesn't."""
    assert [place.id for place in places.find_exact(text)] == expected_ids


@pytest.mark.integration
@pytest.mark.parametrize(
    ("text", "limit", "expected_ids"),
    [
        ("HALL", 10, [4, 1]),
        ("hall", 1, [4]),
        ("lege lib", 10, [1]),  # inside the alias "College Library"
        ("hogwarts", 10, []),
    ],
)
def test_search(places: PlaceRepository, text: str, limit: int, expected_ids: list[int]) -> None:
    """Substrings of names and aliases match, shorter names first, up to the limit."""
    assert [place.id for place in places.search(text, limit)] == expected_ids


@pytest.mark.integration
@pytest.mark.usefixtures("extra_places")
@pytest.mark.parametrize(
    ("text", "expected_names"),
    [("100%", ["100% Juice"]), ("a_b", ["A_B Lab"]), ("c\\d", ["C\\D Lab"])],
)
def test_search_treats_wildcards_as_plain_text(
    places: PlaceRepository, text: str, expected_names: list[str]
) -> None:
    """Special LIKE characters typed by a user only match themselves."""
    assert [place.name for place in places.search(text, 10)] == expected_names


@pytest.mark.integration
@pytest.mark.usefixtures("crowded_places")
@pytest.mark.parametrize(
    ("text", "exact_names", "other_prefix"),
    [
        ("capitol", ["Wisconsin State Capitol"], "Capitol "),  # a whole alias
        ("CaPiToL", ["Wisconsin State Capitol"], "Capitol "),
        ("library mall", ["Library Mall"], "Cafe "),  # a whole name
        ("union", ["Union South", "Memorial Union"], "Union "),  # an alias two places share
    ],
)
def test_search_puts_exact_matches_first(
    places: PlaceRepository, text: str, exact_names: list[str], other_prefix: str
) -> None:
    """Exact matches lead even past the limit; the rest stay ordered by length, then name."""
    others = [f"{other_prefix}{number:02}" for number in range(10 - len(exact_names))]
    assert [place.name for place in places.search(text, 10)] == exact_names + others


@pytest.mark.integration
@pytest.mark.usefixtures("crowded_places")
def test_search_exact_match_with_a_wildcard_character(places: PlaceRepository) -> None:
    """The alias "100%" is an exact match, and its % still doesn't match "100 Juice"."""
    names = [place.name for place in places.search("100%", 10)]
    assert names == ["Building With a Percent Alias", "100% Juice"]


@pytest.mark.integration
def test_fuzzy_forgives_typos_in_names_and_aliases(places: PlaceRepository) -> None:
    """Misspellings still find the place, and unrelated text finds nothing."""
    assert [place.id for place in places.fuzzy("bascum hall", 10)] == [4]
    assert [place.id for place in places.fuzzy("colege libary", 10)] == [1]
    assert places.fuzzy("hogwarts", 10) == []


@pytest.mark.integration
@pytest.mark.parametrize(
    ("text", "expected_ids"),
    [
        ("bascum", [4]),  # exactly 0.40: shares 4 of 10 trigrams with the alias "Bascom"
        ("babcock hall", []),  # 0.39 against "Bascom Hall": a different building
    ],
)
def test_fuzzy_threshold_boundary(
    places: PlaceRepository, text: str, expected_ids: list[int]
) -> None:
    """A score of 0.40 is just enough to match; one between 0.35 and 0.40 is not."""
    assert [place.id for place in places.fuzzy(text, 10)] == expected_ids


@pytest.mark.integration
def test_fuzzy_puts_the_best_match_first_and_applies_the_limit(places: PlaceRepository) -> None:
    """The closest spelling wins even though the other name is shorter."""
    assert [place.id for place in places.fuzzy("memorial unoin", 1)] == [2]


@pytest.mark.integration
def test_input_is_data_not_sql(places: PlaceRepository) -> None:
    """Text that looks like SQL is searched for, never executed."""
    text = "'; DROP TABLE places; --"
    assert places.find_exact(text) == places.search(text, 10) == places.fuzzy(text, 10) == []
    assert places.find_by_id(1) is not None


# --- Resolver with the real database ---


@pytest.mark.integration
@pytest.mark.parametrize(
    ("text", "expected_id"),
    [
        ("Memorial Union", 2),
        ("the College Library.", 1),
        ("helen c. white", 1),
        ("bascum hall", 4),
    ],
)
def test_resolver_finds_one_place(resolver: PlaceResolver, text: str, expected_id: int) -> None:
    """Exact names, aliases, substrings and typos each resolve to a single building."""
    resolution = resolver.resolve(text)
    assert isinstance(resolution, Found)
    assert resolution.place.id == expected_id


@pytest.mark.integration
def test_resolver_asks_which_union(resolver: PlaceResolver) -> None:
    """ "The Union" is a nickname for two buildings, so the resolver doesn't pick one."""
    resolution = resolver.resolve("the Union")
    assert isinstance(resolution, Ambiguous)
    assert {place.name for place in resolution.options} == {"Memorial Union", "Union South"}


@pytest.mark.integration
@pytest.mark.usefixtures("crowded_places")
def test_resolver_offers_only_exact_matches_when_there_are_any(resolver: PlaceResolver) -> None:
    """Names that merely contain the text never become options next to exact matches."""
    capitol = resolver.resolve("the Capitol")
    assert isinstance(capitol, Found)
    assert capitol.place.name == "Wisconsin State Capitol"
    union = resolver.resolve("the Union")
    assert isinstance(union, Ambiguous)
    assert [place.name for place in union.options] == ["Union South", "Memorial Union"]


@pytest.mark.integration
def test_resolver_reports_unknown_places(resolver: PlaceResolver) -> None:
    """A name that resembles nothing in the database is NotFound."""
    assert resolver.resolve("Hogwarts") == NotFound("Hogwarts")
