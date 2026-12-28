from __future__ import annotations

import json

import pytest

from ai_mod_painter.core.keypoint_polygons import (
    POLYGON_COLORS,
    KeypointPolygon,
    TicTac,
    dump_polygons,
    load_polygons,
    new_polygon,
    new_tic_tac,
    polygon_names,
)

WING = KeypointPolygon(("A", "B", "C"), "#FF102030", "#4D405060")
TAIL = KeypointPolygon((), "#80FFFFFF", "#00000000")
ENGINE = TicTac(("FRONT", "BACK"), "#FF102030", "#4D405060", "Motor č. 1")
NAMED = KeypointPolygon(("A",), "#FF102030", "#4D405060", "Křídlo")


@pytest.mark.parametrize(
    "polygons",
    [(), (WING,), (WING, TAIL, NAMED), (WING, ENGINE, TicTac((), "#FF000000", "#FF000000"), TAIL)],
)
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
        {**good, "title": 1},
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
    assert polygon_names([WING, other, ENGINE]) == {"A", "B", "C", "D"}


def test_a_tic_tac_has_at_most_two_spheres():
    good = {"spheres": ["A", "B", "A"], "line": "#FF102030", "fill": "#4D405060"}
    bad = [{**good, "spheres": ["A", "B", "C"]}, {**good, "spheres": "AB"}, {**good, "line": 1}]
    (loaded,) = load_polygons(json.dumps([*bad, good]))
    assert loaded == TicTac(("A", "B"), "#FF102030", "#4D405060") and loaded.is_full


def test_tic_tacs_and_polygons_share_the_colors():
    first = new_tic_tac([])
    assert first == TicTac((), f"#FF{POLYGON_COLORS[0]}", f"#4D{POLYGON_COLORS[0]}")
    assert new_polygon([first]).line == f"#FF{POLYGON_COLORS[1]}"
