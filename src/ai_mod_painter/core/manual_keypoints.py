"""Keypoints changed by hand, in ``keypoints2d-manual.json`` next to ``scene.json``.

The file holds only the changed points, by the ``id`` of the aircraft in ``scene.json``::

    {
      "image_size": [1672, 941],
      "aircraft": [
        {
          "id": "aircraft-16",
          "keypoints": [
            {"name": "WINGRIGHT_3", "x": 897.312, "y": 490.725, "visible": true}
          ]
        }
      ]
    }

``x`` and ``y`` are pixels of an image of ``image_size``, from its top left corner, to a
thousandth of a pixel. ``visible`` is ``null`` for a point that was only moved while nothing told
whether its aircraft hides it. That a point lies beside the image follows from its position.

The file goes away with its last point. A file with anything else in it is never overwritten.
Nothing here needs Qt.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

MANUAL_FILE = "keypoints2d-manual.json"
DECIMALS = 3

Key = tuple[str, str]
"""The ``id`` of an aircraft and the name of its keypoint."""
Size = tuple[int, int]


class ManualError(Exception):
    """A file with other content than changed keypoints; the message is for the user."""


@dataclass(frozen=True)
class ManualPoint:
    x: float
    y: float
    visible: bool | None


@dataclass(frozen=True)
class Manual:
    """The changed points of one frame, in pixels of an image of ``image_size``."""

    image_size: Size
    points: Mapping[Key, ManualPoint] = field(default_factory=dict)

    def points_in(self, size: Size) -> dict[Key, ManualPoint]:
        """The points in pixels of an image of another size."""
        return {key: _scaled(p, self.image_size, size) for key, p in self.points.items()}

    def with_points(self, points: Mapping[Key, ManualPoint], size: Size) -> Manual:
        """Changed or added points, given in pixels of an image of ``size``."""
        changed = {}
        for key, point in points.items():
            point = _scaled(point, size, self.image_size)
            changed[key] = replace(point, x=round(point.x, DECIMALS), y=round(point.y, DECIMALS))
        return replace(self, points={**self.points, **changed})

    def without(self, keys: Collection[Key]) -> Manual:
        return replace(self, points={k: p for k, p in self.points.items() if k not in keys})


def _scaled(point: ManualPoint, old: Size, new: Size) -> ManualPoint:
    if old == new:
        return point
    return replace(point, x=point.x * new[0] / old[0], y=point.y * new[1] / old[1])


def read_manual(folder: Path, image_size: Size) -> Manual:
    """The changed points of a frame folder; none, for ``image_size``, without the file.

    Raises ``ManualError`` for a file with other content and ``OSError`` for one that cannot be
    read.
    """
    try:
        data = json.loads((Path(folder) / MANUAL_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Manual(image_size)
    except ValueError:
        raise ManualError(f"{MANUAL_FILE} is not valid JSON") from None
    try:
        return _parse(data)
    except (KeyError, TypeError, ValueError):
        raise ManualError(f"{MANUAL_FILE} has an unexpected shape") from None


def has_changes(animation: Path) -> bool:
    """Whether a frame of an animation folder has a changed point; unusable files do not count."""

    def changed(folder: str) -> bool:
        if not os.path.exists(os.path.join(folder, MANUAL_FILE)):
            return False  # nearly every frame, and faster than a failed read
        try:
            return bool(read_manual(Path(folder), (1, 1)).points)
        except (ManualError, OSError):
            return False

    try:
        with os.scandir(animation) as entries:
            return any(changed(entry.path) for entry in entries)
    except OSError:
        return False


def _only(entry: dict, *keys: str) -> list:
    """The values of an object with exactly these keys: others would be lost when saving."""
    if set(entry) != set(keys):
        raise ValueError
    return [entry[key] for key in keys]


def _parse(data: dict) -> Manual:
    size, aircraft = _only(data, "image_size", "aircraft")
    width, height = size
    if type(width) is not int or type(height) is not int or min(width, height) <= 0:
        raise ValueError
    points: dict[Key, ManualPoint] = {}
    for entry in aircraft:
        aircraft_id, keypoints = _only(entry, "id", "keypoints")
        for keypoint in keypoints:
            name, x, y, visible = _only(keypoint, "name", "x", "y", "visible")
            key = (aircraft_id, name)
            if (
                not all(isinstance(part, str) for part in key)
                or key in points
                or not all(type(v) in (int, float) and math.isfinite(v) for v in (x, y))
                or not (visible is None or isinstance(visible, bool))
            ):
                raise ValueError
            points[key] = ManualPoint(float(x), float(y), visible)
    return Manual((width, height), points)


def _dump(manual: Manual) -> str:
    """The JSON with one point per line."""
    by_aircraft: dict[str, list[str]] = {}
    for (aircraft_id, name), point in manual.points.items():
        entry = {"name": name, "x": point.x, "y": point.y, "visible": point.visible}
        line = json.dumps(entry, ensure_ascii=False)
        by_aircraft.setdefault(aircraft_id, []).append(f"        {line}")
    aircraft = [
        f'    {{\n      "id": {json.dumps(aircraft_id, ensure_ascii=False)},\n'
        '      "keypoints": [\n' + ",\n".join(lines) + "\n      ]\n    }"
        for aircraft_id, lines in by_aircraft.items()
    ]
    return (
        f'{{\n  "image_size": {json.dumps(list(manual.image_size))},\n'
        '  "aircraft": [\n' + ",\n".join(aircraft) + "\n  ]\n}\n"
    )


def write_manual(folder: Path, manual: Manual) -> None:
    """Save the points atomically, or remove the file when there are none.

    Raises ``OSError``. Read the file first: ``read_manual`` refuses the ones not to overwrite.
    """
    path = Path(folder) / MANUAL_FILE
    if not manual.points:
        path.unlink(missing_ok=True)
        return
    temp = path.with_name(f".{MANUAL_FILE}.tmp")
    temp.write_text(_dump(manual), encoding="utf-8")
    os.replace(temp, path)
