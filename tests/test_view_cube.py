from __future__ import annotations

import numpy as np
import pytest

from ai_mod_painter.core.orbit import Orbit
from ai_mod_painter.core.view_cube import SIDES, SIZE, UPSIDE_DOWN, eased, seen_sides, view_from

LOW, HIGH = (0, -20, 0), (40, 20, 10)
VIEW = (900, 600)


@pytest.fixture
def orbit():
    return Orbit(LOW, HIGH)


def look(orbit, direction):
    view = view_from(direction)
    orbit.look(view, view, 1)
    return orbit


@pytest.mark.parametrize("name", SIDES)
def test_a_click_on_a_side_shows_that_side_alone(orbit, name):
    normal, right, up = SIDES[name]
    look(orbit, normal)
    assert orbit.forward == pytest.approx(-np.array(normal), abs=1e-9)
    (side,) = seen_sides(orbit)
    assert side.name == name and side.centre == pytest.approx((SIZE / 2, SIZE / 2))
    assert side.right[0] > 0 and side.right[1] == pytest.approx(0, abs=1e-9)
    assert side.up[1] < 0 and side.up[0] == pytest.approx(0, abs=1e-9)
    middle = np.array(orbit.target)
    pixels = orbit.on_screen(np.array([middle, middle + right, middle + up]), VIEW)
    assert pixels[1][0] > pixels[0][0] and pixels[2][1] < pixels[0][1]  # the model as well


@pytest.mark.parametrize(
    ("direction", "count"), [((-1, 0, 1), 2), ((0, 1, -1), 2), ((-1, -1, 1), 3), ((1, 1, -1), 3)]
)
def test_an_edge_or_a_corner_looks_from_between_the_sides(orbit, direction, count):
    look(orbit, direction)
    assert -orbit.forward == pytest.approx(np.array(direction) / np.linalg.norm(direction))
    sides = seen_sides(orbit)
    assert len(sides) == count
    cells = [cell for side in sides for cell in side.cells if cell.direction == direction]
    assert len(cells) == count  # one on every side that meets there


def test_from_one_side_there_is_a_way_to_all_around_it(orbit):
    (side,) = seen_sides(look(orbit, (-1, 0, 0)))
    directions = {cell.direction for cell in side.cells}
    assert directions == {(-1, y, z) for y in (-1, 0, 1) for z in (-1, 0, 1)}


def test_the_cube_stays_in_its_square(orbit):
    for yaw in range(0, 360, 15):
        for pitch in range(-90, 91, 15):
            orbit.look((yaw, pitch), (yaw, pitch), 1)
            corners = np.array([corner for side in seen_sides(orbit) for corner in side.corners])
            assert 0 < corners.min() and corners.max() < SIZE


def test_no_text_is_upside_down(orbit):
    top = next(side for side in seen_sides(orbit) if side.name == "TOP")  # with the nose down
    assert top.right[0] > 0 and top.up[1] < 0
    for yaw in range(0, 360, 15):
        orbit.look((yaw, 40), (yaw, 40), 1)
        assert all(side.up[1] <= UPSIDE_DOWN for side in seen_sides(orbit))


def test_the_model_turns_the_shorter_way_and_nothing_else_changes(orbit):
    target, distance = orbit.target.copy(), orbit.distance
    orbit.look((350, 0), (30, 90), 0.5)
    assert (orbit.yaw, orbit.pitch) == pytest.approx((10, 45))
    orbit.look((30, 0), (350, -90), 1)
    assert (orbit.yaw, orbit.pitch) == pytest.approx((350, -90))
    assert orbit.target == pytest.approx(target) and orbit.distance == distance
    assert [eased(share) for share in (-1, 0, 0.5, 1, 2)] == [0, 0, 0.5, 1, 1]
