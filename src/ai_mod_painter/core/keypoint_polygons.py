"""The polygons and tic tacs made of keypoints in the Keypoints dialog, and how they are saved.

A polygon is a list of keypoint names, joined in this order and from the last one back to the
first, with the colors of its line and its area as ``#AARRGGBB``. A tic tac is the outline around
two spheres, with the same colors; until it has both it is saved, but not drawn. Either can have a
title, the name the user gave it. Both hold for every aircraft; ``project_polygons`` and
``project_tic_tacs`` in ``keypoints.py`` find them in the image. They are saved together, in the
order of the dialog, as one JSON text, where a tic tac has ``spheres`` instead of ``points``.
Nothing here needs Qt.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace

POLYGON_COLORS = ("FF3B30", "00B7FF", "FFD60A", "34D058", "FF6AD5", "FF9500", "9B6BFF", "00D5B0")
"""RRGGBB of new polygons, one after another."""
LINE_ALPHA = "FF"
FILL_ALPHA = "4D"  # 30 %
TIC_TAC_SPHERES = 2
_COLOR = re.compile(r"#[0-9A-Fa-f]{8}")


@dataclass(frozen=True)
class KeypointPolygon:
    points: tuple[str, ...]
    """Keypoint names, each once."""
    line: str
    fill: str
    title: str = ""
    """The name given by the user, empty without one."""

    @property
    def names(self) -> tuple[str, ...]:
        return self.points

    def with_names(self, names: tuple[str, ...]) -> KeypointPolygon:
        return replace(self, points=names)


@dataclass(frozen=True)
class TicTac:
    spheres: tuple[str, ...]
    """Names of spheres, each once and at most ``TIC_TAC_SPHERES``; their order means nothing."""
    line: str
    fill: str
    title: str = ""
    """The name given by the user, empty without one."""

    @property
    def names(self) -> tuple[str, ...]:
        return self.spheres

    def with_names(self, names: tuple[str, ...]) -> TicTac:
        return replace(self, spheres=names)

    @property
    def is_full(self) -> bool:
        return len(self.spheres) >= TIC_TAC_SPHERES


Shape = KeypointPolygon | TicTac


def new_polygon(others: Sequence[Shape]) -> KeypointPolygon:
    """A polygon without points, in the first color no other line has."""
    return KeypointPolygon((), *_new_colors(others))


def new_tic_tac(others: Sequence[Shape]) -> TicTac:
    """A tic tac without spheres, in the first color no other line has."""
    return TicTac((), *_new_colors(others))


def _new_colors(others: Sequence[Shape]) -> tuple[str, str]:
    used = {shape.line[3:].upper() for shape in others}
    free = [color for color in POLYGON_COLORS if color not in used]
    color = free[0] if free else POLYGON_COLORS[len(others) % len(POLYGON_COLORS)]
    return f"#{LINE_ALPHA}{color}", f"#{FILL_ALPHA}{color}"


def polygon_names(shapes: Iterable[Shape]) -> frozenset[str]:
    """The names of all keypoints used in the polygons, without those of the tic tacs."""
    polygons = (shape for shape in shapes if isinstance(shape, KeypointPolygon))
    return frozenset(name for polygon in polygons for name in polygon.points)


def plain_polygons(polygons: Iterable[Shape]) -> list[dict]:
    """As JSON knows them."""
    return [asdict(polygon) for polygon in polygons]


def dump_polygons(polygons: Iterable[Shape]) -> str:
    return json.dumps(plain_polygons(polygons))


def load_polygons(text: str) -> tuple[Shape, ...]:
    """The saved polygons and tic tacs; an entry that cannot be used is left out."""
    try:
        return read_polygons(json.loads(text))
    except ValueError:
        return ()


def read_polygons(entries: object) -> tuple[Shape, ...]:
    """What ``plain_polygons`` was given; an entry that cannot be used is left out."""
    if not isinstance(entries, list):
        return ()
    return tuple(shape for entry in entries if (shape := _shape(entry)) is not None)


def _shape(entry: object) -> Shape | None:
    if not isinstance(entry, dict):
        return None
    is_tic_tac = "spheres" in entry
    names = entry["spheres"] if is_tic_tac else entry.get("points")
    colors = (entry.get("line"), entry.get("fill"))
    title = entry.get("title", "")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return None
    if not all(isinstance(color, str) and _COLOR.fullmatch(color) for color in colors):
        return None
    if not isinstance(title, str):
        return None
    names = tuple(dict.fromkeys(names))
    if not is_tic_tac:
        return KeypointPolygon(names, *colors, title)
    return TicTac(names, *colors, title) if len(names) <= TIC_TAC_SPHERES else None
