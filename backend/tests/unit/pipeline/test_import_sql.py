"""Run both importers' SQL against real PostGIS, then roll back.

The database is shared with every other integration test, so nothing here may be committed.
PostgreSQL can roll back TRUNCATE, which makes that possible.
"""

from collections.abc import Iterator

import pytest
from psycopg import Connection
from test_import_network import SAMPLE as NETWORK_SAMPLE
from test_import_network import two_node_way
from test_import_places import SAMPLE as PLACES_SAMPLE

from pipeline import import_network, import_places

pytestmark = pytest.mark.integration


@pytest.fixture
def rolled_back(
    database_connection: Connection[object], monkeypatch: pytest.MonkeyPatch
) -> Iterator[Connection[object]]:
    """Point both importers at the test database and undo whatever they write."""
    for module in (import_network, import_places):
        monkeypatch.setattr(module, "run_in_database", lambda work: work(database_connection))
    yield database_connection
    database_connection.rollback()


def test_network_import_replaces_existing_rows(
    rolled_back: Connection[object],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(import_network, "load_overpass", lambda *args: NETWORK_SAMPLE)
    import_network.main([])
    import_network.main([])  # running it twice must not duplicate anything

    # About 84 + 81.5 m of sidewalk and 111 m of crossing.
    assert capsys.readouterr().out.splitlines()[-1] == "Imported 5 nodes, 4 edges, 0.3 km"
    edges = rolled_back.execute(
        """SELECT id, source, target, length_m, ST_NPoints(geom), highway, lit, is_steps
           FROM edges ORDER BY id"""
    ).fetchall()
    assert len(edges) == 4
    assert edges[1] == (2, 3, 4, pytest.approx(81.5, abs=0.5), 2, "footway", True, False)
    assert edges[0][4] == 3  # type: ignore[index]  # the bend survives inside the geometry


def test_edge_geometry_starts_and_ends_at_its_nodes(
    rolled_back: Connection[object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(import_network, "load_overpass", lambda *args: NETWORK_SAMPLE)
    import_network.main([])
    mismatched = rolled_back.execute(
        """SELECT count(*) FROM edges e
           JOIN nodes s ON s.id = e.source JOIN nodes t ON t.id = e.target
           WHERE NOT ST_Equals(ST_StartPoint(e.geom), s.geom)
              OR NOT ST_Equals(ST_EndPoint(e.geom), t.geom)"""
    ).fetchone()
    assert mismatched == (0,)
    kerb = rolled_back.execute("SELECT kerb, tactile_paving FROM nodes WHERE id = 5").fetchone()
    assert kerb == ("lowered", True)


def test_island_tags_are_stored(
    rolled_back: Connection[object], monkeypatch: pytest.MonkeyPatch
) -> None:
    island = {"crossing:island": "yes"}
    sample = two_node_way(island, island)
    monkeypatch.setattr(import_network, "load_overpass", lambda *args: sample)
    import_network.main([])
    assert rolled_back.execute("SELECT crossing_island FROM edges").fetchall() == [(True,)]
    nodes = rolled_back.execute("SELECT crossing_island FROM nodes ORDER BY id").fetchall()
    assert nodes == [(True,), (None,)]


def test_places_import_stores_aliases_and_warns_about_unmatched_ones(
    rolled_back: Connection[object],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(import_places, "load_overpass", lambda *args: PLACES_SAMPLE)
    import_places.main([])

    output = capsys.readouterr().out
    assert 'WARNING: aliases.json entry "Kohl Center" matches no place' in output
    assert "Imported 2 places" in output
    places = rolled_back.execute(
        "SELECT id, osm_id, name, aliases, ST_X(geom), ST_Y(geom) FROM places ORDER BY id"
    ).fetchall()
    assert places == [
        (1, 1, "Helen C. White Hall", ["College Library"], -89.4013, 43.0766),
        (2, 2, "Wisconsin State Capitol", ["capitol", "state capitol"], -89.3841, 43.0747),
    ]
