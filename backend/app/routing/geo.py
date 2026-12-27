"""Validated latitude and longitude coordinates used by routing and repositories."""

import math
from dataclasses import dataclass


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
        """Parse a comma-separated `lat,lon` string."""
        try:
            lat_text, lon_text = text.split(",")
            return cls(float(lat_text.strip()), float(lon_text.strip()))
        except (ValueError, TypeError) as exc:
            raise ValueError("coordinate must be written as 'lat,lon'") from exc
