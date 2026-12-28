"""The surface of a model: where a line hits it, and which part of it is nearest to a point.

The first answers a click on the 3D model, the second tells what a point on a wing moves with. Both
look at all triangles at once, which takes about 10 ms for 60 000 of them. The hidden points use
``occlusion.py``, which asks the same surface many times. Nothing here needs Qt or knows files.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

Place = tuple[float, float, float]


@dataclass(frozen=True)
class Anchor:
    """A place on the surface: a triangle, and how much of each of its corners."""

    triangle: int
    weights: Place


class Surface:
    def __init__(self, vertices: Sequence[Sequence[float]], triangles: Sequence[Sequence[int]]):
        self.corners = np.asarray(vertices, dtype=float)[np.asarray(triangles, dtype=int)]
        """The three corners of every triangle, ``(triangles, 3, 3)``."""
        used = self.corners.reshape(-1, 3)
        self.low, self.high = used.min(axis=0), used.max(axis=0)
        """The corners of the box around it."""

    def normals(self) -> np.ndarray:
        """One per triangle, of length 1; zeros for a triangle without an area."""
        a, b, c = self._abc()
        normals = np.cross(b - a, c - a)
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        return np.divide(normals, lengths, out=np.zeros_like(normals), where=lengths > 0)

    def _abc(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.corners[:, 0], self.corners[:, 1], self.corners[:, 2]

    def at(self, anchor: Anchor) -> Place:
        x, y, z = np.asarray(anchor.weights) @ self.corners[anchor.triangle]
        return float(x), float(y), float(z)

    def hit(self, origin: Sequence[float], direction: Sequence[float]) -> Anchor | None:
        """The first place of the surface on the half-line, or ``None`` beside it."""
        start, step = np.asarray(origin, dtype=float), np.asarray(direction, dtype=float)
        # Moeller-Trumbore for all triangles, from both sides.
        a, b, c = self._abc()
        one, two = b - a, c - a
        across = np.cross(step, two)
        volume = np.einsum("ij,ij->i", one, across)
        usable = np.abs(volume) > 1e-12  # else parallel to the line, or without an area
        inverse = np.divide(1.0, volume, out=np.zeros_like(volume), where=usable)
        away = start - a
        u = np.einsum("ij,ij->i", away, across) * inverse
        turned = np.cross(away, one)
        v = turned @ step * inverse
        far = np.einsum("ij,ij->i", two, turned) * inverse
        is_hit = usable & (u >= 0) & (v >= 0) & (u + v <= 1) & (far > 0)
        if not is_hit.any():
            return None
        first = int(np.where(is_hit, far, np.inf).argmin())
        right, up = float(u[first]), float(v[first])
        return Anchor(first, (1 - right - up, right, up))

    def closest(self, place: Sequence[float]) -> Anchor:
        """The place on the surface nearest to a point."""
        point = np.asarray(place, dtype=float)
        a, b, c = self._abc()
        count = len(a)
        best = np.full(count, np.inf)
        weights = np.zeros((count, 3))
        for i, (start, end) in enumerate(((a, b), (b, c), (c, a))):  # on the edges
            along = end - start
            length = np.einsum("ij,ij->i", along, along)
            t = np.einsum("ij,ij->i", point - start, along)
            t = np.clip(np.divide(t, length, out=np.zeros(count), where=length > 0), 0, 1)
            away = start + along * t[:, None] - point
            distance = np.einsum("ij,ij->i", away, away)
            nearer = distance < best
            best[nearer] = distance[nearer]
            weights[nearer] = 0.0
            weights[nearer, i] = 1 - t[nearer]
            weights[nearer, (i + 1) % 3] = t[nearer]
        normal = np.cross(b - a, c - a)  # and inside, right above or below the point
        area = np.einsum("ij,ij->i", normal, normal)
        usable = area > 1e-18
        area = np.where(usable, area, 1.0)
        u = np.einsum("ij,ij->i", np.cross(c - b, point - b), normal) / area
        v = np.einsum("ij,ij->i", np.cross(a - c, point - c), normal) / area
        w = 1 - u - v
        distance = np.einsum("ij,ij->i", point - a, normal) ** 2 / area
        inside = usable & (u >= 0) & (v >= 0) & (w >= 0) & (distance <= best)
        best[inside] = distance[inside]
        weights[inside] = np.column_stack([u, v, w])[inside]
        nearest = int(best.argmin())
        return Anchor(nearest, tuple(float(weight) for weight in weights[nearest]))
