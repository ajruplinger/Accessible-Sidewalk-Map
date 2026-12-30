"""Turning Overpass JSON into place rows and attaching nicknames, without a database."""

import json

import pytest

from pipeline import import_places
from pipeline.common import OverpassJson, PipelineError
from pipeline.import_places import PlaceRow, apply_aliases, build_place_rows, replace_places

SAMPLE: OverpassJson = {
    "elements": [
        {
            "type": "way",
            "id": 1,
            "center": {"lat": 43.0766, "lon": -89.4013},
            "tags": {"building": "university", "name": "Helen C. White Hall"},
        },
        {
            "type": "relation",
            "id": 2,
            "center": {"lat": 43.0747, "lon": -89.3841},
            "tags": {"building": "yes", "name": "Wisconsin State Capitol"},
        },
    ]
}


def test_ways_and_relations_become_places() -> None:
    assert build_place_rows(SAMPLE) == [
        PlaceRow(1, "Helen C. White Hall", lon=-89.4013, lat=43.0766),
        PlaceRow(2, "Wisconsin State Capitol", lon=-89.3841, lat=43.0747),
    ]


def test_stadium_without_a_building_tag_becomes_a_place_with_its_alias() -> None:
    camp_randall: OverpassJson = {
        "type": "way",
        "id": 1542809955,
        "center": {"lat": 43.0700456, "lon": -89.4126118},
        "tags": {"leisure": "stadium", "name": "Camp Randall Stadium"},
    }
    entries = json.loads(import_places.ALIASES_PATH.read_text(encoding="utf-8"))
    rows, unmatched = apply_aliases(build_place_rows({"elements": [camp_randall]}), entries)
    assert rows == [
        PlaceRow(
            1542809955,
            "Camp Randall Stadium",
            lon=-89.4126118,
            lat=43.0700456,
            aliases=("Camp Randall",),
        )
    ]
    assert "Camp Randall Stadium" not in unmatched


@pytest.mark.parametrize("element", ["way", "relation"])
@pytest.mark.parametrize("tag", ['["building"]', '["leisure"="stadium"]'])
def test_query_selects_named_buildings_and_stadiums(element: str, tag: str) -> None:
    query = import_places.QUERY_PATH.read_text(encoding="utf-8")
    assert f'{element}{tag}["name"](43.060,-89.430,43.085,-89.375);' in query


def test_aliases_are_applied_and_unmatched_entries_reported() -> None:
    rows, unmatched = apply_aliases(
        build_place_rows(SAMPLE),
        [
            {"name": "Helen C. White Hall", "aliases": ["College Library"]},
            {"name": "Hogwarts", "aliases": ["the castle"]},
        ],
    )
    assert [row.aliases for row in rows] == [("College Library",), ()]
    assert unmatched == ["Hogwarts"]


def test_alias_file_is_valid() -> None:
    entries = json.loads(import_places.ALIASES_PATH.read_text(encoding="utf-8"))
    names = [entry["name"] for entry in entries]
    assert len(names) == len(set(names)) == 12
    assert all(entry["aliases"] for entry in entries)
    # Both must keep this nickname so that "the union" asks which one is meant.
    assert [e["name"] for e in entries if "union" in e["aliases"]] == [
        "Memorial Union",
        "Union South",
    ]


def test_empty_download_never_reaches_the_database() -> None:
    with pytest.raises(PipelineError, match="keeping the existing data"):
        replace_places(None, [])  # type: ignore[arg-type]


def test_main_exits_with_a_readable_message(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object) -> OverpassJson:
        raise PipelineError("Overpass is down")

    monkeypatch.setattr(import_places, "load_overpass", fail)
    with pytest.raises(SystemExit, match="Overpass is down"):
        import_places.main([])
