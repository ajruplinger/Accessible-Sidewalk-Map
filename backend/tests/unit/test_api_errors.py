"""Public validation errors use the API's compact 400 response contract."""

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.errors import register_error_handlers
from app.main import create_app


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


class Body(BaseModel):
    """A request body with one required field."""

    count: int


def app_with_body() -> FastAPI:
    """Build an app with one POST endpoint, which FastAPI documents with a 422 by default."""
    app = FastAPI()
    register_error_handlers(app)

    @app.post("/items")
    def create_item(body: Body) -> int:
        """Echo the number back."""
        return body.count

    return app


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{bad", "The request body is not valid JSON."),
        ("", "The request body must be a JSON object."),
        ("[1]", "The request body must be a JSON object."),
        ("{}", "count: Field required"),
    ],
)
def test_unusable_bodies_are_explained(content: str, message: str) -> None:
    """The message says whether the JSON is broken, the wrong shape, or missing a field."""
    response = TestClient(app_with_body()).post(
        "/items", content=content, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json() == {"error": message}


def test_unexpected_errors_hide_their_details() -> None:
    """A bug gives the standard shape, without the exception text that might hold a secret."""
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/broken")
    def broken() -> None:
        """Fail the way a bug would."""
        raise RuntimeError("password=hunter2")

    # By default TestClient re-raises server errors in the test instead of returning the response.
    response = TestClient(app, raise_server_exceptions=False).get("/broken")
    assert response.status_code == 500
    assert set(response.json()) == {"error"}
    assert "hunter2" not in response.text
    assert "RuntimeError" not in response.text


def test_http_error_headers_are_kept() -> None:
    """Allow tells the client which methods work, and Retry-After when to come back."""
    app = app_with_body()

    @app.get("/busy")
    def busy() -> None:
        """Ask the client to wait."""
        raise HTTPException(503, "Busy.", headers={"Retry-After": "30"})

    client = TestClient(app)
    wrong_method = client.get("/items")
    assert wrong_method.status_code == 405
    assert wrong_method.headers["allow"] == "POST"
    assert client.get("/busy").headers["retry-after"] == "30"


def test_docs_describe_400_instead_of_422() -> None:
    """/docs is generated from this document, so it must match what the API really sends."""
    app = app_with_body()
    app.openapi()  # FastAPI caches the document, so correcting it twice must be harmless
    document = app.openapi()
    responses = document["paths"]["/items"]["post"]["responses"]
    assert set(responses) == {"200", "400"}
    reference = responses["400"]["content"]["application/json"]["schema"]["$ref"]
    assert reference == "#/components/schemas/ErrorResponse"
    assert set(document["components"]["schemas"]) == {"Body", "ErrorResponse"}


def test_every_real_endpoint_documents_the_shared_errors() -> None:
    """No endpoint mentions 422, and their own descriptions of a 400 are kept."""
    document = create_app().openapi()
    assert "422" not in str(document["paths"])
    assert "HTTPValidationError" not in document["components"]["schemas"]
    route = document["paths"]["/api/route"]["get"]["responses"]["400"]
    assert route["description"] == "Bad input, or outside the mapped area"
