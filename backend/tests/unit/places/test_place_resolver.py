"""PlaceResolver decision tests using a fake repository instead of a database."""

import pytest

from app.places.repository import Place
from app.places.resolver import Ambiguous, Found, NotFound, PlaceResolver
from app.routing.geo import LatLon


def _place(place_id: int) -> Place:
    """Build a place whose details don't matter to the resolver."""
    return Place(place_id, f"Place {place_id}", LatLon(43.07, -89.40))


class FakePlaces:
    """Returns prepared results and records which lookups the resolver made."""

    def __init__(
        self,
        exact: list[Place] | None = None,
        substring: list[Place] | None = None,
        similar: list[Place] | None = None,
    ) -> None:
        """Set the result of each kind of lookup; anything omitted finds nothing."""
        self._exact = exact or []
        self._substring = substring or []
        self._similar = similar or []
        self.calls: list[tuple[str, str]] = []

    def find_exact(self, text: str) -> list[Place]:
        """Stand in for the exact lookup."""
        self.calls.append(("exact", text))
        return self._exact

    def search(self, text: str, limit: int) -> list[Place]:
        """Stand in for the substring lookup."""
        self.calls.append(("substring", text))
        return self._substring[:limit]

    def fuzzy(self, text: str, limit: int) -> list[Place]:
        """Stand in for the similar-spelling lookup."""
        self.calls.append(("fuzzy", text))
        return self._similar[:limit]


def test_exact_match_stops_the_search() -> None:
    """Looser lookups don't run, so they can't make an exact match ambiguous."""
    places = FakePlaces(exact=[_place(1)], substring=[_place(1), _place(2)])
    assert PlaceResolver(places).resolve("The Union?") == Found(_place(1))
    assert places.calls == [("exact", "union")]


def test_substring_is_tried_before_fuzzy() -> None:
    """A substring match is used without falling through to similar spellings."""
    places = FakePlaces(substring=[_place(2)], similar=[_place(3)])
    assert PlaceResolver(places).resolve("union") == Found(_place(2))
    assert [kind for kind, _ in places.calls] == ["exact", "substring"]


def test_fuzzy_is_the_last_resort() -> None:
    """Similar spellings are used once the two stricter lookups find nothing."""
    places = FakePlaces(similar=[_place(3)])
    assert PlaceResolver(places).resolve("unoin") == Found(_place(3))
    assert [kind for kind, _ in places.calls] == ["exact", "substring", "fuzzy"]


@pytest.mark.parametrize("step", ["exact", "substring", "similar"])
def test_several_matches_are_ambiguous_and_capped_at_five(step: str) -> None:
    """Every step returns at most five options, in the repository's order."""
    seven = [_place(place_id) for place_id in range(1, 8)]
    places = FakePlaces(**{step: seven})
    assert PlaceResolver(places).resolve("hall") == Ambiguous(tuple(seven[:5]))


def test_no_match_keeps_the_users_wording() -> None:
    """The error message can quote what the user typed, not the normalized form."""
    assert PlaceResolver(FakePlaces()).resolve(" Hogwarts! ") == NotFound("Hogwarts!")


@pytest.mark.parametrize("text", ["", "   ", "?!"])
def test_text_without_words_is_not_searched(text: str) -> None:
    """Empty queries would match every place, so they never reach the repository."""
    places = FakePlaces(substring=[_place(1)])
    assert PlaceResolver(places).resolve(text) == NotFound(text.strip())
    assert places.calls == []
