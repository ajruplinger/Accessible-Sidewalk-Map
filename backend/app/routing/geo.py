"""Validated latitude and longitude coordinates, and the straight-line distance between them."""

import math
from dataclasses import dataclass

# Mean Earth radius. Treating the Earth as a sphere is within about 0.5% of the true distance.
EARTH_RADIUS_M = 6_371_008.8


@dataclass(frozen=True)
class LatLon:
    """A geographic coordinate in API order: latitude first, then longitude."""

    lat: float
    lon: float

    def __post_init__(self) -> None:
        """Reject non-finite and out-of-range coordinates at construction time."""
        if not math.isfinite(self.lat) or not -90 <= self.lat <= 90:
            raise ValueError("latitude must be finite and between -90 and 90")
        if not math.isfinite(self.lon) or not -180 <= self.lon <= 180:
            raise ValueError("longitude must be finite and between -180 and 180")

    @classmethod
    def parse(cls, text: str) -> "LatLon":
        """Parse a comma-separated `lat,lon` string, raising a readable ValueError if it's bad."""
        try:
            lat_text, lon_text = text.split(",")
            lat, lon = float(lat_text), float(lon_text)
        except ValueError as exc:
            raise ValueError("coordinate must be written as 'lat,lon'") from exc
        # Built outside the try block so an out-of-range value keeps its own, more specific message.
        return cls(lat, lon)


def haversine(a: LatLon, b: LatLon) -> float:
    """Return the great-circle distance in meters: the shortest path over a round Earth."""
    lat_a, lat_b = math.radians(a.lat), math.radians(b.lat)
    half_delta_lat = (lat_b - lat_a) / 2
    half_delta_lon = math.radians(b.lon - a.lon) / 2
    h = (
        math.sin(half_delta_lat) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(half_delta_lon) ** 2
    )
    # Rounding can push h just above 1 for opposite points on the globe, which asin rejects.
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, h)))
