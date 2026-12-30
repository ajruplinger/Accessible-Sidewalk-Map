"""POST /api/ask: plan a route from a sentence such as "wheelchair route from A to B"."""

import math

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.ai.anthropic_client import AnthropicClient
from app.ai.ask_service import AskResponse, AskService
from app.ai.llm import LlmClient
from app.ai.rate_limit import RateLimiter, client_address
from app.api.schemas import AskErrorResponse, AskRequest, ErrorResponse
from app.config import Settings
from app.places.repository import PlaceRepository
from app.places.resolver import PlaceResolver


def create_router(
    config: Settings, llm: LlmClient | None = None, limiter: RateLimiter | None = None
) -> APIRouter:
    """Build the Ask endpoint with its LLM client and rate limiter.

    The other routers are plain module variables. This one is built by a function because it needs
    the settings, and because each app needs its own limiter that lasts between requests. Tests
    pass in a fake LLM or limiter.
    """
    language_model = llm or AnthropicClient(config.llm_api_key, config.llm_model)
    rate_limiter = limiter or RateLimiter()
    router = APIRouter(prefix="/api", tags=["ask"])

    # A plain `def` rather than `async def`: FastAPI runs it on a worker thread, so waiting for
    # the LLM doesn't hold up other requests.
    @router.post(
        "/ask",
        response_model=AskResponse,
        responses={
            400: {"model": ErrorResponse, "description": "The body isn't valid JSON"},
            429: {"model": AskErrorResponse, "description": "Too many requests"},
        },
    )
    def ask(body: AskRequest, request: Request) -> AskResponse | JSONResponse:
        """Answer with a route, a question about which place was meant, or an error message."""
        client = client_address(
            request.client.host if request.client else None,
            request.headers.get("x-forwarded-for"),
            config.trust_proxy_headers,
        )
        wait_s = rate_limiter.acquire(client)
        if wait_s > 0:
            return _too_many_requests(wait_s)

        state = request.app.state
        resolver = PlaceResolver(PlaceRepository(state.pool))
        return AskService(language_model, resolver, state.route_service).ask(body.text)

    return router


def _too_many_requests(wait_s: float) -> JSONResponse:
    """Refuse a request, telling the client when to try again."""
    answer = AskErrorResponse(
        type="error", message="You're asking too quickly. Please wait a moment and try again."
    )
    # The header takes whole seconds. Rounding down would invite the client back too early.
    headers = {"Retry-After": str(math.ceil(wait_s))}
    return JSONResponse(status_code=429, content=answer.model_dump(), headers=headers)
