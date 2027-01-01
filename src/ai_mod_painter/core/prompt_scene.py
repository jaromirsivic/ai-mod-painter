"""What a prompt says of the scene of a frame: the heights of the camera and the aircraft, and
where each aircraft is seen in ``render.png``.

The heights and the types come from ``keypoints.py``, the rectangles from the aircraft mask, as
those in the index of an export: cut by the edge of the image and without what a nearer aircraft
covers.
``prompt_queue.py`` makes the text of it and needs no Qt, so this stands apart.
"""

from __future__ import annotations

from ai_mod_painter.core.frame_pictures import PictureError, mask_of
from ai_mod_painter.core.image_cache import file_size
from ai_mod_painter.core.keypoints import SCENE_FILE, KeypointError, KeypointLibrary, read_scene
from ai_mod_painter.core.library import Frame
from ai_mod_painter.core.prompt_queue import SOURCE_LAYER, PromptScene, SeenAircraft


def prompt_scene(frame: Frame, library: KeypointLibrary | None) -> tuple[PromptScene, str]:
    """The scene of a frame with ``render.png``, and what is missing in it, or nothing.

    What is missing is left out, so there is always a scene. ``library`` only says which aircraft
    is nearer.
    """
    try:
        scene = read_scene(frame.path)
    except KeypointError as error:
        return PromptScene(), str(error)
    if scene is None:
        return PromptScene(), f"no {SCENE_FILE}"
    missing = []
    heights = (scene.camera_height, *(aircraft.height for aircraft in scene.aircraft))
    if all(height is None for height in heights):
        missing.append(f"no heights above the terrain in {SCENE_FILE}")

    size = file_size(frame.files[SOURCE_LAYER])
    seen: list[SeenAircraft] = []
    if size.isEmpty():
        missing.append(f"cannot read {SOURCE_LAYER}")
    elif scene.aircraft:
        try:
            mask = mask_of(frame, library)
        except PictureError as error:
            missing.append(f"no rectangles of the aircraft ({error})")
        else:
            rectangles = mask.rectangles(size)
            known = {aircraft.id.casefold(): aircraft for aircraft in scene.aircraft}
            seen = [
                SeenAircraft(known[id_].type, rectangles[id_], known[id_].height)
                for id_ in mask.ids  # nearest first
                if id_ in rectangles
            ]
    return (
        PromptScene(scene.camera_height, (size.width(), size.height()), tuple(seen)),
        "; ".join(missing),
    )
