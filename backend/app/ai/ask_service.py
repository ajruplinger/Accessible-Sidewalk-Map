"""Answer a plain-English route request: read it, find both places, then plan the route.

The LLM does only the first step. Everything after that is ordinary code, so the model can
misread a request but can't invent a place or a path.
"""

import logging
from typing import Literal

from app.ai.llm import LlmClient, LlmError, ToolCall
from app.api.geojson import route_feature
from app.api.schemas import (
    AskClarifyResponse,
    AskErrorResponse,
    AskQuestion,
    AskRouteResponse,
    PlaceResponse,
)
from app.places.repository import Place
from app.places.resolver import Ambiguous, Found, NotFound, PlaceResolver
from app.services.route_service import RouteError, RouteService

logger = logging.getLogger(__name__)

MAX_TEXT_LENGTH = 500

BLANK = "Please type where you want to go."
TOO_LONG = f"Please keep your request under {MAX_TEXT_LENGTH} characters."
INVALID_CHARACTER = "Your request contains an invalid character."
NOT_A_ROUTE = (
    "I can only plan walking routes between places on the UW–Madison campus and downtown. "
    'Name a start and an end, like "wheelchair route from College Library to the Capitol".'
)
# eval/run_eval.py recognizes the next three, because they mean the setup is broken rather than
# that the question was answered wrongly. A test keeps the two files in step.
UNAVAILABLE = (
    "Sorry, the assistant is unavailable right now. "
    "You can still choose places with the search boxes."
)
NOT_LOADED = "The walking network isn't loaded. Please try again later."
UNEXPECTED = "Something went wrong while planning that route. Please try again."

AskResponse = AskRouteResponse | AskClarifyResponse | AskErrorResponse


class AskService:
    """Combines the LLM, the place resolver and the route service."""

    def __init__(
        self, llm: LlmClient, resolver: PlaceResolver, routes: RouteService | None
    ) -> None:
        """Keep the collaborators. `routes` is None when the network failed to load at startup."""
        self._llm = llm
        self._resolver = resolver
        self._routes = routes

    def ask(self, text: str) -> AskResponse:
        """Answer with a route, a question about which place was meant, or an error message.

        This never raises. Every failure becomes an error response the Ask box can show.
        """
        # These checks come first because each LLM call costs money.
        problem = _text_problem(text)
        if problem is not None:
            return _error(problem)
        if self._routes is None:
            return _error(NOT_LOADED)

        try:
            call = self._llm.parse(text)
        except LlmError as exc:
            logger.warning("Ask is unavailable: %s", exc)
            return _error(UNAVAILABLE)
        except Exception:
            logger.exception("Unexpected failure while calling the LLM")
            return _error(UNAVAILABLE)

        if call is None or not call.from_place.strip() or not call.to_place.strip():
            return _error(NOT_A_ROUTE)
        # PostgreSQL text can't hold a NUL character, so searching for one would crash.
        if "\x00" in call.from_place + call.to_place:
            logger.warning("Ask is unavailable: the LLM returned a NUL character")
            return _error(UNAVAILABLE)

        try:
            return self._answer(call, self._routes)
        except RouteError as exc:  # its messages are written for the user
            return _error(str(exc))
        except Exception:  # for example, the database went away
            logger.exception("Unexpected failure while answering an Ask request")
            return _error(UNEXPECTED)

    def _answer(self, call: ToolCall, routes: RouteService) -> AskResponse:
        """Look up both places, then either route between them or explain what's missing."""
        start = self._resolver.resolve(call.from_place)
        goal = self._resolver.resolve(call.to_place)

        # An unknown place comes before any question: answering the question wouldn't help.
        for resolution in (start, goal):
            if isinstance(resolution, NotFound):
                return _error(f'I couldn\'t find a place called "{resolution.text}".')

        if isinstance(start, Found) and isinstance(goal, Found):
            result = routes.route(start.place.pos, goal.place.pos, call.profile)
            return AskRouteResponse(
                type="route",
                from_=_place(start.place),
                to=_place(goal.place),
                profile=call.profile.value,
                route=route_feature(result),
            )

        questions = []
        if isinstance(start, Ambiguous):
            questions.append(_question("from", call.from_place, start))
        if isinstance(goal, Ambiguous):
            questions.append(_question("to", call.to_place, goal))
        return AskClarifyResponse(
            type="clarify",
            question=questions[0].question,
            options=questions[0].options,
            questions=questions,
            from_=_place(start.place) if isinstance(start, Found) else None,
            to=_place(goal.place) if isinstance(goal, Found) else None,
            profile=call.profile.value,
        )


def _text_problem(text: str) -> str | None:
    """Say why the text can't be used, or return None if it can."""
    if not text.strip():
        return BLANK
    if len(text) > MAX_TEXT_LENGTH:
        return TOO_LONG
    if "\x00" in text:
        return INVALID_CHARACTER
    return None


def _error(message: str) -> AskErrorResponse:
    """Build an error answer."""
    return AskErrorResponse(type="error", message=message)


def _question(field: Literal["from", "to"], text: str, options: Ambiguous) -> AskQuestion:
    """Ask which of several matching places the user meant for one end of the route."""
    return AskQuestion(
        field=field,
        question=f'Which place did you mean by "{text.strip()}"?',
        options=[_place(place) for place in options.options],
    )


def _place(place: Place) -> PlaceResponse:
    """Format a place for JSON."""
    return PlaceResponse(id=place.id, name=place.name, lat=place.pos.lat, lon=place.pos.lon)
