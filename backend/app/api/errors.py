"""Shared exception handlers for consistent API error responses."""

from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


def register_error_handlers(app: FastAPI) -> None:
    """Map request validation failures to the documented 400 error shape."""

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
        return JSONResponse(status_code=exc.status_code, content={"error": message})


def _validation_message(errors: Sequence[dict[str, Any]]) -> str:
    """Turn Pydantic error records into a stable, readable summary."""
    if not errors:
        return "Invalid request."
    first = errors[0]
    location = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
    detail = str(first.get("msg", "Invalid value."))
    return f"{location}: {detail}" if location else detail
