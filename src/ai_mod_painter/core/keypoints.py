"""Keypoints of the aircraft in a frame, projected into the image (Show Keypoints).

This module and those named in ``CLAUDE.md`` are the only places that know render file
names. A frame folder may hold ``scene.json`` (written by the renderer):

- ``camera.position``: the camera's 4x4 world matrix (rows) and
  ``camera.projection_matrix`` its 4x4 perspective matrix, whose -1..1 range spans the
  whole render (and so the whole shown image, whatever its size);
- ``aircraft[]``: ``model_id`` (a folder name in the models folder), ``position`` (the
  aircraft root's 4x4 world matrix) and ``rig_controls`` with the wing bend
  (``Bend_both_deg`` or ``Wing flex``) or, of a helicopter, the forward tilt of its main rotor
  (``Rotor_tilt_deg``), which is its bend everywhere here;
- ``height_above_terrain_m`` of the ``camera`` and of every aircraft: metres above the bare ground
  below it, without buildings and trees; an aircraft is measured from its main gear. ``null`` where
  the renderer knows no terrain. The prompt says them (``prompt_scene.py``);
- ``random.weather_time``: the UTC time of the weather and sun (``2020-02-01T14:37Z``), or
  an empty string when the sun was not drawn at random. ``read_weather_time`` reads it for
  the season of the prompt (see ``prompt_queue.py``).

``image_points`` gives the same points as data for the export (``export.py``), and
``KeypointLibrary.problem`` says what a model lacks for that. ``scene_facts`` gives what its index
says of a scene: where the camera and the aircraft are from the centre of the airport, the weather,
the sun and the clouds. The camera's own ``location`` and ``rotation`` in the file are relative to
its parent, so they come from its ``position``.

``scene_frames`` lists every frame folder of an animation that has ``scene.json``, also
the ones without images (which are no frames of ``library.scan_animation``): the second
slider of the master bar picks among them the frame whose keypoints are drawn.

``<models folder>/<model_id>/keypoints-simple.json`` (from ``prepare-keypoints`` in the
airplane-models repository) is a list of samples ``{"bend_deg", "keypoints": [{"name",
"x", "y", "z", "r"}]}`` in metres relative to the aircraft root; ``r`` is 0 for a point
and the radius of a sphere. The sample used is the scene's bend rounded to 0.25 degrees.

``<models folder>/<model_id>/mesh-simple.json`` (from the same tool) is the simplified outer
surface of the aircraft in the same coordinates: ``triangles`` (vertex numbers), ``vertices``
at bend 0, ``moving`` (the numbers of the vertices the bend moves) and ``samples`` with
``{"bend_deg", "vertices"}`` of only those, between which the positions are interpolated.
``bend_control`` is ``Rotor_tilt_deg`` when the bend is the tilt of a rotor.
``see_through`` (only with a rotor or a propeller) are the numbers of the triangles of its
blades: they spin and are blurred, so they are drawn but hide nothing. A point is hidden when
the rest of that surface crosses the line from the camera more than ``HIDDEN_TOLERANCE``
before it (``occlusion.py``). ``keypoints-description.json`` beside them is only copied by the
export. Only the point's own aircraft counts, with its flaps, gear and rudders as saved in the
model. Without the file the points are drawn as unknown.

The projection matrix has ``w = z`` in camera space, which is negative in front of the
camera, so image points are ``clip.xyz / -w``. Points behind the camera are left out. Points
beside the image are kept and marked, and every aircraft gets the smallest upright rectangle
around its points, which knows whether all of them are inside the image. A polygon made of
keypoints (``project_polygons``) is cut at the camera plane, as its lines may go behind it. A
TicTac (``project_tic_tacs``) is the outline around two spheres, which are not drawn themselves
then.
Every polygon, TicTac and sphere has a ``distance``: metres from the camera to the mean of its
points, so that the farthest can be drawn first. A change by hand has no depth and does not count.

Points changed by hand (``manual_keypoints.py``) can be passed to both: they lie where the user
put them, as visible as the user said, and the polygons and rectangles follow. The sphere
``MOTORSPHERE_<n>`` goes with the point ``MOTOR_<n>`` in its centre, and ``MOTORSPHERE_BACK_<n>``
at the other end of the engine moves by as much; both keep their size. The sizes of the filter,
the zoom to an aircraft and the mask do without them.

The points the user added to a model (``custom_keypoints.py``) are drawn with its own ones, also in
polygons and TicTacs, but count for nothing else: not for the rectangles, sizes and distances.
They cannot be changed by hand in the image. One on the surface moves with the wing: by as much as
the nearest triangle of the surface.
Nothing here needs Qt.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections import Counter, OrderedDict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import cached_property
from pathlib import Path

import numpy as np

from ai_mod_painter.core.clipping import clip_line, clip_polygon, convex_hull
from ai_mod_painter.core.custom_keypoints import CustomKeypoints
from ai_mod_painter.core.library import natural_key
from ai_mod_painter.core.manual_keypoints import Key, ManualError, ManualPoint, read_manual
from ai_mod_painter.core.occlusion import Occluder
from ai_mod_painter.core.surface import Anchor, Surface

SCENE_FILE = "scene.json"
KEYPOINTS_FILE = "keypoints-simple.json"
MESH_FILE = "mesh-simple.json"
DESCRIPTION_FILE = "keypoints-description.json"
MODEL_FILES = (KEYPOINTS_FILE, DESCRIPTION_FILE, MESH_FILE)
"""What an export copies of every model."""
HEIGHT_KEY = "height_above_terrain_m"
WEATHER_FACTS = ("visibility_km", "sampled_local_time")
CONTROL_FACTS = (
    *("Sun_azimuth_deg", "Sun_elevation_deg"),
    *("Cloud_type", "Cloud_coverage_pct", "Cloud_base_m"),
)
OPERATIONS = {"flight": "flyby"}
"""Operations of the scene that are called otherwise in the names of the animations."""
ROTOR_TILT = "Rotor_tilt_deg"
BEND_CONTROLS = ("Bend_both_deg", "Wing flex", ROTOR_TILT)
BEND_STEP = 0.25
SPHERE_SEGMENTS = 96
HIDDEN_TOLERANCE = 0.3
"""Metres: a surface closer than this before a point does not hide it."""
MAX_OCCLUDERS = 8
"""How many surfaces (a model at one bend) are kept ready."""
MAX_ANCHORS = 1000
"""How many places of custom points on a surface are kept."""
NEAR = 0.1
"""Metres before the camera where the polygons are cut."""
_ENGINE_SPHERE = re.compile(r"MOTORSPHERE_(?:BACK_)?(\d+)")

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
    is_custom: bool = False
    """Added by the user."""


@dataclass(frozen=True)
class SceneAircraft:
    id: str
    model_id: str
    matrix: Matrix
    bend: float
    type: str = ""
    """Such as ``Airbus A380-861``, for the user."""
    height: float | None = None
    """Metres from its main gear down to the terrain."""


@dataclass(frozen=True)
class Scene:
    camera: Matrix
    projection: Matrix
    aircraft: list[SceneAircraft]
    main: int | None = None
    """Which of them is the main one, the one the camera was placed for."""
    image_size: tuple[int, int] | None = None
    offset_ms: float | None = None
    """When it is, from the first frame of the animation."""
    camera_height: float | None = None
    """Metres from the camera down to the terrain; negative below it."""


@dataclass(frozen=True)
class Dot:
    """A projected point; ``hidden`` by its aircraft, or ``None`` when that is not known."""

    x: float
    y: float
    hidden: bool | None
    outside: bool = False
    """The point lies beside the image."""
    key: Key | None = None
    """What a change by hand is saved under; ``None`` for a point that cannot be changed."""
    number: int = 0
    """Its place in the keypoint file."""
    changed: bool = False
    """The user moved it or set its visibility."""
    is_custom: bool = False
    """The user added it to the model."""


@dataclass(frozen=True)
class Box:
    """The smallest upright rectangle around the projected points of one aircraft."""

    left: float
    top: float
    right: float
    bottom: float
    complete: bool
    """Every point of the aircraft is inside the image (hidden or not)."""
    aircraft: str = ""
    """Its type."""
    aircraft_id: str = ""
    """Its ``id`` in the scene, the first part of a dot's ``key``."""
    behind: bool = False
    """A point of it lies behind the camera, so the aircraft is larger than the rectangle."""

    def reaches_into(self, image_size: tuple[float, float]) -> bool:
        """Whether a part of it lies in the image."""
        width, height = image_size
        return self.right > 0 and self.left < width and self.bottom > 0 and self.top < height


@dataclass(frozen=True)
class Label:
    """The name of a drawn point, or of a drawn sphere at its centre."""

    x: float
    y: float
    name: str
    aircraft: str = ""
    """The type of its aircraft."""
    hidden: bool | None = None
    """By its aircraft (of a sphere: its centre), or ``None`` when that is not known."""
    outside: bool = False
    """It lies beside the image."""


@dataclass(frozen=True)
class Area:
    """A polygon or TicTac of one aircraft in the image; what lies behind the camera is cut off."""

    corners: list[Point]
    """The corners to fill, empty when only a line is left."""
    lines: list[list[Point]]
    """The lines between its points; one that ends where it starts is closed."""
    distance: float
    """Metres from the camera to the mean of its points (for a TicTac, of the two centres)."""


@dataclass(frozen=True)
class Sphere:
    """A sphere of one aircraft in the image."""

    outline: list[Point]
    """Closed, of ``SPHERE_SEGMENTS`` points."""
    distance: float
    """Metres from the camera to its centre."""
    is_custom: bool = False
    """The user added it to the model."""


@dataclass
class Projection:
    dots: list[Dot] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    """In the order of the keypoint files. Several names may lie at one place."""
    spheres: list[Sphere] = field(default_factory=list)
    boxes: list[Box] = field(default_factory=list)
    """One per aircraft with a point in front of the camera, the nearest aircraft first (the
    order of the mask colors); it may reach or lie beside the image."""
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ImagePoint:
    """A keypoint in the image as data: ``x``, ``y`` and ``radius`` in pixels."""

    name: str
    x: float
    y: float
    visible: bool
    """Its aircraft does not hide it (of a sphere: its centre). It may lie beside the image."""
    distance: float
    """Metres from the camera, in a straight line as in the depth images."""
    radius: float | None
    """Of a sphere, as if it were in the middle of the image; ``None`` for a point."""


@dataclass(frozen=True)
class AircraftPoints:
    id: str
    model_id: str
    points: list[ImagePoint]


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


def _type(entry: dict) -> str:
    """The type of an aircraft of the scene; without one the name of its model."""
    return str(entry.get("type") or entry.get("model_id") or "")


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
                type=_type(entry),
                height=_height(entry),
            )
            for entry in data.get("aircraft", [])  # type: ignore[union-attr]
        ]
        scene = Scene(
            camera=_matrix(camera["position"], "camera position"),
            projection=_matrix(camera["projection_matrix"], "camera projection_matrix"),
            aircraft=aircraft,
            main=_main_index(data),
            image_size=_image_size(data),
            offset_ms=_offset_ms(data),
            camera_height=_height(camera),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise KeypointError(f"{SCENE_FILE} lacks the camera or aircraft data") from None
    if len(_scene_cache) > 512:
        _scene_cache.clear()
    _scene_cache[path] = (mtime, scene)
    return scene


def animation_models(animation_folder: Path) -> frozenset[str]:
    """The models of the aircraft in the first usable scene of an animation.

    Its other frames show the same aircraft. None without a usable scene.
    """
    try:
        with os.scandir(animation_folder) as entries:
            folders = [entry.name for entry in entries if _is_dir(entry)]
    except OSError:
        return frozenset()
    for name in sorted(folders, key=natural_key):
        try:
            scene = read_scene(Path(animation_folder) / name)
        except KeypointError:
            continue
        if scene is not None:
            return frozenset(aircraft.model_id for aircraft in scene.aircraft)
    return frozenset()


@dataclass(frozen=True)
class SceneFacts:
    aircraft: tuple[str, ...]
    """The type of every aircraft, such as ``Airbus A380-861``."""
    main: str | None
    """The type of the main aircraft, the one the camera was placed for."""
    time: datetime | None
    """The local time of the scene."""


@dataclass(frozen=True)
class AircraftFacts:
    id: str
    model_id: str
    type: str
    operation: str | None
    """Such as ``takeoff``, ``approach`` or ``flyby``."""
    livery: dict[str, str | None] | None
    """Its ``id`` and ``name``."""
    distance: float
    """Metres from the camera to its centre."""
    location: tuple[float, ...]
    rotation: tuple[float, ...]
    is_main: bool


@dataclass(frozen=True)
class WorldFacts:
    """What the index of an export says of a scene.

    Places are in metres from the centre of the airport, east, north and above the sea; rotations
    are Euler angles XYZ in radians. ``None`` stands for what the scene lacks.
    """

    airport: str | None
    camera_location: tuple[float, ...]
    camera_rotation: tuple[float, ...]
    camera_fov: tuple[float, float]
    """Degrees across the whole width and the whole height of the image."""
    weather: dict[str, object]
    controls: dict[str, object]
    aircraft: list[AircraftFacts]


def scene_facts(data: dict, scene: Scene, library: KeypointLibrary | None) -> WorldFacts:
    """``data`` is the content of the ``scene.json`` that ``scene`` was read from."""
    aircraft = []
    for number, (entry, one) in enumerate(zip(data["aircraft"], scene.aircraft, strict=True)):
        operation, livery = entry.get("operation"), entry.get("livery")
        aircraft.append(
            AircraftFacts(
                id=one.id,
                model_id=one.model_id,
                type=one.type,
                operation=OPERATIONS.get(str(operation), str(operation)) if operation else None,
                livery={key: livery.get(key) for key in ("id", "name")}
                if isinstance(livery, dict)
                else None,
                distance=round(_distance(scene, one, library), 3),
                location=_place(one.matrix),
                rotation=euler_xyz(one.matrix),
                is_main=number == scene.main,
            )
        )
    airport = data.get("airport")
    return WorldFacts(
        airport=str(airport) if airport else None,
        camera_location=_place(scene.camera),
        camera_rotation=euler_xyz(scene.camera),
        camera_fov=field_of_view(scene.projection),
        weather=_some(data.get("weather"), WEATHER_FACTS),
        controls=_some(data.get("controls"), CONTROL_FACTS),
        aircraft=aircraft,
    )


def _some(values: object, keys: Sequence[str]) -> dict[str, object]:
    values = values if isinstance(values, dict) else {}
    found = {key: values.get(key) for key in keys}
    return {key: round(v, 3) if isinstance(v, float) else v for key, v in found.items()}


def _place(matrix: Matrix) -> tuple[float, ...]:
    return tuple(round(row[3], 3) + 0.0 for row in matrix[:3])  # + 0.0 makes -0.0 a plain zero


def euler_xyz(matrix: Matrix) -> tuple[float, ...]:
    """The rotation of a matrix in radians: around X first, then Y, then Z (Blender's XYZ)."""
    m = matrix
    flat = math.hypot(m[0][0], m[1][0])
    if flat > 1e-6:
        x, z = math.atan2(m[2][1], m[2][2]), math.atan2(m[1][0], m[0][0])
    else:  # straight up or down, X and Z turn around the same axis
        x, z = math.atan2(-m[1][2], m[1][1]), 0.0
    return tuple(round(angle, 5) + 0.0 for angle in (x, math.atan2(-m[2][0], flat), z))


def field_of_view(projection: Matrix) -> tuple[float, float]:
    """The horizontal and the vertical angle in degrees that a projection matrix shows."""
    width, height = (
        round(math.degrees(2 * math.atan2(1, abs(scale))), 3)
        for scale in (projection[0][0], projection[1][1])
    )
    return width, height


def camera_fov(frame_folder: Path) -> tuple[float, float] | None:
    """``field_of_view`` of a frame; ``None`` without a ``scene.json`` that can be used."""
    try:
        scene = read_scene(frame_folder)
    except KeypointError:
        return None
    return field_of_view(scene.projection) if scene is not None else None


def scene_mtime(frame_folder: Path) -> int | None:
    try:
        return (Path(frame_folder) / SCENE_FILE).stat().st_mtime_ns
    except OSError:
        return None


def _main_index(data: dict) -> int | None:
    """Which aircraft of the scene is the main one: ``target_slot``, or the only one."""
    aircraft = data.get("aircraft") or []
    slot = 0 if len(aircraft) == 1 else None
    details = data.get("ue_lkpr")
    details = details.get("generation") if isinstance(details, dict) else None
    if isinstance(details, dict) and type(details.get("target_slot")) is int:
        slot = details["target_slot"]
    return slot if slot is not None and 0 <= slot < len(aircraft) else None


def _image_size(data: dict) -> tuple[int, int] | None:
    match data.get("output_size_px"):
        case [int(width), int(height)] if width > 0 and height > 0:
            return width, height
    return None


def _offset_ms(data: dict) -> float | None:
    offset = data.get("offset_ms")
    return offset if type(offset) in (int, float) else None


def _height(entry: dict) -> float | None:
    height = entry.get(HEIGHT_KEY)
    return height if type(height) in (int, float) and math.isfinite(height) else None


def read_scene_facts(frame_folder: Path) -> SceneFacts | None:
    """What the animation filter needs of a scene; ``None`` without ``scene.json``.

    Raises ``KeypointError`` for a file that cannot be used.
    """
    path = Path(frame_folder) / SCENE_FILE
    if not path.is_file():
        return None
    data = _read_json(path)
    try:
        aircraft = tuple(_type(entry) for entry in data["aircraft"])
        weather = data.get("weather") or {}
        main, local = _main_index(data), weather.get("sampled_local_time")
    except (KeyError, TypeError, AttributeError):
        raise KeypointError(f"{SCENE_FILE} lacks the aircraft data") from None
    try:
        time = datetime.fromisoformat(str(local)) if local else None
    except ValueError:
        time = None
    return SceneFacts(aircraft, aircraft[main] if main is not None else None, time)


def aircraft_in_image(
    frame_folder: Path, library: KeypointLibrary, image_size: tuple[int, int]
) -> list[tuple[Box, float]]:
    """The box of every aircraft that reaches into the image, in the order of the scene.

    In pixels of an image of ``image_size``, each with the share of its points that lie in the
    image. Raises ``KeypointError`` for files that cannot be used, also of a single model, and
    without a scene.
    """
    scene = read_scene(frame_folder)
    if scene is None:
        raise KeypointError(f"no {SCENE_FILE}")
    found = []
    for aircraft in scene.aircraft:
        alone = replace(scene, aircraft=[aircraft])
        projection = project(alone, library, image_size, find_hidden=False)
        if projection.notes:
            raise KeypointError(projection.notes[0])
        if projection.boxes and projection.boxes[0].reaches_into(image_size):
            inside = sum(not dot.outside for dot in projection.dots) / len(projection.dots)
            found.append((projection.boxes[0], inside))
    return found


def shown_boxes(
    frame_folder: Path, library: KeypointLibrary, image_size: tuple[int, int]
) -> list[Box]:
    """What Show rectangle draws: the box of every aircraft that reaches into the image.

    In pixels of an image of ``image_size``, with the points changed by hand. Raises
    ``KeypointError`` for files that cannot be used, also of a single model, and without a scene.
    """
    scene = read_scene(frame_folder)
    if scene is None:
        raise KeypointError(f"no {SCENE_FILE}")
    try:
        manual = read_manual(frame_folder, scene.image_size or image_size)
    except (ManualError, OSError) as error:
        raise KeypointError(str(error)) from None
    points = manual.points_in(image_size)
    projection = project(scene, library, image_size, find_hidden=False, manual=points)
    if projection.notes:
        raise KeypointError(projection.notes[0])
    return [box for box in projection.boxes if box.reaches_into(image_size)]


def main_aircraft_size(frame_folder: Path, library: KeypointLibrary) -> tuple[int, int] | None:
    """Width and height in pixels of the box of the main aircraft within the image.

    ``None`` when the scene does not name it or its image size, or when it lies beside the
    image. Raises ``KeypointError`` for files that cannot be used.
    """
    scene = read_scene(frame_folder)
    if scene is None:
        return None
    if scene.main is None or scene.image_size is None:
        return None
    width, height = scene.image_size
    alone = replace(scene, aircraft=[scene.aircraft[scene.main]])
    boxes = project(alone, library, (width, height), find_hidden=False).boxes
    if not boxes:
        return None
    box = boxes[0]
    seen = (
        min(box.right, width) - max(box.left, 0),
        min(box.bottom, height) - max(box.top, 0),
    )
    return (round(seen[0]), round(seen[1])) if min(seen) > 0 else None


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


@dataclass(frozen=True)
class Mesh:
    triangles: list[tuple[int, int, int]]
    vertices: list[tuple[float, float, float]]
    moving: list[int]
    samples: list[tuple[float, list[tuple[float, float, float]]]]
    """``(bend_deg, positions of the moving vertices)`` sorted by bend."""
    see_through: frozenset[int] = frozenset()
    """The triangles of spinning blades, which hide nothing."""
    tilts_rotor: bool = False
    """The bend is the tilt of a helicopter's main rotor."""

    @cached_property
    def hiding(self) -> list[tuple[int, int, int]]:
        """The triangles that hide what is behind them."""
        return [t for i, t in enumerate(self.triangles) if i not in self.see_through]

    @cached_property
    def _places(self) -> dict[int, int]:
        """Where in ``moving`` a vertex is."""
        return {vertex: place for place, vertex in enumerate(self.moving)}

    @cached_property
    def _arrays(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[np.ndarray]]:
        """The vertices, the triangles, ``moving`` and the positions of every sample."""
        return (
            np.array(self.vertices, dtype=float),
            np.array(self.triangles, dtype=int),
            np.array(self.moving, dtype=int),
            [np.array(places, dtype=float).reshape(-1, 3) for _bend, places in self.samples],
        )

    def bends(self) -> tuple[float, float]:
        """The least and the greatest bend; both 0 for a surface that does not bend."""
        if not self.moving or not self.samples:
            return 0.0, 0.0
        return self.samples[0][0], self.samples[-1][0]

    def _around(self, bend: float) -> tuple[int, int, float]:
        """The samples around a bend and how far it is from the first one to the second."""
        after = next((i for i, s in enumerate(self.samples) if s[0] >= bend), None)
        if after is None or after == 0:
            closest = len(self.samples) - 1 if after is None else 0
            return closest, closest, 0.0
        low, high = self.samples[after - 1][0], self.samples[after][0]
        return after - 1, after, (bend - low) / (high - low)

    def surface_at(self, bend: float) -> Surface:
        vertices, triangles, moving, samples = self._arrays
        if samples and bend != 0:  # the vertices are those at bend 0
            start, end, t = self._around(bend)
            vertices = vertices.copy()
            vertices[moving] = samples[start] + (samples[end] - samples[start]) * t
        return Surface(vertices, triangles)

    def vertices_at(self, bend: float) -> list[tuple[float, float, float]]:
        """All vertices at a bend; beyond the samples the closest one is used."""
        if not self.samples:
            return self.vertices
        first, second, t = self._around(bend)
        start, end = self.samples[first][1], self.samples[second][1]
        vertices = list(self.vertices)
        for i, a, b in zip(self.moving, start, end, strict=True):
            vertices[i] = _between(a, b, t)
        return vertices

    def shift_at(self, anchor: Anchor, bend: float) -> tuple[float, float, float]:
        """How far a bend moves a place on the surface from where it is at bend 0."""
        shift = [0.0, 0.0, 0.0]
        if self.samples:
            first, second, t = self._around(bend)
            start, end = self.samples[first][1], self.samples[second][1]
            for vertex, weight in zip(self.triangles[anchor.triangle], anchor.weights, strict=True):
                place = self._places.get(vertex)
                if place is not None:
                    moved = _between(start[place], end[place], t)
                    for axis in range(3):
                        shift[axis] += weight * (moved[axis] - self.vertices[vertex][axis])
        return tuple(shift)  # type: ignore[return-value]


def _between(a: Sequence[float], b: Sequence[float], t: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def parse_mesh(data: object) -> Mesh:
    """``mesh-simple.json`` content; raises ``KeypointError`` for an unexpected shape."""
    try:
        vertices = [(float(x), float(y), float(z)) for x, y, z in data["vertices"]]  # type: ignore[index]
        triangles = [(int(a), int(b), int(c)) for a, b, c in data["triangles"]]  # type: ignore[index]
        moving = [int(i) for i in data["moving"]]  # type: ignore[index]
        samples = [
            (
                float(sample["bend_deg"]),
                [(float(x), float(y), float(z)) for x, y, z in sample["vertices"]],
            )
            for sample in data["samples"]  # type: ignore[index]
        ]
        see_through = frozenset(int(i) for i in data.get("see_through", []))  # type: ignore[attr-defined]
        tilts_rotor = data.get("bend_control") == ROTOR_TILT  # type: ignore[attr-defined]
    except (AttributeError, KeyError, TypeError, ValueError):
        raise KeypointError(f"{MESH_FILE} has an unexpected shape") from None
    numbers = [i for triangle in triangles for i in triangle] + moving
    if (
        not triangles
        or min(numbers) < 0
        or max(numbers) >= len(vertices)
        or not all(0 <= i < len(triangles) for i in see_through)
        or any(len(positions) != len(moving) for _bend, positions in samples)
        or len({bend for bend, _positions in samples}) != len(samples)
    ):
        raise KeypointError(f"{MESH_FILE} has an unexpected shape")
    samples.sort(key=lambda sample: sample[0])
    return Mesh(triangles, vertices, moving, samples, see_through, tilts_rotor)


class KeypointLibrary:
    """Reads and caches the keypoints and surfaces of the models in one models folder."""

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = Path(models_dir)
        self._cache: dict[str, tuple[int, Samples]] = {}
        self._meshes: dict[str, tuple[int, Mesh]] = {}
        self._occluders: OrderedDict[tuple[str, int, float], Occluder] = OrderedDict()
        self._surfaces: dict[str, tuple[int, Surface]] = {}
        self._anchors: dict[tuple, Anchor] = {}
        """Where on the surface the custom points are, by the model, its time and their place."""
        self.custom = CustomKeypoints()
        """The points the user added to the models of this folder."""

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

    def points(self, model_id: str, bend: float) -> list[Keypoint]:
        """The keypoints of a model at a bend, and after them those the user added."""
        own = nearest_sample(self.samples(model_id), bend)
        return [*own, *self.custom_points(model_id, bend)]

    def custom_points(self, model_id: str, bend: float) -> list[Keypoint]:
        """Those the user added, where they are at a bend."""
        points = []
        for point in self.custom.points(model_id):
            x, y, z = point.x, point.y, point.z
            if point.on_plane:
                try:
                    dx, dy, dz = self._shift(model_id, (x, y, z), bend)
                    x, y, z = x + dx, y + dy, z + dz
                except KeypointError:
                    pass  # without a surface it stays where it is
            points.append(Keypoint(point.name, x, y, z, point.r, is_custom=True))
        return points

    def _shift(self, model_id: str, place: tuple[float, float, float], bend: float):
        mtime, mesh = self._mesh(model_id)
        if not mesh.samples:
            return (0.0, 0.0, 0.0)
        key = (model_id, mtime, place)
        anchor = self._anchors.get(key)
        if anchor is None:
            if len(self._anchors) > MAX_ANCHORS:
                self._anchors.clear()
            anchor = self._anchors[key] = self.surface(model_id).closest(place)
        return mesh.shift_at(anchor, round(bend / BEND_STEP) * BEND_STEP)

    def model_ids(self) -> list[str]:
        """The folders with a ``keypoints-simple.json``, usable or not, sorted naturally."""
        try:
            with os.scandir(self.models_dir) as entries:
                models = [e.name for e in entries if _is_dir(e)]
        except OSError:
            return []
        found = [m for m in models if (self.models_dir / m / KEYPOINTS_FILE).is_file()]
        return sorted(found, key=natural_key)

    def problem(self, model_id: str) -> str:
        """Which of the ``MODEL_FILES`` a model lacks or has broken; empty when none."""
        if not (self.models_dir / model_id).is_dir():
            return f"no folder for {model_id}"
        problems = []
        for read in (self.samples, self._description, self._mesh):
            try:
                read(model_id)
            except KeypointError as error:
                problems.append(str(error))
        return "; ".join(problems)

    def _description(self, model_id: str) -> object:
        path = self.models_dir / model_id / DESCRIPTION_FILE
        if not path.is_file():
            raise KeypointError(f"no {DESCRIPTION_FILE} for {model_id}")
        try:
            return _read_json(path)
        except KeypointError as error:
            raise KeypointError(f"{model_id}: {error}") from None

    def models_with_surface(self) -> list[str]:
        """The models with usable keypoints and a ``mesh-simple.json``, sorted naturally."""
        return [
            model_id
            for model_id, _samples in self._all_samples()
            if (self.models_dir / model_id / MESH_FILE).is_file()
        ]

    def bends(self, model_id: str) -> tuple[float, float]:
        """How far the surface of a model bends. Raises ``KeypointError`` without a usable one."""
        return self._mesh(model_id)[1].bends()

    def tilts_rotor(self, model_id: str) -> bool:
        """Is the bend of a model the tilt of its rotor? Raises as ``bends``."""
        return self._mesh(model_id)[1].tilts_rotor

    def surface(self, model_id: str, bend: float = 0.0) -> Surface:
        """The surface of a model at a bend. Raises ``KeypointError`` without a usable one.

        The triangles have the same order at every bend. Only the one at bend 0 is kept.
        """
        mtime, mesh = self._mesh(model_id)
        if bend != 0:
            return mesh.surface_at(bend)
        cached = self._surfaces.get(model_id)
        if cached is None or cached[0] != mtime:
            cached = self._surfaces[model_id] = (mtime, mesh.surface_at(0.0))
        return cached[1]

    def state(self) -> str:
        """The folder and the times of its keypoint files: another state, other sizes."""
        times = []
        try:
            with os.scandir(self.models_dir) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    try:
                        time = os.stat(os.path.join(entry.path, KEYPOINTS_FILE)).st_mtime_ns
                    except OSError:
                        continue
                    times.append(f"{entry.name}={time}")
        except OSError:
            pass
        text = "|".join([str(self.models_dir), *times])
        return hashlib.sha256(text.encode()).hexdigest()

    def names(self) -> list[str]:
        """The keypoint names of all models, each once, and at the end those the user added.

        The model with the most of them gives the order; names only others have follow. A
        model whose file cannot be used is left out.
        """
        found = sorted(self._own_names().values(), key=len, reverse=True)
        own = [name for names in found for name in names]
        return list(dict.fromkeys([*own, *self.custom.names()]))

    def names_by_model(self) -> dict[str, list[str]]:
        """The keypoint names of every model, by its folder name, sorted naturally.

        Those the user added are the last. A model whose file cannot be used is left out.
        """
        return {
            model_id: [*names, *(point.name for point in self.custom.points(model_id))]
            for model_id, names in self._own_names().items()
        }

    def _own_names(self) -> dict[str, list[str]]:
        return {
            model_id: list(dict.fromkeys(p.name for _bend, points in samples for p in points))
            for model_id, samples in self._all_samples()
        }

    def spheres(self) -> frozenset[str]:
        """The names that are a sphere in at least one model."""
        return self.custom.spheres().union(
            point.name
            for _model_id, samples in self._all_samples()
            for _bend, points in samples
            for point in points
            if point.r > 0
        )

    def _all_samples(self) -> list[tuple[str, Samples]]:
        try:
            with os.scandir(self.models_dir) as entries:
                models = sorted((e.name for e in entries if _is_dir(e)), key=natural_key)
        except OSError:
            return []
        found = []
        for model_id in models:
            try:
                found.append((model_id, self.samples(model_id)))
            except KeypointError:
                continue
        return found

    def occluder(self, model_id: str, bend: float) -> Occluder:
        """What hides points of a model at ``bend`` rounded to 0.25 degrees, as its keypoints."""
        mtime, mesh = self._mesh(model_id)
        rounded = round(bend / BEND_STEP) * BEND_STEP if mesh.samples else 0.0
        key = (model_id, mtime, rounded)
        occluder = self._occluders.get(key)
        if occluder is None:
            occluder = Occluder(mesh.vertices_at(rounded), mesh.hiding)
            self._occluders[key] = occluder
            if len(self._occluders) > MAX_OCCLUDERS:
                self._occluders.popitem(last=False)
        self._occluders.move_to_end(key)
        return occluder

    def _mesh(self, model_id: str) -> tuple[int, Mesh]:
        """The surface as in its file, and the time of that file."""
        path = self.models_dir / model_id / MESH_FILE
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            raise KeypointError(f"no {MESH_FILE} for {model_id}") from None
        cached = self._meshes.get(model_id)
        if cached is None or cached[0] != mtime:
            try:
                cached = (mtime, parse_mesh(_read_json(path)))
            except KeypointError as error:
                raise KeypointError(f"{model_id}: {error}") from None
            self._meshes[model_id] = cached
        return cached


# --- distances ----------------------------------------------------------------------------


def _centre(aircraft: SceneAircraft, library: KeypointLibrary | None) -> tuple[float, float, float]:
    """The middle of the box around the aircraft's keypoints, in its own coordinates.

    Without them the root, which lies at the nose on the ground.
    """
    try:
        samples = library.samples(aircraft.model_id) if library is not None else []
    except KeypointError:
        samples = []
    points = nearest_sample(samples, aircraft.bend) if samples else []
    if not points:
        return (0.0, 0.0, 0.0)
    axes = ([p.x for p in points], [p.y for p in points], [p.z for p in points])
    return tuple((min(axis) + max(axis)) / 2 for axis in axes)  # type: ignore[return-value]


def _distance(scene: Scene, aircraft: SceneAircraft, library: KeypointLibrary | None) -> float:
    """Metres from the camera to the centre of an aircraft."""
    eye = [scene.camera[i][3] for i in range(3)]
    return math.dist(eye, transform(aircraft.matrix, _centre(aircraft, library))[:3])


def aircraft_distances(scene: Scene, library: KeypointLibrary | None) -> dict[str, float]:
    """Metres from the camera to the centre of every aircraft, by its ``id`` in lower case."""
    return {a.id.casefold(): _distance(scene, a, library) for a in scene.aircraft}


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
        clip = self.clip(world)
        if clip[3] > -1e-9:  # on or behind the camera plane
            return None
        return self.image_point(clip)

    def clip(self, world: Sequence[float]) -> tuple[float, float, float, float]:
        """Homogeneous coordinates; ``-w`` is the distance before the camera plane."""
        return transform(self.view_projection, world)

    def distance(self, matrix: Matrix, points: Sequence[Keypoint]) -> float:
        """Metres to the mean of points of the aircraft with this ``matrix``.

        Rounded, so that shapes with the same middle are at the same distance.
        """
        axes = ([p.x for p in points], [p.y for p in points], [p.z for p in points])
        middle = [sum(axis) / len(points) for axis in axes]
        return round(math.dist(self.eye, transform(matrix, middle)[:3]), 6)

    def image_point(self, clip: Sequence[float]) -> Point:
        x, y, _z, w = clip
        return ((x / -w + 1) * self.sx, (1 - y / -w) * self.sy)

    def moved(self, clip: Sequence[float], x: float, y: float) -> tuple[float, ...]:
        """The same distance before the camera, but at another point of the image."""
        _x, _y, z, w = clip
        return ((x / self.sx - 1) * -w, (1 - y / self.sy) * -w, z, w)


def _is_hidden(
    change: ManualPoint | None,
    occluder: Occluder,
    eye: Sequence[float],
    point: Keypoint,
    scale: float,
) -> bool:
    """Whether its aircraft hides a point; what the user said goes first.

    ``eye`` is the camera in the aircraft's own coordinates.
    """
    if change is not None and change.visible is not None:
        return not change.visible
    return occluder.hides(eye, (point.x, point.y, point.z), HIDDEN_TOLERANCE / scale)


class _Changes:
    """The points changed by hand, for the aircraft of a scene that an ``id`` tells apart."""

    def __init__(self, scene: Scene, manual: Mapping[Key, ManualPoint]) -> None:
        self._manual = manual
        self._ids = Counter(aircraft.id for aircraft in scene.aircraft)

    def key(self, aircraft: SceneAircraft, point: Keypoint) -> Key | None:
        if point.is_custom or point.r > 0 or not aircraft.id or self._ids[aircraft.id] > 1:
            return None
        return aircraft.id, point.name

    def get(
        self,
        aircraft: SceneAircraft,
        point: Keypoint,
        points: Mapping[str, Keypoint],
        camera: _Camera,
    ) -> ManualPoint | None:
        """The change of a point; a sphere of an engine moves by as much as its ``MOTOR_<n>``.

        ``points`` are those of the aircraft by name. With the point in its centre the sphere
        shares the visibility too.
        """
        if point.r <= 0:
            return self._of(aircraft, point)
        match = _ENGINE_SPHERE.fullmatch(point.name)
        motor = points.get(f"MOTOR_{match[1]}") if match else None
        change = self._of(aircraft, motor) if motor is not None else None
        if change is None or (motor.x, motor.y, motor.z) == (point.x, point.y, point.z):
            return change
        start, here = (
            camera.project(transform(aircraft.matrix, (p.x, p.y, p.z))) for p in (motor, point)
        )
        if start is None or here is None:
            return None
        return ManualPoint(here[0] + change.x - start[0], here[1] + change.y - start[1], None)

    def _of(self, aircraft: SceneAircraft, point: Keypoint) -> ManualPoint | None:
        key = self.key(aircraft, point)
        return self._manual.get(key) if key is not None else None


def _sphere_outline(
    camera: _Camera, centre: Sequence[float], radius: float, shift: Point = (0.0, 0.0)
) -> list[Point] | None:
    """The silhouette of a sphere as Blender's keypoint overlay draws it, moved by ``shift``.

    ``None`` when a part of it is not before the camera.
    """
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
        outline.append((point[0] + shift[0], point[1] + shift[1]))
    return outline


def _box(dots: list[Dot], complete: bool, aircraft: SceneAircraft, behind: bool) -> Box:
    xs, ys = [dot.x for dot in dots], [dot.y for dot in dots]
    return Box(min(xs), min(ys), max(xs), max(ys), complete, aircraft.type, aircraft.id, behind)


def project(
    scene: Scene,
    library: KeypointLibrary,
    image_size: tuple[float, float],
    find_hidden: bool = True,
    skip: Collection[str] = (),
    pinned: Collection[str] = (),
    manual: Mapping[Key, ManualPoint] | None = None,
    joined: Collection[tuple[int, str]] = (),
) -> Projection:
    """Dots, sphere outlines and the box of every aircraft, in pixels of an image of ``image_size``.

    Positions stay floats. A dot knows whether its own aircraft hides it. Problems with
    single aircraft go to ``notes``; a scene whose camera cannot be inverted raises
    ``KeypointError``. Without ``find_hidden`` no surface is read and every ``hidden`` is
    ``None``: the boxes do not need it. The points and spheres named in ``skip`` are left out
    of ``dots`` and ``spheres``; the boxes still go around all points. The names in ``pinned``
    (the points of the polygons) are drawn as dots even so, a sphere as a dot at its centre.
    ``manual`` are the points changed by hand, in pixels of the same image; one behind the
    camera stays left out. ``joined`` are the spheres ``project_tic_tacs`` found in a TicTac:
    they are left out of ``spheres``, but keep their name.
    """
    result = Projection()
    labels: list[tuple[int, Label]] = []
    boxes: list[tuple[float, Box]] = []
    camera = _Camera(scene, image_size)
    changes = _Changes(scene, manual or {})
    missing: list[str] = []
    for index, aircraft in enumerate(scene.aircraft):
        try:
            sample = library.points(aircraft.model_id, aircraft.bend)
        except KeypointError as error:
            if aircraft.model_id not in missing:
                missing.append(aircraft.model_id)
                result.notes.append(str(error))
            continue
        scale = _uniform_scale(aircraft.matrix)
        occluder = None
        if find_hidden:
            try:
                occluder = library.occluder(aircraft.model_id, aircraft.bend)
                # In the aircraft's own coordinates one surface serves every frame.
                eye = transform(invert(aircraft.matrix), camera.eye)
            except KeypointError as error:
                occluder = None
                if str(error) not in result.notes:
                    result.notes.append(str(error))
        dots: list[Dot] = []
        """All points of the model in front of the camera, also the skipped ones: the box needs
        them."""
        complete, behind = True, False
        spheres: dict[tuple[float, ...], Sphere | None] = {}
        """By their place, as several names may stand for one physical sphere. Those the user
        added, with ``True`` as the first item, are spheres of their own."""
        joined_places: set[tuple[float, ...]] = set()
        by_name = {point.name: point for point in sample}
        for number, point in enumerate(sample):
            world = transform(aircraft.matrix, (point.x, point.y, point.z))
            is_sphere = point.r > 0
            counts = not is_sphere and not point.is_custom
            ticked, is_pinned = point.name not in skip, point.name in pinned
            position = camera.project(world)
            change = changes.get(aircraft, point, by_name, camera)
            shift = (0.0, 0.0)
            if position is None:
                complete = complete and not counts
                behind = behind or counts
            else:
                x, y = position
                if change is not None:
                    shift = (change.x - x, change.y - y)
                    x, y = change.x, change.y
                outside = not (0 <= x <= image_size[0] and 0 <= y <= image_size[1])
                has_dot = is_pinned or (ticked and not is_sphere)
                has_label = has_dot or ticked
                hidden = None
                if occluder is not None and has_label:
                    hidden = _is_hidden(change, occluder, eye, point, scale)
                elif change is not None and change.visible is not None:
                    hidden = not change.visible
                key = changes.key(aircraft, point)
                changed = change is not None
                dot = Dot(x, y, hidden, outside, key, number, changed, point.is_custom)
                if counts:
                    dots.append(dot)
                if has_dot:
                    result.dots.append(dot)
                if has_label:
                    label = Label(x, y, point.name, aircraft.type, hidden, outside)
                    labels.append((number, label))
            if not is_sphere:
                continue
            place = (point.is_custom, *(round(v, 6) for v in world[:3]), point.r, *shift)
            if (index, point.name) in joined:
                joined_places.add(place)
            elif ticked and place not in spheres:
                outline = _sphere_outline(camera, world, point.r * scale, shift)
                distance = camera.distance(aircraft.matrix, [point])
                spheres[place] = outline and Sphere(outline, distance, point.is_custom)
        for place, sphere in spheres.items():
            if sphere is not None and place not in joined_places:
                result.spheres.append(sphere)
        if dots:
            complete = complete and not any(dot.outside for dot in dots)
            box = _box(dots, complete, aircraft, behind)
            boxes.append((_distance(scene, aircraft, library), box))
    result.labels = [label for _number, label in sorted(labels, key=lambda item: item[0])]
    result.boxes = [box for _distance, box in sorted(boxes, key=lambda item: item[0])]
    return result


def image_points(
    scene: Scene,
    library: KeypointLibrary,
    image_size: tuple[float, float],
    manual: Mapping[Key, ManualPoint] | None = None,
) -> list[AircraftPoints]:
    """All keypoints of every aircraft as data, in pixels of an image of ``image_size``.

    They lie where ``project`` draws them, with the changes by hand (``manual``), but nothing is
    left out except points behind the camera. A change by hand has no depth, so the distance is
    that of the point's own place. The radius of a sphere is what it would have in the middle of
    the image at the same depth: towards the edges a camera stretches it into an ellipse.

    Raises ``KeypointError`` for a model without usable keypoints or surface.
    """
    camera = _Camera(scene, image_size)
    changes = _Changes(scene, manual or {})
    (fx, *_), (_, fy, *_), *_ = scene.projection
    focal = math.sqrt(abs(fx * camera.sx * fy * camera.sy))
    """In pixels."""
    result = []
    for aircraft in scene.aircraft:
        sample = library.points(aircraft.model_id, aircraft.bend)
        occluder = library.occluder(aircraft.model_id, aircraft.bend)
        eye = transform(invert(aircraft.matrix), camera.eye)
        scale = _uniform_scale(aircraft.matrix)
        by_name = {point.name: point for point in sample}
        points = []
        for point in sample:
            world = transform(aircraft.matrix, (point.x, point.y, point.z))
            position = camera.project(world)
            if position is None:
                continue
            change = changes.get(aircraft, point, by_name, camera)
            x, y = position if change is None else (change.x, change.y)
            depth = -camera.clip(world)[3]
            points.append(
                ImagePoint(
                    name=point.name,
                    x=x,
                    y=y,
                    visible=not _is_hidden(change, occluder, eye, point, scale),
                    distance=math.dist(camera.eye, world[:3]),
                    radius=point.r * scale * focal / depth if point.r > 0 else None,
                )
            )
        result.append(AircraftPoints(aircraft.id, aircraft.model_id, points))
    return result


def project_polygons(
    scene: Scene,
    library: KeypointLibrary,
    image_size: tuple[float, float],
    polygons: Sequence[Sequence[str]],
    manual: Mapping[Key, ManualPoint] | None = None,
) -> list[list[Area]]:
    """For every polygon (keypoint names in order) its area on each aircraft.

    A name the model does not have is left out and its neighbours are joined. Two points give
    a line, one gives nothing. Aircraft without usable keypoints are left out (``project``
    notes them), as is an area wholly behind the camera. ``manual`` is that of ``project``.
    """
    camera = _Camera(scene, image_size)
    changes = _Changes(scene, manual or {})
    result: list[list[Area]] = [[] for _ in polygons]
    for aircraft in scene.aircraft:
        try:
            sample = library.points(aircraft.model_id, aircraft.bend)
        except KeypointError:
            continue
        points = {p.name: p for p in sample}

        def corner(
            point: Keypoint,
            aircraft: SceneAircraft = aircraft,
            points: Mapping[str, Keypoint] = points,
        ) -> tuple[float, ...]:
            clip = camera.clip(transform(aircraft.matrix, (point.x, point.y, point.z)))
            change = None
            if clip[3] < 0:
                change = changes.get(aircraft, point, points, camera)
            return clip if change is None else camera.moved(clip, change.x, change.y)

        for areas, names in zip(result, polygons, strict=True):
            own = [points[name] for name in names if name in points]
            corners = [corner(point) for point in own]
            outline = [*corners, corners[0]] if len(corners) > 2 else corners
            lines = clip_line(outline, _before_camera)
            if lines:
                fill = clip_polygon(corners, _before_camera) if len(corners) > 2 else []
                areas.append(
                    Area(
                        [camera.image_point(point) for point in fill],
                        [[camera.image_point(point) for point in line] for line in lines],
                        camera.distance(aircraft.matrix, own),
                    )
                )
    return result


def project_tic_tacs(
    scene: Scene,
    library: KeypointLibrary,
    image_size: tuple[float, float],
    tic_tacs: Sequence[Sequence[str]],
    manual: Mapping[Key, ManualPoint] | None = None,
) -> tuple[list[list[Area]], frozenset[tuple[int, str]]]:
    """For every TicTac (names of two spheres) its area on each aircraft, and the spheres in them.

    The outline goes around both spheres and is exact in perspective. An aircraft that lacks one
    of the spheres, or has one that reaches behind the camera, has no area and keeps both spheres:
    those in an area are given as ``(number of the aircraft in the scene, name)``, for ``project``.
    ``manual`` is that of ``project``.
    """
    camera = _Camera(scene, image_size)
    changes = _Changes(scene, manual or {})
    result: list[list[Area]] = [[] for _ in tic_tacs]
    joined: set[tuple[int, str]] = set()
    for index, aircraft in enumerate(scene.aircraft):
        try:
            sample = library.points(aircraft.model_id, aircraft.bend)
        except KeypointError:
            continue
        points = {p.name: p for p in sample}
        scale = _uniform_scale(aircraft.matrix)
        for areas, names in zip(result, tic_tacs, strict=True):
            spheres = [points[name] for name in names if name in points and points[name].r > 0]
            if len(spheres) != 2:
                continue
            outlines = []
            for sphere in spheres:
                world = transform(aircraft.matrix, (sphere.x, sphere.y, sphere.z))
                centre = camera.project(world)
                change = changes.get(aircraft, sphere, points, camera)
                shift = (0.0, 0.0)
                if centre is not None and change is not None:
                    shift = (change.x - centre[0], change.y - centre[1])
                outlines.append(_sphere_outline(camera, world, sphere.r * scale, shift))
            if None in outlines:
                continue
            hull = convex_hull([point for outline in outlines for point in outline])
            distance = camera.distance(aircraft.matrix, spheres)
            areas.append(Area(hull, [[*hull, hull[0]]], distance))
            joined.update((index, sphere.name) for sphere in spheres)
    return result, frozenset(joined)


def _before_camera(clip: Sequence[float]) -> float:
    return -clip[3] - NEAR


def aircraft_boxes(
    scene: Scene, library: KeypointLibrary, image_size: tuple[float, float]
) -> list[Box]:
    """The boxes of the aircraft in the image, nearest first (the order of the mask colors).

    A box may reach beside the image, but not lie wholly there. Aircraft without usable
    keypoints are left out. Raises ``KeypointError`` as ``project`` does.
    """
    boxes = project(scene, library, image_size, find_hidden=False).boxes
    return [box for box in boxes if box.reaches_into(image_size)]
