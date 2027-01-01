"""Compress: turns the PNG images of animations into five JPEG XL files and deletes the PNG images.

Every frame folder with images gets exactly these; the names of the images are in
``layer_presets.py``, that of the last file only here::

    render-photo.jxl    the photo, lossy
    render.jxl          the render, lossy
    render.z.jxl        the depth image, see ``depth.py``
    z.jxl               the same with every n-th pixel only, for the export
    mask.jxl            the aircraft mask as M shows it, with its alpha
    compressed.json     where each aircraft is seen in the mask, and that all are complete

The PNG images are gone for good afterwards, so nothing is deleted before the new files of the
whole animation are written, read again and compared with the pixels they were made of. An
animation that lacks anything, above all its photo, is left as it is, and so is one whose prompt
still waits for its ``render.png``.

A frame with ``compressed.json`` is done, whatever PNG images it still has: an interrupted run
is taken up again by deleting those, unless one is newer. Without it the frame is made anew, from
the PNG images, of which none is gone then. ``z.jxl`` is the exception: when a done frame lacks it,
or has it with another stride, it is made of ``render.z.jxl``.

The pictures are those of the export (``frame_pictures.py``), which copies them. Nothing here needs
a window.
"""

from __future__ import annotations

import errno
import json
import os
import stat
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize

from ai_mod_painter.core import jxl
from ai_mod_painter.core.aircraft_mask import PALETTE
from ai_mod_painter.core.depth import DEFAULT_STRIDE, every, reduced_size
from ai_mod_painter.core.frame_mask import FrameMask
from ai_mod_painter.core.frame_pictures import (
    DEPTH_QUALITY,
    MASK_QUALITY,
    PHOTO_QUALITY,
    RENDER_QUALITY,
    PictureError,
    Quality,
    filled_up,
    mask_of,
    mask_pixels,
    missing_in,
    pack,
    pixels_of,
    whole_depth,
)
from ai_mod_painter.core.keypoints import SCENE_FILE, KeypointError, KeypointLibrary, read_scene
from ai_mod_painter.core.layer_presets import (
    COMPRESSED,
    DEPTH_LAYER,
    MASK_LAYER,
    PHOTO_LAYER,
    RENDER_LAYER,
    SMALL_DEPTH_LAYER,
    image_of,
)
from ai_mod_painter.core.library import Frame, scan_animation
from ai_mod_painter.core.processes import default_workers, share
from ai_mod_painter.core.prompt_queue import waiting_prompts
from ai_mod_painter.core.review import queued_files

INFO_FILE = "compressed.json"
VERSION = 1
IMAGES = (*COMPRESSED.values(), MASK_LAYER)
"""What a compressed frame must have."""
NEW_FILES = (SMALL_DEPTH_LAYER, *IMAGES, INFO_FILE)
"""In the order they get their names: the last one says that all are there."""
DELETED_EXTENSION = ".png"
PART = ".part"
"""Behind the name of a file until it is complete; the application shows no such file."""
MAX_DIFFERENCE = 12.0
"""How far the colors of a lossy picture may be from the original on average, of 255. It is about 1
for renders; more than this means that something went wrong."""
TRIES = 10
"""A virus scanner or a program that shows an image may hold a file for a moment."""
DISK_FULL = "The disk is full"

Rectangle = tuple[int, int, int, int]
IsCancelled = Callable[[], bool]


class CompressError(Exception):
    """Why an animation is not compressed; the message is for the user."""


class NoPhotoError(CompressError):
    pass


# --- what a compressed frame says of itself ---------------------------------------------------


@dataclass(frozen=True)
class CompressedFrame:
    missing: tuple[int, int]
    """How many columns and rows its photo lacked."""
    rectangles: dict[str, Rectangle]
    """Where the aircraft are seen in the mask, by their ``id`` in lower case."""


def read_compressed(folder: Path) -> CompressedFrame | None:
    """What a frame folder says of itself; ``None`` when it is not, or not wholly, compressed."""
    if not all((Path(folder) / name).is_file() for name in IMAGES):
        return None
    try:
        data = json.loads((Path(folder) / INFO_FILE).read_text(encoding="utf-8"))
        if data["version"] != VERSION:
            return None
        columns, rows = (int(value) for value in data["photo_lacked"])
        rectangles = {}
        for entry in data["aircraft"]:
            if entry["rectangle"] is not None:
                left, top, right, bottom = (int(value) for value in entry["rectangle"])
                rectangles[str(entry["id"])] = (left, top, right, bottom)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return CompressedFrame((columns, rows), rectangles)


def read_small_depth(folder: Path, stride: int) -> bytes | None:
    """The content of ``z.jxl`` of a compressed frame; ``None`` unless it has this ``stride``."""
    path, size = folder / SMALL_DEPTH_LAYER, jxl.read_size(folder / COMPRESSED[DEPTH_LAYER])
    if size is None or jxl.read_size(path) != reduced_size(size, stride):
        return None
    return path.read_bytes()


def small_depth_pixels(folder: Path, stride: int) -> np.ndarray:
    """What belongs into ``z.jxl`` of a compressed frame. Raises ``PictureError``."""
    name = COMPRESSED[DEPTH_LAYER]
    try:
        return every(jxl.decode((folder / name).read_bytes()), stride)
    except ValueError as error:
        raise PictureError(f"{name} in {folder.name}: {error}") from None


def _info(mask: FrameMask, size: tuple[int, int], missing: tuple[int, int]) -> bytes:
    seen = mask.rectangles(QSize(*size))
    aircraft = [
        {"id": name, "color": PALETTE[i % len(PALETTE)], "rectangle": seen.get(name)}
        for i, name in enumerate(mask.ids)
    ]
    data = {"version": VERSION, "photo_lacked": missing, "aircraft": aircraft}
    return (json.dumps(data, ensure_ascii=False) + "\n").encode()


# --- one animation ----------------------------------------------------------------------------


def compress_animation(
    animation: Path,
    library: KeypointLibrary,
    waiting: frozenset[str] = frozenset(),
    stride: int = DEFAULT_STRIDE,
) -> int | None:
    """Compress an animation. Returns the bytes it saved, or ``None`` when it was compressed.

    ``z.jxl`` gets every ``stride``-th pixel.
    ``waiting`` are the queue files whose prompts are not processed yet. Raises ``CompressError``
    when something is missing and ``OSError`` when a file cannot be written; every PNG image is
    still there then.
    """
    try:
        frames = scan_animation(animation).frames
    except OSError as error:
        raise CompressError(f"cannot read the folder: {error.strerror or error}") from None
    if not frames:
        raise CompressError("no images")
    todo = [frame for frame in frames if read_compressed(frame.path) is None]
    small = [f for f in frames if f not in todo and read_small_depth(f.path, stride) is None]
    if not todo and not small and not any(_images_to_delete(frame.path) for frame in frames):
        return None
    _check(frames, todo)
    if waiting.intersection(queued_files(animation)):
        raise CompressError("its prompt is still in the queue")
    for frame in frames:
        if frame not in todo:
            _check_age(frame.path)
    infos: dict[Path, bytes] = {}
    try:
        for frame in todo:
            infos[frame.path] = _make(frame, library, stride)
        for frame in small:
            pixels = small_depth_pixels(frame.path, stride)
            _write_part(frame, SMALL_DEPTH_LAYER, pixels, DEPTH_QUALITY)
        added = sum(_put_in_place(folder, info) for folder, info in infos.items())
        added += sum(_replace_small_depth(frame.path) for frame in small)
    except (PictureError, KeypointError) as error:
        raise CompressError(str(error)) from None
    finally:
        for frame in (*todo, *small):
            _clean_up(frame.path)
    return sum(_delete_images(frame.path) for frame in frames) - added


def _check(frames: Iterable[Frame], todo: Iterable[Frame]) -> None:
    """Raise a ``CompressError`` when a file is missing, before anything is made."""
    if all(image_of(frame, PHOTO_LAYER) is None for frame in frames):
        raise NoPhotoError(f"no {PHOTO_LAYER}")
    for frame in todo:
        if PHOTO_LAYER not in frame.files:
            raise NoPhotoError(f"no {PHOTO_LAYER} in {frame.name}")
        for layer in (RENDER_LAYER, DEPTH_LAYER):
            if layer not in frame.files:
                raise CompressError(f"no {layer} in {frame.name}")
        if not (frame.path / SCENE_FILE).is_file():
            raise CompressError(f"no {SCENE_FILE} in {frame.name}")


def _check_age(folder: Path) -> None:
    """Raise a ``CompressError`` when a PNG image came after the frame was compressed.

    What an interrupted run left is older; a newer one, such as another photo, is in none of the
    new files.
    """
    made = (folder / INFO_FILE).stat().st_mtime_ns
    for path in _images_to_delete(folder):
        if path.stat().st_mtime_ns > made:
            raise CompressError(f"{path.name} in {folder.name} is newer than the compressed images")


def _make(frame: Frame, library: KeypointLibrary, stride: int) -> bytes:
    """Write the new images of a frame beside the old ones, with ``PART`` behind their names.

    Returns the content of ``INFO_FILE``.
    """
    depth = pixels_of(frame.files[DEPTH_LAYER])
    scene = read_scene(frame.path)
    size = (scene.image_size if scene is not None else None) or (depth.shape[1], depth.shape[0])
    depth = whole_depth(depth, size)
    _write_part(frame, DEPTH_LAYER, depth, DEPTH_QUALITY)
    _write_part(frame, SMALL_DEPTH_LAYER, every(depth, stride), DEPTH_QUALITY)
    photo = pixels_of(frame.files[PHOTO_LAYER])
    missing = missing_in(photo, size)
    _write_part(frame, PHOTO_LAYER, filled_up(photo, size, PHOTO_LAYER), PHOTO_QUALITY)
    render = pixels_of(frame.files[RENDER_LAYER])
    _write_part(frame, RENDER_LAYER, filled_up(render, size, RENDER_LAYER), RENDER_QUALITY)
    mask = mask_of(frame, library)
    _write_part(frame, MASK_LAYER, mask_pixels(mask, size), MASK_QUALITY)
    return _info(mask, size, missing)


def _write_part(frame: Frame, layer: str, pixels: np.ndarray, quality: Quality) -> None:
    """Write one image and read it again. Raises ``PictureError`` when it is not the same."""
    name = COMPRESSED.get(layer, layer)
    path = frame.path / f"{name}{PART}"
    _write(path, pack(pixels, quality))
    try:
        again = jxl.decode(path.read_bytes())
    except ValueError as error:
        raise PictureError(f"{name} in {frame.name}: {error}") from None
    if not _is_same(pixels, again, quality):
        raise PictureError(f"{name} in {frame.name} differs from the original")


def _is_same(pixels: np.ndarray, again: np.ndarray, quality: Quality) -> bool:
    if pixels.ndim == 3 and pixels.shape[2] == 4 and again.shape[2:] == (3,):
        if not (pixels[..., 3] == 255).all():
            return False
        pixels = pixels[..., :3]  # the encoder leaves out an alpha that says nothing
    if pixels.shape != again.shape or pixels.dtype != again.dtype:
        return False
    if quality.lossless:
        return np.array_equal(pixels, again)
    difference = np.abs(pixels.astype(np.int16) - again)
    if pixels.ndim == 3 and pixels.shape[2] == 4:  # what is transparent has no color
        difference = difference[pixels[..., 3] > 0]
    return difference.size == 0 or float(difference.mean()) <= MAX_DIFFERENCE


def _write(path: Path, content: bytes) -> None:
    """Write a file and wait until the disk has it: what it is made of is deleted soon."""
    with path.open("wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def _put_in_place(folder: Path, info: bytes) -> int:
    """Give the new files of a frame their names, ``INFO_FILE`` last. Returns their size."""
    _write(folder / f"{INFO_FILE}{PART}", info)
    placed: list[Path] = []
    try:
        for name in NEW_FILES:
            placed.append(_give_name(folder, name))
    except OSError:
        for path in placed:
            path.unlink(missing_ok=True)
        raise
    return sum(path.stat().st_size for path in placed)


def _replace_small_depth(folder: Path) -> int:
    """Put a new ``z.jxl`` in place of an older one. Returns how many bytes more that are."""
    path = folder / SMALL_DEPTH_LAYER
    before = path.stat().st_size if path.is_file() else 0
    return _give_name(folder, SMALL_DEPTH_LAYER).stat().st_size - before


def _give_name(folder: Path, name: str) -> Path:
    part, final = folder / f"{name}{PART}", folder / name
    _try_again(lambda: os.replace(part, final))
    return final


def _clean_up(folder: Path) -> None:
    for name in NEW_FILES:
        try:
            (folder / f"{name}{PART}").unlink(missing_ok=True)
        except OSError:
            continue  # it is ignored, and overwritten by the next run


def _images_to_delete(folder: Path) -> list[Path]:
    """Every PNG image in a frame folder, whatever its name."""
    with os.scandir(folder) as entries:
        return [
            Path(entry.path)
            for entry in entries
            if os.path.splitext(entry.name)[1].casefold() == DELETED_EXTENSION and entry.is_file()
        ]


def _delete_images(folder: Path) -> int:
    """Delete the PNG images of a compressed frame. Returns how many bytes that were."""
    if read_compressed(folder) is None:
        raise CompressError(
            f"the new files in {folder.name} are not complete, nothing deleted there"
        )
    freed = 0
    for path in _images_to_delete(folder):
        size = path.stat().st_size
        try:
            _try_again(lambda path=path: _delete(path))
        except OSError as error:
            why = error.strerror or error
            raise CompressError(
                f"compressed, but {path.name} in {folder.name} cannot be deleted: {why}"
            ) from None
        freed += size
    return freed


def _delete(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        os.chmod(path, stat.S_IWRITE)  # it may be read-only
        path.unlink(missing_ok=True)


def _try_again(action: Callable[[], None]) -> None:
    for attempt in range(TRIES):
        try:
            action()
            return
        except PermissionError:
            if attempt == TRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


# --- many animations --------------------------------------------------------------------------


@dataclass
class Summary:
    done: int = 0
    compressed: int = 0
    before: int = 0
    """How many were compressed already."""
    without_photo: list[str] = field(default_factory=list)
    """The names of those left as they are because they have no photo."""
    skipped: list[tuple[str, str]] = field(default_factory=list)
    """The name of every other one that is not compressed, and why."""
    saved: int = 0
    """Bytes."""
    stopped: bool = False
    problem: str = ""
    """What ended it early."""


@dataclass(frozen=True)
class _Outcome:
    saved: int | None = None
    """``None`` when it was compressed already."""
    why: str = ""
    """Empty unless it is left as it is."""
    has_no_photo: bool = False
    is_disk_full: bool = False


_library: KeypointLibrary | None = None
"""Of a worker process, so that every model is read once."""
_waiting: frozenset[str] = frozenset()
_stride = DEFAULT_STRIDE


def _start_worker(models_dir: Path, waiting: frozenset[str], stride: int) -> None:
    global _library, _waiting, _stride
    _library, _waiting, _stride = KeypointLibrary(models_dir), waiting, stride


def _compress_in_worker(animation: Path) -> _Outcome:
    assert _library is not None
    return _compress(animation, _library, _waiting, _stride)


def _compress(
    animation: Path, library: KeypointLibrary, waiting: frozenset[str], stride: int
) -> _Outcome:
    try:
        return _Outcome(compress_animation(animation, library, waiting, stride))
    except CompressError as error:
        return _Outcome(why=str(error), has_no_photo=isinstance(error, NoPhotoError))
    except OSError as error:
        is_full = error.errno == errno.ENOSPC
        return _Outcome(why=f"{error.strerror or error}", is_disk_full=is_full)
    except Exception as error:  # one animation must not end the others
        return _Outcome(why=f"{type(error).__name__}: {error}")


def compress_animations(
    animations: Sequence[Path],
    models_dir: Path,
    queue_dir: Path,
    report: Callable[[Summary], None] = lambda _summary: None,
    is_cancelled: IsCancelled = lambda: False,
    workers: int | None = None,
    stride: int = DEFAULT_STRIDE,
) -> Summary:
    """Compress the animations in several processes; ``queue_dir`` is where the prompts wait.

    When ``is_cancelled`` or on a full disk the animations being compressed are finished and no more
    are started.
    """
    waiting = waiting_prompts(queue_dir)
    summary = Summary()
    skipped: dict[int, tuple[str, str]] = {}
    without_photo: dict[int, str] = {}

    def add(number: int, outcome: _Outcome) -> None:
        summary.done += 1
        name = animations[number].name
        if outcome.has_no_photo:
            without_photo[number] = name
            summary.without_photo.append(name)
        elif outcome.why:
            skipped[number] = (name, outcome.why)
            summary.skipped.append(skipped[number])
        elif outcome.saved is None:
            summary.before += 1
        else:
            summary.compressed += 1
            summary.saved += outcome.saved
        if outcome.is_disk_full:
            summary.problem = DISK_FULL
        report(summary)

    def must_stop() -> bool:
        return bool(summary.problem) or is_cancelled()

    workers = min(default_workers() if workers is None else workers, len(animations))
    try:
        if workers <= 1:
            library = KeypointLibrary(models_dir)
            for number, animation in enumerate(animations):
                if must_stop():
                    break
                add(number, _compress(animation, library, waiting, stride))
        else:
            start_args = (models_dir, waiting, stride)
            share(
                animations, _compress_in_worker, _start_worker, start_args, workers, add, must_stop
            )
    except BrokenProcessPool:
        summary.problem = "A process of the compression ended unexpectedly"
    summary.stopped = summary.done < len(animations)
    # In the order of the list, not in the one the processes ended.
    summary.skipped = [skipped[number] for number in sorted(skipped)]
    summary.without_photo = [without_photo[number] for number in sorted(without_photo)]
    return summary
