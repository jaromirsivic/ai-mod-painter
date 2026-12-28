from __future__ import annotations

import pytest

from ai_mod_painter.core.surface import Surface

# Two walls across z: a square at z = 0 and another at z = 2.
SQUARE = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
WALLS = Surface(
    [(x, y, 0) for x, y in SQUARE] + [(x, y, 2) for x, y in SQUARE],
    [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)],
)


def place(surface, origin, direction):
    return surface.at(surface.hit(origin, direction))


def test_a_line_hits_the_first_wall_from_either_side():
    assert place(WALLS, (0.5, 0.2, 9), (0, 0, -1)) == pytest.approx((0.5, 0.2, 2))
    assert place(WALLS, (0.5, 0.2, -9), (0, 0, 3)) == pytest.approx((0.5, 0.2, 0))
    assert place(WALLS, (0.5, 0.2, 1), (0, 0, -1)) == pytest.approx((0.5, 0.2, 0))
    assert WALLS.hit((-0.5, 0.2, 9), (0, 0, -1)).triangle == 3


def test_a_line_beside_away_or_along_the_walls_hits_nothing():
    assert WALLS.hit((1.5, 0, 9), (0, 0, -1)) is None
    assert WALLS.hit((0, 0, 9), (0, 0, 1)) is None
    assert WALLS.hit((-5, 0, 1), (1, 0, 0)) is None


@pytest.mark.parametrize(
    ("place", "nearest"),
    [
        ((0.5, 0.2, 0.3), (0.5, 0.2, 0)),  # above the inside
        ((0.5, 0.2, 1.9), (0.5, 0.2, 2)),
        ((3, 0.5, 0), (1, 0.5, 0)),  # beside an edge
        ((3, 4, 2), (1, 1, 2)),  # beside a corner
    ],
)
def test_the_anchor_is_the_nearest_place_on_the_surface(place, nearest):
    anchor = WALLS.closest(place)
    corners = WALLS.corners[anchor.triangle]
    assert sum(anchor.weights) == pytest.approx(1) and min(anchor.weights) >= 0
    assert tuple(anchor.weights @ corners) == pytest.approx(nearest)


def test_a_triangle_without_an_area_has_no_normal_and_does_no_harm():
    surface = Surface([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 0, 0), (0, 1, 2)])
    assert surface.normals().tolist() == [[0, 0, 0], [0, 0, 1]]
    assert place(surface, (0.2, 0.2, 1), (0, 0, -1)) == pytest.approx((0.2, 0.2, 0))
    assert surface.closest((0.2, 0.2, 1)).triangle == 1
