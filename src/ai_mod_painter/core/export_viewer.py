"""The viewer of an exported dataset: a web page beside it, and the data the page reads.

::

    viewer.html              the page, opened with a double click
    viewer/js, css, img/     what it is made of
    manifest.json            the name of the project and where its license and the indexes are
    LICENSE.txt              the license of the dataset
    viewer/data/             what this module writes for it
        manifest.js              the name of the project and the text of the license
        index.js                 the same as index/index.json
        index-extended/<n>.js    the folders of index/index-extended.json, ``PART_SIZE`` in each
        models.js                the names of the keypoints of every model
        models/<model>.js        its mesh-simple.json
        sets.js                  the saved keypoints ``EXPORTED_SETS``, see ``keypoint_sets.py``
        folders/<animation>.js   the scene of the photo with the keypoints, see ``folder_data``
        animations/<animation>.js   the keypoints before and after the photo, see ``animation_data``
        pixels/<animation>/<image>.js   the same as the .jxl in data, in base64

The page is made from ``viewer-src`` (``npm run build``) into ``html``, where the manifest and the
license are written by hand, and an export copies all of that folder. A browser does not let a page
opened from a folder read JSON files, but it may run scripts. So everything here is JSON put into a
variable by a line of JavaScript; the page has the names of these files in
``viewer-src/src/data/dataset.ts``. The page can show the images in ``data``, but the browser does
not tell it their pixels, which its status bar needs: hence ``pixels``.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path

from ai_mod_painter.core.custom_keypoints import CustomKeypoints
from ai_mod_painter.core.files import write_atomically
from ai_mod_painter.core.keypoint_sets import KeypointSet, dump_sets
from ai_mod_painter.core.keypoints import (
    MESH_FILE,
    KeypointLibrary,
    Scene,
    aircraft_boxes,
    project,
)
from ai_mod_painter.core.manual_keypoints import Key, ManualPoint

VIEWER_SOURCE = Path(__file__).resolve().parents[3] / "html"
PAGE = "viewer.html"
DATA = Path("viewer") / "data"
MANIFEST_FILE = "manifest.json"
MANIFEST, INDEX, MODELS, SETS = "manifest", "index", "models", "sets"
EXPORTED_SETS = ("default", "basic")
"""The page starts with the first one; it has its name too."""
PART_SIZE = 1000
"""Folders in one ``index-extended/<n>.js``: the page reads only those it lists. It has the number
too."""
NOT_BUILT = "The viewer is missing: run “npm run build” in viewer-src and export again"
DECIMALS = 3


def copy_viewer(target: Path) -> str:
    """Put the page into the target folder, over an older one.

    Returns why that is not possible, if so: the data can be exported nevertheless.
    """
    page = VIEWER_SOURCE / PAGE
    if not page.is_file() or not page.stat().st_size:
        return NOT_BUILT
    files = [path for path in VIEWER_SOURCE.rglob("*") if path.is_file()]
    files.sort(key=lambda path: path == page)  # the page comes last, when it has all it needs
    try:
        for path in files:
            place = target / path.relative_to(VIEWER_SOURCE)
            place.parent.mkdir(parents=True, exist_ok=True)
            write_atomically(place, path.read_bytes())
    except OSError as error:
        return f"Cannot copy the viewer: {error.strerror or error}"
    return ""


def write_manifest(target: Path) -> str:
    """The name of the project and its license, which the page shows first.

    Returns why that is not possible, if so: the page then goes without them.
    """
    try:
        manifest = _read(MANIFEST_FILE, json.loads)
        name, license_file = (manifest[key] for key in ("projectName", "license"))
        text = _read(license_file, str)
    except OSError as error:
        name = Path(error.filename or MANIFEST_FILE).name
        return f"The viewer has no license: cannot read {name}: {error.strerror or error}"
    except (ValueError, KeyError, TypeError):
        return f"The viewer has no license: {MANIFEST_FILE} is not valid"
    try:
        _write(target, MANIFEST, _json({"projectName": str(name), "license": text}))
    except OSError as error:
        return f"Cannot copy the viewer: {error.strerror or error}"
    return ""


def _read[T](name: str, parse: Callable[[str], T]) -> T:
    return parse((VIEWER_SOURCE / name).read_text(encoding="utf-8-sig"))


def write_index(target: Path, index: Mapping, entries: Sequence[Mapping]) -> None:
    """``index`` is what is in index.json, ``entries`` are the folders of index-extended.json."""
    for start in range(0, len(entries), PART_SIZE):
        part = entries[start : start + PART_SIZE]
        _write(target, f"index-extended/{start // PART_SIZE}", _json(part))
    _write(target, INDEX, _json(index))


def write_folder(target: Path, name: str, data: Mapping) -> None:
    _write(target, f"folders/{name}", _json(data))


def write_animation(target: Path, name: str, data: Mapping) -> None:
    _write(target, f"animations/{name}", _json(data))


def write_pixels(target: Path, name: str, images: Mapping[str, bytes]) -> None:
    """``images`` are the contents of the image files of a folder, by their names."""
    for file, content in images.items():
        _write(target, f"pixels/{name}/{file}", _json(base64.b64encode(content).decode("ascii")))


def write_models(
    target: Path, models_dir: Path, used: Iterable[str], custom: CustomKeypoints
) -> None:
    """The surfaces of the models ``used``, and the names of all models in ``models_dir``.

    ``models_dir`` is the folder with the models in the target, so models of earlier exports count.
    Those exported before there was a viewer get their surface now.
    """
    library = KeypointLibrary(models_dir)
    library.custom = custom
    missing = {
        model
        for model in library.models_with_surface()
        if not (target / DATA / f"models/{model}.js").is_file()
    }
    for model in sorted(missing.union(used)):
        text = (models_dir / model / MESH_FILE).read_text(encoding="utf-8")
        _write(target, f"models/{model}", text)
    names = {"models": library.names_by_model(), "spheres": sorted(library.spheres())}
    _write(target, MODELS, _json(names))


def write_sets(target: Path, saved: Mapping[str, KeypointSet]) -> None:
    """Those of the saved keypoints the page offers; one that is not there is left out."""
    _write(target, SETS, dump_sets({name: saved[name] for name in EXPORTED_SETS if name in saved}))


def folder_data(
    scene: Scene,
    library: KeypointLibrary,
    size: tuple[int, int],
    manual: Mapping[Key, ManualPoint],
    points: Mapping,
) -> dict:
    """What the page needs of one frame, beside its images and its entry in the index.

    ``points`` is its ``keypoints2d.json``: where the points lie in the image comes from there. A
    point behind the camera is not in it and has only its ``place``, which every point has: metres
    in the coordinates of the aircraft, with the wing bent. The polygons, TicTacs and spheres need
    it. ``boxes`` are the rectangles Show rectangle draws, ``focus`` is the one F6 zooms to.
    """
    aircraft = []
    for plane, entry in zip(scene.aircraft, points["aircraft"], strict=True):
        in_image = {point["name"]: point for point in entry["keypoints"]}
        keypoints = []
        for point in library.points(plane.model_id, plane.bend):
            keypoint: dict = {"name": point.name, "place": [point.x, point.y, point.z]}
            if point.r > 0:
                keypoint["r"] = point.r
            if point.is_custom:
                keypoint["custom"] = True
            keypoint |= {
                key: in_image[point.name][key]
                for key in ("x", "y", "visible")
                if point.name in in_image
            }
            keypoints.append(keypoint)
        aircraft.append(
            {
                "id": plane.id,
                "model_id": plane.model_id,
                "type": plane.type,
                "matrix": plane.matrix,
                "bend": plane.bend,
                "keypoints": keypoints,
            }
        )
    boxes = project(scene, library, size, find_hidden=False, manual=manual).boxes
    seen = aircraft_boxes(scene, library, size)
    focus = (
        [
            min(box.left for box in seen),
            min(box.top for box in seen),
            max(box.right for box in seen),
            max(box.bottom for box in seen),
        ]
        if seen
        else None
    )
    return {
        "image_size": list(size),
        "camera": scene.camera,
        "projection": scene.projection,
        "focus": focus and [round(value, DECIMALS) for value in focus],
        "boxes": [
            {
                "rectangle": [
                    round(value, DECIMALS) for value in (box.left, box.top, box.right, box.bottom)
                ],
                "complete": box.complete,
                "aircraft": box.aircraft,
            }
            for box in boxes
        ],
        "aircraft": aircraft,
    }


def animation_data(
    photo: Scene, frames: Sequence[tuple[Scene, Mapping]], library: KeypointLibrary
) -> dict:
    """How the ``aircraft`` of ``folder_data`` move: what differs in every frame from the photo.

    ``frames`` are the scenes with their ``keypoints2d.json``. ``time`` is in seconds from the
    photo. An aircraft of the photo that a frame lacks is ``None`` there. ``points`` are in the
    order of its keypoints: ``[x, y, visible]``, or ``None`` behind the camera. ``places`` are only
    there when the wing is bent in another way. Without the times there are no frames.
    """
    if photo.offset_ms is None or any(scene.offset_ms is None for scene, _ in frames):
        return {"frames": []}
    still = [library.points(plane.model_id, plane.bend) for plane in photo.aircraft]
    found = []
    for scene, points in frames:
        moved = {
            (plane.id, plane.model_id): (plane, entry["keypoints"])
            for plane, entry in zip(scene.aircraft, points["aircraft"], strict=True)
        }
        aircraft: list[dict | None] = []
        for plane, own in zip(photo.aircraft, still, strict=True):
            if (plane.id, plane.model_id) not in moved:
                aircraft.append(None)
                continue
            now, keypoints = moved[plane.id, plane.model_id]
            in_image = {point["name"]: point for point in keypoints}
            entry = {
                "matrix": now.matrix,
                "bend": now.bend,
                "points": [
                    [point["x"], point["y"], point["visible"]] if point else None
                    for point in (in_image.get(one.name) for one in own)
                ],
            }
            bent = {point.name: point for point in library.points(now.model_id, now.bend)}
            places = [bent.get(point.name, point) for point in own]
            if places != own:
                entry["places"] = [[point.x, point.y, point.z] for point in places]
            aircraft.append(entry)
        found.append(
            {
                "time": round((scene.offset_ms - photo.offset_ms) / 1000, DECIMALS),
                "camera": scene.camera,
                "projection": scene.projection,
                "aircraft": aircraft,
            }
        )
    return {"frames": sorted(found, key=lambda frame: frame["time"])}


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _write(target: Path, name: str, text: str) -> None:
    path = target / DATA / f"{name}.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    script = f"(window.aiModViewer ??= {{}})[{json.dumps(name)}] = {text.strip()};\n"
    write_atomically(path, script.encode("utf-8"))
