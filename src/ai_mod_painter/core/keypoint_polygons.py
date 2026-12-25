"""The polygons made of keypoints in the Keypoints dialog, and how they are saved.

A polygon is a list of keypoint names, joined in this order and from the last one back to the
first, with the colors of its line and its area as ``#AARRGGBB``. The polygons hold for every
aircraft; ``project_polygons`` in ``keypoints.py`` finds them in the image. They are saved as
one JSON text. Nothing here needs Qt.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass

POLYGON_COLORS = ("FF3B30", "00B7FF", "FFD60A", "34D058", "FF6AD5", "FF9500", "9B6BFF", "00D5B0")
"""RRGGBB of new polygons, one after another."""
LINE_ALPHA = "FF"
FILL_ALPHA = "4D"  # 30 %
_COLOR = re.compile(r"#[0-9A-Fa-f]{8}")


@dataclass(frozen=True)
class KeypointPolygon:
    points: tuple[str, ...]
    """Keypoint names, each once."""
    line: str
    fill: str


def new_polygon(others: Sequence[KeypointPolygon]) -> KeypointPolygon:
    """A polygon without points, in the first color no other line has."""
    used = {polygon.line[3:].upper() for polygon in others}
    free = [color for color in POLYGON_COLORS if color not in used]
    color = free[0] if free else POLYGON_COLORS[len(others) % len(POLYGON_COLORS)]
    return KeypointPolygon((), f"#{LINE_ALPHA}{color}", f"#{FILL_ALPHA}{color}")


def polygon_names(polygons: Iterable[KeypointPolygon]) -> frozenset[str]:
    """The names of all keypoints used in the polygons."""
    return frozenset(name for polygon in polygons for name in polygon.points)


def plain_polygons(polygons: Iterable[KeypointPolygon]) -> list[dict]:
    """As JSON knows them."""
    return [asdict(polygon) for polygon in polygons]


def dump_polygons(polygons: Iterable[KeypointPolygon]) -> str:
    return json.dumps(plain_polygons(polygons))


def load_polygons(text: str) -> tuple[KeypointPolygon, ...]:
    """The saved polygons; an entry that cannot be used is left out."""
    try:
        return read_polygons(json.loads(text))
    except ValueError:
        return ()


def read_polygons(entries: object) -> tuple[KeypointPolygon, ...]:
    """The polygons ``plain_polygons`` made; an entry that cannot be used is left out."""
    if not isinstance(entries, list):
        return ()
    return tuple(polygon for entry in entries if (polygon := _polygon(entry)) is not None)


def _polygon(entry: object) -> KeypointPolygon | None:
    if not isinstance(entry, dict):
        return None
    points, colors = entry.get("points"), (entry.get("line"), entry.get("fill"))
    if not isinstance(points, list) or not all(isinstance(name, str) for name in points):
        return None
    if not all(isinstance(color, str) and _COLOR.fullmatch(color) for color in colors):
        return None
    return KeypointPolygon(tuple(dict.fromkeys(points)), *colors)
