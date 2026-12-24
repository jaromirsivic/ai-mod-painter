"""Gathers what the filter needs to know about many animations (``AnimationFacts``).

The name of the folder gives the airport and the flight, ``scene.json`` of its first frame with
images the aircraft and the time, the keypoints of the model the size, and ``tags.json`` the
grade. Reading thousands of scenes takes seconds, so the facts are kept in a file outside the
render output. Those of an animation hold until its ``scene.json`` changes; the grade is
read every time.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ai_mod_painter.core.animation_filter import AnimationFacts
from ai_mod_painter.core.keypoints import (
    KeypointError,
    KeypointLibrary,
    main_aircraft_size,
    read_scene_facts,
    scene_mtime,
)
from ai_mod_painter.core.library import frames_with_images
from ai_mod_painter.core.prompt_queue import airport_and_flight
from ai_mod_painter.core.tags import read_grade

READERS = 8
"""Threads that read files; most of the time they wait for the disk."""
MEASURERS = 2
"""Threads that measure aircraft; more of them only get in each other's way."""
CHUNK = 200
"""How many animations are read between two reports (and checks for a cancel)."""
FORMAT = 1

Facts = dict[Path, AnimationFacts]


def name_facts(animation: Path) -> AnimationFacts:
    """What the name of the folder alone says."""
    airport, flight = airport_and_flight(Path(animation).name)
    return AnimationFacts(airport=airport, flight=flight)


def _read(animation: Path) -> AnimationFacts:
    facts = name_facts(animation)
    try:
        frames = tuple(frames_with_images(animation))
    except OSError:
        return facts
    facts = replace(facts, frames=frames)
    if not frames:
        return facts
    folder = animation / frames[0]
    mtime = scene_mtime(folder)
    try:
        scene = read_scene_facts(folder)
    except KeypointError:
        scene = None
    if scene is None:
        return facts
    return replace(
        facts, scene_mtime=mtime, aircraft=scene.aircraft, main=scene.main, time=scene.time
    )


def _grade(animation: Path, facts: AnimationFacts) -> int | None:
    grades = (read_grade(animation / name) for name in facts.frames)
    return next((grade for grade in grades if grade is not None), None)


def _update(animation: Path, known: AnimationFacts | None) -> AnimationFacts:
    facts = known
    if (
        facts is None
        or facts.scene_mtime is None
        or scene_mtime(animation / facts.frames[0]) != facts.scene_mtime
    ):
        facts = _read(animation)
    return replace(facts, grade=_grade(animation, facts))


def _measure(animation: Path, facts: AnimationFacts, library: KeypointLibrary) -> AnimationFacts:
    try:
        size = main_aircraft_size(animation / facts.frames[0], library)
    except KeypointError:
        size = None
    return replace(facts, measured=True, size=size)


def update_facts(
    animations: Sequence[Path],
    facts: Facts,
    library: KeypointLibrary | None = None,
    report: Callable[[int], None] = lambda done: None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> bool:
    """Bring ``facts`` up to date for these animations; with ``library`` also the sizes.

    ``report`` gets how many are done. ``False`` when it was cancelled; what was read until
    then stays in ``facts``.
    """
    with ThreadPoolExecutor(READERS) as readers, ThreadPoolExecutor(MEASURERS) as measurers:
        for start in range(0, len(animations), CHUNK):
            if is_cancelled():
                return False
            chunk = animations[start : start + CHUNK]
            read = list(readers.map(lambda path: _update(path, facts.get(path)), chunk))
            facts.update(zip(chunk, read, strict=True))
            if library is not None:
                todo = [
                    path
                    for path in chunk
                    if facts[path].scene_mtime is not None and not facts[path].measured
                ]
                sizes = measurers.map(lambda path: _measure(path, facts[path], library), todo)
                facts.update(zip(todo, list(sizes), strict=True))
            report(start + len(chunk))
    return True


def forget_sizes(facts: Facts) -> None:
    for path, known in facts.items():
        if known.measured:
            facts[path] = replace(known, measured=False, size=None)


# --- the file -------------------------------------------------------------------------------


def _file_of(cache_dir: Path, root: Path) -> Path:
    name = hashlib.sha256(os.path.normcase(os.path.abspath(root)).encode()).hexdigest()[:16]
    return Path(cache_dir) / f"facts-{name}.json"


def load_facts(cache_dir: Path, root: Path, models: str) -> Facts:
    """The facts saved for a root, without the sizes when those come from other ``models``.

    ``models`` is the state of the models folder (``KeypointLibrary.state``). Nothing for a
    file that is missing or cannot be used.
    """
    try:
        data = json.loads(_file_of(cache_dir, root).read_text(encoding="utf-8"))
        if data["format"] != FORMAT:
            return {}
        facts = {}
        for name, (frames, mtime, aircraft, main, time, measured, size) in data["facts"].items():
            path = Path(root) / name
            facts[path] = replace(
                name_facts(path),
                frames=tuple(frames),
                scene_mtime=mtime,
                aircraft=tuple(aircraft),
                main=main,
                time=datetime.fromisoformat(time) if time else None,
                measured=measured,
                size=tuple(size) if size else None,
            )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}
    if data.get("models") != models:
        forget_sizes(facts)
    return facts


def save_facts(cache_dir: Path, root: Path, models: str, facts: Facts) -> None:
    """Write the facts atomically. Raises ``OSError``."""
    data = {
        "format": FORMAT,
        "root": str(root),
        "models": models,
        "facts": {
            path.name: (
                known.frames,
                known.scene_mtime,
                known.aircraft,
                known.main,
                known.time.isoformat() if known.time is not None else None,
                known.measured,
                known.size,
            )
            for path, known in facts.items()
            if known.scene_mtime is not None
        },
    }
    target = _file_of(cache_dir, root)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.tmp")
    temp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(temp, target)
