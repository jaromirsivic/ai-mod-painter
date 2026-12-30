"""The camera that circles a 3D model: turning, zooming, moving, and what lies under the mouse.

Places are metres in the coordinates of the model with z up; positions on screen are pixels from
the top left corner of a view of ``size``. Nothing here needs Qt.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

FIELD_OF_VIEW = math.radians(35)
"""From the bottom to the top of the view."""
DEGREES_PER_PIXEL = 0.4
MAX_PITCH = 90.0
ZOOM_STEP = 0.85
"""What one step of the wheel leaves of the distance."""
CLOSEST, FARTHEST = 0.05, 8.0
"""The distances allowed, in radii of the model."""
OUTLINE_POINTS = 64

Size = tuple[float, float]
View = tuple[float, float]
"""The yaw and the pitch, in degrees."""
_TAN = math.tan(FIELD_OF_VIEW / 2)


class Orbit:
    def __init__(self, low: Sequence[float], high: Sequence[float]) -> None:
        """Look at the box between two corners, from the front, the left and a little above."""
        low, high = np.asarray(low, dtype=float), np.asarray(high, dtype=float)
        self.target = (low + high) / 2
        """The camera looks at it and circles it."""
        self.radius = max(float(np.linalg.norm(high - low)) / 2, 1e-3)
        self.distance = 0.8 * self.radius / math.sin(FIELD_OF_VIEW / 2)
        self.yaw, self.pitch = 215.0, 20.0

    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """To the right, up and forward as seen on screen."""
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        forward = -np.array(
            [math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)]
        )
        right = np.array([-math.sin(yaw), math.cos(yaw), 0.0])
        return right, np.cross(right, forward), forward

    @property
    def forward(self) -> np.ndarray:
        return self.axes()[2]

    @property
    def eye(self) -> np.ndarray:
        return self.target - self.forward * self.distance

    def turn(self, dx: float, dy: float) -> None:
        """Turn the model with the mouse, moved by so many pixels."""
        self.yaw = (self.yaw - dx * DEGREES_PER_PIXEL) % 360
        self.pitch = min(max(self.pitch + dy * DEGREES_PER_PIXEL, -MAX_PITCH), MAX_PITCH)

    def look(self, start: View, end: View, share: float) -> None:
        """Look from so far on the shorter way from one view to another; 1 is the end of it."""
        around = (end[0] - start[0] + 180) % 360 - 180
        self.yaw = (start[0] + around * share) % 360
        self.pitch = start[1] + (end[1] - start[1]) * share

    def zoom(self, steps: float) -> None:
        """Come closer, or go away with negative steps."""
        distance = self.distance * ZOOM_STEP**steps
        self.distance = min(max(distance, CLOSEST * self.radius), FARTHEST * self.radius)

    def move(self, dx: float, dy: float, size: Size) -> None:
        """Move the model with the mouse, moved by so many pixels."""
        right, up, _forward = self.axes()
        metres = 2 * self.distance * _TAN / size[1]
        self.target = self.target + (up * dy - right * dx) * metres

    def matrix(self, size: Size) -> np.ndarray:
        """The 4x4 matrix (rows) from the model to the -1..1 cube of OpenGL."""
        right, up, forward = self.axes()
        view = np.eye(4)
        view[:3, :3] = right, up, -forward
        view[:3, 3] = -view[:3, :3] @ self.eye
        near, far = self.distance * 0.02, self.distance + 4 * self.radius
        projection = np.zeros((4, 4))
        projection[0, 0] = size[1] / size[0] / _TAN
        projection[1, 1] = 1 / _TAN
        projection[2, 2] = (far + near) / (near - far)
        projection[2, 3] = 2 * far * near / (near - far)
        projection[3, 2] = -1
        return projection @ view

    def ray(self, x: float, y: float, size: Size) -> tuple[np.ndarray, np.ndarray]:
        """The eye, and the direction from it through a pixel."""
        right, up, forward = self.axes()
        half = size[1] / 2
        across, above = (x - size[0] / 2) / half * _TAN, (half - y) / half * _TAN
        return self.eye, forward + right * across + up * above

    def on_screen(self, places: np.ndarray, size: Size) -> np.ndarray | None:
        """Pixels of places ``(count, 3)``; ``None`` when one is not before the camera."""
        right, up, forward = self.axes()
        away = np.asarray(places, dtype=float) - self.eye
        depth = away @ forward
        if (depth <= self.distance * 1e-3).any():
            return None
        half = size[1] / 2
        x = size[0] / 2 + away @ right / depth / _TAN * half
        y = half - away @ up / depth / _TAN * half
        return np.column_stack([x, y])

    def outline(self, centre: Sequence[float], radius: float, size: Size) -> np.ndarray | None:
        """The silhouette of a sphere in pixels; ``None`` when it reaches behind the camera."""
        centre = np.asarray(centre, dtype=float)
        to_eye = self.eye - centre
        distance = float(np.linalg.norm(to_eye))
        if distance <= radius:
            return None
        normal = to_eye / distance
        offset = radius * radius / distance
        ring = math.sqrt(radius * radius - offset * offset)
        helper = np.array([1.0, 0, 0]) if abs(normal[0]) < 0.9 else np.array([0, 1.0, 0])
        one = np.cross(normal, helper)
        one /= np.linalg.norm(one)
        two = np.cross(normal, one)
        angles = np.arange(OUTLINE_POINTS) * math.tau / OUTLINE_POINTS
        circle = np.cos(angles)[:, None] * one + np.sin(angles)[:, None] * two
        return self.on_screen(centre + normal * offset + circle * ring, size)
