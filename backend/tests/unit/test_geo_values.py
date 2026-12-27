"""Value type validation and orientation tests for geographic coordinates."""

import pytest

from app.routing.geo import LatLon
from app.routing.graph import Arc, Edge


def test_lat_lon_parses_latitude_before_longitude() -> None:
    """The API coordinate convention is latitude first."""
    assert LatLon.parse("43.07, -89.40") == LatLon(43.07, -89.40)


@pytest.mark.parametrize("lat,lon", [(90.1, 0), (0, -180.1), (float("nan"), 0)])
def test_lat_lon_rejects_invalid_values(lat: float, lon: float) -> None:
    """Invalid and non-finite values never enter the graph."""
    with pytest.raises(ValueError):
        LatLon(lat, lon)


def test_arc_coordinates_follow_travel_direction() -> None:
    """A reverse traversal reverses the edge's stored source-to-target shape."""
    first = LatLon(43.0, -89.0)
    last = LatLon(43.1, -89.1)
    edge = Edge(1, None, 1, 2, (first, last), 10.0)
    assert Arc(edge, 2, 1).coords() == (last, first)


def test_edge_step_property_can_be_derived_from_highway_tag() -> None:
    """The dataclass keeps the planned source tag available for routing rules."""
    edge = Edge(1, None, 1, 2, (), 10.0, highway="steps")
    assert edge.highway == "steps"
