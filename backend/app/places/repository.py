"""SQL queries that look up named places by id, exact name, substring or similar spelling."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.routing.geo import LatLon

# pg_trgm scores similarity from 0 (nothing shared) to 1 (same text).
# At 0.35, short names that only share a word got through: "bascum hall" offered Babcock Hall (0.39)
# and Birge Hall (0.35) next to Bascom Hall (0.60). 0.40 drops those and keeps most real typos.
MIN_SIMILARITY = 0.40

_SELECT_BY_ID = """
    SELECT id, name, ST_Y(geom) AS lat, ST_X(geom) AS lon
    FROM places
    WHERE id = %(id)s
"""

# unnest() turns the aliases array into rows, so EXISTS asks "does any alias match?".
_SELECT_EXACT = """
    SELECT id, name, ST_Y(geom) AS lat, ST_X(geom) AS lon
    FROM places
    WHERE lower(name) = lower(%(text)s)
       OR EXISTS (SELECT 1 FROM unnest(aliases) AS alias WHERE lower(alias) = lower(%(text)s))
    ORDER BY length(name), name, id
"""

# The first ORDER BY term is true for the rows _SELECT_EXACT would find. false sorts before true, so
# DESC puts those first, and LIMIT can't cut them off in favor of shorter names.
_SELECT_SUBSTRING = r"""
    SELECT id, name, ST_Y(geom) AS lat, ST_X(geom) AS lon
    FROM places
    WHERE name ILIKE %(pattern)s ESCAPE '\'
       OR EXISTS (
           SELECT 1 FROM unnest(aliases) AS alias WHERE alias ILIKE %(pattern)s ESCAPE '\'
       )
    ORDER BY (
           lower(name) = lower(%(text)s)
           OR EXISTS (SELECT 1 FROM unnest(aliases) AS alias WHERE lower(alias) = lower(%(text)s))
       ) DESC,
       length(name), name, id
    LIMIT %(limit)s
"""

# A place scores as well as its best name or alias. GREATEST ignores NULL, which is what max()
# returns for a place without aliases. similarity() returns a 4-byte real, so the threshold is
# cast to match. Both sides then round the same way, and a score equal to the threshold counts.
_SELECT_FUZZY = """
    SELECT id, name, lat, lon
    FROM (
        SELECT id, name, ST_Y(geom) AS lat, ST_X(geom) AS lon,
               GREATEST(
                   similarity(name, %(text)s),
                   (SELECT max(similarity(alias, %(text)s)) FROM unnest(aliases) AS alias)
               ) AS score
        FROM places
    ) AS scored
    WHERE score >= %(min_similarity)s::real
    ORDER BY score DESC, length(name), name, id
    LIMIT %(limit)s
"""


@dataclass(frozen=True)
class Place:
    """A named building or landmark that a route can start or end at."""

    id: int
    name: str
    pos: LatLon


class PlaceRepository:
    """Reads places, borrowing a pooled connection for each query."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Keep the shared pool; no connection is used until a method is called."""
        self._pool = pool

    def find_by_id(self, place_id: int) -> Place | None:
        """Return the place with this id, or None if there isn't one."""
        places = self._fetch_places(_SELECT_BY_ID, {"id": place_id})
        return places[0] if places else None

    def find_exact(self, text: str) -> list[Place]:
        """Return places whose whole name or any whole alias equals `text`, ignoring case.

        This is a list because an alias can be shared: "union" belongs to two buildings.
        """
        return self._fetch_places(_SELECT_EXACT, {"text": text})

    def search(self, text: str, limit: int) -> list[Place]:
        """Return places with `text` anywhere in the name or an alias.

        Places whose whole name or a whole alias equals `text` come first, then shorter names.
        """
        pattern = f"%{escape_like(text)}%"
        return self._fetch_places(
            _SELECT_SUBSTRING, {"text": text, "pattern": pattern, "limit": limit}
        )

    def fuzzy(self, text: str, limit: int) -> list[Place]:
        """Return places spelled similarly to `text`, best match first, to forgive typos."""
        return self._fetch_places(
            _SELECT_FUZZY, {"text": text, "min_similarity": MIN_SIMILARITY, "limit": limit}
        )

    def _fetch_places(self, sql: str, params: Mapping[str, Any]) -> list[Place]:
        """Run one query and convert each row to a Place."""
        with self._pool.connection() as connection:
            with connection.cursor(row_factory=dict_row) as cursor:
                rows = cursor.execute(sql, params).fetchall()
        return [
            Place(id=row["id"], name=row["name"], pos=LatLon(lat=row["lat"], lon=row["lon"]))
            for row in rows
        ]


def escape_like(text: str) -> str:
    r"""Escape LIKE's special characters so user text only matches itself.

    In a LIKE pattern `%` means "anything" and `_` means "any one character". The backslash must
    be escaped first, or it would double the backslashes added for the other two.
    """
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
