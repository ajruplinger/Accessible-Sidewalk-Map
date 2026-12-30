"""Coordinate parsing and great-circle distance tests."""

import math

import pytest

from app.routing.geo import EARTH_RADIUS_M, LatLon, haversine


@pytest.mark.parametrize("text", ["", "43.07", "43.07,-89.4,1", "north,west", "43.07;-89.4"])
def test_parse_rejects_malformed_text(text: str) -> None:
    """Anything other than two numbers explains the expected format."""
    with pytest.raises(ValueError, match="written as 'lat,lon'"):
        LatLon.parse(text)


@pytest.mark.parametrize(
    "text,message", [("95,0", "latitude"), ("0,181", "longitude"), ("nan,0", "latitude")]
)
def test_parse_names_the_out_of_range_value(text: str, message: str) -> None:
    """A well-formed but impossible coordinate says which half is wrong."""
    with pytest.raises(ValueError, match=message):
        LatLon.parse(text)


def test_haversine_of_a_point_with_itself_is_zero() -> None:
    """No movement means no distance."""
    point = LatLon(43.07, -89.4)
    assert haversine(point, point) == 0


def test_haversine_one_degree_of_latitude() -> None:
    """One degree along a meridian is 1/360 of the Earth's circumference."""
    expected = 2 * math.pi * EARTH_RADIUS_M / 360
    assert haversine(LatLon(43, -89), LatLon(44, -89)) == pytest.approx(expected)


def test_haversine_accounts_for_longitude_lines_converging() -> None:
    """A step east in Madison is shorter than the same step at the equator."""
    in_madison = haversine(LatLon(43.07, -89.400), LatLon(43.07, -89.399))
    at_equator = haversine(LatLon(0, -89.400), LatLon(0, -89.399))
    assert in_madison == pytest.approx(81.2, abs=0.1)
    assert at_equator == pytest.approx(111.2, abs=0.1)


def test_haversine_is_symmetric() -> None:
    """Distance does not depend on direction."""
    a, b = LatLon(43.07, -89.4), LatLon(43.08, -89.38)
    assert haversine(a, b) == haversine(b, a)


def test_haversine_handles_opposite_points_on_the_globe() -> None:
    """Antipodal points are half a circumference apart, with no math domain error."""
    assert haversine(LatLon(45, 0), LatLon(-45, 180)) == pytest.approx(math.pi * EARTH_RADIUS_M)
