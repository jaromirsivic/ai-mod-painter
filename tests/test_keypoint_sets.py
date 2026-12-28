from __future__ import annotations

import json

import pytest

from ai_mod_painter.core.keypoint_polygons import KeypointPolygon, TicTac
from ai_mod_painter.core.keypoint_sets import KeypointSet, dump_sets, load_sets

WING = KeypointPolygon(("B", "A", "C"), "#FF102030", "#4D405060")
TAIL = KeypointPolygon((), "#80FFFFFF", "#00000000")
FULL = KeypointSet(
    frozenset({"NOSE", "Å"}), (WING, TicTac(("FRONT",), "#FF102030", "#4D405060"), TAIL)
)


@pytest.mark.parametrize(
    "sets", [{}, {"none": KeypointSet()}, {"křídlo": FULL, "b": KeypointSet()}]
)
def test_sets_come_back_as_saved(sets):
    assert load_sets(dump_sets(sets)) == sets


@pytest.mark.parametrize("text", ["", "no json", "5", "[]", "null"])
def test_an_odd_text_gives_no_sets(text):
    assert load_sets(text) == {}


def test_a_damaged_set_is_left_out():
    good = json.loads(dump_sets({"good": FULL}))["good"]
    bad = [
        3,
        {},
        {**good, "unticked": "NOSE"},
        {**good, "unticked": [1]},
        {**good, "polygons": None},
        {**good, "polygons": {}},
        {**good, "polygons": [*good["polygons"], {"points": []}]},
    ]
    plain = {f"bad {i}": entry for i, entry in enumerate(bad)} | {"good": good}
    assert load_sets(json.dumps(plain)) == {"good": FULL}


def test_the_ticks_of_custom_points_are_not_saved():
    saved = load_sets(dump_sets({"a": KeypointSet(frozenset({"NOSE", "Custom 01"}))}))
    assert saved == {"a": KeypointSet(frozenset({"NOSE"}))}
