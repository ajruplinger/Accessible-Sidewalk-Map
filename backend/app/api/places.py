"""GET /api/places: the search behind the start and end boxes."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.schemas import ErrorResponse, PlaceResponse
from app.places.repository import PlaceRepository

MAX_RESULTS = 10

router = APIRouter(prefix="/api", tags=["places"])


@router.get("/places", responses={400: {"model": ErrorResponse}})
def search_places(
    request: Request, q: Annotated[str, Query(min_length=2, max_length=100)]
) -> list[PlaceResponse]:
    """Find places containing the text, or ones spelled similarly if none do."""
    # PostgreSQL text can't hold a NUL character, so the query would fail with a server error.
    if "\x00" in q:
        raise HTTPException(400, "q contains an invalid character.")

    repository = PlaceRepository(request.app.state.pool)
    places = repository.search(q, MAX_RESULTS) or repository.fuzzy(q, MAX_RESULTS)
    return [
        PlaceResponse(id=place.id, name=place.name, lat=place.pos.lat, lon=place.pos.lon)
        for place in places
    ]
