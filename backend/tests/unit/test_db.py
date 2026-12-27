"""Database pool construction tests that do not need a running database."""

from app.db import create_pool


def test_pool_can_be_constructed_without_opening_connections() -> None:
    """Pool setup can be inspected in a unit test without a PostgreSQL server."""
    pool = create_pool("postgresql://test:test@localhost/test", open_immediately=False)
    assert pool.closed
    pool.close()
    assert pool.closed
