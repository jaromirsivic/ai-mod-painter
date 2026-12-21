"""Keypoints of the aircraft in a frame, projected into the image (Show Keypoints).

This module and the two named in ``CLAUDE.md`` are the only places that know render file
names. A frame folder may hold ``scene.json`` (written by the renderer):

- ``camera.position``: the camera's 4x4 world matrix (rows) and
  ``camera.projection_matrix`` its 4x4 perspective matrix, whose -1..1 range spans the
  whole render (and so the whole shown image, whatever its size);
- ``aircraft[]``: ``model_id`` (a folder name in the models folder), ``position`` (the
  aircraft root's 4x4 world matrix) and ``rig_controls`` with the wing bend
  (``Bend_both_deg`` or ``Wing flex``);
- ``random.weather_time``: the UTC time of the weather and sun (``2020-02-01T14:37Z``), or
  an empty string when the sun was not drawn at random. ``read_weather_time`` reads it for
  the season of the prompt (see ``prompt_queue.py``).

``scene_frames`` lists every frame folder of an animation that has ``scene.json``, also
the ones without images (which are no frames of ``library.scan_animation``): the second
slider of the master bar picks among them the frame whose keypoints are drawn.

``<models folder>/<model_id>/keypoints-simple.json`` (from ``prepare-keypoints`` in the
airplane-models repository) is a list of samples ``{"bend_deg", "keypoints": [{"name",
"x", "y", "z", "r"}]}`` in metres relative to the aircraft root; ``r`` is 0 for a point
and the radius of a sphere. The sample used is the scene's bend rounded to 0.25 degrees.

The projection matrix has ``w = z`` in camera space, which is negative in front of the
camera, so image points are ``clip.xyz / -w``. Points behind the camera are left out.
Nothing here needs Qt.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ai_mod_painter.core.library import natural_key

SCENE_FILE = "scene.json"
KEYPOINTS_FILE = "keypoints-simple.json"
BEND_CONTROLS = ("Bend_both_deg", "Wing flex")
BEND_STEP = 0.25
SPHERE_SEGMENTS = 96

Matrix = tuple[tuple[float, ...], ...]
Point = tuple[float, float]


class KeypointError(Exception):
    """A scene or keypoint file that cannot be used; the message is for the status line."""


@dataclass(frozen=True)
class Keypoint:
    name: str
    x: float
    y: float
    z: float
    r: float


@dataclass(frozen=True)
class SceneAircraft:
    id: str
    model_id: str
    matrix: Matrix
    bend: float


@dataclass(frozen=True)
class Scene:
    camera: Matrix
    projection: Matrix
    aircraft: list[SceneAircraft]


@dataclass
class Projection:
    dots: list[Point] = field(default_factory=list)
    spheres: list[list[Point]] = field(default_factory=list)
    """One closed outline of ``SPHERE_SEGMENTS`` image points per sphere."""
    notes: list[str] = field(default_factory=list)


# --- 4x4 matrices (row-major tuples) -------------------------------------------------------


def _matrix(value: object, what: str) -> Matrix:
    try:
        rows = tuple(tuple(float(v) for v in row) for row in value)  # type: ignore[union-attr]
    except (TypeError, ValueError):
        raise KeypointError(f"{what} is not a 4x4 matrix") from None
    if len(rows) != 4 or any(len(row) != 4 for row in rows):
        raise KeypointError(f"{what} is not a 4x4 matrix")
    return rows


def multiply(a: Matrix, b: Matrix) -> Matrix:
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)) for i in range(4)
    )


def transform(m: Matrix, p: Sequence[float]) -> tuple[float, float, float, float]:
    x, y, z = p[0], p[1], p[2]
    return tuple(row[0] * x + row[1] * y + row[2] * z + row[3] for row in m)  # type: ignore[return-value]


def invert(m: Matrix) -> Matrix:
    """Gauss-Jordan inverse; raises ``KeypointError`` for a singular matrix."""
    a = [list(row) + [1.0 if i == j else 0.0 for j in range(4)] for i, row in enumerate(m)]
    for col in range(4):
        pivot = max(range(col, 4), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            raise KeypointError("the camera matrix cannot be inverted")
        a[col], a[pivot] = a[pivot], a[col]
        scale = a[col][col]
        a[col] = [v / scale for v in a[col]]
        for r in range(4):
            if r != col and a[r][col] != 0.0:
                factor = a[r][col]
                a[r] = [v - factor * w for v, w in zip(a[r], a[col], strict=True)]
    return tuple(tuple(row[4:]) for row in a)


# --- files --------------------------------------------------------------------------------


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise KeypointError(f"cannot read {path.name}: {error.strerror or error}") from None
    except ValueError:
        raise KeypointError(f"{path.name} is not valid JSON") from None


def _bend(controls: object) -> float:
    if isinstance(controls, dict):
        for key in BEND_CONTROLS:
            value = controls.get(key)
            if isinstance(value, int | float):
                return float(value)
    return 0.0


def scene_frames(animation_folder: Path) -> list[tuple[str, Path]]:
    """``(name, folder)`` of every subfolder with ``scene.json``, sorted naturally.

    Frame folders without images count too. An animation folder that cannot be listed
    gives an empty list.
    """
    try:
        with os.scandir(animation_folder) as entries:
            folders = [(e.name, Path(e.path)) for e in entries if _is_dir(e)]
    except OSError:
        return []
    found = [(name, path) for name, path in folders if (path / SCENE_FILE).is_file()]
    found.sort(key=lambda item: natural_key(item[0]))
    return found


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


_scene_cache: dict[Path, tuple[int, Scene]] = {}


def read_scene(frame_folder: Path) -> Scene | None:
    """The scene of a frame folder, or ``None`` when it has no ``scene.json``.

    Cached by modification time. Raises ``KeypointError`` for a file that cannot be used.
    """
    path = Path(frame_folder) / SCENE_FILE
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return None
    cached = _scene_cache.get(path)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    data = _read_json(path)
    try:
        camera = data["camera"]  # type: ignore[index]
        optics = camera.get("optics") or {}
        if optics.get("type", "PERSP") != "PERSP":
            raise KeypointError(f"the camera is {optics.get('type')}, not perspective")
        aircraft = [
            SceneAircraft(
                id=str(entry.get("id", "")),
                model_id=str(entry["model_id"]),
                matrix=_matrix(entry["position"], "aircraft position"),
                bend=_bend(entry.get("rig_controls")),
            )
            for entry in data.get("aircraft", [])  # type: ignore[union-attr]
        ]
        scene = Scene(
            camera=_matrix(camera["position"], "camera position"),
            projection=_matrix(camera["projection_matrix"], "camera projection_matrix"),
            aircraft=aircraft,
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise KeypointError(f"{SCENE_FILE} lacks the camera or aircraft data") from None
    if len(_scene_cache) > 512:
        _scene_cache.clear()
    _scene_cache[path] = (mtime, scene)
    return scene


def read_weather_time(frame_folder: Path) -> datetime | None:
    """``random.weather_time`` of a frame's ``scene.json``.

    ``None`` when there is no ``scene.json`` or it has no weather time. Raises
    ``KeypointError`` for a file that cannot be read or a time that is not ISO 8601.
    """
    path = Path(frame_folder) / SCENE_FILE
    if not path.is_file():
        return None
    data = _read_json(path)
    options = data.get("random") if isinstance(data, dict) else None
    value = options.get("weather_time") if isinstance(options, dict) else None
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        raise KeypointError(f"weather_time {value!r} in {SCENE_FILE} is not a time") from None


Samples = list[tuple[float, list[Keypoint]]]


def parse_samples(data: object) -> Samples:
    """``keypoints-simple.json`` content -> ``[(bend_deg, keypoints)]`` sorted by bend."""
    try:
        samples = [
            (
                float(sample["bend_deg"]),
                [
                    Keypoint(
                        str(row["name"]),
                        float(row["x"]),
                        float(row["y"]),
                        float(row["z"]),
                        float(row["r"]),
                    )
                    for row in sample["keypoints"]
                ],
            )
            for sample in data  # type: ignore[union-attr]
        ]
    except (KeyError, TypeError, ValueError):
        raise KeypointError(f"{KEYPOINTS_FILE} has an unexpected shape") from None
    if not samples:
        raise KeypointError(f"{KEYPOINTS_FILE} has no samples")
    samples.sort(key=lambda sample: sample[0])
    return samples


def nearest_sample(samples: Samples, bend: float) -> list[Keypoint]:
    """The sample for ``bend`` rounded to 0.25 degrees (the closest one when it is missing)."""
    rounded = round(bend / BEND_STEP) * BEND_STEP
    return min(samples, key=lambda sample: abs(sample[0] - rounded))[1]


class KeypointLibrary:
    """Reads and caches ``keypoints-simple.json`` of the models in one models folder."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = Path(models_dir)
        self._cache: dict[str, tuple[int, Samples]] = {}

    def samples(self, model_id: str) -> Samples:
        path = self.models_dir / model_id / KEYPOINTS_FILE
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            raise KeypointError(f"no {KEYPOINTS_FILE} for {model_id}") from None
        cached = self._cache.get(model_id)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        try:
            samples = parse_samples(_read_json(path))
        except KeypointError as error:
            raise KeypointError(f"{model_id}: {error}") from None
        self._cache[model_id] = (mtime, samples)
        return samples


# --- projection ---------------------------------------------------------------------------


def _sub(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(a: Sequence[float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _scaled(a: Sequence[float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _uniform_scale(m: Matrix) -> float:
    return sum(_length((m[0][c], m[1][c], m[2][c])) for c in range(3)) / 3


class _Camera:
    def __init__(self, scene: Scene, image_size: tuple[float, float]) -> None:
        self.view_projection = multiply(scene.projection, invert(scene.camera))
        self.eye = (scene.camera[0][3], scene.camera[1][3], scene.camera[2][3])
        # NDC -1..1 spans the whole render, so it spans the whole shown image too.
        self.sx = image_size[0] / 2
        self.sy = image_size[1] / 2

    def project(self, world: Sequence[float]) -> Point | None:
        x, y, _z, w = transform(self.view_projection, world)
        if w > -1e-9:  # on or behind the camera plane
            return None
        return ((x / -w + 1) * self.sx, (1 - y / -w) * self.sy)


def _sphere_outline(camera: _Camera, centre: Sequence[float], radius: float) -> list[Point] | None:
    """The silhouette of a sphere as Blender's keypoint overlay draws it."""
    to_eye = _sub(camera.eye, centre)
    distance = _length(to_eye)
    if distance <= radius:
        return None
    normal = _scaled(to_eye, 1 / distance)
    offset = radius * radius / distance
    ring = math.sqrt(radius * radius - offset * offset)
    helper = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _cross(normal, helper)
    u = _scaled(u, ring / _length(u))
    v = _cross(normal, u)
    base = (
        centre[0] + normal[0] * offset,
        centre[1] + normal[1] * offset,
        centre[2] + normal[2] * offset,
    )
    outline = []
    for i in range(SPHERE_SEGMENTS):
        angle = i * math.tau / SPHERE_SEGMENTS
        c, s = math.cos(angle), math.sin(angle)
        point = camera.project(
            (
                base[0] + c * u[0] + s * v[0],
                base[1] + c * u[1] + s * v[1],
                base[2] + c * u[2] + s * v[2],
            )
        )
        if point is None:
            return None
        outline.append(point)
    return outline


def project(scene: Scene, library: KeypointLibrary, image_size: tuple[float, float]) -> Projection:
    """Dots and sphere outlines of every aircraft, in pixels of an image of ``image_size``.

    Positions stay floats. Problems with single aircraft go to ``notes``; a scene whose
    camera cannot be inverted raises ``KeypointError``.
    """
    result = Projection()
    camera = _Camera(scene, image_size)
    missing: list[str] = []
    for aircraft in scene.aircraft:
        try:
            samples = library.samples(aircraft.model_id)
        except KeypointError as error:
            if aircraft.model_id not in missing:
                missing.append(aircraft.model_id)
                result.notes.append(str(error))
            continue
        scale = _uniform_scale(aircraft.matrix)
        drawn_spheres: set[tuple[float, float, float, float]] = set()
        for point in nearest_sample(samples, aircraft.bend):
            world = transform(aircraft.matrix, (point.x, point.y, point.z))
            if point.r <= 0:
                dot = camera.project(world)
                if dot is not None:
                    result.dots.append(dot)
                continue
            key = (round(world[0], 6), round(world[1], 6), round(world[2], 6), point.r)
            if key in drawn_spheres:  # alias names of one physical sphere
                continue
            drawn_spheres.add(key)
            outline = _sphere_outline(camera, world, point.r * scale)
            if outline is not None:
                result.spheres.append(outline)
    return result
