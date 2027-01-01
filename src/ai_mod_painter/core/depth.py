"""The distance from the camera stored in a depth image (the renderer's ``.z.png``).

Which file holds it is decided in ``layer_presets.py`` (CLAUDE.md); this module knows only
the format. An RGBA image with 8 bits per channel and the size of the frame holds, per
pixel, the distance from the camera centre in whole centimetres:

- alpha 255: ``R * 65536 + G * 256 + B`` centimetres; ``FF FF FF`` (16 777 215 cm) also
  stands for every larger distance;
- alpha 0 (``FF FF FF 00``): infinity, nothing was hit (the sky).

The image may come premultiplied (the image cache's format): that keeps RGB at alpha 255,
and alpha 0 only needs to be recognised.

A reduced image (:func:`is_reduced`) has every ``n``-th pixel of every ``n``-th row, from the first
one on (:func:`every`). The distances between them are computed from the decoded ones, never from
the colors: see :func:`_between`. The web viewer has its own copy of that,
``viewer-src/src/data/depth.ts``.
"""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QImage

from ai_mod_painter.core.compositor import WORK_FORMAT

MAX_CM = 0xFFFFFF
"""The largest value the format holds; it also stands for every larger distance."""
DEFAULT_STRIDE = 4
MAX_STRIDE = 16
REDUCED = 1.5
"""An image this many times smaller than it should be, or more, is a reduced one. One that only
lacks a few columns or rows is not."""
JUMP = 1.25
"""Where the samples around a pixel differ more than this many times there is an edge."""

Size = tuple[int, int]
"""Width and height."""


def every(pixels: np.ndarray, stride: int) -> np.ndarray:
    """The reduced image: every ``stride``-th pixel of every ``stride``-th row."""
    return pixels[::stride, ::stride]


def reduced_size(size: Size, stride: int) -> Size:
    """The size of what ``every`` makes of an image."""
    return -(-size[0] // stride), -(-size[1] // stride)


def is_reduced(size: Size, whole: Size) -> bool:
    """Whether an image of ``size`` is a reduced one of an image of the size ``whole``."""
    return whole[0] >= REDUCED * size[0] and whole[1] >= REDUCED * size[1]


def distance_cm(image: QImage, x: int, y: int, size: Size | None = None) -> int | None:
    """The distance at pixel ``x, y`` in centimetres; ``None`` for infinity.

    The pixel is one of a picture of ``size``, when that is not the size of the image.
    """
    own = image.width(), image.height()
    if size is not None and is_reduced(own, size):
        cm = _between(_samples(image), np.array([x]), np.array([y]), size)[0, 0]
        return None if np.isinf(cm) else int(cm)
    if size is not None:
        x = min(x * own[0] // size[0], own[0] - 1)
        y = min(y * own[1] // size[1], own[1] - 1)
    rgba = image.pixel(x, y)  # 0xAARRGGBB
    if rgba >> 24 == 0:
        return None
    return rgba & 0xFFFFFF


def distances_m(image: QImage, size: Size | None = None) -> np.ndarray:
    """The distance of every pixel in metres (rows x columns, float32); ``inf`` for infinity.

    Of a reduced image those of every pixel of the picture of ``size``.
    """
    return (_all_cm(image, size) / 100).astype(np.float32)


def enlarged(image: QImage, size: Size) -> QImage:
    """A reduced image in the whole ``size``, as if it had never been reduced."""
    cm = _all_cm(image, size)
    is_finite = np.isfinite(cm)
    rows = np.where(is_finite, cm, 0).astype(np.uint32)
    rows[is_finite] |= 0xFF000000
    height, width = rows.shape
    return QImage(rows.data, width, height, width * 4, WORK_FORMAT).copy()


def _all_cm(image: QImage, size: Size | None) -> np.ndarray:
    samples = _samples(image)
    if size is None or not is_reduced((image.width(), image.height()), size):
        return samples
    return _between(samples, np.arange(size[0]), np.arange(size[1]), size)


def _samples(image: QImage) -> np.ndarray:
    """The distances an image holds, in centimetres (float64); ``inf`` for infinity."""
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    rows = np.frombuffer(image.constBits(), np.uint32).reshape(height, -1)[:, :width]
    return np.where(rows >> 24 == 0, np.inf, rows & 0xFFFFFF)


# --- between the samples of a reduced image ------------------------------------------------


def _step(whole: int, count: int) -> float:
    """How many pixels one sample is from the next one, whether their count was rounded up, as
    ``every`` does, or down. Sure unless there are fewer samples than that."""
    up, down = math.ceil(whole / count), whole // count
    if math.ceil(whole / up) == count:
        return up
    return down if whole // down == count else whole / count


def _weights(share: np.ndarray) -> tuple[np.ndarray, ...]:
    """Of the four samples around a place, ``share`` of the way from the second to the third:
    a Catmull-Rom spline."""
    return (
        ((-0.5 * share + 1) * share - 0.5) * share,
        (1.5 * share - 2.5) * share * share + 1,
        ((-1.5 * share + 2) * share + 0.5) * share,
        (0.5 * share - 0.5) * share * share,
    )


def _between(samples: np.ndarray, xs: np.ndarray, ys: np.ndarray, size: Size) -> np.ndarray:
    """The distances in whole centimetres at the columns ``xs`` and the rows ``ys``, both growing,
    of a picture of ``size`` that ``samples`` are a reduced image of.

    Bicubic, but never beyond the four samples around the pixel: at an edge the curve would swing
    far out, even below zero. The nearest sample is taken where a mean would say nothing: beside
    infinity or ``MAX_CM``, and at a ``JUMP``, where it would be a place between an aircraft and
    what is behind it. A pixel that has a sample gets just that; behind the last one it is repeated.
    """
    height, width = samples.shape
    across = np.minimum(xs / _step(size[0], width), width - 1)
    down = np.minimum(ys / _step(size[1], height), height - 1)
    columns, rows = np.floor(across).astype(int), np.floor(down).astype(int)
    left, top = columns[0], rows[0]
    # Only the samples needed, with one before and two behind them.
    used = samples[
        np.clip(np.arange(top - 1, rows[-1] + 3), 0, height - 1)[:, None],
        np.clip(np.arange(left - 1, columns[-1] + 3), 0, width - 1),
    ]
    is_known = used < MAX_CM
    values = np.where(is_known, used, 0)

    weights = _weights(across - columns)
    lines = sum(values[:, columns - left + i] * weights[i] for i in range(4))
    weights = _weights(down - rows)
    cm = sum(lines[rows - top + i] * weights[i][:, None] for i in range(4))

    # Of every square between four samples.
    corners = [used[1 + i : used.shape[0] - 2 + i, 1 + j : used.shape[1] - 2 + j] for i, j in _FOUR]
    low, high = np.minimum.reduce(corners), np.maximum.reduce(corners)
    is_smooth = high <= JUMP * low
    for i in range(4):
        for j in range(4):
            is_smooth &= is_known[i : used.shape[0] - 3 + i, j : used.shape[1] - 3 + j]

    at = (rows - top)[:, None], columns - left
    cm = np.floor(np.clip(cm, low[at], high[at]) + 0.5)
    nearest = samples[np.floor(down + 0.5).astype(int)[:, None], np.floor(across + 0.5).astype(int)]
    return np.where(is_smooth[at], cm, nearest)


_FOUR = ((0, 0), (0, 1), (1, 0), (1, 1))


def format_distance(cm: int | None) -> str:
    """``2177.29 m``; ``∞`` for infinity; ``≥ 167772.15 m`` at the top of the range."""
    if cm is None:
        return "∞"
    text = f"{cm // 100}.{cm % 100:02d} m"
    return f"≥ {text}" if cm >= MAX_CM else text
