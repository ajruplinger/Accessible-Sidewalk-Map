"""Enable PostGIS and fuzzy text search for spatial data and place lookup."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Install database extensions used by later schema and query code."""
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")


def downgrade() -> None:
    """Keep shared database extensions available during schema rollback."""
