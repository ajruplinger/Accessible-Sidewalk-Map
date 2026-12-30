"""Migration 0004 on a database that already holds data, up and down.

This uses its own database on the test server, because changing the schema of the shared one would
break the other integration tests.
"""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from app.db import create_pool
from app.network.loader import load_graph

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATABASE = "test_island_migration"

pytestmark = pytest.mark.integration


def alembic(database_url: str, *command: str) -> None:
    """Run an Alembic command against one database, as a developer would."""
    env = {**os.environ, "DATABASE_URL": database_url}
    subprocess.run(
        [sys.executable, "-m", "alembic", *command], cwd=BACKEND_DIR, env=env, check=True
    )


@pytest.fixture
def database_at_0003(postgis_database: str) -> Iterator[str]:
    """Create a database as it was before the island columns, holding one mapped crossing."""
    # CREATE and DROP DATABASE can't run inside a transaction, hence autocommit.
    with psycopg.connect(postgis_database, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {DATABASE}")
        admin.execute(f"CREATE DATABASE {DATABASE}")
        try:
            url = postgis_database.rsplit("/", 1)[0] + f"/{DATABASE}"
            alembic(url, "upgrade", "0003")
            with psycopg.connect(url) as connection:
                connection.execute(
                    """INSERT INTO nodes (id, geom, kerb) VALUES
                       (1, ST_GeomFromText('POINT(-89.4 43.07)', 4326), 'lowered'),
                       (2, ST_GeomFromText('POINT(-89.4 43.0701)', 4326), 'lowered')"""
                )
                connection.execute(
                    """INSERT INTO edges (source, target, geom, length_m, footway) VALUES
                       (1, 2, ST_GeomFromText('LINESTRING(-89.4 43.07, -89.4 43.0701)', 4326),
                        11.1, 'crossing')"""
                )
            yield url
        finally:
            admin.execute(f"DROP DATABASE {DATABASE} WITH (FORCE)")


def island_columns(database_url: str) -> list[str]:
    """Name the tables that have the island column."""
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            """SELECT table_name FROM information_schema.columns
               WHERE column_name = 'crossing_island' ORDER BY table_name"""
        ).fetchall()
    return [row[0] for row in rows]


def test_existing_data_survives_the_upgrade_and_the_downgrade(database_at_0003: str) -> None:
    """A migrated database works before it is re-imported, and the migration can be undone."""
    alembic(database_at_0003, "upgrade", "head")
    assert island_columns(database_at_0003) == ["edges", "nodes"]
    with create_pool(database_at_0003) as pool:
        graph = load_graph(pool)
    (arc,) = graph.arcs_from(1)
    assert arc.edge.crossing_island is None
    assert graph.node(1).crossing_island is None

    alembic(database_at_0003, "downgrade", "0003")
    assert island_columns(database_at_0003) == []
    with psycopg.connect(database_at_0003) as connection:
        counts = connection.execute(
            "SELECT (SELECT count(*) FROM nodes), (SELECT count(*) FROM edges)"
        ).fetchone()
    assert counts == (2, 1)
    alembic(database_at_0003, "upgrade", "head")  # and it can be applied again
