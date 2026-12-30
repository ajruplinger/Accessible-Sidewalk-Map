"""Shared exception handlers for consistent API error responses."""

from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.api.schemas import ErrorResponse


def register_error_handlers(app: FastAPI) -> None:
    """Give every failure the documented `{"error": ...}` shape, in responses and in /docs."""

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return a concise client error instead of FastAPI's default 422 body."""
        del request
        message = _validation_message(exc.errors())
        return JSONResponse(status_code=400, content={"error": message})

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
        """Return framework HTTP errors in the public API's standard error shape."""
        del request
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        # Some statuses need their headers, such as Allow on a 405 or Retry-After on a 503.
        return JSONResponse(
            status_code=exc.status_code, content={"error": message}, headers=exc.headers
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """Hide the details of a bug from the client.

        The exception text could contain SQL or a connection string. It isn't lost: Starlette
        re-raises the exception after sending this response, so the server logs the traceback.
        """
        del request, exc
        return JSONResponse(
            status_code=500,
            content={"error": "Something went wrong on the server. Please try again later."},
        )

    _document_validation_errors_as_400(app)


def _validation_message(errors: Sequence[dict[str, Any]]) -> str:
    """Turn Pydantic error records into a stable, readable summary."""
    if not errors:
        return "Invalid request."
    first = errors[0]
    location = tuple(first.get("loc", ()))
    if first.get("type") == "json_invalid":
        # Here `loc` is a character position rather than a field, which reads like nonsense.
        return "The request body is not valid JSON."
    if location == ("body",):
        # The problem is the body as a whole: it's missing, or it's a list or a bare value.
        return "The request body must be a JSON object."
    field = ".".join(str(part) for part in location if part != "body")
    detail = str(first.get("msg", "Invalid value."))
    return f"{field}: {detail}" if field else detail


def _document_validation_errors_as_400(app: FastAPI) -> None:
    """Make /docs show the 400 we really send instead of FastAPI's built-in 422.

    FastAPI adds a 422 to every endpoint with parameters and has no setting to change that, so
    this wraps the method that generates the documentation and corrects its result.
    """
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        """Generate the documentation, then replace each 422. Repeating this changes nothing."""
        document = generate()
        schemas = document.get("components", {}).get("schemas", {})
        for path in document.get("paths", {}).values():
            for operation in path.values():
                if operation.get("responses", {}).pop("422", None) is None:
                    continue
                schemas.setdefault("ErrorResponse", ErrorResponse.model_json_schema())
                # setdefault keeps an endpoint's own description of its 400, if it has one.
                operation["responses"].setdefault(
                    "400",
                    {
                        "description": "Invalid request",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                            }
                        },
                    },
                )
        # These only described the 422 body, so nothing refers to them any more.
        schemas.pop("HTTPValidationError", None)
        schemas.pop("ValidationError", None)
        return document

    # Replacing the method on this one object is FastAPI's documented way to customize the docs.
    app.openapi = openapi  # type: ignore[method-assign]
