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
