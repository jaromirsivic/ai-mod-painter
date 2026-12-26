"""The Default layer preset, and the phases of Cycle.

This module (with ``prompt_queue.py``) is the only place where layer names matter; see
CLAUDE.md. Trees without these names get the generic default order with every layer
visible.

Default, bottom first:

1. every layer whose name ends with ``.z.png``, in the library's default order: eye off,
   R off (also when the name contains ``aircraft``);
2. ``render_scene.png``: eye off, R off;
3. ``render.png``: eye on, R off (at the bottom when there is no scene layer);
4. ``render-photo.png``: eye on, R off, right above ``render.png``;
5. every other layer in the library's default order; a layer whose name contains
   ``aircraft`` gets R on and eye off, the others eye on and R off.

Cycle shows ``render.png`` and ``render-photo.png`` without the keypoints, then the photo and the
render with them, each image alone (:data:`CYCLE`). A phase whose image a frame does not have is
left out.

Ctrl+Space shows or hides ``render_aircraft.png`` (:data:`AIRCRAFT_LAYER`).

The aircraft mask (``aircraft_mask.py``) is made of the PNG images with ``aircraft-<number>``
in their name (:func:`aircraft_files`), as ``aircraft_aircraft-15_sun.png``. That part is the
aircraft's ``id`` in the scene, and ``aircraft_aircraft-15_sun.z.png`` holds its distances.

The status line reads the distance from the camera under the cursor from
``render.z.png`` (:data:`DEPTH_LAYER`, decoded by ``depth.py``), shown or hidden.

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
MASK_WORD = "aircraft"
HIDDEN_SUFFIX = ".z.png"
"""Layers ending with this go below ``render_scene.png``, hidden."""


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
    depth: Path | None


def aircraft_files(frame: Frame) -> list[AircraftFile]:
    """The images of single aircraft in a frame, ordered by the number of the aircraft."""
    found = []
    for key, path in frame.files.items():
        match = _AIRCRAFT_ID.search(key)
        if match is None or not key.endswith(".png") or key.endswith(HIDDEN_SUFFIX):
            continue
        depth = frame.files.get(key.removesuffix(".png") + HIDDEN_SUFFIX)
        found.append(AircraftFile(match.group(), path, depth))
    found.sort(key=lambda file: (natural_key(file.id), natural_key(file.image.name)))
    return found


def default_preset(layers: Sequence[Layer]) -> list[LayerState]:
    """Layer states bottom first for ``layers`` (given in the library's default order)."""
    by_key = {layer.key: layer for layer in layers}
    hidden = [layer for layer in layers if layer.key.endswith(HIDDEN_SUFFIX)]
    states = [LayerState(layer.key, layer.name, visible=False) for layer in hidden]
    if SCENE_LAYER in by_key:
        states.append(LayerState(SCENE_LAYER, by_key[SCENE_LAYER].name, visible=False))
    if RENDER_LAYER in by_key:
        states.append(LayerState(RENDER_LAYER, by_key[RENDER_LAYER].name))
    if PHOTO_LAYER in by_key:
        states.append(LayerState(PHOTO_LAYER, by_key[PHOTO_LAYER].name))
    for layer in layers:
        if layer.key in (SCENE_LAYER, RENDER_LAYER, PHOTO_LAYER) or layer in hidden:
            continue
        masked = MASK_WORD in layer.key
        states.append(LayerState(layer.key, layer.name, visible=not masked, red=masked))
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
    return [key for key in dict.fromkeys(phase.layer for phase in CYCLE) if key in frame.files]


def cycle_phase(frame: Frame, number: int) -> int | None:
    """The phase to show for ``number`` (an index of ``CYCLE``) in a frame.

    Without the image of that phase it is the one with the other image and the same keypoints;
    ``None`` when the frame has neither.
    """
    wanted = CYCLE[number]
    if wanted.layer in frame.files:
        return number
    for i, phase in enumerate(CYCLE):
        if phase.keypoints == wanted.keypoints and phase.layer in frame.files:
            return i
    return None


def next_cycle_phase(frame: Frame, number: int) -> int:
    """The phase after ``number`` whose image the frame has; ``number`` when there is none."""
    for step in range(1, len(CYCLE)):
        following = (number + step) % len(CYCLE)
        if CYCLE[following].layer in frame.files:
            return following
    return number


def only_layer(states: Sequence[LayerState], key: str) -> list[LayerState]:
    """The same layers in the same order with just one visible, in its own colors."""
    return [replace(s, visible=s.key == key, red=s.red and s.key != key) for s in states]


def with_flags_of(states: Sequence[LayerState], preset: Sequence[LayerState]) -> list[LayerState]:
    """The same layers in the same order, visible and red as in ``preset``."""
    flags = {s.key: s for s in preset}
    return [flags.get(s.key, s) for s in states]
