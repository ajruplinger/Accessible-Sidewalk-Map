"""The accessibility rules: what an edge costs for a given kind of traveler, and why.

Each rule either blocks an edge or multiplies its length by a factor, so a 100 m gravel path at
x3.0 competes with 300 m of pavement. The same assessment drives routing, the warnings shown with
a route, and the colors on the network map.
"""

import math
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from app.routing.graph import CrossingCurbs, Edge, Node

# Every factor must be >= 1.0. A* estimates the remaining cost from straight-line distance, and a
# factor below 1 would let a path cost less than that estimate, which breaks A*'s guarantee of
# finding the cheapest route.
STANDARD_UNPAVED_FACTOR = 1.2
STANDARD_ROAD_FACTOR = 1.1
WHEELCHAIR_UNKNOWN_CURB_FACTOR = 1.5
WHEELCHAIR_UNPAVED_FACTOR = 3.0
WHEELCHAIR_STEEP_FACTOR = 2.0
WHEELCHAIR_ROAD_FACTOR = 1.3

STEEP_INCLINE_PERCENT = 5.0
MAX_INCLINE_PERCENT = 8.0

PASSABLE_KERBS = frozenset({"lowered", "flush", "no", "rolled"})
UNPAVED_SURFACES = frozenset(
    {
        "gravel",
        "dirt",
        "grass",
        "sand",
        "unpaved",
        "fine_gravel",
        "ground",
        "earth",
        "mud",
        "pebblestone",
        "woodchips",
    }
)
ROAD_HIGHWAYS = frozenset(
    {
        "residential",
        "service",
        "unclassified",
        "tertiary",
        "secondary",
        "primary",
        "living_street",
    }
)

# A signed number, then an optional percent or degree sign: "6%", "-10 %", "5°", "6".
_INCLINE_PATTERN = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*([%°]?)")


class Profile(StrEnum):
    """Who is traveling. The string values match the API's `profile` parameter."""

    STANDARD = "standard"
    WHEELCHAIR = "wheelchair"

    @property
    def speed_mps(self) -> float:
        """Assumed travel speed in meters per second."""
        return 1.0 if self is Profile.WHEELCHAIR else 1.3


@dataclass(frozen=True)
class Assessment:
    """The verdict on one edge for one profile.

    `factor` always reflects the non-blocking rules, even on a blocked edge, so check `blocked`
    before using it as a cost.
    """

    blocked: bool
    factor: float
    warnings: tuple[str, ...]
    block_reasons: tuple[str, ...]

    @property
    def status(self) -> Literal["ok", "caution", "blocked"]:
        """Summarize the verdict for the network map."""
        if self.blocked:
            return "blocked"
        if self.factor > 1 or self.warnings:
            return "caution"
        return "ok"


def assess(edge: Edge, from_node: Node, to_node: Node, profile: Profile) -> Assessment:
    """Apply every accessibility rule to an edge. Swapping the two nodes changes nothing."""
    if profile is Profile.WHEELCHAIR:
        return _assess_wheelchair(edge, from_node, to_node)
    return _assess_standard(edge)


def cost(edge: Edge, from_node: Node, to_node: Node, profile: Profile) -> float | None:
    """Return the edge's length weighted by its factor, or None if the edge is blocked."""
    assessment = assess(edge, from_node, to_node, profile)
    if assessment.blocked:
        return None
    return edge.length_m * assessment.factor


def parse_incline_percent(text: str | None) -> float | None:
    """Return how steep an OSM incline tag is as a positive percentage, or None if unusable.

    Uphill and downhill are equally hard to manage in a wheelchair, so the sign is dropped. A
    number without a unit is read as a percentage. Values that aren't a single number (`up`,
    `yes`, `1:12`) are ignored rather than guessed at.
    """
    match = _INCLINE_PATTERN.fullmatch((text or "").strip())
    if match is None:
        return None
    value = abs(float(match.group(1)))
    if match.group(2) == "°":
        # A slope's percentage is rise over run, which is the tangent of its angle. No real path
        # is vertical, so 90° or more is a tagging mistake.
        return math.tan(math.radians(value)) * 100 if value < 90 else None
    return value


def _curbs_of_lone_piece(edge: Edge, from_node: Node, to_node: Node) -> CrossingCurbs:
    """Judge a crossing edge by its own two ends, for edges `mark_crossings` hasn't seen.

    This is right when the edge is the whole crossing and too cautious when it is only a piece.
    Two ends can't show all four curbs of a crossing with an island, so that is never fully known.
    """
    has_island = edge.crossing_island or from_node.crossing_island or to_node.crossing_island
    # Untagged, or tagged with a value we don't recognize: either way, we don't know.
    passable_count = sum(node.kerb in PASSABLE_KERBS for node in (from_node, to_node))
    if passable_count == 2 and not has_island:
        return CrossingCurbs.ALL_PASSABLE
    return CrossingCurbs.SOME_PASSABLE if passable_count else CrossingCurbs.NONE_PASSABLE


def _assess_standard(edge: Edge) -> Assessment:
    """Nudge walkers toward paved, separated paths. Nothing is blocked for this profile."""
    factor = 1.0
    if edge.surface in UNPAVED_SURFACES:
        factor *= STANDARD_UNPAVED_FACTOR
    if edge.highway in ROAD_HIGHWAYS:
        factor *= STANDARD_ROAD_FACTOR
    return Assessment(blocked=False, factor=factor, warnings=(), block_reasons=())


def _assess_wheelchair(edge: Edge, from_node: Node, to_node: Node) -> Assessment:
    """Block what a wheelchair can't pass, and penalize and explain what is only difficult."""
    factor = 1.0
    warnings: list[str] = []
    block_reasons: list[str] = []

    if edge.is_steps:
        block_reasons.append("stairs")
    if edge.wheelchair == "no":
        block_reasons.append("a path marked not wheelchair accessible")

    # Curbs only matter where the path actually crosses a road, not where it passes beside one.
    if edge.is_crossing:
        curbs = edge.crossing_curbs or _curbs_of_lone_piece(edge, from_node, to_node)
        # A raised curb blocks the pieces that touch it, whatever the whole crossing looks like,
        # so no route can pass over it.
        if "raised" in (from_node.kerb, to_node.kerb):
            block_reasons.append("a raised curb with no ramp")
        elif curbs is not CrossingCurbs.ALL_PASSABLE:
            warnings.append("curb ramp unknown")
            # One known passable curb suggests the crossing was built with ramps, so a partly
            # known crossing is only a warning. Knowing nothing about any curb also costs extra.
            if curbs is CrossingCurbs.NONE_PASSABLE:
                factor *= WHEELCHAIR_UNKNOWN_CURB_FACTOR

    if edge.surface in UNPAVED_SURFACES:
        factor *= WHEELCHAIR_UNPAVED_FACTOR
        warnings.append("unpaved surface")

    incline = parse_incline_percent(edge.incline)
    if incline is not None:
        if incline > MAX_INCLINE_PERCENT:
            block_reasons.append("an incline steeper than 8%")
        elif incline >= STEEP_INCLINE_PERCENT:
            factor *= WHEELCHAIR_STEEP_FACTOR
            warnings.append("steep incline (5–8%)")

    if edge.highway in ROAD_HIGHWAYS:
        factor *= WHEELCHAIR_ROAD_FACTOR
        warnings.append("no sidewalk mapped (walks along a road)")

    return Assessment(
        blocked=bool(block_reasons),
        factor=factor,
        warnings=tuple(warnings),
        block_reasons=tuple(block_reasons),
    )
