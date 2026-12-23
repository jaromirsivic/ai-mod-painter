"""Simulated camera focus: sharp around one distance, blurred in front of it and behind it.

Knows no file names; the distances come from ``depth.distances_m``. With the focus at
``S`` metres and the spread ``q`` everything from ``S / q`` to ``S * q`` stays sharp.
Beyond that the blur radius grows like a lens does it, as a share of the largest one:

- behind: ``1 - (S * q) / d``;
- in front: ``(S / q) / d - 1``, at most 1.

A real lens has nearly everything sharp at hundreds of metres, so the largest radius is a
fixed share of the image width instead (:data:`MAX_RADIUS`).

The blur is a disc in linear light. The image is blurred with a few radii and every pixel
is mixed from the two nearest ones; large radii are computed in a smaller image. Sharp
things do not bleed into the blurred background, while a blurred foreground does spread
over what is behind it.
"""

from __future__ import annotations

import math
import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PySide6.QtGui import QImage

from ai_mod_painter.core.compositor import WORK_FORMAT

INFINITY_STEP = 201
"""The last position of the focus slider: infinity. 0 to 200 are 1 m to 10 km."""
FARTHEST = 10_000.0
"""The largest finite focus in metres; at infinity the sharp part starts at this / spread."""
SPREAD_STEPS = 100
MIN_SPREAD = 1.05
MAX_SPREAD = 20.0
DEFAULT_FOCUS_STEP = 100  # 100 m
DEFAULT_SPREAD_STEP = 37  # 1.25

MAX_RADIUS = 0.0084
"""The largest blur radius as a share of the image width (14 px at 1672 px)."""
RADIUS_STEP = 1.6  # each blurred copy has this many times the radius of the one before
SMALL_RADIUS = 4.0  # px; larger discs are computed in a halved image (or quartered, ...)
GAMMA = 2.2
EPSILON = 1e-3

_WORKERS = min(6, os.cpu_count() or 1)
_BANDS = 12
_pool = ThreadPoolExecutor(_WORKERS, thread_name_prefix="focus")
cv2.setNumThreads(2)  # the copies are already made side by side; more threads only compete
_TO_LINEAR = (np.arange(256, dtype=np.float32) / 255) ** GAMMA
_FROM_LINEAR = (np.linspace(0, 1, 4096) ** (1 / GAMMA) * 255 + 0.5).astype(np.uint8)


# --- slider positions --------------------------------------------------------------------


def focus_distance(step: int) -> float:
    """Metres for a focus slider position, logarithmic; ``inf`` at the last one."""
    if step >= INFINITY_STEP:
        return math.inf
    return FARTHEST ** (max(step, 0) / (INFINITY_STEP - 1))


def spread_factor(step: int) -> float:
    """The spread for a slider position: every step widens the sharp part by the same share."""
    low, high = math.log(MIN_SPREAD), math.log(MAX_SPREAD)
    share = min(max(step, 0), SPREAD_STEPS) / SPREAD_STEPS
    return math.exp(low * (high / low) ** share)


def sharp_range(focus: float, spread: float) -> tuple[float, float]:
    """The nearest and the farthest sharp distance in metres."""
    if math.isinf(focus):
        return FARTHEST / spread, math.inf
    return focus / spread, focus * spread


def _number_and_unit(metres: float) -> tuple[str, str]:
    if math.isinf(metres):
        return "∞", ""
    value, unit = (metres, "m") if metres < 999.5 else (metres / 1000, "km")
    return (f"{value:.1f}" if value < 9.95 else f"{value:.0f}"), unit


def format_metres(metres: float) -> str:
    """``3.2 m``, ``133 m``, ``2.5 km`` or ``∞``."""
    return " ".join(_number_and_unit(metres)).strip()


def format_range(near: float, far: float) -> str:
    """``106 – 166 m``, ``800 m – 1.3 km`` or ``8.0 km – ∞``."""
    number, unit = _number_and_unit(near)
    far_unit = _number_and_unit(far)[1]
    start = number if unit == far_unit else f"{number} {unit}"
    return f"{start} – {format_metres(far)}"


# --- blur --------------------------------------------------------------------------------


def _disc(radius: float) -> np.ndarray:
    n = math.ceil(radius)
    y, x = np.mgrid[-n : n + 1, -n : n + 1]
    kernel = np.clip(radius + 0.5 - np.hypot(x, y), 0, 1).astype(np.float32)
    return kernel / kernel.sum()


def _blur(pixels: np.ndarray, radius: float) -> np.ndarray:
    scale = 1
    while radius / scale > SMALL_RADIUS:
        scale *= 2
    height, width = pixels.shape[:2]
    if scale > 1:
        size = (math.ceil(width / scale), math.ceil(height / scale))
        pixels = cv2.resize(pixels, size, interpolation=cv2.INTER_AREA)
    pixels = cv2.filter2D(pixels, -1, _disc(radius / scale), borderType=cv2.BORDER_REPLICATE)
    if scale > 1:
        pixels = cv2.resize(pixels, (width, height), interpolation=cv2.INTER_LINEAR)
    return pixels


def _radii(largest: float) -> list[float]:
    """The radii of the blurred copies, smallest first, ending with ``largest``."""
    radii = []
    radius = 1.0
    while radius < largest:
        radii.append(radius)
        radius *= RADIUS_STEP
    return [*radii, largest]


def _mix(
    sharp: np.ndarray, copies: Sequence[np.ndarray], radii: Sequence[float], radius: np.ndarray
) -> np.ndarray:
    """Every pixel from the two copies whose radii are the nearest to its own ``radius``."""
    result = sharp.copy()
    height = result.shape[0]

    def band(index: int) -> None:
        rows = slice(height * index // _BANDS, height * (index + 1) // _BANDS)
        below = 0.0
        for copy, above in zip(copies, radii, strict=True):
            share = np.clip((radius[rows] - below) / (above - below), 0, 1)[..., None]
            result[rows] += (copy[rows] - result[rows]) * share
            below = above

    list(_pool.map(band, range(_BANDS)))
    return result


def _blur_behind(pixels: np.ndarray, radius: np.ndarray, radii: Sequence[float]) -> np.ndarray:
    def copy(r: float) -> np.ndarray:
        # Only what is blurred itself takes part: sharp things do not bleed out.
        weight = np.clip(radius / (0.5 * r), 0, 1)
        # (Where nothing does, the copy is black, but there the radius is 0 and it is unused.)
        blurred = _blur(pixels * weight[..., None], r)
        blurred /= np.maximum(_blur(weight, r), EPSILON)[..., None]
        return blurred

    return _mix(pixels, list(_pool.map(copy, radii)), radii, radius)


def _spread_in_front(radius: np.ndarray, largest: float) -> np.ndarray:
    """The radius in front, reaching over the edge of the foreground."""
    height, width = radius.shape
    scale = max(1, min(4, int(largest / 2)))
    small = cv2.resize(
        radius,
        (math.ceil(width / scale), math.ceil(height / scale)),
        interpolation=cv2.INTER_AREA,
    )
    n = math.ceil(largest / scale)
    grown = cv2.dilate(small, np.ones((2 * n + 1, 2 * n + 1), np.uint8))
    grown = cv2.resize(_blur(grown, largest / scale), (width, height))
    return np.maximum(radius, np.clip(2 * grown - largest, 0, largest))


def _blur_in_front(pixels: np.ndarray, radius: np.ndarray, radii: Sequence[float]) -> np.ndarray:
    copies = list(_pool.map(lambda r: _blur(pixels, r), radii))
    return _mix(pixels, copies, radii, radius)


# --- images ------------------------------------------------------------------------------


def _pixels(image: QImage) -> np.ndarray:
    """BGRA rows of an ARGB32 image; a view, valid only as long as ``image``."""
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), -1)
    return rows[:, : image.width() * 4].reshape(image.height(), image.width(), 4)


def _focused(
    bgra: np.ndarray, distances: np.ndarray, near: float, far: float
) -> tuple[np.ndarray, np.ndarray]:
    """The refocused pixels, and the blur radius each of them got (0: untouched)."""
    largest = max(bgra.shape[1] * MAX_RADIUS, 1.0)
    inverse = 1 / np.maximum(distances, 0.01)  # infinity gives 0
    front = np.clip(near * inverse - 1, 0, 1) * np.float32(largest)
    if math.isinf(far):
        behind = np.zeros_like(front)
    else:
        behind = np.clip(1 - far * inverse, 0, 1) * np.float32(largest)

    opaque = bool((bgra[..., 3] == 255).all())
    pixels = _TO_LINEAR[bgra[..., :3]]
    if not opaque:  # colors weighted by alpha, with alpha as the fourth channel
        alpha = bgra[..., 3:].astype(np.float32) / 255
        pixels = np.concatenate([pixels * alpha, alpha], axis=2)

    radii = _radii(largest)
    if behind.any():
        pixels = _blur_behind(pixels, behind, radii)
    if front.any():
        front = _spread_in_front(front, largest)
        pixels = _blur_in_front(pixels, front, radii)

    result = np.empty_like(bgra)
    result[..., 3] = 255
    if not opaque:
        alpha = np.clip(pixels[..., 3:], 0, 1)
        result[..., 3:] = (alpha * 255 + 0.5).astype(np.uint8)
        pixels = pixels[..., :3] / np.maximum(alpha, EPSILON)
    result[..., :3] = _FROM_LINEAR[(np.clip(pixels, 0, 1) * 4095 + 0.5).astype(np.uint16)]
    return result, np.maximum(front, behind)


def refocus(
    image: QImage, distances: np.ndarray, focus: float, spread: float, preview: bool = False
) -> QImage:
    """``image`` as if focused at ``focus`` metres; pixels in the sharp part do not change.

    ``distances`` in metres are matched to the image when the sizes differ. ``preview``
    computes the blur at half the size, several times faster; the result is as large as
    ``image`` and the sharp part is still exact.
    """
    source = image.convertToFormat(QImage.Format.Format_ARGB32)
    bgra = _pixels(source)
    height, width = bgra.shape[:2]
    near, far = sharp_range(focus, spread)

    size = (max(width // 2, 1), max(height // 2, 1)) if preview else (width, height)
    work = bgra if size == (width, height) else cv2.resize(bgra, size, interpolation=cv2.INTER_AREA)
    if distances.shape != (size[1], size[0]):
        # The nearest value: a mix of two distances would be a distance of neither.
        distances = cv2.resize(distances, size, interpolation=cv2.INTER_NEAREST)
    result, radius = _focused(work, distances, near, far)
    if work is not bgra:
        result = cv2.resize(result, (width, height), interpolation=cv2.INTER_LINEAR)
        radius = cv2.resize(radius, (width, height), interpolation=cv2.INTER_LINEAR)
    result = np.where(radius[..., None] > 0, result, bgra)

    result = np.ascontiguousarray(result)
    out = QImage(result.data, width, height, width * 4, QImage.Format.Format_ARGB32)
    return out.convertToFormat(WORK_FORMAT)
