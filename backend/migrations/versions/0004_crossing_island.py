"""Record which crossings OpenStreetMap says have a traffic island in the middle."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add a column to both tables, because mappers tag the crossing way, its road node, or both.

    Existing rows get NULL, which means "not recorded", until the network is imported again.
    """
    op.execute("ALTER TABLE nodes ADD COLUMN crossing_island BOOLEAN")
    op.execute("ALTER TABLE edges ADD COLUMN crossing_island BOOLEAN")


def downgrade() -> None:
    """Remove both columns. Only the island tags are lost, and an import brings them back."""
    op.execute("ALTER TABLE edges DROP COLUMN crossing_island")
    op.execute("ALTER TABLE nodes DROP COLUMN crossing_island")
