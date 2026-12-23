"""The aircraft mask: every aircraft of a frame filled with one color of its own.

Knows no file names and no distances of whole aircraft: ``draw_mask`` gets the aircraft
nearest first, each with its number in ``PALETTE``, and draws them farthest first, so that a
nearer one covers those behind it. The alpha of the aircraft images is kept.

A pixel of an aircraft is left out when the depth image of the whole frame is more than
``HIDDEN_TOLERANCE_M`` nearer there than the aircraft's own depth image (both decoded by
``depth.py``): something stands before it. Clouds and fog count too, because the renderer
writes them into the depth image like a solid surface. Half transparent pixels at the outline
have no depth of their own and follow the nearest pixel that has one.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from ai_mod_painter.core.compositor import WORK_FORMAT, tint
from ai_mod_painter.core.depth import distances_m

HIDDEN_TOLERANCE_M = 1.0
"""A surface less than this before the aircraft does not hide it."""

PALETTE = (
    *("#FF0000", "#3C0FFF", "#00FF00", "#1ED2FF", "#696900"),
    *("#FF78D2", "#78FFB4", "#F0F000", "#0069E1", "#962D2D"),
    *("#FF00FF", "#FF9600", "#FFE1A5", "#009600", "#007869"),
    *("#784B78", "#FF0069", "#D2C3FF", "#871EA5", "#E19696"),
    *("#1E78B4", "#B4D25A", "#FF785A", "#A50069", "#96F0E1"),
)
"""25 colors as far apart as possible in CIELAB, the first ones the farthest."""


@dataclass(frozen=True)
class MaskPart:
    """One aircraft image; without ``depth`` it is drawn whole."""

    image: QImage
    depth: QImage | None
    color: int
    """The number in ``PALETTE``; beyond its end the colors start again."""


def draw_mask(
    parts: Sequence[MaskPart], scene_depth: QImage | None, size: QSize
) -> tuple[QImage, list[bool]]:
    """The mask of ``size``, and for each part whether all of it is hidden.

    ``parts`` are nearest first. ``scene_depth`` is the depth image of the whole frame; without
    it nothing is hidden. Images of another size are stretched to ``size``.
    """
    mask = QImage(size, WORK_FORMAT)
    mask.fill(Qt.GlobalColor.transparent)
    gone = [False] * len(parts)
    painter = QPainter(mask)
    for i in reversed(range(len(parts))):
        part = parts[i]
        image = _stretched(part.image, size, Qt.TransformationMode.SmoothTransformation)
        area = _opaque_area(image)
        if area.isEmpty():
            continue
        cut = image.copy(area)
        if part.depth is not None and scene_depth is not None:
            own, scene = (_distances(d, size, area) for d in (part.depth, scene_depth))
            gone[i] = _hide(cut, own, scene)
        painter.drawImage(area.topLeft(), tint(cut, QColor(PALETTE[part.color % len(PALETTE)])))
    painter.end()
    return mask, gone


def _stretched(image: QImage, size: QSize, mode: Qt.TransformationMode) -> QImage:
    if image.size() != size:
        image = image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, mode)
    return image.convertToFormat(WORK_FORMAT)


def _distances(depth: QImage, size: QSize, area: QRect) -> np.ndarray:
    """The distances in ``area``; neighbouring values are never mixed."""
    fast = Qt.TransformationMode.FastTransformation
    return distances_m(_stretched(depth, size, fast).copy(area))


def _pixels(image: QImage) -> np.ndarray:
    """The pixels (``0xAARRGGBB``) of an image in ``WORK_FORMAT``; writing changes the image."""
    rows = np.frombuffer(image.bits(), np.uint32).reshape(image.height(), -1)
    return rows[:, : image.width()]


def _opaque_area(image: QImage) -> QRect:
    """The smallest rectangle around the pixels that are not fully transparent."""
    rows = np.frombuffer(image.constBits(), np.uint32).reshape(image.height(), -1)
    alpha = (rows[:, : image.width()] >> 24).astype(np.uint8)
    return QRect(*cv2.boundingRect(alpha))


def _hide(image: QImage, own: np.ndarray, scene: np.ndarray) -> bool:
    """Clear the pixels of ``image`` with something before them; ``True`` when none is left."""
    known = np.isfinite(own)
    if not known.any():
        return False
    hidden = np.zeros(own.shape, bool)
    hidden[known] = scene[known] < own[known] - HIDDEN_TOLERANCE_M
    if not hidden.any():
        return False
    # Every pixel gets the label of the nearest known one (known pixels are the zeros).
    _, labels = cv2.distanceTransformWithLabels(
        (~known).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
    )
    hidden_label = np.zeros(labels.max() + 1, bool)
    hidden_label[labels[known]] = hidden[known]
    pixels = _pixels(image)
    pixels[hidden_label[labels]] = 0
    return not pixels.any()
