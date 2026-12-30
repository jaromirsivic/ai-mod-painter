"""Export: a dataset of the listed animations in another folder.

::

    data/<animation>/   one folder for every animation
    aircraft/<model>/   the files of the models (``keypoints.MODEL_FILES``) the animations use
    index/              which folders data has and what is in them, see ``export_index.py``
    viewer.html         a page to look at it, with its files in viewer/, see ``export_viewer.py``
    manifest.json       the name of the project and where the index and LICENSE.txt are
    export-log.txt      one entry for every export

Every animation gets exactly these files; their names are known only here (what is read has its
names in ``layer_presets.py`` and ``keypoints.py``)::

    render-photo.jxl             the photo
    render.z.jxl                 the depth image, see ``depth.py``
    mask.jxl                     the aircraft mask as M shows it, with its alpha
    scene.json                   a copy of the scene of the photo's frame
    keypoints2d.json             the keypoints of that frame in the image
    scene-animation.json         {"scenes": [the scene of every frame with one]}
    keypoints2d-animation.json   {"frames": [the keypoints2d.json of each of them]}

The images have the copyright and the license, ``RIGHTS``, in their metadata.

The frame is the first one with a photo. All its images, the mask and the keypoints have the size
the scene says. A smaller photo or depth image is filled up: its last column and then its last row
are repeated. An animation that lacks anything is not exported, and the log says why.

The files of a folder are written into a hidden one first, which then takes the place of an older
one of that name. So a stop or an error leaves neither half an animation nor a hole. The models
come first, then the animations; the index is written now and then and at the end.

``check_models`` finds the aircraft models without usable files before anything is written.
Nothing here needs a window.
"""

from __future__ import annotations

import errno
import json
import multiprocessing
import os
import shutil
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ProcessPoolExecutor,
    ThreadPoolExecutor,
    as_completed,
    wait,
)
from concurrent.futures.process import BrokenProcessPool
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from ai_mod_painter.core.custom_keypoints import CustomKeypoints
from ai_mod_painter.core.export_index import ExportIndex, folder_entry
from ai_mod_painter.core.export_viewer import (
    animation_data,
    copy_viewer,
    folder_data,
    write_animation,
    write_folder,
    write_manifest,
    write_models,
    write_pixels,
    write_sets,
)
from ai_mod_painter.core.frame_mask import FrameMask, frame_mask
from ai_mod_painter.core.image_cache import decode
from ai_mod_painter.core.jxl import Rights, encode
from ai_mod_painter.core.keypoint_sets import KeypointSet
from ai_mod_painter.core.keypoints import (
    MODEL_FILES,
    SCENE_FILE,
    AircraftPoints,
    KeypointError,
    KeypointLibrary,
    animation_models,
    image_points,
    read_scene,
    scene_facts,
    scene_frames,
)
from ai_mod_painter.core.layer_presets import DEPTH_LAYER, PHOTO_LAYER
from ai_mod_painter.core.library import Frame, scan_animation
from ai_mod_painter.core.manual_keypoints import ManualError, read_manual
from ai_mod_painter.core.tags import read_tags

DATA_DIR = "data"
MODELS_DIR = "aircraft"
PHOTO_FILE = "render-photo.jxl"
DEPTH_FILE = "render.z.jxl"
MASK_FILE = "mask.jxl"
SCENE_COPY = "scene.json"
POINTS_FILE = "keypoints2d.json"
SCENES_FILE = "scene-animation.json"
FRAMES_FILE = "keypoints2d-animation.json"
LOG_FILE = "export-log.txt"
DISK_FULL = "The disk is full"
RIGHTS = Rights(
    copyright="www.pilandrome.com",
    license="CC0 1.0 Universal",
    license_url="https://creativecommons.org/publicdomain/zero/1.0/",
)
"""In the metadata of every image. The license is the one in ``html/LICENSE.txt``."""

DECIMALS = 3
"""Of a pixel and of a metre."""
MAX_WORKERS = 8
CHECK_THREADS = 16
INDEX_SECONDS = 30.0
"""How often the index is written while the export runs."""
MUCH_MISSING = 8
"""The log names a photo that lacked more columns or rows: the repeated edge can be seen."""
RENAME_TRIES = 10
"""A virus scanner may hold a new file for a moment, and its folder cannot be renamed then."""

IsCancelled = Callable[[], bool]


class ExportError(Exception):
    """Why an animation, or the whole export, is not possible; the message is for the user."""


# --- options ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Quality:
    lossless: bool
    percent: int = 90
    """Kept for later while ``lossless``."""

    def level(self) -> int | None:
        return None if self.lossless else self.percent

    def __str__(self) -> str:
        return "lossless" if self.lossless else f"lossy {self.percent} %"


@dataclass(frozen=True)
class Options:
    target: str = ""
    photo: Quality = Quality(lossless=False)
    depth: Quality = Quality(lossless=True)
    """A distance is one number in three color channels: lossy ones are wrong by kilometres."""
    mask: Quality = Quality(lossless=True)


def dump_options(options: Options) -> str:
    return json.dumps(asdict(options))


def load_options(text: str) -> Options:
    """The saved options; the default ones for anything else."""

    def quality(value: object) -> Quality:
        lossless, percent = value["lossless"], value["percent"]  # type: ignore[index]
        if type(lossless) is not bool or type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError
        return Quality(lossless, percent)

    try:
        data = json.loads(text)
        if not isinstance(data["target"], str):
            raise ValueError
        qualities = {name: quality(data[name]) for name in ("photo", "depth", "mask")}
        return Options(data["target"], **qualities)
    except (KeyError, TypeError, ValueError):
        return Options()


# --- the target folder --------------------------------------------------------------------


def target_problem(target: str, sources: Iterable[Path | None]) -> str:
    """Why nothing may be exported to a folder; empty when it can be used.

    Folders in the target are replaced, so it must not be, hold or lie in one of the ``sources``
    (the renders and the models).
    """
    if not target.strip():
        return "Choose the folder to export to"
    path = Path(target)
    if not path.is_absolute():
        return "The folder to export to needs its whole path"
    if path.exists() and not path.is_dir():
        return "This is not a folder"
    for source in sources:
        if source is None:
            continue
        if _lies_in(path, source) or _lies_in(source, path):
            return f"The folder to export to must not be, hold or lie in {source}"
    return ""


def _lies_in(path: Path, folder: Path) -> bool:
    """Whether ``path`` is ``folder`` or somewhere below it, also by another way there."""
    path, folder = path.resolve(), folder.resolve()
    if path.is_relative_to(folder):
        return True
    for parent in (path, *path.parents):
        try:
            if os.path.samefile(parent, folder):
                return True
        except OSError:
            continue  # it does not exist yet
    return False


def exported_names(target: str) -> frozenset[str]:
    """The names of the animations exported to a target, case-folded."""
    if not target.strip() or not Path(target).is_absolute():
        return frozenset()
    try:
        with os.scandir(Path(target) / DATA_DIR) as entries:
            return frozenset(entry.name.casefold() for entry in entries if entry.is_dir())
    except OSError:
        return frozenset()


def free_bytes(target: str) -> int | None:
    """The free space where the target is, or will be; ``None`` when that is not known."""
    path = Path(target)
    if not target.strip() or not path.is_absolute():
        return None
    for folder in (path, *path.parents):
        try:
            return shutil.disk_usage(folder).free
        except OSError:
            continue
    return None


# --- the models ---------------------------------------------------------------------------


@dataclass
class ModelCheck:
    problems: dict[str, str] = field(default_factory=dict)
    """What is wrong with a model, by its name."""
    used: dict[Path, frozenset[str]] = field(default_factory=dict)
    """The models in the scene of each animation."""

    @property
    def done(self) -> int:
        return len(self.used)

    def uses(self, animations: Iterable[Path]) -> dict[str, int]:
        """How many of these animations each model with a problem is in, for those that are."""
        counts: dict[str, int] = {}
        for animation in animations:
            for model in self.used.get(animation, ()):
                if model in self.problems:
                    counts[model] = counts.get(model, 0) + 1
        return counts


def check_models(
    animations: Sequence[Path],
    models_dir: Path,
    report: Callable[[ModelCheck], None] = lambda _check: None,
    is_cancelled: IsCancelled = lambda: False,
) -> ModelCheck:
    """Which models lack one of their files or have a broken one. Only reads.

    First the models of the folder, which takes a second, then those the animations use: one of
    them may have no folder at all. ``report`` comes after the first part and after every
    animation.
    """
    library = KeypointLibrary(models_dir)
    check = ModelCheck()
    known: set[str] = set()

    def look_at(models: Iterable[str]) -> None:
        for model in models:
            if model not in known:
                known.add(model)
                problem = library.problem(model)
                if problem:
                    check.problems[model] = problem

    look_at(library.model_ids())
    report(check)
    with ThreadPoolExecutor(CHECK_THREADS) as pool:
        futures = {pool.submit(animation_models, a): a for a in animations}
        for future in as_completed(futures):
            if is_cancelled():
                pool.shutdown(cancel_futures=True)
                break
            models = future.result()
            look_at(sorted(models))
            check.used[futures[future]] = models
            report(check)
    return check


# --- one animation ------------------------------------------------------------------------


@dataclass(frozen=True)
class Exported:
    """What one exported animation is, for the index and the log."""

    entry: dict
    """Of the index."""
    missing: tuple[int, int]
    """How many columns and rows its photo lacked."""


def export_animation(animation: Path, options: Options, library: KeypointLibrary) -> Exported:
    """Write the folder of one animation, in place of an older one.

    Raises ``ExportError`` when something is missing and ``OSError`` when a file cannot be written;
    an older folder stays then.
    """
    files, exported, seen, moving = _content_of(animation, options, library)
    target = Path(options.target)
    _put_folder(target / DATA_DIR, animation.name, files)
    write_folder(target, animation.name, seen)
    write_animation(target, animation.name, moving)
    images = {name: files[name] for name in (PHOTO_FILE, DEPTH_FILE, MASK_FILE)}
    write_pixels(target, animation.name, images)
    return exported


def export_model(model: str, models_dir: Path, target: Path) -> None:
    """Copy the files of an aircraft model, in place of an older folder. Raises as above."""
    if model in ("", ".", "..") or Path(model).name != model:
        raise ExportError(f"{model!r} is not the name of a model")
    files = {}
    for name in MODEL_FILES:
        path = Path(models_dir) / model / name
        if not path.is_file():
            raise ExportError(f"no {name} for {model}")
        files[name] = path.read_bytes()
    _put_folder(Path(target) / MODELS_DIR, model, files)


def _put_folder(parent: Path, name: str, files: Mapping[str, bytes]) -> None:
    """Make a folder with these files, in place of an older one, which stays on an ``OSError``."""
    final = parent / name
    part, old = (parent / f".{name}.{end}" for end in ("part", "old"))
    if old.exists():  # an export was killed between the two renames
        if final.exists():
            shutil.rmtree(old)
        else:
            _rename(old, final)
    if part.exists():
        shutil.rmtree(part)
    part.mkdir(parents=True)
    try:
        for file, content in files.items():
            (part / file).write_bytes(content)
        had_one = final.exists()
        if had_one:
            _rename(final, old)
        try:
            _rename(part, final)
        except OSError:
            if had_one:
                _rename(old, final)
            raise
    except OSError:
        shutil.rmtree(part, ignore_errors=True)
        raise
    if had_one:
        shutil.rmtree(old)


def _rename(path: Path, to: Path) -> None:
    for attempt in range(RENAME_TRIES):
        try:
            path.rename(to)
            return
        except PermissionError:
            if attempt == RENAME_TRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def _content_of(
    animation: Path, options: Options, library: KeypointLibrary
) -> tuple[dict[str, bytes], Exported, dict, dict]:
    """Everything the folder of an animation gets, by the names of the files, what it is, and what
    the viewer needs of its photo and of all its frames."""
    try:
        frames = scan_animation(animation).frames
    except OSError as error:
        raise ExportError(f"cannot read the folder: {error.strerror or error}") from None
    frame = next((f for f in frames if PHOTO_LAYER in f.files), None)
    if frame is None:
        raise ExportError(f"no {PHOTO_LAYER}")
    if DEPTH_LAYER not in frame.files:
        raise ExportError(f"no {DEPTH_LAYER} in {frame.name}")
    if not (frame.path / SCENE_FILE).is_file():
        raise ExportError(f"no {SCENE_FILE} in {frame.name}")

    depth, photo = (_pixels(frame.files[layer]) for layer in (DEPTH_LAYER, PHOTO_LAYER))
    try:
        frame_scene = read_scene(frame.path)
    except KeypointError as error:
        raise ExportError(f"{frame.name}: {error}") from None
    assert frame_scene is not None
    size = frame_scene.image_size or (depth.shape[1], depth.shape[0])
    missing = (size[0] - photo.shape[1], size[1] - photo.shape[0])
    depth, photo = filled_up(depth, size, DEPTH_LAYER), filled_up(photo, size, PHOTO_LAYER)
    scenes, points, frames = [], [], []
    for name, folder in scene_frames(animation):
        try:
            points.append(_points_of(folder, size, library))
            scenes.append(json.loads((folder / SCENE_FILE).read_text(encoding="utf-8")))
            frames.append((read_scene(folder), points[-1]))
        except (KeypointError, ManualError) as error:
            raise ExportError(f"{name}: {error}") from None
        if folder == frame.path:
            frame_points, facts = points[-1], scene_facts(scenes[-1], frame_scene, library)
    mask = _mask_of(frame, library)
    entry = folder_entry(
        f"./{DATA_DIR}/{animation.name}",
        animation.name,
        sorted(read_tags(frame.path)),
        size,
        facts,
        mask.rectangles(QSize(*size)),
    )
    files = {
        PHOTO_FILE: encode(photo, options.photo.level(), RIGHTS),
        DEPTH_FILE: encode(depth, options.depth.level(), RIGHTS),
        MASK_FILE: encode(_mask_pixels(mask, size), options.mask.level(), RIGHTS),
        SCENE_COPY: (frame.path / SCENE_FILE).read_bytes(),
        POINTS_FILE: _lines(frame_points).encode(),
        SCENES_FILE: _json({"scenes": scenes}).encode(),
        FRAMES_FILE: _json({"frames": points}).encode(),
    }
    manual = read_manual(frame.path, size).points_in(size)
    return (
        files,
        Exported(entry, missing),
        folder_data(frame_scene, library, size, manual, frame_points),
        animation_data(frame_scene, frames, library),
    )


def _pixels(path: Path) -> np.ndarray:
    """The values of an image file as they are, in the order R, G, B, alpha."""
    # OpenCV opens no path with other than ASCII letters on Windows, so it gets the content.
    data = np.frombuffer(path.read_bytes(), np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED) if data.size else None
    if image is None:
        raise ExportError(f"cannot read {path.name} in {path.parent.name}")
    if image.ndim == 3:
        code = cv2.COLOR_BGRA2RGBA if image.shape[2] == 4 else cv2.COLOR_BGR2RGB
        image = cv2.cvtColor(image, code)
    return image


def filled_up(pixels: np.ndarray, size: tuple[int, int], name: str) -> np.ndarray:
    """A smaller image in the whole ``size``: its last column, then its last row are repeated.

    Raises ``ExportError`` for a larger one; ``name`` is for the message.
    """
    height, width = pixels.shape[:2]
    if width > size[0] or height > size[1]:
        raise ExportError(f"{name} is {width} x {height}, larger than {size[0]} x {size[1]}")
    if (width, height) == size:
        return pixels
    room = [(0, size[1] - height), (0, size[0] - width), (0, 0)]
    return np.pad(pixels, room[: pixels.ndim], mode="edge")


def _mask_of(frame: Frame, library: KeypointLibrary) -> FrameMask:
    """The aircraft mask of a frame. Raises ``ExportError`` when an image is missing."""

    def image_of(path: Path) -> QImage | None:
        image = decode(path)
        return None if image.isNull() else image

    mask = frame_mask(frame, library, image_of)
    if mask.problems:
        raise ExportError("mask: " + "; ".join(mask.problems))
    return mask


def _mask_pixels(mask: FrameMask, size: tuple[int, int]) -> np.ndarray:
    """The mask as RGBA."""
    image = mask.draw(QSize(*size)).convertToFormat(QImage.Format.Format_RGBA8888)
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), -1)
    return rows[:, : image.width() * 4].reshape(image.height(), image.width(), 4).copy()


def _points_of(folder: Path, size: tuple[int, int], library: KeypointLibrary) -> dict:
    """The ``keypoints2d.json`` of a frame."""
    scene = read_scene(folder)
    if scene is None:
        raise KeypointError(f"no {SCENE_FILE}")
    manual = read_manual(folder, scene.image_size or size).points_in(size)
    aircraft = image_points(scene, library, size, manual)
    return {"image_size": list(size), "aircraft": [_aircraft(a) for a in aircraft]}


def _aircraft(aircraft: AircraftPoints) -> dict:
    keypoints = []
    for point in aircraft.points:
        entry = {
            "name": point.name,
            "x": round(point.x, DECIMALS),
            "y": round(point.y, DECIMALS),
            "visible": point.visible,
            "distance": round(point.distance, DECIMALS),
        }
        if point.radius is not None:
            entry["radius"] = round(point.radius, DECIMALS)
        keypoints.append(entry)
    return {"id": aircraft.id, "model_id": aircraft.model_id, "keypoints": keypoints}


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _lines(points: Mapping) -> str:
    """A ``keypoints2d.json`` with one keypoint per line."""
    aircraft = []
    for entry in points["aircraft"]:
        head = ",\n".join(
            f'      "{key}": {json.dumps(entry[key], ensure_ascii=False)}'
            for key in ("id", "model_id")
        )
        lines = ",\n".join(
            f"        {json.dumps(point, ensure_ascii=False)}" for point in entry["keypoints"]
        )
        aircraft.append(f'    {{\n{head},\n      "keypoints": [\n{lines}\n      ]\n    }}')
    return (
        f'{{\n  "image_size": {json.dumps(points["image_size"])},\n'
        '  "aircraft": [\n' + ",\n".join(aircraft) + "\n  ]\n}\n"
    )


# --- many animations ----------------------------------------------------------------------


@dataclass
class Summary:
    done: int = 0
    exported: int = 0
    skipped: list[tuple[str, str]] = field(default_factory=list)
    """The name of each animation that was not exported, and why."""
    models: int = 0
    """How many aircraft models were copied."""
    filled: int = 0
    """How many of the exported photos were filled up."""
    much_filled: list[tuple[str, str]] = field(default_factory=list)
    """The name of each animation whose photo lacked a lot, and how much."""
    stopped: bool = False
    problem: str = ""
    """What ended the export early, or that the log could not be written."""
    viewer_problem: str = ""
    """Why the page to look at the dataset could not be copied; everything else is exported."""


@dataclass(frozen=True)
class _Outcome:
    why: str = ""
    """Empty when the animation was exported."""
    is_disk_full: bool = False
    exported: Exported | None = None


_library: KeypointLibrary | None = None
"""Of a worker process, so that every model is read once."""


def _start_worker(models_dir: Path, custom: CustomKeypoints) -> None:
    global _library
    _library = KeypointLibrary(models_dir)
    _library.custom = custom


def _export_in_worker(animation: Path, options: Options) -> _Outcome:
    assert _library is not None
    return _export(animation, options, _library)


def _export(animation: Path, options: Options, library: KeypointLibrary) -> _Outcome:
    try:
        exported = export_animation(animation, options, library)
    except ExportError as error:
        return _Outcome(str(error))
    except OSError as error:
        return _Outcome(f"{error.strerror or error}", error.errno == errno.ENOSPC)
    except Exception as error:  # one animation must not end the others
        return _Outcome(f"{type(error).__name__}: {error}")
    return _Outcome(exported=exported)


def default_workers() -> int:
    return max(1, min(MAX_WORKERS, (os.cpu_count() or 2) // 2))


def export_animations(
    animations: Sequence[Path],
    options: Options,
    models_dir: Path,
    custom: CustomKeypoints | None = None,
    sets: Mapping[str, KeypointSet] | None = None,
    report: Callable[[Summary], None] = lambda _summary: None,
    is_cancelled: IsCancelled = lambda: False,
    title: str = "",
    workers: int | None = None,
) -> Summary:
    """Export the animations and the models they use, and add an entry to the log.

    Several processes share the work, as projecting the keypoints is plain Python. When
    ``is_cancelled`` or on a full disk the animations being exported are finished and no more are
    started. ``sets`` are the saved keypoints, of which the viewer gets some. ``title`` says in the
    log which animations these are. Raises ``OSError`` when the target cannot be created and
    ``ExportIndexError`` when its index cannot be added to.
    """
    target = Path(options.target)
    index = ExportIndex(target)
    target.mkdir(parents=True, exist_ok=True)
    started = datetime.now().astimezone()
    custom = custom if custom is not None else CustomKeypoints()
    summary = Summary()
    skipped: list[int] = []
    much_filled: list[int] = []
    entries: dict[int, dict] = {}
    index_time = time.monotonic()

    def write_index() -> None:
        """In the order of the list, not in the one the processes end."""
        nonlocal index_time
        for number in sorted(entries):
            index.put(entries[number])
        entries.clear()
        index.write()
        index_time = time.monotonic()

    def add(number: int, outcome: _Outcome) -> None:
        nonlocal index_time
        summary.done += 1
        if outcome.why:
            skipped.append(number)
            summary.skipped.append((animations[number].name, outcome.why))
        else:
            summary.exported += 1
        if outcome.exported is not None:
            entries[number] = outcome.exported.entry
            columns, rows = outcome.exported.missing
            if columns or rows:
                summary.filled += 1
            if max(columns, rows) > MUCH_MISSING:
                much_filled.append(number)
                text = f"lacked {columns} columns and {rows} rows"
                summary.much_filled.append((animations[number].name, text))
        if outcome.is_disk_full:
            summary.problem = DISK_FULL
        if time.monotonic() - index_time > INDEX_SECONDS:
            try:
                write_index()
            except OSError:
                index_time = time.monotonic()  # it is tried again, and at the end for good
        report(summary)

    def must_stop() -> bool:
        return bool(summary.problem) or is_cancelled()

    workers = min(default_workers() if workers is None else workers, len(animations))
    try:
        summary.viewer_problem = copy_viewer(target) or write_manifest(target)
        summary.problem = _export_models(
            animations, models_dir, target, custom, sets or {}, summary, is_cancelled
        )
        if workers <= 1:
            library = KeypointLibrary(models_dir)
            library.custom = custom
            for number, animation in enumerate(animations):
                if must_stop():
                    break
                add(number, _export(animation, options, library))
        else:
            _share(animations, options, (models_dir, custom), workers, add, must_stop)
    except BrokenProcessPool:
        summary.problem = "A process of the export ended unexpectedly"
    finally:
        summary.stopped = summary.done < len(animations)
        summary.skipped = _in_order(skipped, summary.skipped)
        summary.much_filled = _in_order(much_filled, summary.much_filled)
        for name, write in (
            (index.path.name, write_index),
            (LOG_FILE, lambda: _write_log(options, title, started, summary, len(animations))),
        ):
            try:
                write()
            except OSError as error:
                text = f"Cannot write {name}: {error.strerror or error}"
                summary.problem = f"{summary.problem}. {text}" if summary.problem else text
    return summary


def _in_order(numbers: Sequence[int], entries: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    """In the order of the list of animations, not in the one the processes ended."""
    return [entry for _number, entry in sorted(zip(numbers, entries, strict=True))]


def _export_models(
    animations: Sequence[Path],
    models_dir: Path,
    target: Path,
    custom: CustomKeypoints,
    sets: Mapping[str, KeypointSet],
    summary: Summary,
    is_cancelled: IsCancelled,
) -> str:
    """Copy every model the animations use. Returns why that is not possible, if so."""
    models: set[str] = set()
    with ThreadPoolExecutor(CHECK_THREADS) as pool:
        for used in pool.map(lambda a: () if is_cancelled() else animation_models(a), animations):
            models.update(used)
    copied: list[str] = []
    for model in sorted(models):
        if is_cancelled():
            break
        try:
            export_model(model, models_dir, target)
        except ExportError as error:
            return f"Cannot copy the aircraft models: {error}"
        except OSError as error:
            if error.errno == errno.ENOSPC:
                return DISK_FULL
            return f"Cannot copy the aircraft model {model}: {error.strerror or error}"
        summary.models += 1
        copied.append(model)
    try:
        write_models(target, target / MODELS_DIR, copied, custom)
        write_sets(target, sets)
    except OSError as error:
        if error.errno == errno.ENOSPC:
            return DISK_FULL
        return f"Cannot write the models for the viewer: {error.strerror or error}"
    return ""


def _share(
    animations: Sequence[Path],
    options: Options,
    worker_args: tuple[Path, CustomKeypoints],
    workers: int,
    add: Callable[[int, _Outcome], None],
    must_stop: IsCancelled,
) -> None:
    """Export in ``workers`` processes; only a few animations wait in the queue."""
    # Not forked: the application has threads. The same on every system.
    context = multiprocessing.get_context("spawn")
    waiting = iter(enumerate(animations))
    running: dict[Future[_Outcome], int] = {}
    with ProcessPoolExecutor(workers, context, _start_worker, worker_args) as pool:
        while True:
            if must_stop():
                for future in [f for f in running if f.cancel()]:
                    del running[future]
            else:
                while len(running) < 2 * workers:
                    number, animation = next(waiting, (-1, None))
                    if animation is None:
                        break
                    running[pool.submit(_export_in_worker, animation, options)] = number
            if not running:
                return
            finished, _others = wait(running, timeout=0.2, return_when=FIRST_COMPLETED)
            for future in finished:
                add(running.pop(future), future.result())


def _write_log(
    options: Options, title: str, started: datetime, summary: Summary, total: int
) -> None:
    """Add what an export did to the log in the target folder."""
    state = f"stopped after {summary.done} of {total}" if summary.stopped else f"{total}"
    lines = [
        f"{started.isoformat(timespec='seconds')} Export: {state} animations",
        *([title] if title else []),
        f"{PHOTO_FILE}: {options.photo}, {DEPTH_FILE}: {options.depth}, "
        f"{MASK_FILE}: {options.mask}",
        *([summary.problem] if summary.problem else []),
        *([summary.viewer_problem] if summary.viewer_problem else []),
        f"Exported: {summary.exported}",
        f"Not exported: {len(summary.skipped)}",
        *(f"  {name}: {why}" for name, why in summary.skipped),
        f"Aircraft models: {summary.models}",
        *([f"Photos filled up to the whole size: {summary.filled}"] if summary.filled else []),
        *(f"  {name}: {what}" for name, what in summary.much_filled),
    ]
    with (Path(options.target) / LOG_FILE).open("a", encoding="utf-8") as log:
        log.write("\n".join(lines) + "\n\n")
