"""The distance from the camera stored in a depth image (the renderer's ``.z.png``).

Which file holds it is decided in ``layer_presets.py`` (CLAUDE.md); this module knows only
the format. An RGBA image with 8 bits per channel and the size of the frame holds, per
pixel, the distance from the camera centre in whole centimetres:

- alpha 255: ``R * 65536 + G * 256 + B`` centimetres; ``FF FF FF`` (16 777 215 cm) also
  stands for every larger distance;
- alpha 0 (``FF FF FF 00``): infinity, nothing was hit (the sky).

The image may come premultiplied (the image cache's format): that keeps RGB at alpha 255,
and alpha 0 only needs to be recognised.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtGui import QImage

MAX_CM = 0xFFFFFF
"""The largest value the format holds; it also stands for every larger distance."""


def distance_cm(image: QImage, x: int, y: int) -> int | None:
    """The distance at pixel ``x, y`` in centimetres; ``None`` for infinity."""
    rgba = image.pixel(x, y)  # 0xAARRGGBB
    if rgba >> 24 == 0:
        return None
    return rgba & 0xFFFFFF


def distances_m(image: QImage) -> np.ndarray:
    """The distance of every pixel in metres (rows x columns, float32); ``inf`` for infinity."""
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), np.uint32).reshape(height, -1)[:, :width]
    metres = (rows & 0xFFFFFF).astype(np.float32) / 100
    metres[rows >> 24 == 0] = np.inf
    return metres


def format_distance(cm: int | None) -> str:
    """``2177.29 m``; ``∞`` for infinity; ``≥ 167772.15 m`` at the top of the range."""
    if cm is None:
        return "∞"
    text = f"{cm // 100}.{cm % 100:02d} m"
    return f"≥ {text}" if cm >= MAX_CM else text
