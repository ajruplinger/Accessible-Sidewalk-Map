"""Liveness endpoint and application resource lifecycle tests."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as main
from app.config import Settings


class FakePool:
    """Small pool stand-in for testing app startup and shutdown without PostgreSQL."""

    closed = False

    def close(self) -> None:
        """Record that the application lifespan released its database resource."""
        self.closed = True


def test_health_returns_up() -> None:
    """The liveness endpoint is a stable response for deployment checks."""
    response = TestClient(main.create_app()).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "UP"}


def test_lifespan_opens_and_closes_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pool is available on app state and closed when the server stops."""
    pool = FakePool()
    monkeypatch.setattr(main, "create_pool", lambda database_url: pool)
    app = main.create_app(Settings(database_url="postgresql://test/test"))
    assert isinstance(app, FastAPI)
    with TestClient(app) as client:
        assert client.app.state.pool is pool
        assert pool.closed is False
    assert pool.closed is True
