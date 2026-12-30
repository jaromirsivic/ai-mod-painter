"""The texts of the status line under the image.

::

    zoom 59 % | FOV 80° | X: 836, Y: 470 | #6E8FB4FF | distance 2177.29 m from camera

After them come the sizes of the rectangles drawn. What is missing takes its separator with it:
every value but the zoom begins with one (``following``). The web viewer has the same line and its
own copy of this module, ``viewer-src/src/data/status.ts``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ai_mod_painter.core.depth import format_distance
from ai_mod_painter.core.keypoints import Box

BOXES_NAMED = 3
"""Of more rectangles than this the status line only counts the rest."""
SEPARATOR = " | "
LONGEST_PIXEL = " | X: 0000, Y: 0000 | #DDDDDDDD | distance 00000.00 m from camera"
"""The place kept for the pixel, so that what follows stays where it is as the mouse moves."""


def _whole(value: float) -> int:
    """Rounded, a half up as in JavaScript."""
    return math.floor(value + 0.5)


def format_zoom(zoom: float) -> str:
    percent = zoom * 100
    return f"zoom {_whole(percent * 10) / 10 if percent < 10 else _whole(percent)} %"


def following(text: str) -> str:
    """A text to stand after another one."""
    return SEPARATOR + text if text else ""


def format_pixel(x: int, y: int, rgba: Sequence[int]) -> str:
    color = "".join(f"{value:02X}" for value in rgba)
    return f"X: {x}, Y: {y}{SEPARATOR}#{color}"


def format_pixel_distance(cm: int | None) -> str:
    """Of the depth image, ``None`` for infinity."""
    return f"distance {format_distance(cm)} from camera"


def format_fov(fov: Sequence[float]) -> str:
    """The diagonal field of view in whole degrees, of the horizontal and the vertical one."""
    width, height = (math.tan(math.radians(angle) / 2) for angle in fov)
    return f"FOV {_whole(math.degrees(2 * math.atan(math.hypot(width, height))))}°"


def format_boxes(boxes: Sequence[Box], image_size: tuple[int, int]) -> str:
    """The sizes of the rectangles drawn, in whole pixels of the image, also beside it.

    Of several the first ``BOXES_NAMED``, with the aircraft: those in the image before those
    beside it, and the nearest one first as ``project`` gives them.
    """
    sizes = [
        (box.aircraft, f"{_whole(box.right - box.left)} x {_whole(box.bottom - box.top)}")
        for box in sorted(boxes, key=lambda box: not box.reaches_into(image_size))
    ]
    if not sizes:
        return ""
    if len(sizes) == 1:
        return f"rectangle {sizes[0][1]} px"
    named = ", ".join(f"{aircraft} {size}" for aircraft, size in sizes[:BOXES_NAMED])
    more = f"  +{len(sizes) - BOXES_NAMED}" if len(sizes) > BOXES_NAMED else ""
    return f"rectangles: {named} px{more}"
