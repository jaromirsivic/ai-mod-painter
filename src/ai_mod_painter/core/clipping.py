"""Cut polygons and lines at a straight border.

Points are tuples of any number of coordinates, so the same code cuts homogeneous points at
the camera plane and image points at the edges of the screen. ``side`` tells how far a point
is on the kept side (negative: beyond the border) and must be linear in the coordinates.

A cut polygon and its cut outline are separate: along the border the area has an edge that is
no line of the polygon. A line whose first and last points are equal is closed.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

Vector = tuple[float, ...]
Side = Callable[[Vector], float]


def _crossing(a: Vector, b: Vector, side_a: float, side_b: float) -> Vector:
    t = side_a / (side_a - side_b)
    return tuple(p + (q - p) * t for p, q in zip(a, b, strict=True))


def clip_polygon(corners: Sequence[Vector], side: Side) -> list[Vector]:
    """The corners of the kept part of a closed polygon; empty when nothing is left."""
    kept: list[Vector] = []
    for i, a in enumerate(corners):
        b = corners[(i + 1) % len(corners)]
        side_a, side_b = side(a), side(b)
        if side_a >= 0:
            kept.append(a)
        if (side_a >= 0) != (side_b >= 0):
            kept.append(_crossing(a, b, side_a, side_b))
    return kept


def convex_hull(points: Sequence[Vector]) -> list[Vector]:
    """The corners of the smallest convex polygon around points of a plane, without repeats.

    Around two outlines that are convex themselves it is their outer parts and the two lines that
    touch both.
    """
    ordered = sorted(set(points))
    if len(ordered) < 3:
        return ordered
    return _half_hull(ordered)[:-1] + _half_hull(ordered[::-1])[:-1]


def _half_hull(points: Sequence[Vector]) -> list[Vector]:
    """One side of the hull of sorted points, from the first to the last one."""
    half: list[Vector] = []
    for p in points:
        while len(half) > 1:
            (ax, ay), (bx, by) = half[-2], half[-1]
            if (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) > 0:
                break
            half.pop()
        half.append(p)
    return half


def clip_line(line: Sequence[Vector], side: Side) -> list[list[Vector]]:
    """The kept pieces of a line through several points."""
    pieces: list[list[Vector]] = []
    joined = False  # the last piece ends at the point the next segment starts with
    for a, b in zip(line, line[1:], strict=False):
        side_a, side_b = side(a), side(b)
        if side_a < 0 and side_b < 0:
            joined = False
            continue
        start = a if side_a >= 0 else _crossing(a, b, side_a, side_b)
        end = b if side_b >= 0 else _crossing(a, b, side_a, side_b)
        if joined:
            pieces[-1].append(end)
        else:
            pieces.append([start, end])
        joined = side_b >= 0
    closed = len(line) > 2 and line[0] == line[-1]
    if closed and len(pieces) > 1 and joined and side(line[0]) >= 0:
        # The cut line still goes through the point where it was closed.
        pieces[0] = pieces.pop() + pieces[0][1:]
    return pieces
