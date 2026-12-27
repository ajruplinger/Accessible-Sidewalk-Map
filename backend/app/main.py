"""Create the FastAPI app and manage shared resources for its lifetime."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.schemas import HealthResponse
from app.config import Settings, settings
from app.db import create_pool


def create_app(config: Settings = settings) -> FastAPI:
    """Build an application instance, keeping resource setup testable."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Open and close the shared database connection pool with the server."""
        pool = create_pool(config.database_url)
        application.state.pool = pool
        try:
            yield
        finally:
            pool.close()

    application = FastAPI(
        title="Accessible Sidewalk Map",
        version="0.1.0",
        lifespan=lifespan,
    )
    register_error_handlers(application)

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        """Answer whether the HTTP server is alive for deploy checks."""
        return HealthResponse(status="UP")

    return application


app = create_app()
