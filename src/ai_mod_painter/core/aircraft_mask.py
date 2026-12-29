"""The aircraft mask: every aircraft of a frame filled with one color of its own.

Knows no file names and no distances: ``draw_mask`` gets the aircraft nearest first, each with its
number in ``PALETTE``, and draws them farthest first, so that a nearer one covers those behind it.
The alpha of the aircraft images is kept. ``visible_rectangles`` says where each of them is seen.

Only aircraft hide each other. The depth image of the whole frame is not asked what else stands
before them, because the renderer writes clouds and thin haze into it like a solid surface: whole
aircraft in plain sight would be missing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from ai_mod_painter.core.compositor import WORK_FORMAT, tint

PALETTE = (
    *("#FF0000", "#3C0FFF", "#00FF00", "#1ED2FF", "#696900"),
    *("#FF78D2", "#78FFB4", "#F0F000", "#0069E1", "#962D2D"),
    *("#FF00FF", "#FF9600", "#FFE1A5", "#009600", "#007869"),
    *("#784B78", "#FF0069", "#D2C3FF", "#871EA5", "#E19696"),
    *("#1E78B4", "#B4D25A", "#FF785A", "#A50069", "#96F0E1"),
)
"""25 colors as far apart as possible in CIELAB, the first ones the farthest."""
OPAQUE = 128
"""The alpha from which a pixel counts as one of the aircraft for its rectangle."""


@dataclass(frozen=True)
class MaskPart:
    """One aircraft image."""

    image: QImage
    color: int
    """The number in ``PALETTE``; beyond its end the colors start again."""


def draw_mask(parts: Sequence[MaskPart], size: QSize) -> QImage:
    """The mask of ``size``. ``parts`` are nearest first; those of another size are stretched."""
    mask = QImage(size, WORK_FORMAT)
    mask.fill(Qt.GlobalColor.transparent)
    painter = QPainter(mask)
    for part in reversed(parts):
        color = QColor(PALETTE[part.color % len(PALETTE)])
        painter.drawImage(0, 0, tint(_of_size(part.image, size), color))
    painter.end()
    return mask


def visible_rectangles(
    parts: Sequence[MaskPart], size: QSize
) -> dict[int, tuple[int, int, int, int]]:
    """Left, top, right and bottom of what the mask shows of each aircraft, by its ``color``.

    In pixels, the last two just outside. An aircraft that is not seen has none.
    """
    covered = np.zeros((size.height(), size.width()), bool)
    seen: dict[int, np.ndarray] = {}
    for part in parts:
        opaque = _alpha(_of_size(part.image, size)) >= OPAQUE
        visible = opaque & ~covered
        seen[part.color] = seen[part.color] | visible if part.color in seen else visible
        covered |= opaque
    found = {}
    for color, pixels in seen.items():
        rows, columns = (np.flatnonzero(pixels.any(axis)) for axis in (1, 0))
        if rows.size:
            ends = (columns[0], rows[0], columns[-1] + 1, rows[-1] + 1)
            found[color] = tuple(int(end) for end in ends)
    return found


def _of_size(image: QImage, size: QSize) -> QImage:
    if image.size() == size:
        return image
    return image.scaled(
        size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    )


def _alpha(image: QImage) -> np.ndarray:
    image = image.convertToFormat(QImage.Format.Format_Alpha8)
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), -1)
    return rows[:, : image.width()].copy()
