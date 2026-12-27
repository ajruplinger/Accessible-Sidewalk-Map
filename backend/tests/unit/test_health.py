"""Liveness endpoint contract tests."""

from fastapi.testclient import TestClient

from app.main import create_app


def test_health_returns_up() -> None:
    """The liveness endpoint is a stable response for deployment checks."""
    response = TestClient(create_app()).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "UP"}
