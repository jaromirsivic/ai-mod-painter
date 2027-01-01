"""Do all images of an animation have the same size?

Universal: every image of every frame counts, whatever its name, but those of the
layers the caller leaves out. Only the image headers are read (no decoding), so this is cheap enough
to run with every scan.
"""

from __future__ import annotations

from collections.abc import Collection

from ai_mod_painter.core.image_cache import file_size
from ai_mod_painter.core.library import Animation

Size = tuple[int, int]


def image_sizes(animation: Animation, without: Collection[str] = ()) -> dict[Size, int]:
    """(width, height) -> number of images of that size; unreadable images are left out, and those
    of the layers ``without``."""
    sizes: dict[Size, int] = {}
    for frame in animation.frames:
        for key, path in frame.files.items():
            if key in without:
                continue
            size = file_size(path)
            if not size.isValid() or size.isEmpty():
                continue
            key = (size.width(), size.height())
            sizes[key] = sizes.get(key, 0) + 1
    return sizes


def is_uniform(sizes: dict[Size, int]) -> bool:
    return len(sizes) <= 1


def describe_sizes(sizes: dict[Size, int]) -> str:
    """``1672 x 941 (140), 1920 x 1080 (10)``: the most frequent size first."""
    ordered = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))
    return ", ".join(f"{w} x {h} ({count})" for (w, h), count in ordered)
