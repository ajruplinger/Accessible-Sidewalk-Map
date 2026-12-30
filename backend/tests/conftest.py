"""Shared pytest fixtures for fast unit tests and optional PostGIS integration tests."""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote, urlparse

import psycopg
import pytest
from testcontainers.community.postgres import PostgresContainer

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _initialize_database(database_url: str) -> None:
    """Apply the schema and seed the hand-drawn graph in a target database."""
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
    )
    with psycopg.connect(database_url) as connection:
        fixture_sql = (BACKEND_DIR / "tests" / "fixtures" / "small_network.sql").read_text()
        connection.execute(fixture_sql)


def _validate_test_database_url(database_url: str) -> None:
    """Reject configured integration databases that are not clearly test-only."""
    database_name = unquote(urlparse(database_url).path.removeprefix("/"))
    if not database_name.startswith("test_"):
        raise ValueError(
            "TEST_DATABASE_URL must point to a dedicated database whose name starts with 'test_'; "
            "the integration fixture resets its schema data."
        )


@pytest.fixture(scope="session")
def postgis_database() -> Iterator[str]:
    """Start PostGIS once and apply the repository migrations for integration tests."""
    configured_url = os.environ.get("TEST_DATABASE_URL")
    if configured_url is not None:
        _validate_test_database_url(configured_url)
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
    """Open a connection whose test changes are rolled back after each test."""
    connection = psycopg.connect(postgis_database)
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()
