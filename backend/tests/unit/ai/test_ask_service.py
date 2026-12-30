"""AskService tests with a fake LLM, resolver and route service."""

import pytest

from app.ai.ask_service import (
    BLANK,
    INVALID_CHARACTER,
    NOT_A_ROUTE,
    NOT_LOADED,
    TOO_LONG,
    UNAVAILABLE,
    UNEXPECTED,
    AskResponse,
    AskService,
)
from app.ai.llm import LlmError, ToolCall
from app.api.schemas import AskClarifyResponse, AskErrorResponse, AskRouteResponse
from app.places.repository import Place
from app.places.resolver import Ambiguous, Found, NotFound, Resolution
from app.routing.astar import RouteResult
from app.routing.edge_cost import Profile
from app.routing.geo import LatLon
from app.services.route_service import NoRouteError

BASCOM = Place(1, "Bascom Hall", LatLon(43.075, -89.404))
LIBRARY = Place(2, "Memorial Library", LatLon(43.076, -89.398))
MEMORIAL_UNION = Place(3, "Memorial Union", LatLon(43.076, -89.400))
UNION_SOUTH = Place(4, "Union South", LatLon(43.072, -89.408))


class FakeLlm:
    """Returns a prepared result and records what it was asked."""

    def __init__(self, result: ToolCall | None | Exception) -> None:
        """Set the result. An exception is raised instead of returned."""
        self._result = result
        self.texts: list[str] = []

    def parse(self, text: str) -> ToolCall | None:
        """Stand in for the model."""
        self.texts.append(text)
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class FakeResolver:
    """Knows two buildings and an ambiguous "union"."""

    def resolve(self, text: str) -> Resolution:
        """Look the name up in memory."""
        known: dict[str, Resolution] = {
            "bascom": Found(BASCOM),
            "library": Found(LIBRARY),
            "union": Ambiguous((UNION_SOUTH, MEMORIAL_UNION)),
        }
        if text == "database down":
            raise RuntimeError("secret connection string")
        return known.get(text, NotFound(text))


class FakeRoutes:
    """Plans a straight line, or fails if told to."""

    def __init__(self, error: Exception | None = None) -> None:
        """Optionally set an error to raise."""
        self._error = error

    def route(self, from_: LatLon, to: LatLon, profile: Profile) -> RouteResult:
        """Return a route with recognizable values."""
        if self._error is not None:
            raise self._error
        return RouteResult(
            node_path=(1, 2),
            coords=(from_, to),
            distance_m=130.0,
            cost=130.0,
            est_minutes=2.2,
            warnings=("curb ramp unknown",),
            profile=profile,
        )


def ask(
    from_place: str,
    to_place: str,
    profile: Profile = Profile.STANDARD,
    error: Exception | None = None,
) -> AskResponse:
    """Run the service as if the model had extracted these values."""
    llm = FakeLlm(ToolCall(from_place, to_place, profile))
    return AskService(llm, FakeResolver(), FakeRoutes(error)).ask("some request")


def message_of(answer: AskResponse) -> str:
    """Check that an answer is an error and return its message."""
    assert isinstance(answer, AskErrorResponse)
    return answer.message


def test_two_known_places_give_a_route() -> None:
    """The answer names both places and carries the profile through to the route."""
    answer = ask("bascom", "library", Profile.WHEELCHAIR)
    assert isinstance(answer, AskRouteResponse)
    assert (answer.from_.id, answer.to.id) == (BASCOM.id, LIBRARY.id)
    assert answer.profile == answer.route.properties.profile == "wheelchair"
    # GeoJSON is (lon, lat), so this also checks that the route runs from start to end.
    assert answer.route.geometry.coordinates == [(-89.404, 43.075), (-89.398, 43.076)]


@pytest.mark.parametrize(
    ("from_place", "to_place", "field", "from_id", "to_id"),
    [
        ("union", "library", "from", None, LIBRARY.id),
        ("bascom", "union", "to", BASCOM.id, None),
    ],
)
def test_one_ambiguous_place_gives_one_question(
    from_place: str, to_place: str, field: str, from_id: int | None, to_id: int | None
) -> None:
    """The known end is returned, so the browser can route as soon as the other is chosen."""
    answer = ask(from_place, to_place, Profile.WHEELCHAIR)
    assert isinstance(answer, AskClarifyResponse)
    assert (answer.from_ and answer.from_.id, answer.to and answer.to.id) == (from_id, to_id)
    assert answer.profile == "wheelchair"
    (question,) = answer.questions
    assert question.field == field
    assert question.question == 'Which place did you mean by "union"?'
    assert [option.name for option in question.options] == ["Union South", "Memorial Union"]
    assert (answer.question, answer.options) == (question.question, question.options)


def test_two_ambiguous_places_give_two_questions() -> None:
    """The start is asked first."""
    answer = ask("union", "union")
    assert isinstance(answer, AskClarifyResponse)
    assert [question.field for question in answer.questions] == ["from", "to"]
    assert answer.from_ is None and answer.to is None


@pytest.mark.parametrize(
    ("from_place", "to_place"),
    [("Hogwarts", "library"), ("bascom", "Hogwarts"), ("union", "Hogwarts")],
)
def test_unknown_place_is_named(from_place: str, to_place: str) -> None:
    """An unknown place wins over an ambiguous one, because answering wouldn't help."""
    message = message_of(ask(from_place, to_place))
    assert message == 'I couldn\'t find a place called "Hogwarts".'


def test_route_failure_keeps_its_explanation() -> None:
    """RouteService's messages are already written for the user."""
    explanation = "No wheelchair-accessible path found. The only connection uses stairs."
    assert message_of(ask("bascom", "library", error=NoRouteError(explanation))) == explanation


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", BLANK),
        (" \n ", BLANK),
        ("x" * 501, TOO_LONG),
        ("bascom to\x00 library", INVALID_CHARACTER),
    ],
)
def test_unusable_text_never_reaches_the_llm(text: str, message: str) -> None:
    """These requests can't succeed, so they shouldn't cost money."""
    llm = FakeLlm(None)
    assert message_of(AskService(llm, FakeResolver(), FakeRoutes()).ask(text)) == message
    assert llm.texts == []


def test_longest_allowed_text_reaches_the_llm() -> None:
    """The limit is 500 characters, inclusive."""
    llm = FakeLlm(None)
    AskService(llm, FakeResolver(), FakeRoutes()).ask("x" * 500)
    assert len(llm.texts) == 1


@pytest.mark.parametrize("call", [None, ToolCall("", "library", Profile.STANDARD)])
def test_other_requests_are_declined(call: ToolCall | None) -> None:
    """A missing end is treated like text that isn't a route request."""
    service = AskService(FakeLlm(call), FakeResolver(), FakeRoutes())
    assert message_of(service.ask("tell me a joke")) == NOT_A_ROUTE


@pytest.mark.parametrize("error", [LlmError("no key"), RuntimeError("bug"), ValueError("bug")])
def test_any_llm_failure_points_to_the_search_boxes(error: Exception) -> None:
    """PLAN.md 10 gives the exact wording, and says any exception gets it."""
    service = AskService(FakeLlm(error), FakeResolver(), FakeRoutes())
    assert message_of(service.ask("bascom to library")) == UNAVAILABLE
    assert UNAVAILABLE == (
        "Sorry, the assistant is unavailable right now. "
        "You can still choose places with the search boxes."
    )


def test_nul_in_a_place_name_is_an_llm_failure() -> None:
    """PostgreSQL would reject the search, so it's caught first."""
    assert message_of(ask("bas\x00com", "library")) == UNAVAILABLE


@pytest.mark.parametrize(
    ("from_place", "error"), [("database down", None), ("bascom", RuntimeError("secret"))]
)
def test_unexpected_failures_are_hidden(from_place: str, error: Exception | None) -> None:
    """The service never raises, and internal details stay in the log."""
    assert message_of(ask(from_place, "library", error=error)) == UNEXPECTED


def test_missing_network_is_reported_before_paying_for_the_llm() -> None:
    """RouteService is None when the graph failed to load."""
    llm = FakeLlm(None)
    assert message_of(AskService(llm, FakeResolver(), None).ask("bascom to library")) == NOT_LOADED
    assert llm.texts == []
