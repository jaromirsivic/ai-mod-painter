"""Does a surface hide a point from the camera? (the hidden keypoints, see ``keypoints.py``)

An ``Occluder`` is a triangle mesh in a tree of bounding boxes. ``hides`` follows the line
from the eye to a point and answers whether a triangle lies on it more than ``tolerance``
before the point: points sit on the surface or a little under it, and those are not hidden.
Triangles count from both sides.

Plain Python is enough: a tree of 60 000 triangles is built in about 0.3 s and answers for
the points of one aircraft in a few milliseconds. Nothing here needs Qt or knows files.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

LEAF_SIZE = 8
"""The most triangles in one box that is not split any more."""

Vector = Sequence[float]


class Occluder:
    def __init__(self, vertices: Sequence[Vector], triangles: Sequence[Sequence[int]]) -> None:
        self._corners = [(vertices[a], vertices[b], vertices[c]) for a, b, c in triangles]
        self._boxes = [
            (
                min(a[0], b[0], c[0]),
                min(a[1], b[1], c[1]),
                min(a[2], b[2], c[2]),
                max(a[0], b[0], c[0]),
                max(a[1], b[1], c[1]),
                max(a[2], b[2], c[2]),
            )
            for a, b, c in self._corners
        ]
        self._root = self._node(list(range(len(self._corners)))) if self._corners else None
        del self._boxes  # only needed to build the tree

    def _node(self, numbers: list[int]) -> tuple:
        """``(box, triangle numbers, None, None)`` or ``(box, None, one half, other half)``."""
        boxes = [self._boxes[i] for i in numbers]
        box = (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            min(b[2] for b in boxes),
            max(b[3] for b in boxes),
            max(b[4] for b in boxes),
            max(b[5] for b in boxes),
        )
        if len(numbers) <= LEAF_SIZE:
            return (box, numbers, None, None)
        axis = max(range(3), key=lambda k: box[k + 3] - box[k])
        numbers.sort(key=lambda i: self._boxes[i][axis] + self._boxes[i][axis + 3])
        middle = len(numbers) // 2
        return (box, None, self._node(numbers[:middle]), self._node(numbers[middle:]))

    def hides(self, eye: Vector, point: Vector, tolerance: float) -> bool:
        """Is there a surface between ``eye`` and ``point``, over ``tolerance`` before it?"""
        ex, ey, ez = eye[0], eye[1], eye[2]
        dx, dy, dz = point[0] - ex, point[1] - ey, point[2] - ez
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        if self._root is None or length <= tolerance:
            return False
        end = 1 - tolerance / length  # 0 is the eye and 1 the point
        axes = ((0, ex, dx), (1, ey, dy), (2, ez, dz))
        stack = [self._root]
        while stack:
            box, numbers, one, other = stack.pop()
            near, far = 0.0, end
            for k, start, step in axes:
                if step == 0.0:
                    if not box[k] <= start <= box[k + 3]:
                        near = math.inf
                        break
                    continue
                a, b = (box[k] - start) / step, (box[k + 3] - start) / step
                if a > b:
                    a, b = b, a
                near = max(near, a)
                far = min(far, b)
            if near > far:
                continue
            if numbers is None:
                stack.append(one)
                stack.append(other)
                continue
            for i in numbers:
                # Moeller-Trumbore: where the line crosses the triangle's plane, and inside it?
                a, b, c = self._corners[i]
                ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
                hx, hy, hz = dy * vz - dz * vy, dz * vx - dx * vz, dx * vy - dy * vx
                volume = ux * hx + uy * hy + uz * hz
                if abs(volume) < 1e-12:  # parallel to the line, or without an area
                    continue
                sx, sy, sz = ex - a[0], ey - a[1], ez - a[2]
                u = (sx * hx + sy * hy + sz * hz) / volume
                if u < 0 or u > 1:
                    continue
                qx, qy, qz = sy * uz - sz * uy, sz * ux - sx * uz, sx * uy - sy * ux
                v = (dx * qx + dy * qy + dz * qz) / volume
                if v < 0 or u + v > 1:
                    continue
                if 0 < (vx * qx + vy * qy + vz * qz) / volume < end:
                    return True
        return False
