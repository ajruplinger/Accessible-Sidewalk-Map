"""The Ask models use `from_` in Python and "from" in JSON."""

import pytest

from app.api.schemas import AskClarifyResponse, AskRequest, PlaceResponse

PLACE = PlaceResponse(id=1, name="Bascom Hall", lat=43.07, lon=-89.4)


@pytest.mark.parametrize("name", ["from_", "from"])
def test_clarify_keeps_the_start_whichever_name_is_used(name: str) -> None:
    """Passing `from_` used to be silently ignored, which sent `"from": null` to the browser."""
    fields = {"type": "clarify", "question": "Which?", "options": [], "questions": []}
    response = AskClarifyResponse(**fields, to=None, profile="standard", **{name: PLACE})
    body = response.model_dump(by_alias=True)
    assert body["from"] == PLACE.model_dump()
    assert "from_" not in body


@pytest.mark.parametrize("text", ["", "x" * 501])
def test_request_leaves_length_checks_to_the_service(text: str) -> None:
    """The contract answers these with HTTP 200 and an error message, not a 400."""
    assert AskRequest(text=text).text == text
