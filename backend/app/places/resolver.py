"""Turn the text a user typed for a place into one place, a choice of places, or no match."""

import string
from dataclasses import dataclass

from app.places.repository import Place, PlaceRepository

MAX_OPTIONS = 5


@dataclass(frozen=True)
class Found:
    """The text matched exactly one place."""

    place: Place


@dataclass(frozen=True)
class Ambiguous:
    """The text matched several places, so the user has to choose from these options."""

    options: tuple[Place, ...]


@dataclass(frozen=True)
class NotFound:
    """Nothing matched. `text` is the user's own wording, ready to quote in a message."""

    text: str


Resolution = Found | Ambiguous | NotFound


class PlaceResolver:
    """Resolves place names by trying strict matching first, then looser matching."""

    def __init__(self, places: PlaceRepository) -> None:
        """Use the given repository for every lookup."""
        self._places = places

    def resolve(self, text: str) -> Resolution:
        """Find the place meant by `text`, trying exact, then substring, then fuzzy matching.

        It stops at the first step that finds anything, so a precise match is never diluted by
        looser ones. It never guesses: several matches always come back as Ambiguous.
        """
        query = normalize(text)
        if not query:
            # An empty substring is inside every name, so don't search for it.
            return NotFound(text.strip())

        # `or` returns the first non-empty list and doesn't run the queries after it.
        matches = (
            self._places.find_exact(query)
            or self._places.search(query, MAX_OPTIONS)
            or self._places.fuzzy(query, MAX_OPTIONS)
        )
        if not matches:
            return NotFound(text.strip())
        if len(matches) == 1:
            return Found(matches[0])
        return Ambiguous(tuple(matches[:MAX_OPTIONS]))


def normalize(text: str) -> str:
    """Reduce differences that don't change which place is meant.

    Lowercases, collapses runs of whitespace, strips trailing punctuation and drops a leading
    "the ", so "  The  Union? " becomes "union".
    """
    collapsed = " ".join(text.lower().split())
    return collapsed.rstrip(string.punctuation + " ").removeprefix("the ")
