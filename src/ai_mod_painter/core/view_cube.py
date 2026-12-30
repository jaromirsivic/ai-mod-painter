"""The cube beside a 3D model that turns with it: a click on it looks at the model from there.

Every side has 3 x 3 cells. The middle one looks at that side, those at an edge or a corner look
from between two or three sides, so there are 26 directions. The cube is seen by an ``Orbit`` but
from infinitely far, which keeps its size. The same is in ``viewer-src/src/geometry/viewCube.ts``.
Nothing here needs Qt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ai_mod_painter.core.orbit import Orbit, View

SIZE = 112
"""Pixels of the square the cube turns in."""
HALF = 31.0
"""Pixels from the middle to a side, so that the corners stay in the square."""
MIDDLE = 0.6
"""Where the middle cell of a side ends, when the side ends at 1."""
TURN_MS = 300
"""How long the model turns to where the click was."""
UPSIDE_DOWN = 0.5
"""How many pixels the letters of a text may point down before it is turned around."""
_EDGE_ON = 1e-3
"""A side seen from its edge is not drawn."""
_STEPS = (-1.0, -MIDDLE, MIDDLE, 1.0)

Direction = tuple[int, int, int]
"""From the model to the eye: the nose is at negative x, the left wing at negative y, z is up."""
Pixel = tuple[float, float]

SIDES: dict[str, tuple[Direction, Direction, Direction]] = {
    "FRONT": ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
    "BACK": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "LEFT": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
    "RIGHT": ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),
    "TOP": ((0, 0, 1), (0, 1, 0), (-1, 0, 0)),
    "BOTTOM": ((0, 0, -1), (0, -1, 0), (-1, 0, 0)),
}
"""Where every side points, and what is on the right and up of it, seen from there."""


@dataclass(frozen=True)
class Cell:
    direction: Direction
    corners: tuple[Pixel, ...]


@dataclass(frozen=True)
class Side:
    name: str
    centre: Pixel
    right: Pixel
    """From the centre to where the text on the side goes, half as long as the side."""
    up: Pixel
    """Where its letters point. The text is turned around when it would be upside down."""
    corners: tuple[Pixel, ...]
    cells: tuple[Cell, ...]


def seen_sides(orbit: Orbit) -> list[Side]:
    """The one to three sides that show, in pixels of the square."""
    to_right, to_top, forward = orbit.axes()

    def pixel(place: np.ndarray) -> Pixel:
        x, y = float(place @ to_right), float(place @ to_top)
        return SIZE / 2 + x * HALF, SIZE / 2 - y * HALF

    sides = []
    for name, axes in SIDES.items():
        normal, right, up = (np.array(axis) for axis in axes)
        if -forward @ normal < _EDGE_ON:
            continue

        def corners(x: tuple, y: tuple, side: tuple = (normal, right, up)) -> tuple[Pixel, ...]:
            normal, right, up = side
            around = ((x[0], y[0]), (x[1], y[0]), (x[1], y[1]), (x[0], y[1]))
            return tuple(pixel(normal + right * a + up * b) for a, b in around)

        cells = []
        for column in range(3):
            for row in range(3):
                direction = normal + right * (column - 1) + up * (row - 1)
                place = corners(_STEPS[column : column + 2], _STEPS[row : row + 2])
                cells.append(Cell(tuple(direction.tolist()), place))
        centre, right_end, top = pixel(normal), pixel(normal + right), pixel(normal + up)
        turned = -1 if top[1] - centre[1] > UPSIDE_DOWN else 1
        sides.append(
            Side(
                name,
                centre,
                (turned * (right_end[0] - centre[0]), turned * (right_end[1] - centre[1])),
                (turned * (top[0] - centre[0]), turned * (top[1] - centre[1])),
                corners((-1, 1), (-1, 1)),
                tuple(cells),
            )
        )
    return sides


def view_from(direction: Direction) -> View:
    """How the ``Orbit`` looks from there. From the top and the bottom the nose points up."""
    x, y, z = direction
    if x == y == 0:
        return (0.0, 90.0) if z > 0 else (180.0, -90.0)
    return math.degrees(math.atan2(y, x)) % 360, math.degrees(math.atan2(z, math.hypot(x, y)))


def eased(share: float) -> float:
    """How far the model is after a share of ``TURN_MS``: it starts and stops slowly."""
    share = min(max(share, 0.0), 1.0)
    return share * share * (3 - 2 * share)
