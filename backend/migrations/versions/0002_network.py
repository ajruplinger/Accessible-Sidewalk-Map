"""Store OSM network vertices and pedestrian edges with spatial indexes."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the graph tables and indexes used by routing and map queries."""
    op.execute(
        """CREATE TABLE nodes (
            id BIGINT PRIMARY KEY,
            geom geometry(Point, 4326) NOT NULL,
            kerb TEXT,
            tactile_paving BOOLEAN,
            barrier TEXT
        )"""
    )
    op.execute(
        """CREATE TABLE edges (
            id BIGSERIAL PRIMARY KEY,
            osm_way_id BIGINT,
            source BIGINT NOT NULL REFERENCES nodes(id),
            target BIGINT NOT NULL REFERENCES nodes(id),
            geom geometry(LineString, 4326) NOT NULL,
            length_m DOUBLE PRECISION NOT NULL,
            highway TEXT,
            footway TEXT,
            surface TEXT,
            incline TEXT,
            wheelchair TEXT,
            crossing TEXT,
            lit BOOLEAN,
            is_steps BOOLEAN GENERATED ALWAYS AS (highway = 'steps') STORED
        )"""
    )
    op.execute("CREATE INDEX nodes_geom_idx ON nodes USING GIST (geom)")
    op.execute("CREATE INDEX edges_geom_idx ON edges USING GIST (geom)")
    op.execute("CREATE INDEX edges_source_idx ON edges (source)")
    op.execute("CREATE INDEX edges_target_idx ON edges (target)")


def downgrade() -> None:
    """Remove network tables and their dependent indexes."""
    op.execute("DROP TABLE IF EXISTS edges")
    op.execute("DROP TABLE IF EXISTS nodes")
