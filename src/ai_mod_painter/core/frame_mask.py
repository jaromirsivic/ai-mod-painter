"""What the aircraft mask of a frame is made of: its images, their colors and what is wrong.

The mask on screen (M) and the exported one both come from here, so they are the same. The nearest
aircraft gets the first color of the palette. A compressed frame has the mask as an image, which is
taken as it is. ``aircraft_mask.py`` draws the mask,
``layer_presets.py`` knows which images it needs and ``keypoints.py`` the distances.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage

from ai_mod_painter.core.aircraft_mask import PALETTE, MaskPart, draw_mask, visible_rectangles
from ai_mod_painter.core.keypoints import (
    SCENE_FILE,
    KeypointError,
    KeypointLibrary,
    aircraft_distances,
    read_scene,
)
from ai_mod_painter.core.layer_presets import MASK_LAYER, AircraftFile, aircraft_files
from ai_mod_painter.core.library import Frame


@dataclass
class FrameMask:
    parts: list[MaskPart] = field(default_factory=list)
    """Nearest first."""
    image: QImage | None = None
    """The mask itself, of a compressed frame, instead of ``parts`` and ``ids``."""
    ids: list[str] = field(default_factory=list)
    """The aircraft by their color, in lower case."""
    notes: list[str] = field(default_factory=list)
    """For the user, in the order they were found."""
    problems: list[str] = field(default_factory=list)
    """Those of the ``notes`` that say something is missing or cannot be read."""

    def draw(self, size: QSize) -> QImage:
        if self.image is None:
            return draw_mask(self.parts, size)
        if self.image.size() == size:
            return self.image
        return self.image.scaled(
            size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
        )

    def rectangles(self, size: QSize) -> dict[str, tuple[int, int, int, int]]:
        """Where the aircraft are seen in the mask, by their ``id`` (``visible_rectangles``)."""
        return {self.ids[c]: box for c, box in visible_rectangles(self.parts, size).items()}

    def _problem(self, text: str) -> None:
        self.notes.append(text)
        self.problems.append(text)


def mask_paths(frame: Frame) -> list[Path]:
    """The images ``frame_mask`` asks for."""
    if MASK_LAYER in frame.files:
        return [frame.files[MASK_LAYER]]
    return [file.image for file in aircraft_files(frame)]


def frame_mask(
    frame: Frame, library: KeypointLibrary | None, image_of: Callable[[Path], QImage | None]
) -> FrameMask:
    """``image_of`` gives a decoded image, or ``None`` for one that cannot be read."""
    mask = FrameMask()
    if MASK_LAYER in frame.files:
        mask.image = image_of(frame.files[MASK_LAYER])
        if mask.image is None:
            mask._problem(f"cannot read {frame.files[MASK_LAYER].name}")
        return mask
    files = _nearest_first(frame, library, mask)
    colors: dict[str, int] = {}
    for file in files:  # images of one aircraft share its color
        colors.setdefault(file.id, len(colors))
    mask.ids = list(colors)
    if len(colors) > len(PALETTE):
        mask.notes.append(f"more than {len(PALETTE)} aircraft, colors repeat")
    for file in files:
        image = image_of(file.image)
        if image is None:
            mask._problem(f"cannot read {file.image.name}")
        else:
            mask.parts.append(MaskPart(image, colors[file.id]))
    return mask


def _nearest_first(
    frame: Frame, library: KeypointLibrary | None, mask: FrameMask
) -> list[AircraftFile]:
    """The aircraft images of a frame; what is wrong with their order goes to ``mask``.

    Aircraft missing in the scene are the farthest; without a scene the order is by number.
    """
    files = aircraft_files(frame)
    if not files:
        mask._problem(f"no images of single aircraft in {frame.name}")
        return []
    try:
        scene = read_scene(frame.path)
    except KeypointError as error:
        mask._problem(f"{error}, colors by aircraft number")
        return files
    if scene is None:
        mask._problem(f"no {SCENE_FILE} in {frame.name}, colors by aircraft number")
        return files
    distances = aircraft_distances(scene, library)
    unknown = dict.fromkeys(file.id for file in files if file.id not in distances)
    files.sort(key=lambda file: distances.get(file.id, float("inf")))  # keeps ties by number
    if unknown:
        mask._problem(f"{', '.join(unknown)} not in {SCENE_FILE}")
    return files
