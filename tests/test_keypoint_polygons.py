from __future__ import annotations

import json

import pytest

from ai_mod_painter.core.keypoint_polygons import (
    POLYGON_COLORS,
    KeypointPolygon,
    dump_polygons,
    load_polygons,
    new_polygon,
    polygon_names,
)

WING = KeypointPolygon(("A", "B", "C"), "#FF102030", "#4D405060")
TAIL = KeypointPolygon((), "#80FFFFFF", "#00000000")


@pytest.mark.parametrize("polygons", [(), (WING,), (WING, TAIL)])
def test_polygons_come_back_as_saved(polygons):
    assert load_polygons(dump_polygons(polygons)) == polygons


@pytest.mark.parametrize("text", ["", "no json", "5", "{}", "null"])
def test_an_odd_text_gives_no_polygons(text):
    assert load_polygons(text) == ()


def test_a_bad_entry_is_left_out_and_a_repeated_name_kept_once():
    good = {"points": ["A", "B", "A"], "line": "#ff102030", "fill": "#4D405060"}
    bad = [
        3,
        {},
        {**good, "points": "AB"},
        {**good, "points": ["A", 1]},
        {**good, "line": "red"},
        {**good, "fill": "#102030"},
        {**good, "fill": None},
    ]
    loaded = load_polygons(json.dumps([*bad, good]))
    assert loaded == (KeypointPolygon(("A", "B"), "#ff102030", "#4D405060"),)


def test_new_polygons_take_the_first_free_color_and_start_again():
    polygons = []
    for color in POLYGON_COLORS:
        polygons.append(new_polygon(polygons))
        assert polygons[-1] == KeypointPolygon((), f"#FF{color}", f"#4D{color}")
    assert new_polygon(polygons).line == f"#FF{POLYGON_COLORS[0]}"
    del polygons[2]
    assert new_polygon(polygons).line == f"#FF{POLYGON_COLORS[2]}"


def test_the_names_of_all_polygons():
    other = KeypointPolygon(("C", "D"), "#FF000000", "#FF000000")
    assert polygon_names([WING, other]) == {"A", "B", "C", "D"}
