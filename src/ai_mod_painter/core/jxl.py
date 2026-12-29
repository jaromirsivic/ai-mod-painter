"""Writes pictures as JPEG XL. Knows no file names and needs no Qt.

The effort is a trade of time for size, measured on renders of 1672 x 941: lossy pictures do not
get smaller above 5, lossless ones are about 7 % smaller at 7 than at 5.
"""

from __future__ import annotations

import imagecodecs
import numpy as np

LOSSLESS = 101
"""What the library takes any ``level`` above 100 for."""
LOSSY_EFFORT = 5
LOSSLESS_EFFORT = 7


def encode(pixels: np.ndarray, quality: int | None) -> bytes:
    """A gray, RGB or RGBA picture (rows x columns x channels, not premultiplied) as JPEG XL.

    ``quality`` is 1 to 100 as for a JPEG; 90 is visually lossless. ``None`` is lossless: every
    value comes back as it was, also the color of a fully transparent pixel.
    """
    if quality is not None and not 1 <= quality <= 100:
        raise ValueError(f"the quality is 1 to 100, not {quality}")
    return imagecodecs.jpegxl_encode(
        np.ascontiguousarray(pixels),
        level=LOSSLESS if quality is None else quality,
        effort=LOSSLESS_EFFORT if quality is None else LOSSY_EFFORT,
        numthreads=1,  # the export runs several processes
    )
