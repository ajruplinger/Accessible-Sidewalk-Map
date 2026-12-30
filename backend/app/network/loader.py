"""Build the in-memory routing graph from the database, once, when the server starts."""

import logging

from psycopg_pool import ConnectionPool

from app.network.repository import NetworkRepository
from app.routing.graph import Graph

logger = logging.getLogger(__name__)


def load_graph(pool: ConnectionPool) -> Graph:
    """Read every node and edge and return the graph. An empty database gives an empty graph."""
    repository = NetworkRepository(pool)
    graph = Graph.build(repository.find_all_nodes(), repository.find_all_edges())
    if graph.node_count == 0:
        logger.warning(
            "The network tables are empty. Run `python -m pipeline.import_network`, then restart."
        )
    else:
        logger.info("Loaded graph: %d nodes, %d edges", graph.node_count, graph.edge_count)
    return graph
