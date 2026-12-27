"""Database foundation checks that need the real PostGIS extension."""

import pytest
from psycopg import Connection


@pytest.mark.integration
def test_migrations_and_fixture_load(database_connection: Connection[object]) -> None:
    """Migrations install PostGIS tables and the graph fixture loads into them."""
    with database_connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM nodes")
        assert cursor.fetchone() == (10,)
        cursor.execute("SELECT count(*) FROM edges")
        assert cursor.fetchone() == (13,)
        cursor.execute("SELECT count(*) FROM places")
        assert cursor.fetchone() == (4,)


@pytest.mark.integration
def test_fixture_geometry_uses_longitude_first(database_connection: Connection[object]) -> None:
    """PostGIS X/Y values follow the plan's longitude, latitude storage order."""
    with database_connection.cursor() as cursor:
        cursor.execute("SELECT ST_X(geom), ST_Y(geom) FROM nodes WHERE id = 1")
        lon, lat = cursor.fetchone() or (None, None)
        assert lon == pytest.approx(-89.4)
        assert lat == pytest.approx(43.07)
