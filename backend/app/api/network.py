"""GET /api/network: the accessibility overlay for the part of the map in view."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.geojson import network_collection
from app.api.schemas import ErrorResponse, FeatureCollection
from app.network.repository import NetworkRepository
from app.routing.edge_cost import Profile
from app.routing.graph import Graph

MAX_SIDE_DEGREES = 0.2
# Subtracting coordinates leaves tiny errors: -89.3 - -89.5 is 0.20000000000000284.
ROUNDING_SLACK = 1e-9
# A safety net, not a page size. The whole study area has about 30,000 edges, and a lower limit
# would silently leave streets off the map.
MAX_EDGES = 50_000

router = APIRouter(prefix="/api", tags=["network"])


@router.get(
    "/network",
    responses={
        400: {"model": ErrorResponse, "description": "Bad bbox"},
        503: {"model": ErrorResponse, "description": "The walking network isn't loaded"},
    },
)
def get_network(
    request: Request,
    bbox: Annotated[str, Query(description="minLon,minLat,maxLon,maxLat")],
    profile: Profile = Profile.STANDARD,
) -> FeatureCollection:
    """Return each edge in the box, marked ok, caution or blocked for the profile."""
    graph: Graph | None = getattr(request.app.state, "graph", None)
    if graph is None:
        raise HTTPException(503, "The walking network isn't loaded. Please try again later.")
    try:
        min_lon, min_lat, max_lon, max_lat = parse_bbox(bbox)
    except ValueError as exc:
        raise HTTPException(400, f"bbox: {exc}") from exc

    repository = NetworkRepository(request.app.state.pool)
    edges = repository.edges_in_bbox(min_lon, min_lat, max_lon, max_lat, MAX_EDGES)
    return network_collection(edges, graph, profile)


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    """Parse `minLon,minLat,maxLon,maxLat`, raising a readable ValueError if it's unusable.

    Longitude comes first here, unlike `from=` and `to=`, because that's the usual bbox order.
    """
    try:
        min_lon, min_lat, max_lon, max_lat = (float(part) for part in text.split(","))
    except ValueError as exc:
        raise ValueError("must be written as 'minLon,minLat,maxLon,maxLat'") from exc
    # These chained checks are also False for NaN, which float() accepts.
    if not (-180 <= min_lon < max_lon <= 180 and -90 <= min_lat < max_lat <= 90):
        raise ValueError("minimums must be below maximums, within valid longitudes and latitudes")
    if max(max_lon - min_lon, max_lat - min_lat) > MAX_SIDE_DEGREES + ROUNDING_SLACK:
        raise ValueError(f"each side must be at most {MAX_SIDE_DEGREES} degrees")
    return min_lon, min_lat, max_lon, max_lat
