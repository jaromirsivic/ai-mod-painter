"""The pictures of a frame as Export and Compress write them: their pixels and how they are packed.

Both use the same, so Export can copy what Compress made. Every picture gets the whole size of the
scene and the copyright and the license, ``RIGHTS``, in its metadata.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from ai_mod_painter.core.depth import is_reduced
from ai_mod_painter.core.frame_mask import FrameMask, frame_mask
from ai_mod_painter.core.image_cache import decode
from ai_mod_painter.core.jxl import Rights, encode
from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.layer_presets import DEPTH_LAYER, MASK_LAYER
from ai_mod_painter.core.library import Frame

RIGHTS = Rights(
    copyright="www.pilandrome.com",
    license="CC0 1.0 Universal",
    license_url="https://creativecommons.org/publicdomain/zero/1.0/",
)
"""In the metadata of every picture. The license is the one in ``html/LICENSE.txt``."""


class PictureError(Exception):
    """Why a picture cannot be made; the message is for the user."""


@dataclass(frozen=True)
class Quality:
    lossless: bool
    percent: int = 90
    """Of a lossy picture."""

    def level(self) -> int | None:
        return None if self.lossless else self.percent

    def __str__(self) -> str:
        return "lossless" if self.lossless else f"lossy {self.percent} %"


PHOTO_QUALITY = Quality(lossless=False)
RENDER_QUALITY = Quality(lossless=False)
DEPTH_QUALITY = Quality(lossless=True)
"""A distance is one number in three color channels: lossy ones are wrong by kilometres."""
MASK_QUALITY = Quality(lossless=True)
"""Its colors are those of the palette, and it is the smaller one so."""


def pack(pixels: np.ndarray, quality: Quality) -> bytes:
    """The content of the file of a picture."""
    return encode(pixels, quality.level(), RIGHTS)


def pixels_of(path: Path) -> np.ndarray:
    """The values of an image file as they are, in the order R, G, B, alpha."""
    # OpenCV opens no path with other than ASCII letters on Windows, so it gets the content.
    data = np.frombuffer(path.read_bytes(), np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED) if data.size else None
    if image is None:
        raise PictureError(f"cannot read {path.name} in {path.parent.name}")
    if image.ndim == 3:
        code = cv2.COLOR_BGRA2RGBA if image.shape[2] == 4 else cv2.COLOR_BGR2RGB
        image = cv2.cvtColor(image, code)
    return image


def filled_up(pixels: np.ndarray, size: tuple[int, int], name: str) -> np.ndarray:
    """A smaller image in the whole ``size``: its last column, then its last row are repeated.

    Raises ``PictureError`` for a larger one; ``name`` is for the message.
    """
    height, width = pixels.shape[:2]
    if width > size[0] or height > size[1]:
        raise PictureError(f"{name} is {width} x {height}, larger than {size[0]} x {size[1]}")
    if (width, height) == size:
        return pixels
    room = [(0, size[1] - height), (0, size[0] - width), (0, 0)]
    return np.pad(pixels, room[: pixels.ndim], mode="edge")


def whole_depth(pixels: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """The depth image in the whole ``size``. Raises ``PictureError`` also for one that is a reduced
    image already: repeating its edge would fill most of it with one distance."""
    height, width = pixels.shape[:2]
    if is_reduced((width, height), size):
        raise PictureError(
            f"{DEPTH_LAYER} is {width} x {height}, much smaller than {size[0]} x {size[1]}"
        )
    return filled_up(pixels, size, DEPTH_LAYER)


def missing_in(pixels: np.ndarray, size: tuple[int, int]) -> tuple[int, int]:
    """How many columns and rows an image lacks to ``size``."""
    return size[0] - pixels.shape[1], size[1] - pixels.shape[0]


def mask_of(frame: Frame, library: KeypointLibrary | None) -> FrameMask:
    """The aircraft mask of a frame, drawn from the images of single aircraft.

    Raises ``PictureError`` when one is missing. A ``mask.jxl`` an interrupted compression may have
    left is not used: it does not say where each aircraft is.
    """
    files = {key: path for key, path in frame.files.items() if key != MASK_LAYER}
    frame = Frame(frame.name, frame.path, files)

    def image_of(path: Path) -> QImage | None:
        image = decode(path)
        return None if image.isNull() else image

    mask = frame_mask(frame, library, image_of)
    if mask.problems:
        raise PictureError("mask: " + "; ".join(mask.problems))
    return mask


def mask_pixels(mask: FrameMask, size: tuple[int, int]) -> np.ndarray:
    """The mask as RGBA."""
    image = mask.draw(QSize(*size)).convertToFormat(QImage.Format.Format_RGBA8888)
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), -1)
    return rows[:, : image.width() * 4].reshape(image.height(), image.width(), 4).copy()
