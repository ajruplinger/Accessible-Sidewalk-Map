"""Create the FastAPI app and manage shared resources for its lifetime."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool

from app.api import ask, network, places, routes
from app.api.errors import register_error_handlers
from app.api.schemas import HealthResponse
from app.config import Settings, settings
from app.db import create_pool
from app.network.loader import load_graph
from app.network.repository import NetworkRepository
from app.services.route_service import RouteService

logger = logging.getLogger(__name__)

# Where `npm run build` puts the website. The Docker image keeps the same folder layout.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(config: Settings = settings) -> FastAPI:
    """Build an application instance, keeping resource setup testable."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Open the connection pool and load the graph at startup; close the pool at shutdown."""
        # Python hides INFO messages by default, which would hide the loaded node count.
        logging.basicConfig(level=logging.INFO)
        pool = create_pool(config.database_url)
        application.state.pool = pool
        try:
            _load_network(application, pool, config.max_snap_m)
            yield
        finally:
            pool.close()

    application = FastAPI(
        title="Accessible Sidewalk Map",
        version="0.1.0",
        lifespan=lifespan,
    )
    # Compress responses for browsers that accept it, which shrinks the map data several times over.
    # The app does this itself because Tailscale, which sits in front of it, doesn't.
    application.add_middleware(GZipMiddleware)
    register_error_handlers(application)
    application.include_router(routes.router)
    application.include_router(places.router)
    application.include_router(network.router)
    application.include_router(ask.create_router(config))

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        """Answer whether the HTTP server is alive for deploy checks."""
        return HealthResponse(status="UP")

    # Routes are tried in the order they were added and "/" matches every path, so this must stay
    # last. The folder is missing until the frontend is built; in development Vite serves the
    # website instead. html=True makes "/" return index.html.
    if FRONTEND_DIST.is_dir():
        application.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")

    return application


def _load_network(application: FastAPI, pool: ConnectionPool, max_snap_m: float) -> None:
    """Load the graph and put it, and the RouteService that uses it, on `application.state`.

    If loading fails or there is no data, the server still starts. Both values stay None, and the
    endpoints that need them answer 503 until the problem is fixed and the server is restarted.
    """
    application.state.graph = None
    application.state.route_service = None
    try:
        graph = load_graph(pool)
    except Exception:  # whatever went wrong, log the full traceback and keep the server up
        logger.exception("Could not load the walking network")
        return
    if graph.node_count > 0:
        application.state.graph = graph
        application.state.route_service = RouteService(graph, NetworkRepository(pool), max_snap_m)


app = create_app()
