"""GET /api/route: plan a route between two points or places."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.geojson import route_feature
from app.api.schemas import ErrorResponse, RouteFeature
from app.places.repository import PlaceRepository
from app.routing.edge_cost import Profile
from app.routing.geo import LatLon
from app.services.route_service import NoRouteError, OutsideAreaError, RouteService

router = APIRouter(prefix="/api", tags=["routes"])


# `from` is a reserved word in Python, so the parameters need other names. The aliases are what
# appears in the URL.
@router.get(
    "/route",
    responses={
        400: {"model": ErrorResponse, "description": "Bad input, or outside the mapped area"},
        404: {"model": ErrorResponse, "description": "Unknown place, or no route"},
        503: {"model": ErrorResponse, "description": "The walking network isn't loaded"},
    },
)
def get_route(
    request: Request,
    from_coords: Annotated[str | None, Query(alias="from", description="lat,lon")] = None,
    to_coords: Annotated[str | None, Query(alias="to", description="lat,lon")] = None,
    from_place: Annotated[int | None, Query(alias="fromPlace")] = None,
    to_place: Annotated[int | None, Query(alias="toPlace")] = None,
    profile: Profile = Profile.STANDARD,
) -> RouteFeature:
    """Plan a route. Each end is given as either coordinates or a place id."""
    service: RouteService | None = getattr(request.app.state, "route_service", None)
    if service is None:
        raise HTTPException(503, "The walking network isn't loaded. Please try again later.")

    places = PlaceRepository(request.app.state.pool)
    start = _resolve_end(places, "from", from_coords, from_place)
    goal = _resolve_end(places, "to", to_coords, to_place)
    try:
        return route_feature(service.route(start, goal, profile))
    except OutsideAreaError as exc:
        raise HTTPException(400, str(exc)) from exc
    except NoRouteError as exc:
        raise HTTPException(404, str(exc)) from exc


def _resolve_end(
    places: PlaceRepository, name: str, coords: str | None, place_id: int | None
) -> LatLon:
    """Turn one end of the request into a position. `name` is "from" or "to", for messages."""
    if coords is not None and place_id is None:
        try:
            return LatLon.parse(coords)
        except ValueError as exc:
            raise HTTPException(400, f"{name}: {exc}") from exc
    if place_id is not None and coords is None:
        place = places.find_by_id(place_id)
        if place is None:
            raise HTTPException(404, f"There is no place with id {place_id}.")
        return place.pos
    raise HTTPException(400, f"Give either {name} or {name}Place, not both or neither.")
