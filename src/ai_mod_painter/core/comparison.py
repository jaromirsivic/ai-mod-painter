"""Compares the photo made of a render with the render: a picture to look at, and the shift.

Knows no file names. The aircraft image has the size of the render and is transparent beside
the aircraft; its alpha gives the outline. A photo of a slightly other size is stretched to
that of the render.

The shift is where the edges of the render around the aircraft fit those of the photo best.
It is that of the whole aircraft: a part that moved alone, or was made up, does not show in it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ai_mod_painter.core import jxl
from ai_mod_painter.core.keypoints import Box

CELL = 760
"""Width and greatest height of one of the four images of a picture."""
GAP = 6
TITLE = 26
MARK = (255, 0, 255)
"""Magenta, as BGR: rare on aircraft and in landscapes."""
BACKGROUND = 40
MIN_MARGIN = 12
MIN_SEARCH, MAX_SEARCH = 6, 40
"""How far the shift is looked for, in pixels; between them 6 % of the aircraft."""
MIN_SIDE = 8
"""A smaller area says nothing about the shift."""

Area = tuple[int, int, int, int]
"""Left, top, right, bottom."""


class ComparisonError(Exception):
    """An image that cannot be compared; the message is for the user."""


@dataclass(frozen=True)
class Comparison:
    picture: np.ndarray
    """Top left the aircraft in the render, top right in the photo, bottom left the same with
    the outline from the render, bottom right the whole photo with the aircraft marked."""
    seen: int
    """The longer side of the aircraft within the image, in pixels."""
    shift: float | None
    """How far the aircraft moved, in % of ``seen``; ``None`` when that cannot be measured."""


def read_image(path: Path, flags: int = cv2.IMREAD_COLOR) -> np.ndarray:
    """Like ``cv2.imread``, which cannot read every path on Windows, nor JPEG XL."""
    try:
        if Path(path).suffix.casefold() == ".jxl":
            image = _read_jxl(path, flags)
        else:
            image = cv2.imdecode(np.fromfile(path, np.uint8), flags)
    except (OSError, ValueError, cv2.error):
        image = None
    if image is None:
        raise ComparisonError(f"{Path(path).name} cannot be read")
    return image


def _read_jxl(path: Path, flags: int) -> np.ndarray:
    image = jxl.decode(Path(path).read_bytes())
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.shape[2] == 4 and flags == cv2.IMREAD_UNCHANGED:
        return cv2.cvtColor(image, cv2.COLOR_RGBA2BGRA)
    return cv2.cvtColor(image[..., :3], cv2.COLOR_RGB2BGR)


def compare(render: Path, photo: Path, aircraft: Path, box: Box) -> Comparison:
    """``box`` goes around the aircraft in pixels of the render. Raises ``ComparisonError``."""
    before = read_image(render)
    height, width = before.shape[:2]
    after = _fitted(read_image(photo), width, height, cv2.INTER_AREA)
    mask = _fitted(_opaque(aircraft), width, height, cv2.INTER_NEAREST)
    area = (
        max(round(box.left), 0),
        max(round(box.top), 0),
        min(round(box.right), width),
        min(round(box.bottom), height),
    )
    if area[0] >= area[2] or area[1] >= area[3]:
        raise ComparisonError("the aircraft lies beside the image")
    seen = max(area[2] - area[0], area[3] - area[1])
    moved = _moved(before, after, mask, area, seen)
    shift = None if moved is None else round(100 * moved / seen, 1)
    return Comparison(_picture(before, after, mask, area, seen), seen, shift)


def _fitted(image: np.ndarray, width: int, height: int, how: int) -> np.ndarray:
    if image.shape[:2] == (height, width):
        return image
    return cv2.resize(image, (width, height), interpolation=how)


def _opaque(path: Path) -> np.ndarray:
    image = read_image(path, cv2.IMREAD_UNCHANGED)
    if image.ndim != 3 or image.shape[2] != 4:
        raise ComparisonError(f"{Path(path).name} has no transparency")
    return (image[:, :, 3] > np.iinfo(image.dtype).max // 2).astype(np.uint8)


# --- the shift ------------------------------------------------------------------------------


def _edges(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray = cv2.GaussianBlur(gray, (0, 0), 0.8)
    return cv2.magnitude(cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1))


def _moved(
    before: np.ndarray, after: np.ndarray, mask: np.ndarray, area: Area, seen: int
) -> float | None:
    """The distance in pixels."""
    reach = max(MIN_SEARCH, min(MAX_SEARCH, int(0.06 * seen)))
    height, width = mask.shape
    left, top = max(area[0] - 3, reach), max(area[1] - 3, reach)
    right, bottom = min(area[2] + 3, width - reach), min(area[3] + 3, height - reach)
    if min(right - left, bottom - top) < MIN_SIDE:
        return None
    # Only the part that is needed, with room for the filters.
    x, y = max(left - reach - 4, 0), max(top - reach - 4, 0)
    part = np.s_[y : bottom + reach + 4, x : right + reach + 4]
    old, new = _edges(before[part]), _edges(after[part])
    left, top, right, bottom = left - x, top - y, right - x, bottom - y
    near = cv2.dilate(mask[part], np.ones((5, 5), np.uint8))[top:bottom, left:right]
    sample = old[top:bottom, left:right]
    if not (sample * near).any():
        return None
    fits = cv2.matchTemplate(
        new[top - reach : bottom + reach, left - reach : right + reach],
        sample,
        cv2.TM_CCORR_NORMED,
        mask=near.astype(np.float32),
    )
    fits[~np.isfinite(fits)] = -1  # nothing but one color there
    dy, dx = np.unravel_index(int(fits.argmax()), fits.shape)
    return math.hypot(dx - reach, dy - reach)


# --- the picture ----------------------------------------------------------------------------


def _picture(
    before: np.ndarray, after: np.ndarray, mask: np.ndarray, area: Area, seen: int
) -> np.ndarray:
    height, width = mask.shape
    margin = max(MIN_MARGIN, seen // 5)
    left, top = max(area[0] - margin, 0), max(area[1] - margin, 0)
    right, bottom = min(area[2] + margin, width), min(area[3] + margin, height)
    part = np.s_[top:bottom, left:right]
    scale = CELL / max(right - left, bottom - top)
    # Enlarged without smoothing, so that single pixels can be told apart.
    how = cv2.INTER_NEAREST if scale > 1 else cv2.INTER_AREA
    size = (max(1, round((right - left) * scale)), max(1, round((bottom - top) * scale)))
    old, new = (cv2.resize(image[part], size, interpolation=how) for image in (before, after))
    outline = new.copy()
    shape = cv2.resize(mask[part], size, interpolation=cv2.INTER_NEAREST)
    lines, _ = cv2.findContours(shape, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(outline, lines, -1, MARK, 1)

    small = CELL / max(width, height)
    whole = cv2.resize(
        after,
        (max(1, round(width * small)), max(1, round(height * small))),
        interpolation=cv2.INTER_AREA,
    )
    corners = [round(value * small) for value in area]
    cv2.rectangle(whole, tuple(corners[:2]), tuple(corners[2:]), MARK, 1)

    rows = [
        _row(("render", old), ("photo", new)),
        _row(("photo + outline of the render", outline), ("whole photo", whole)),
    ]
    return np.vstack(rows)


def _row(*cells: tuple[str, np.ndarray]) -> np.ndarray:
    height = max(image.shape[0] for _title, image in cells)
    row = np.full((TITLE + height + GAP, 2 * CELL + GAP, 3), BACKGROUND, np.uint8)
    for i, (title, image) in enumerate(cells):
        x = i * (CELL + GAP)
        cv2.putText(row, title, (x + 4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,) * 3, 1)
        row[TITLE : TITLE + image.shape[0], x : x + image.shape[1]] = image
    return row
