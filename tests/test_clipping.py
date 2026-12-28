from __future__ import annotations

from ai_mod_painter.core.clipping import clip_line, clip_polygon, convex_hull

SQUARE = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
RING = [*SQUARE, SQUARE[0]]


def right_of(x):
    return lambda p: p[0] - x


def test_nothing_is_cut_on_the_kept_side():
    assert clip_polygon(SQUARE, right_of(-1)) == SQUARE
    assert clip_line(RING, right_of(-1)) == [RING]


def test_nothing_is_left_beyond_the_border():
    assert clip_polygon(SQUARE, right_of(5)) == []
    assert clip_line(RING, right_of(5)) == []


def test_the_cut_edge_belongs_to_the_area_but_is_no_line():
    assert clip_polygon(SQUARE, right_of(1)) == [(1, 0), (4, 0), (4, 4), (1, 4)]
    assert clip_line(RING, right_of(1)) == [[(1, 0), (4, 0), (4, 4), (1, 4)]]


def test_a_line_cut_away_from_its_ends_stays_joined_there():
    # The kept part goes through the first corner, where the ring was closed.
    assert clip_line(RING, lambda p: 3 - p[0]) == [[(3, 4), (0, 4), (0, 0), (3, 0)]]


def test_an_open_line_can_fall_into_pieces():
    zigzag = [(2.0, 0.0), (0.0, 1.0), (2.0, 2.0)]
    assert clip_line(zigzag, right_of(1)) == [[(2, 0), (1, 0.5)], [(1, 1.5), (2, 2)]]


def test_the_hull_has_only_the_corners():
    inside = [(1.0, 1.0), (2.0, 0.0), (4.0, 4.0), (3.0, 2.0)]  # also on an edge and repeated
    hull = convex_hull([*inside, *SQUARE])
    assert sorted(hull) == sorted(SQUARE) and len(hull) == 4
    assert all(
        abs(a[0] - b[0]) + abs(a[1] - b[1]) == 4 for a, b in zip(hull, hull[1:], strict=False)
    )
    assert convex_hull([(1.0, 1.0), (1.0, 1.0)]) == [(1.0, 1.0)]
