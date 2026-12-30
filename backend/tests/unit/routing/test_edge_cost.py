"""Accessibility rule tests: one per row of the PLAN.md §6.3 table, plus their interactions."""

from dataclasses import replace
from itertools import product

import pytest

from app.routing.edge_cost import (
    PASSABLE_KERBS,
    ROAD_HIGHWAYS,
    UNPAVED_SURFACES,
    Assessment,
    Profile,
    assess,
    cost,
    parse_incline_percent,
)
from app.routing.geo import LatLon
from app.routing.graph import CrossingCurbs, Edge, Node

STANDARD = Profile.STANDARD
WHEELCHAIR = Profile.WHEELCHAIR


def make_edge(
    *,
    highway: str | None = "footway",
    footway: str | None = None,
    surface: str | None = None,
    incline: str | None = None,
    wheelchair: str | None = None,
    crossing: str | None = None,
) -> Edge:
    """Build a 100 m edge carrying only the tags a test cares about."""
    return Edge(1, None, 1, 2, (), 100.0, highway, footway, surface, incline, wheelchair, crossing)


def assess_edge(
    edge: Edge, profile: Profile, from_kerb: str | None = None, to_kerb: str | None = None
) -> Assessment:
    """Assess an edge between two nodes with the given curb tags."""
    from_node = Node(1, LatLon(43.0, -89.0), kerb=from_kerb)
    to_node = Node(2, LatLon(43.0, -89.1), kerb=to_kerb)
    return assess(edge, from_node, to_node, profile)


def assert_free(result: Assessment) -> None:
    """Check that no rule had any effect."""
    assert result == Assessment(blocked=False, factor=1.0, warnings=(), block_reasons=())
    assert result.status == "ok"


def assert_blocked(result: Assessment, reason: str) -> None:
    """Check that exactly one rule blocked the edge."""
    assert result.blocked
    assert result.block_reasons == (reason,)
    assert result.status == "blocked"


def assert_caution(result: Assessment, factor: float, *warnings: str) -> None:
    """Check that the edge is usable at a penalty."""
    assert not result.blocked
    assert result.factor == pytest.approx(factor)
    assert result.warnings == warnings
    assert result.status == "caution"


# --- One test per table row ---


def test_steps() -> None:
    """Stairs block wheelchairs only."""
    edge = make_edge(highway="steps")
    assert_free(assess_edge(edge, STANDARD))
    assert_blocked(assess_edge(edge, WHEELCHAIR), "stairs")


def test_wheelchair_no() -> None:
    """An explicit wheelchair=no tag blocks wheelchairs only."""
    edge = make_edge(wheelchair="no")
    assert_free(assess_edge(edge, STANDARD))
    assert_blocked(assess_edge(edge, WHEELCHAIR), "a path marked not wheelchair accessible")


@pytest.mark.parametrize(
    "from_kerb,to_kerb", [("raised", None), (None, "raised"), ("raised", "lowered")]
)
def test_crossing_with_a_raised_curb(from_kerb: str | None, to_kerb: str | None) -> None:
    """One raised curb blocks the crossing, whichever end it's on and whatever the other is."""
    edge = make_edge(footway="crossing")
    assert_free(assess_edge(edge, STANDARD, from_kerb, to_kerb))
    assert_blocked(assess_edge(edge, WHEELCHAIR, from_kerb, to_kerb), "a raised curb with no ramp")


def test_crossing_with_no_curb_tags() -> None:
    """Missing curb data is penalized, not assumed safe."""
    edge = make_edge(crossing="marked")
    assert_free(assess_edge(edge, STANDARD))
    assert_caution(assess_edge(edge, WHEELCHAIR), 1.5, "curb ramp unknown")


@pytest.mark.parametrize("kerb", sorted(PASSABLE_KERBS))
def test_crossing_with_passable_curbs(kerb: str) -> None:
    """Passable curbs at both ends clear the crossing completely."""
    edge = make_edge(footway="crossing")
    assert_free(assess_edge(edge, STANDARD, kerb, "lowered"))
    assert_free(assess_edge(edge, WHEELCHAIR, kerb, "lowered"))


@pytest.mark.parametrize("unknown", [None, "yes"])
@pytest.mark.parametrize("passable", sorted(PASSABLE_KERBS))
def test_crossing_with_one_unknown_curb(passable: str, unknown: str | None) -> None:
    """One unknown side warns without a penalty, whichever end it is on."""
    edge = make_edge(footway="crossing")
    assert_free(assess_edge(edge, STANDARD, passable, unknown))
    assert_caution(assess_edge(edge, WHEELCHAIR, passable, unknown), 1.0, "curb ramp unknown")
    assert_caution(assess_edge(edge, WHEELCHAIR, unknown, passable), 1.0, "curb ramp unknown")


def test_unjudged_crossing_with_an_island_is_never_fully_known() -> None:
    """Two ends can't account for an island's curbs, on either of the two places for the tag."""
    edge = make_edge(footway="crossing")
    tagged = replace(edge, crossing_island=True)
    assert_caution(assess_edge(tagged, WHEELCHAIR, "lowered", "flush"), 1.0, "curb ramp unknown")
    a = Node(1, LatLon(43.0, -89.0), kerb="lowered")
    b = Node(2, LatLon(43.0, -89.1), kerb="lowered", crossing_island=True)
    assert_caution(assess(edge, a, b, WHEELCHAIR), 1.0, "curb ramp unknown")
    assert_caution(assess(edge, b, a, WHEELCHAIR), 1.0, "curb ramp unknown")
    assert_caution(assess_edge(tagged, WHEELCHAIR), 1.5, "curb ramp unknown")  # no curb known


@pytest.mark.parametrize("surface", sorted(UNPAVED_SURFACES))
def test_unpaved_surface(surface: str) -> None:
    """Loose surfaces are mildly discouraged for walkers and heavily for wheelchairs."""
    edge = make_edge(surface=surface)
    assert_caution(assess_edge(edge, STANDARD), 1.2)
    assert_caution(assess_edge(edge, WHEELCHAIR), 3.0, "unpaved surface")


@pytest.mark.parametrize("incline", ["8.1%", "-10 %", "5°"])
def test_incline_over_8_percent(incline: str) -> None:
    """Too steep blocks wheelchairs, uphill or downhill, in either unit."""
    edge = make_edge(incline=incline)
    assert_free(assess_edge(edge, STANDARD))
    assert_blocked(assess_edge(edge, WHEELCHAIR), "an incline steeper than 8%")


@pytest.mark.parametrize("incline", ["5%", "-6.5%", "8%", "3°"])
def test_incline_from_5_to_8_percent(incline: str) -> None:
    """Both ends of the 5-8% range are included."""
    edge = make_edge(incline=incline)
    assert_free(assess_edge(edge, STANDARD))
    assert_caution(assess_edge(edge, WHEELCHAIR), 2.0, "steep incline (5–8%)")


@pytest.mark.parametrize("highway", sorted(ROAD_HIGHWAYS))
def test_road_with_no_sidewalk(highway: str) -> None:
    """Walking along a road is allowed but discouraged."""
    edge = make_edge(highway=highway)
    assert_caution(assess_edge(edge, STANDARD), 1.1)
    assert_caution(assess_edge(edge, WHEELCHAIR), 1.3, "no sidewalk mapped (walks along a road)")


# --- Verdicts on the whole crossing (see test_crossings.py for how they are reached) ---


def test_whole_crossing_verdict_replaces_the_pieces_own_ends() -> None:
    """A piece ending mid-road is judged by its crossing, not by the node without a curb."""
    piece = make_edge(footway="crossing")
    clear = replace(piece, crossing_curbs=CrossingCurbs.ALL_PASSABLE)
    partly = replace(piece, crossing_curbs=CrossingCurbs.SOME_PASSABLE)
    unknown = replace(piece, crossing_curbs=CrossingCurbs.NONE_PASSABLE)
    assert_free(assess_edge(clear, WHEELCHAIR, "lowered", None))
    assert_caution(assess_edge(partly, WHEELCHAIR), 1.0, "curb ramp unknown")
    assert_caution(assess_edge(unknown, WHEELCHAIR), 1.5, "curb ramp unknown")


@pytest.mark.parametrize("curbs", [None, *CrossingCurbs])
def test_raised_curb_blocks_whatever_the_verdict_says(curbs: CrossingCurbs | None) -> None:
    """Even a wrong whole-crossing verdict can't unblock a piece that touches a raised curb."""
    edge = replace(make_edge(footway="crossing"), crossing_curbs=curbs)
    assert_blocked(assess_edge(edge, WHEELCHAIR, "raised", "lowered"), "a raised curb with no ramp")
    assert_blocked(assess_edge(edge, WHEELCHAIR, None, "raised"), "a raised curb with no ramp")


# --- Cases near the edges of the rules ---


@pytest.mark.parametrize("profile", list(Profile))
def test_plain_paved_sidewalk_is_free(profile: Profile) -> None:
    """An ordinary sidewalk costs exactly its length."""
    assert_free(assess_edge(make_edge(footway="sidewalk", surface="concrete"), profile))


def test_curbs_are_ignored_away_from_crossings() -> None:
    """Walking past a raised curb is fine if the path doesn't go over it."""
    assert_free(assess_edge(make_edge(footway="sidewalk"), WHEELCHAIR, "raised", "raised"))


def test_unrecognized_curb_value_counts_as_unknown() -> None:
    """kerb=yes says a curb exists but not whether it can be crossed."""
    result = assess_edge(make_edge(footway="crossing"), WHEELCHAIR, "yes", None)
    assert_caution(result, 1.5, "curb ramp unknown")


@pytest.mark.parametrize("incline", [None, "4.9%", "up", "down", "yes"])
def test_gentle_or_unmeasured_incline_is_free(incline: str | None) -> None:
    """Slopes below 5%, and tags that give no measurement, have no effect."""
    assert_free(assess_edge(make_edge(incline=incline), WHEELCHAIR))


@pytest.mark.parametrize(
    "text,expected",
    [
        ("6%", 6.0),
        ("-10 %", 10.0),
        ("+7.5%", 7.5),
        (" 6 ", 6.0),
        ("0%", 0.0),
        ("5°", 8.749),
        ("-45°", 100.0),
    ],
)
def test_parse_incline_percent(text: str, expected: float) -> None:
    """Percentages are used as given and degrees are converted with tan."""
    assert parse_incline_percent(text) == pytest.approx(expected, abs=0.001)


@pytest.mark.parametrize("text", [None, "", "up", "down", "yes", "steep", "1:12", "5-8%", "90°"])
def test_parse_incline_ignores_values_it_cannot_read(text: str | None) -> None:
    """In particular 1:12 must not be misread as 1%."""
    assert parse_incline_percent(text) is None


# --- How rules combine ---


def test_factors_multiply() -> None:
    """Independent difficulties compound, and each one is explained."""
    edge = make_edge(highway="service", crossing="unmarked", surface="gravel", incline="6%")
    assert_caution(assess_edge(edge, STANDARD), 1.2 * 1.1)
    assert_caution(
        assess_edge(edge, WHEELCHAIR),
        1.5 * 3.0 * 2.0 * 1.3,
        "curb ramp unknown",
        "unpaved surface",
        "steep incline (5–8%)",
        "no sidewalk mapped (walks along a road)",
    )


def test_every_block_reason_is_reported() -> None:
    """An edge can be blocked for several reasons at once."""
    edge = make_edge(highway="steps", footway="crossing", wheelchair="no", incline="30%")
    assert assess_edge(edge, WHEELCHAIR, "raised").block_reasons == (
        "stairs",
        "a path marked not wheelchair accessible",
        "a raised curb with no ramp",
        "an incline steeper than 8%",
    )


def test_every_factor_is_at_least_one() -> None:
    """The A* invariant holds for every combination of tags the rules look at."""
    edges = [
        make_edge(
            highway=highway,
            footway=footway,
            surface=surface,
            incline=incline,
            wheelchair=wheelchair,
        )
        for highway, footway, surface, incline, wheelchair in product(
            [None, "footway", "steps", *ROAD_HIGHWAYS],
            [None, "crossing"],
            [None, "asphalt", *UNPAVED_SURFACES],
            [None, "up", "0%", "6%", "20%"],
            [None, "yes", "no"],
        )
    ]
    for edge, kerb, profile in product(edges, [None, "raised", "lowered"], Profile):
        assert assess_edge(edge, profile, kerb).factor >= 1.0
    for curbs, kerb, profile in product(CrossingCurbs, [None, "raised", "lowered"], Profile):
        crossing = replace(make_edge(footway="crossing"), crossing_curbs=curbs)
        assert assess_edge(crossing, profile, kerb).factor >= 1.0


def test_cost_is_weighted_length_or_none() -> None:
    """Cost applies the factor to the length, and a blocked edge has no cost at all."""
    node = Node(1, LatLon(43.0, -89.0))
    assert cost(make_edge(surface="gravel"), node, node, WHEELCHAIR) == pytest.approx(300.0)
    assert cost(make_edge(surface="gravel"), node, node, STANDARD) == pytest.approx(120.0)
    assert cost(make_edge(highway="steps"), node, node, WHEELCHAIR) is None


def test_profile_values_match_the_api() -> None:
    """The API's query strings convert directly to profiles."""
    assert Profile("standard") is STANDARD
    assert Profile("wheelchair") is WHEELCHAIR
    assert (STANDARD.speed_mps, WHEELCHAIR.speed_mps) == (1.3, 1.0)
