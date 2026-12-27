"""Shared pytest fixtures for fast unit tests and optional PostGIS integration tests."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from testcontainers.community.postgres import PostgresContainer

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _initialize_database(database_url: str) -> None:
    """Apply the schema and seed the hand-drawn graph in a target database."""
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    subprocess.run(["alembic", "upgrade", "head"], cwd=BACKEND_DIR, env=env, check=True)
    with psycopg.connect(database_url) as connection:
        fixture_sql = (BACKEND_DIR / "tests" / "fixtures" / "small_network.sql").read_text()
        connection.execute(fixture_sql)


@pytest.fixture(scope="session")
def postgis_database() -> Iterator[str]:
    """Start PostGIS once and apply the repository migrations for integration tests."""
    configured_url = os.environ.get("TEST_DATABASE_URL")
    if configured_url is not None:
        _initialize_database(configured_url)
        yield configured_url
        return

    with PostgresContainer("postgis/postgis:16-3.4") as postgres:
        database_url = postgres.get_connection_url().replace(
            "postgresql+psycopg2://", "postgresql://"
        )
        _initialize_database(database_url)
        yield database_url


@pytest.fixture
def database_connection(postgis_database: str) -> Iterator[psycopg.Connection[object]]:
    """Open a transaction-scoped connection to the migrated integration database."""
    with psycopg.connect(postgis_database) as connection:
        yield connection
