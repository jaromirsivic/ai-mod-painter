"""The Default layer preset, and the phases of Cycle.

This module (with ``prompt_queue.py``) is the only place where layer names matter; see
CLAUDE.md. Trees without these names get the generic default order with every layer
visible.

Default, bottom first:

1. every layer whose name ends with ``.z.png`` or ``.z.jxl`` and ``z.jxl``, in the library's default
   order: eye off, R off (also when the name contains ``aircraft``);
2. ``render_scene.png``: eye off, R off;
3. ``render.png``: eye on, R off (at the bottom when there is no scene layer);
4. ``render-photo.png``: eye on, R off, right above ``render.png``;
5. every other layer in the library's default order; a layer whose name contains
   ``aircraft`` gets R on and eye off, the others eye on and R off;
6. ``mask.jxl``: eye off, R off.

Compress (``compress.py``) makes ``render.jxl``, ``render-photo.jxl`` and ``render.z.jxl`` of the
PNG images and ``mask.jxl`` of those of single aircraft, and deletes the PNG images. ``z.jxl`` is
``render.z.jxl`` with every n-th pixel only. Each of the first three counts as its PNG image
everywhere (:func:`image_key`, :func:`image_of`), only no prompt can be queued for it.

Cycle shows ``render.png`` and ``render-photo.png`` without the keypoints, then the photo and the
render with them, each image alone (:data:`CYCLE`). A phase whose image a frame does not have is
left out.

Ctrl+Space shows or hides ``render_aircraft.png`` (:data:`AIRCRAFT_LAYER`).

The aircraft mask (``aircraft_mask.py``) is made of the PNG images with ``aircraft-<number>``
in their name (:func:`aircraft_files`), as ``aircraft_aircraft-15_sun.png``. That part is the
aircraft's ``id`` in the scene. ``aircraft_aircraft-15_sun.z.png``, its distances, is not used.

The status line reads the distance from the camera under the cursor from
``render.z.png`` (:data:`DEPTH_LAYER`, decoded by ``depth.py``), shown or hidden; without it and
``render.z.jxl`` from ``z.jxl``. A depth image may be smaller than the picture
(:func:`pictures_of`).

Names are compared without regard to letter case (layer keys are case-folded).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from ai_mod_painter.core.layer_state import LayerState
from ai_mod_painter.core.library import Frame, Layer, layer_key, natural_key

SCENE_LAYER = layer_key("render_scene.png")
RENDER_LAYER = layer_key("render.png")
PHOTO_LAYER = layer_key("render-photo.png")
"""What the prompt queue makes of ``render.png`` (see ``prompt_queue.py``)."""
AIRCRAFT_LAYER = layer_key("render_aircraft.png")
DEPTH_LAYER = layer_key("render.z.png")
"""The distance from the camera of every pixel of ``render.png`` (see ``depth.py``)."""
SMALL_DEPTH_LAYER = layer_key("z.jxl")
"""The same with every ``n``-th pixel only, which Compress and Export make."""
MASK_LAYER = layer_key("mask.jxl")
"""The aircraft mask of a compressed frame."""
COMPRESSED = {
    RENDER_LAYER: layer_key("render.jxl"),
    PHOTO_LAYER: layer_key("render-photo.jxl"),
    DEPTH_LAYER: layer_key("render.z.jxl"),
}
"""What Compress makes of an image."""
MASK_WORD = "aircraft"
HIDDEN_SUFFIX = (".z.png", ".z.jxl")
"""Layers ending with this go below ``render_scene.png``, hidden."""


def image_key(frame: Frame, layer: str) -> str | None:
    """The key a frame has an image under: its PNG one or the compressed one, of the depth image
    also the small one."""
    small = SMALL_DEPTH_LAYER if layer == DEPTH_LAYER else None
    for key in (layer, COMPRESSED.get(layer), small):
        if key in frame.files:
            return key
    return None


def image_of(frame: Frame, layer: str) -> Path | None:
    """The file of :func:`image_key`."""
    key = image_key(frame, layer)
    return frame.files[key] if key is not None else None


def is_depth(layer: str) -> bool:
    """Whether the images of a layer hold distances."""
    return layer.endswith(HIDDEN_SUFFIX) or layer == SMALL_DEPTH_LAYER


def pictures_of(frame: Frame) -> list[Path]:
    """The photo and the render: the first one says how large the depth images should be."""
    paths = (image_of(frame, layer) for layer in (PHOTO_LAYER, RENDER_LAYER))
    return [path for path in paths if path is not None]


def is_compressed(frame: Frame) -> bool:
    """Whether the frame has its render only as Compress makes it."""
    return image_key(frame, RENDER_LAYER) == COMPRESSED[RENDER_LAYER]


@dataclass(frozen=True)
class CyclePhase:
    """What Cycle shows for a while: one layer alone, with or without the keypoints."""

    layer: str
    keypoints: bool


CYCLE = (
    CyclePhase(RENDER_LAYER, keypoints=False),
    CyclePhase(PHOTO_LAYER, keypoints=False),
    CyclePhase(PHOTO_LAYER, keypoints=True),
    CyclePhase(RENDER_LAYER, keypoints=True),
)
"""The phases of Cycle in their order; the first one follows the last one."""

_AIRCRAFT_ID = re.compile(r"aircraft-\d+")


@dataclass(frozen=True)
class AircraftFile:
    """The image of one aircraft alone in a frame."""

    id: str
    """``aircraft-15``, in lower case."""
    image: Path


def aircraft_files(frame: Frame) -> list[AircraftFile]:
    """The images of single aircraft in a frame, ordered by the number of the aircraft."""
    found = []
    for key, path in frame.files.items():
        match = _AIRCRAFT_ID.search(key)
        if match is None or not key.endswith(".png") or key.endswith(HIDDEN_SUFFIX):
            continue
        found.append(AircraftFile(match.group(), path))
    found.sort(key=lambda file: (natural_key(file.id), natural_key(file.image.name)))
    return found


def default_preset(layers: Sequence[Layer]) -> list[LayerState]:
    """Layer states bottom first for ``layers`` (given in the library's default order)."""
    by_key = {layer.key: layer for layer in layers}
    hidden = [layer for layer in layers if is_depth(layer.key)]
    states = [LayerState(layer.key, layer.name, visible=False) for layer in hidden]
    if SCENE_LAYER in by_key:
        states.append(LayerState(SCENE_LAYER, by_key[SCENE_LAYER].name, visible=False))
    shown = [
        key
        for layer in (RENDER_LAYER, PHOTO_LAYER)
        for key in (layer, COMPRESSED[layer])
        if key in by_key
    ]
    states += [LayerState(key, by_key[key].name) for key in shown]
    for layer in layers:
        if layer.key in (SCENE_LAYER, MASK_LAYER, *shown) or layer in hidden:
            continue
        masked = MASK_WORD in layer.key
        states.append(LayerState(layer.key, layer.name, visible=not masked, red=masked))
    if MASK_LAYER in by_key:
        states.append(LayerState(MASK_LAYER, by_key[MASK_LAYER].name, visible=False))
    return states


def keep_states(current: Sequence[LayerState], preset: Sequence[LayerState]) -> list[LayerState]:
    """The current set-up for a rescanned animation (both lists bottom first).

    Layers that are still there keep their order and flags; layers gone from the rescan
    are dropped; new layers get the flags of ``preset`` and go right above the nearest
    layer that is below them in ``preset`` (or to the bottom).
    """
    preset_keys = {s.key for s in preset}
    result = [s for s in current if s.key in preset_keys]
    known = {s.key for s in result}
    for i, state in enumerate(preset):
        if state.key in known:
            continue
        position = 0
        for below in reversed(preset[:i]):
            if below.key in known:
                position = next(j for j, s in enumerate(result) if s.key == below.key) + 1
                break
        result.insert(position, state)
        known.add(state.key)
    return result


# --- Cycle ---------------------------------------------------------------------------------


def cycle_layers(frame: Frame) -> list[str]:
    """The layers Cycle shows in a frame, each once; none when it has no such image."""
    keys = (image_key(frame, layer) for layer in dict.fromkeys(phase.layer for phase in CYCLE))
    return [key for key in keys if key is not None]


def cycle_phase(frame: Frame, number: int) -> int | None:
    """The phase to show for ``number`` (an index of ``CYCLE``) in a frame.

    Without the image of that phase it is the one with the other image and the same keypoints;
    ``None`` when the frame has neither.
    """
    wanted = CYCLE[number]
    if image_key(frame, wanted.layer) is not None:
        return number
    for i, phase in enumerate(CYCLE):
        if phase.keypoints == wanted.keypoints and image_key(frame, phase.layer) is not None:
            return i
    return None


def next_cycle_phase(frame: Frame, number: int) -> int:
    """The phase after ``number`` whose image the frame has; ``number`` when there is none."""
    for step in range(1, len(CYCLE)):
        following = (number + step) % len(CYCLE)
        if image_key(frame, CYCLE[following].layer) is not None:
            return following
    return number


def only_layer(states: Sequence[LayerState], key: str) -> list[LayerState]:
    """The same layers in the same order with just one visible, in its own colors."""
    return [replace(s, visible=s.key == key, red=s.red and s.key != key) for s in states]


def with_flags_of(states: Sequence[LayerState], preset: Sequence[LayerState]) -> list[LayerState]:
    """The same layers in the same order, visible and red as in ``preset``."""
    flags = {s.key: s for s in preset}
    return [flags.get(s.key, s) for s in states]
