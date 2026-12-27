"""Store searchable named places as spatial points."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the places table with spatial and trigram search indexes."""
    op.execute(
        """CREATE TABLE places (
            id SERIAL PRIMARY KEY,
            osm_id BIGINT,
            name TEXT NOT NULL,
            aliases TEXT[] NOT NULL DEFAULT '{}',
            geom geometry(Point, 4326) NOT NULL
        )"""
    )
    op.execute("CREATE INDEX places_geom_idx ON places USING GIST (geom)")
    op.execute("CREATE INDEX places_name_trgm_idx ON places USING GIN (lower(name) gin_trgm_ops)")


def downgrade() -> None:
    """Drop the places table and its indexes."""
    op.execute("DROP TABLE IF EXISTS places")
