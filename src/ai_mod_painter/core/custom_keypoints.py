"""The keypoints the user adds to the aircraft models, a point or a sphere each.

They are kept in memory only and are gone when the application ends. Every model has up to
``MAX_CUSTOM`` of its own, called ``Custom 01`` to ``Custom 99``. Their places are metres relative
to the aircraft root with the wing not bent, like those of the model's own keypoints: x from the
nose to the tail, y to the right, z up. ``KeypointLibrary.custom`` in ``keypoints.py`` holds them
and puts them into the image. Nothing here needs Qt or knows files.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, replace

MAX_CUSTOM = 99
_NAME = re.compile(r"Custom \d\d")


@dataclass(frozen=True)
class CustomKeypoint:
    name: str
    x: float
    y: float
    z: float
    r: float
    """The radius of a sphere, 0 for a point."""
    on_plane: bool
    """It was put on the surface and moves with a bent wing; one in space stays where it is."""

    @property
    def is_sphere(self) -> bool:
        return self.r > 0


class CustomKeypoints:
    def __init__(self) -> None:
        self._points: dict[str, dict[str, CustomKeypoint]] = {}
        self._last: dict[str, int] = {}
        """The highest number a model ever had."""

    def points(self, model_id: str) -> tuple[CustomKeypoint, ...]:
        """Those of a model, sorted by name."""
        points = self._points.get(model_id, {})
        return tuple(points[name] for name in sorted(points))

    def is_full(self, model_id: str) -> bool:
        return len(self._points.get(model_id, {})) >= MAX_CUSTOM

    def add(
        self, model_id: str, x: float, y: float, z: float, r: float, on_plane: bool
    ) -> CustomKeypoint:
        """Add one under the next number; that of a removed one comes again only after the last.

        So a polygon with a removed point does not get another one unnoticed. Raises
        ``ValueError`` when the model is full.
        """
        if self.is_full(model_id):
            raise ValueError(f"{model_id} has {MAX_CUSTOM} custom keypoints already")
        points = self._points.setdefault(model_id, {})
        number = self._last.get(model_id, 0) + 1
        if number > MAX_CUSTOM:
            number = next(n for n in range(1, MAX_CUSTOM + 1) if _name(n) not in points)
        else:
            self._last[model_id] = number
        point = CustomKeypoint(_name(number), x, y, z, r, on_plane)
        points[point.name] = point
        return point

    def change(self, model_id: str, name: str, **values: float) -> None:
        """Set ``x``, ``y``, ``z`` or ``r`` of one; a sphere stays a sphere and a point a point."""
        points = self._points[model_id]
        changed = replace(points[name], **values)
        if changed.is_sphere != points[name].is_sphere:
            raise ValueError("a point has no radius and a sphere has one")
        points[name] = changed

    def remove(self, model_id: str, name: str) -> None:
        del self._points[model_id][name]

    def names(self) -> list[str]:
        """The names used in any model, each once and sorted."""
        return sorted({name for points in self._points.values() for name in points})

    def spheres(self) -> frozenset[str]:
        """The names that are a sphere in at least one model."""
        return frozenset(
            point.name
            for points in self._points.values()
            for point in points.values()
            if point.is_sphere
        )


def _name(number: int) -> str:
    return f"Custom {number:02}"


def without_custom(names: Collection[str]) -> frozenset[str]:
    """The names without those of custom keypoints: what may be saved about them."""
    return frozenset(name for name in names if not _NAME.fullmatch(name))
