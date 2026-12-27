"""Public validation errors use the API's compact 400 response contract."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.errors import register_error_handlers


def test_validation_errors_return_400_with_error_key() -> None:
    """Request validation failures use the same human-readable shape as other errors."""
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/value")
    def read_value(value: int) -> dict[str, int]:
        """Small test route that triggers FastAPI's request validation."""
        return {"value": value}

    response = TestClient(app).get("/value", params={"value": "not-an-integer"})
    assert response.status_code == 400
    assert response.json()["error"].startswith("query.value:")


def test_missing_route_uses_the_common_error_shape() -> None:
    """FastAPI's default 404 response is normalized like other API errors."""
    app = FastAPI()
    register_error_handlers(app)
    response = TestClient(app).get("/missing")
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}
