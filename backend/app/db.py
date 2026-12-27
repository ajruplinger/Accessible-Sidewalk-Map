"""Create the PostgreSQL connection pool used by application services."""

from psycopg_pool import ConnectionPool


def create_pool(database_url: str, *, open_immediately: bool = True) -> ConnectionPool:
    """Build a psycopg pool with a small bounded connection range."""
    return ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=10,
        open=open_immediately,
    )
