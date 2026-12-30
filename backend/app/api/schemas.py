"""Pydantic models that document and validate the public JSON API contract."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Liveness response for the server and deployment checks."""

    status: Literal["UP"]


class PlaceResponse(BaseModel):
    """A named place with its geographic position."""

    id: int
    name: str
    lat: float
    lon: float


class RouteProperties(BaseModel):
    """Summary fields attached to a route GeoJSON feature."""

    profile: Literal["standard", "wheelchair"]
    distance_m: float
    est_minutes: float
    warnings: list[str]
    node_count: int


class LineStringGeometry(BaseModel):
    """GeoJSON line coordinates in longitude, latitude order."""

    type: Literal["LineString"]
    coordinates: list[tuple[float, float]]


class RouteFeature(BaseModel):
    """GeoJSON feature returned by route endpoints."""

    type: Literal["Feature"]
    geometry: LineStringGeometry
    properties: RouteProperties


class NetworkProperties(BaseModel):
    """Accessibility data shown for one network edge."""

    id: int
    status: Literal["ok", "caution", "blocked"]
    highway: str | None = None
    footway: str | None = None
    surface: str | None = None
    notes: list[str] = Field(default_factory=list)


class NetworkFeature(BaseModel):
    """GeoJSON feature for one sidewalk or crossing."""

    type: Literal["Feature"]
    geometry: LineStringGeometry
    properties: NetworkProperties


class FeatureCollection(BaseModel):
    """GeoJSON collection returned by the network endpoint."""

    type: Literal["FeatureCollection"]
    features: list[NetworkFeature]


class AskRequest(BaseModel):
    """Natural language request for a walking route.

    There are no length limits here on purpose. Breaking one would be a 400, but the contract
    answers blank or too-long text with a normal `{"type": "error"}`, which AskService produces.
    """

    text: str = Field(description="1 to 500 characters, such as 'wheelchair route from A to B'")


class AskRouteResponse(BaseModel):
    """Resolved route response for an Ask request."""

    # `from` is a reserved word in Python, so the field is `from_` in code and "from" in JSON.
    # Without populate_by_name, Pydantic would only accept the JSON name when building one. The two
    # aliases mean the same as alias="from", but mypy would then insist on the JSON name too.
    model_config = ConfigDict(populate_by_name=True)

    type: Literal["route"]
    from_: PlaceResponse = Field(validation_alias="from", serialization_alias="from")
    to: PlaceResponse
    profile: Literal["standard", "wheelchair"]
    route: RouteFeature


class AskQuestion(BaseModel):
    """One place choice needed to resolve a natural language route request."""

    field: Literal["from", "to"]
    question: str
    options: list[PlaceResponse]


class AskClarifyResponse(BaseModel):
    """Clarification response when a place name matches multiple places."""

    model_config = ConfigDict(populate_by_name=True)  # see AskRouteResponse

    type: Literal["clarify"]
    question: str
    options: list[PlaceResponse]
    questions: list[AskQuestion]
    from_: PlaceResponse | None = Field(
        default=None, validation_alias="from", serialization_alias="from"
    )
    to: PlaceResponse | None
    profile: Literal["standard", "wheelchair"]


class AskErrorResponse(BaseModel):
    """Human-readable Ask failure response."""

    type: Literal["error"]
    message: str


class ErrorResponse(BaseModel):
    """Consistent error body for ordinary API endpoints."""

    error: str
