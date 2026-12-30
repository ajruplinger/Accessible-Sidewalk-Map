"""Tests for the pure text helpers used by place search."""

import pytest

from app.places.repository import escape_like
from app.places.resolver import normalize


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Memorial Union", "memorial union"),
        ("  Bascom Hall\n", "bascom hall"),
        ("Memorial \t  Union", "memorial union"),
        ("the Union?!", "union"),
        ("Bascom Hall .", "bascom hall"),
        ("  The   Union. ", "union"),
        # Only trailing punctuation and a whole leading word "the" are dropped.
        ("Helen C. White Hall", "helen c. white hall"),
        ("Theater Hall", "theater hall"),
        ("On the Square", "on the square"),
        ("?!", ""),
        ("   ", ""),
    ],
)
def test_normalize(text: str, expected: str) -> None:
    """Normalization removes noise but keeps the words that identify a place."""
    assert normalize(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("union", "union"),
        ("100%", r"100\%"),
        ("a_b", r"a\_b"),
        ("a\\b", r"a\\b"),
        (r"\%", r"\\\%"),
    ],
)
def test_escape_like(text: str, expected: str) -> None:
    """LIKE wildcards and the escape character itself are all escaped once."""
    assert escape_like(text) == expected
