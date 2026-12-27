"""Immutable value types shared by routing algorithms and graph loading."""

from dataclasses import dataclass

from app.routing.geo import LatLon


@dataclass(frozen=True)
class Node:
    """A graph vertex and the accessibility tags attached to its OSM point."""

    id: int
    pos: LatLon
    kerb: str | None = None
    tactile_paving: bool | None = None
    barrier: str | None = None


@dataclass(frozen=True)
class Edge:
    """A directed-shape street segment that connects two graph vertices."""

    id: int
    osm_way_id: int | None
    source: int
    target: int
    coords: tuple[LatLon, ...]
    length_m: float
    highway: str | None = None
    footway: str | None = None
    surface: str | None = None
    incline: str | None = None
    wheelchair: str | None = None
    crossing: str | None = None
    lit: bool | None = None


@dataclass(frozen=True)
class Arc:
    """An edge viewed in a particular direction during graph traversal."""

    edge: Edge
    from_id: int
    to_id: int

    def coords(self) -> tuple[LatLon, ...]:
        """Return the edge shape ordered from this arc's start to its end."""
        if self.from_id == self.edge.source and self.to_id == self.edge.target:
            return self.edge.coords
        return tuple(reversed(self.edge.coords))
