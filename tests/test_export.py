from __future__ import annotations

import errno
import json
import shutil
import time
from pathlib import Path

import imagecodecs
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QCheckBox, QComboBox, QMessageBox, QSpinBox

from ai_mod_painter.core import export, export_viewer
from ai_mod_painter.core.aircraft_mask import PALETTE
from ai_mod_painter.core.animation_filter import AnimationFilter
from ai_mod_painter.core.custom_keypoints import CustomKeypoints
from ai_mod_painter.core.export import (
    DATA_DIR,
    LOG_FILE,
    MODELS_DIR,
    ExportError,
    check_models,
    export_animation,
    export_animations,
    export_model,
    exported_names,
    target_problem,
)
from ai_mod_painter.core.export_index import (
    EXTENDED_FILE,
    INDEX_DIR,
    INDEX_FILE,
    ExportIndex,
    ExportIndexError,
    index_problem,
)
from ai_mod_painter.core.frame_pictures import PictureError, filled_up
from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.manual_keypoints import Manual, ManualPoint, write_manual
from ai_mod_painter.core.tags import toggle_tag
from ai_mod_painter.ui.animations_dialog import Phase
from ai_mod_painter.ui.main_window import MainWindow
from tests.conftest import make_image
from tests.scenes import flight_scene, write_jet

FILES = {
    "render-photo.jxl",
    "z.jxl",
    "mask.jxl",
    "scene.json",
    "keypoints2d.json",
    "scene-animation.json",
    "keypoints2d-animation.json",
}
NAMES = [f"2026-12-0{i}-LOWI-flyby" for i in range(1, 6)]
SIZE = (40, 20)


def at_m(metres):
    cm = metres * 100
    return (cm >> 16, cm >> 8 & 255, cm & 255, 255)


def box(columns, color, background=(0, 0, 0, 0)):
    pixels = {(x, y): color for x in columns for y in range(4, 12)}
    return {"size": SIZE, "color": background, "pixels": pixels}


def scene_of(*aircraft, **more):
    """A scene with the size of the images, and with what else the index asks for."""
    data = json.loads(flight_scene(*aircraft))
    data |= {"output_size_px": list(SIZE), "airport": "LOWI", **more}
    for entry in data["aircraft"]:
        entry |= {"operation": "flight", "livery": {"id": "x", "name": "X Air", "rig_index": 1}}
    return json.dumps(data)


def animation(name, x=0.0):
    """Frame 20 with images of aircraft 0 at 300 m and 1 at 50 m, frames 3 and 100 without."""
    folder = f"{name}/frame20"
    far, near = f"{folder}/aircraft_aircraft-0_sun", f"{folder}/aircraft_aircraft-1_sun"
    scenes = {
        f"{name}/{frame}/scene.json": scene_of(("A", x, 300 + i), ("B", x, 50 + i))
        for i, frame in enumerate(("frame20", "frame3", "frame100"))
    }
    return {
        **scenes,
        f"{folder}/render.png": {"size": SIZE},
        f"{folder}/render-photo.png": {"size": SIZE, "color": (200, 100, 50, 255)},
        f"{folder}/render.z.png": box(range(8, 20), at_m(50), at_m(400)),
        f"{far}.png": box(range(2, 12), (90, 90, 90, 255)),
        f"{far}.z.png": box(range(2, 12), at_m(300)),
        f"{near}.png": box(range(8, 20), (90, 90, 90, 128)),
        f"{near}.z.png": box(range(8, 20), at_m(50)),
    }


def write_surface(models, model="jet"):
    """The two files beside the keypoints."""
    (models / model / "keypoints-description.json").write_text("{}", encoding="utf-8")
    mesh = {
        "triangles": [[0, 1, 2]],
        "vertices": [[-9, -9, 5], [-8, -9, 5], [-9, -8, 5]],
        "moving": [],
        "samples": [],
    }
    (models / model / "mesh-simple.json").write_text(json.dumps(mesh), encoding="utf-8")


@pytest.fixture
def models(tmp_path):
    folder = write_jet(tmp_path / "models")
    write_surface(folder)
    return folder


@pytest.fixture(autouse=True)
def built_viewer(tmp_path_factory, monkeypatch):
    """The page as it is built, but small."""
    source = tmp_path_factory.mktemp("html")
    (source / "viewer" / "js").mkdir(parents=True)
    (source / "viewer.html").write_text("<html>", encoding="utf-8")
    (source / "viewer" / "js" / "viewer.js").write_text("1", encoding="utf-8")
    manifest = {"projectName": "Jets", "license": "LICENSE.txt"}
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (source / "LICENSE.txt").write_text("Do what\nyou want", encoding="utf-8")
    monkeypatch.setattr(export_viewer, "VIEWER_SOURCE", source)
    return source


@pytest.fixture
def root(make_tree):
    root = make_tree({k: v for name in NAMES for k, v in animation(name).items()})
    for name in NAMES:
        toggle_tag(root / name / "frame20", 1)  # without a tag it is not exported
    return root


@pytest.fixture
def target(tmp_path):
    return tmp_path / "dataset"


def data_of(target):
    return target / DATA_DIR


def index_of(target):
    """The extended one."""
    return read(index_path(target).parent, EXTENDED_FILE)


def index_path(target):
    return target / INDEX_DIR / EXTENDED_FILE


def content(folder):
    return {p.name: p.read_bytes() for p in Path(folder).iterdir()}


def read(folder, name):
    return json.loads((Path(folder) / name).read_text(encoding="utf-8"))


def decoded(folder, name):
    return imagecodecs.jpegxl_decode((Path(folder) / name).read_bytes())


def pixels_of(path):
    image = QImage(str(path)).convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)


# --- one animation -----------------------------------------------------------------------


def test_the_folder_of_an_animation(root, models, target):
    source = root / NAMES[0] / "frame20"
    before = sorted(root.rglob("*"))
    export_animation(root / NAMES[0], target, KeypointLibrary(models))
    folder = data_of(target) / NAMES[0]
    assert {p.name for p in folder.iterdir()} == FILES
    assert {p.name for p in data_of(target).iterdir()} == {NAMES[0]}
    assert sorted(root.rglob("*")) == before

    assert np.array_equal(decoded(folder, "z.jxl"), pixels_of(source / "render.z.png")[::4, ::4])
    photo = decoded(folder, "render-photo.jxl")
    assert photo.shape[:2] == SIZE[::-1]
    assert np.abs(photo[..., :3].astype(int) - (200, 100, 50)).max() <= 6

    assert (folder / "scene.json").read_bytes() == (source / "scene.json").read_bytes()
    scenes = read(folder, "scene-animation.json")
    frames = [root / NAMES[0] / f for f in ("frame3", "frame20", "frame100")]
    assert scenes == {"scenes": [read(f, "scene.json") for f in frames]}

    points = read(folder, "keypoints2d.json")
    assert points["image_size"] == list(SIZE)
    assert [(a["id"], a["model_id"]) for a in points["aircraft"]] == [
        ("aircraft-0", "jet"),
        ("aircraft-1", "jet"),
    ]
    a, b = points["aircraft"][1]["keypoints"]
    assert a == {
        "name": "A",
        "x": round(20 - 0.6624 / 50 * 20, 3),
        "y": round(10 + 0.5 * 1.177 / 50 * 10, 3),
        "visible": True,
        "distance": round((1 + 0.25 + 2500) ** 0.5, 3),
    }
    every = read(folder, "keypoints2d-animation.json")
    assert list(every) == ["frames"] and len(every["frames"]) == 3
    assert every["frames"][1] == points
    distances = [f["aircraft"][1]["keypoints"][0]["distance"] for f in every["frames"]]
    assert distances[1] < distances[0] < distances[2]


def test_the_mask_is_the_one_on_screen(qtbot, settings, root, models, target, tmp_path):
    export_animation(root / NAMES[0], target, KeypointLibrary(models))
    mask = decoded(data_of(target) / NAMES[0], "mask.jxl")
    nearest, farther = (QColor(c).getRgb()[:3] for c in PALETTE[:2])
    assert tuple(mask[5, 4]) == (*farther, 255)
    assert mask[5, 15][3] == 128 and np.abs(mask[5, 15][:3].astype(int) - nearest).max() <= 1
    assert not mask[0].any() and not mask[:, 25:].any()  # nothing around the aircraft

    window = MainWindow(settings=settings, queue_dir=tmp_path / "q", prompts_dir=tmp_path / "p")
    qtbot.addWidget(window)
    window.open_root(root)
    window.animations.set_models_folder(models)
    window.animations.select_row(0)
    qtbot.waitUntil(lambda: window.shown_index is not None, timeout=5000)
    window.layers.mask_button.click()
    qtbot.waitUntil(lambda: window._mask is not None, timeout=5000)
    shown = window._mask.convertToFormat(QImage.Format.Format_RGBA8888)
    shown = np.frombuffer(shown.constBits(), np.uint8).reshape(mask.shape)
    assert np.array_equal(shown, mask)
    window.close()


def test_an_aircraft_in_haze_is_whole_in_the_mask(root, models, target):
    frame = root / NAMES[0] / "frame20"
    make_image(frame / "render.z.png", SIZE, at_m(2))
    (frame / "aircraft_aircraft-1_sun.z.png").unlink()  # not needed
    export_animation(root / NAMES[0], target, KeypointLibrary(models))
    mask = decoded(data_of(target) / NAMES[0], "mask.jxl")
    assert (mask[4:12, 2:8, 3] == 255).all() and mask[5, 15][3] == 128


def test_points_moved_by_hand_and_added_ones_are_exported(root, models, target):
    frame = root / NAMES[0] / "frame20"
    moved = {("aircraft-1", "A"): ManualPoint(100.0, 50.0, False)}
    write_manual(frame, Manual((400, 200), moved))  # the size of the scene, ten times larger
    library = KeypointLibrary(models)
    library.custom.add("jet", 0, 0, 0, 1.5, on_plane=False)
    export_animation(root / NAMES[0], target, library)
    every = read(data_of(target) / NAMES[0], "keypoints2d-animation.json")["frames"]
    a, _b, added = every[1]["aircraft"][1]["keypoints"]
    assert (a["x"], a["y"], a["visible"]) == (10.0, 5.0, False)
    assert added["name"] == "Custom 01" and added["radius"] > 0
    assert every[0]["aircraft"][1]["keypoints"][0]["visible"] is True


@pytest.mark.parametrize(
    ("gone", "why"),
    [
        ("frame20/render-photo.png", "no render-photo.png"),
        ("frame20/render.z.png", "no render.z.png in frame20"),
        ("frame20/scene.json", "no scene.json in frame20"),
        ("frame20/tags.json", "no tag in frame20"),
    ],
)
def test_without_a_file_nothing_is_written(root, models, target, gone, why):
    (root / NAMES[0] / gone).unlink()
    old = data_of(target) / NAMES[0]
    old.mkdir(parents=True)
    (old / "old.txt").write_text("old", encoding="utf-8")
    with pytest.raises(ExportError, match=why):
        export_animation(root / NAMES[0], target, KeypointLibrary(models))
    assert content(old) == {"old.txt": b"old"}
    assert exported_names(str(target)) == {NAMES[0].casefold()}


@pytest.mark.parametrize(
    ("file", "why"),
    [
        ("frame20/render-photo.png", "cannot read render-photo.png in frame20"),
        ("frame20/aircraft_aircraft-0_sun.png", "cannot read aircraft_aircraft-0_sun.png"),
        ("frame3/scene.json", "frame3: scene.json is not valid JSON"),
        ("frame3/keypoints2d-manual.json", "frame3: keypoints2d-manual.json is not valid JSON"),
    ],
)
def test_a_broken_file_is_named(root, models, target, file, why):
    (root / NAMES[0] / file).write_text("broken", encoding="utf-8")
    with pytest.raises(ExportError, match=why):
        export_animation(root / NAMES[0], target, KeypointLibrary(models))


def test_an_older_folder_is_replaced_whole(root, models, target):
    old = data_of(target) / NAMES[0]
    (old / "more").mkdir(parents=True)
    (old / "more" / "old.txt").write_text("old", encoding="utf-8")
    export_animation(root / NAMES[0], target, KeypointLibrary(models))
    assert {p.name for p in old.iterdir()} == FILES
    assert {p.name for p in data_of(target).iterdir()} == {NAMES[0]}


def test_a_folder_that_cannot_be_put_in_place_leaves_the_older_one(
    root, models, target, monkeypatch
):
    old = data_of(target) / NAMES[0]
    old.mkdir(parents=True)
    (old / "old.txt").write_text("old", encoding="utf-8")
    real = export._rename

    def rename(path, to):
        if path.name.endswith(".part"):
            raise PermissionError(errno.EACCES, "in use")
        real(path, to)

    monkeypatch.setattr(export, "_rename", rename)
    with pytest.raises(PermissionError):
        export_animation(root / NAMES[0], target, KeypointLibrary(models))
    assert content(old) == {"old.txt": b"old"}
    assert {p.name for p in data_of(target).iterdir()} == {NAMES[0]}


def test_what_a_killed_export_left_is_cleaned_up(root, models, target):
    data = data_of(target)
    (data / f".{NAMES[0]}.part").mkdir(parents=True)
    (data / f".{NAMES[0]}.old").mkdir()
    export_animation(root / NAMES[0], target, KeypointLibrary(models))
    assert {p.name for p in data.iterdir()} == {NAMES[0]}


def test_smaller_images_are_filled_up_and_larger_ones_refused(root, models, target):
    whole = np.arange(3 * 4 * 3, dtype=np.uint8).reshape(3, 4, 3)
    assert filled_up(whole, (4, 3), "x") is whole
    filled = filled_up(whole, (6, 5), "x")
    assert filled.shape == (5, 6, 3) and np.array_equal(filled[:3, :4], whole)
    assert (filled[:3, 4:] == whole[:, -1:]).all() and (filled[3:] == filled[2]).all()
    assert filled_up(whole[..., 0], (5, 3), "x").shape == (3, 5)
    for size in ((3, 3), (4, 2), (9, 2)):
        with pytest.raises(PictureError, match="x is 4 x 3, larger than"):
            filled_up(whole, size, "x")

    frame = root / NAMES[0] / "frame20"
    make_image(frame / "render-photo.png", (39, 20), (200, 100, 50, 255))
    pixels = np.random.default_rng(1).integers(0, 256, (18, 37, 4), np.uint8)
    pixels[..., 3] = 255
    data = pixels.tobytes()
    QImage(data, 37, 18, 37 * 4, QImage.Format.Format_RGBA8888).save(str(frame / "render.z.png"))
    exported = export_animation(root / NAMES[0], target, KeypointLibrary(models), stride=1)
    folder = data_of(target) / NAMES[0]
    assert exported.missing == (1, 0)
    for name in ("render-photo.jxl", "z.jxl", "mask.jxl"):
        assert decoded(folder, name).shape[:2] == SIZE[::-1]
    depth = decoded(folder, "z.jxl")
    assert np.array_equal(depth[:18, :37], pixels)
    assert (depth[:, 37:] == depth[:, 36:37]).all() and (depth[18:] == depth[17]).all()
    assert read(folder, "keypoints2d.json")["image_size"] == list(SIZE)

    make_image(frame / "render-photo.png", (41, 20), (200, 100, 50, 255))
    with pytest.raises(ExportError, match="render-photo.png is 41 x 20, larger than 40 x 20"):
        export_animation(root / NAMES[0], target, KeypointLibrary(models))


def test_the_log_says_which_photos_were_filled_up(root, models, target):
    for name, size in ((NAMES[1], (39, 20)), (NAMES[2], (40, 9))):
        make_image(root / name / "frame20" / "render-photo.png", size, (1, 2, 3, 255))
    summary = export_animations([root / n for n in NAMES[:3]], target, models, workers=2)
    assert (summary.exported, summary.filled) == (3, 2)
    assert summary.much_filled == [(NAMES[2], "lacked 0 columns and 11 rows")]
    log = (target / LOG_FILE).read_text(encoding="utf-8")
    assert "Photos filled up to the whole size: 2\n  " + NAMES[2] in log


# --- the index ---------------------------------------------------------------------------


def test_the_entry_of_a_folder(root, models, target):
    toggle_tag(root / NAMES[0] / "frame20", 4)
    export_animations([root / NAMES[0]], target, models, workers=1)
    index = index_of(target)
    assert list(index) == ["version", "folders"] and index["version"] == "1.0.0"
    (entry,) = index["folders"]
    aircraft = entry.pop("aircraft")
    assert entry == {
        "path": f"./data/{NAMES[0]}",
        "original_folder_name": NAMES[0],
        "tags": [1, 4],
        "output_size_px": list(SIZE),
        "focus_rectangle": [2, 4, 20, 12],
        "airport": "LOWI",
        "camera": {
            "location": [0.0, 0.0, 0.0],
            "rotation": [0.0, 0.0, 0.0],
            "fov_deg": [112.959, 80.704],
        },
        "weather": {"visibility_km": None, "sampled_local_time": "2020-02-10T09:30+01:00"},
        "controls": {
            "Sun_azimuth_deg": None,
            "Sun_elevation_deg": None,
            "Cloud_type": None,
            "Cloud_coverage_pct": None,
            "Cloud_base_m": None,
        },
    }
    # The main one is first, although the other one is nearer and covers a part of it.
    assert [a["id"] for a in aircraft] == ["aircraft-0", "aircraft-1"]
    assert [a["rectangle"] for a in aircraft] == [[2, 4, 8, 12], [8, 4, 20, 12]]
    assert aircraft[0] == {
        "id": "aircraft-0",
        "model_id": "jet",
        "type": "A",
        "operation": "flyby",
        "livery": {"id": "x", "name": "X Air"},
        "distance": 300.0,
        "rectangle": [2, 4, 8, 12],
        "location": [0.0, 0.0, -300.0],
        "rotation": [0.0, 0.0, 0.0],
    }
    assert (target / DATA_DIR / NAMES[0]).is_dir()


def test_aircraft_that_are_not_seen_are_not_in_the_index(root, models, target):
    frame = root / NAMES[0] / "frame20"
    make_image(frame / "aircraft_aircraft-0_sun.png", SIZE, (0, 0, 0, 0))
    export_animations([root / NAMES[0]], target, models, workers=1)
    (entry,) = index_of(target)["folders"]
    assert [a["id"] for a in entry["aircraft"]] == ["aircraft-1"]
    assert entry["focus_rectangle"] == [8, 4, 20, 12] and entry["tags"] == [1]
    make_image(frame / "aircraft_aircraft-1_sun.png", SIZE, (0, 0, 0, 0))
    export_animations([root / NAMES[0]], target, models, workers=1)
    (entry,) = index_of(target)["folders"]
    assert entry["aircraft"] == [] and entry["focus_rectangle"] is None


def test_another_export_replaces_only_its_entries(root, models, target):
    animations = [root / name for name in NAMES]
    export_animations(animations[1:4], target, models, workers=2)
    path = index_path(target)
    index = index_of(target)
    small = {"version": "1.0.0", "pathPrefix": "./data/", "folders": NAMES[1:4]}
    assert read(path.parent, INDEX_FILE) == small
    assert [e["original_folder_name"] for e in index["folders"]] == NAMES[1:4]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 3 + 3 + 2  # a line for a folder
    index["note"] = "mine"
    index["folders"][0]["more"] = 1
    path.write_text(json.dumps(index), encoding="utf-8-sig")

    toggle_tag(root / NAMES[2] / "frame20", 3)
    (root / NAMES[3] / "frame20" / "render-photo.png").unlink()  # its folder stays, so its entry
    export_animations([animations[0], *animations[2:4]], target, models, workers=1)
    again = index_of(target)
    assert again["note"] == "mine"
    names = [e["original_folder_name"] for e in again["folders"]]
    assert names == [*NAMES[1:4], NAMES[0]]
    assert read(path.parent, INDEX_FILE) == small | {"folders": names}
    assert again["folders"][0]["more"] == 1 and again["folders"][1]["tags"] == [1, 3]
    assert again["folders"][2] == index["folders"][2]
    assert exported_names(str(target)) == {n.casefold() for n in NAMES[:4]}


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("{", "not valid JSON"),
        ("[]", "not an index of an export"),
        ('{"version": "1.0.0", "folders": {}}', "not an index of an export"),
        ('{"version": "2.0.0", "folders": []}', "has the version 2.0.0, not 1.0.0"),
        ('{"folders": []}', "has the version missing"),
    ],
)
def test_another_index_is_never_overwritten(root, models, target, text, why):
    path = index_path(target)
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    assert why in index_problem(str(target))
    with pytest.raises(ExportIndexError, match=why):
        export_animations([root / NAMES[0]], target, models, workers=1)
    assert content(path.parent) == {EXTENDED_FILE: text.encode()}
    assert list(target.iterdir()) == [path.parent]


def test_no_index_yet_is_no_problem(tmp_path):
    assert index_problem("") == index_problem("x") == index_problem(str(tmp_path)) == ""
    ExportIndex(tmp_path).write()
    assert list(tmp_path.iterdir()) == []  # nothing to write


def test_the_index_is_written_meanwhile_and_a_failure_is_reported(
    root, models, target, monkeypatch
):
    monkeypatch.setattr(export, "INDEX_SECONDS", -1.0)
    counts = []

    def count(_summary):
        counts.append(len(index_of(target)["folders"]))

    animations = [root / name for name in NAMES[:3]]
    export_animations(animations, target, models, report=count, workers=1)
    assert counts == [1, 2, 3]

    def fail(self):
        raise PermissionError(errno.EACCES, "in use")

    monkeypatch.setattr(ExportIndex, "write", fail)
    summary = export_animations(animations, target, models, workers=1)
    assert summary.exported == 3 and summary.problem == "Cannot write index-extended.json: in use"


# --- the models in the target ------------------------------------------------------------


def test_only_the_models_used_are_copied(root, models, target):
    write_jet(models / "more")
    shutil.move(models / "more" / "jet", models / "glider")
    write_surface(models, "glider")
    copies = target / MODELS_DIR
    (copies / "jet").mkdir(parents=True)
    (copies / "jet" / "old.txt").write_text("old", encoding="utf-8")
    (copies / "older").mkdir()
    (models / "jet" / "plane.blend").write_text("large", encoding="utf-8")
    summary = export_animations([root / NAMES[0]], target, models, workers=1)
    assert summary.models == 1 and {p.name for p in copies.iterdir()} == {"jet", "older"}
    copied = content(copies / "jet")
    assert set(copied) == {
        "keypoints-simple.json",
        "keypoints-description.json",
        "mesh-simple.json",
    }
    assert all((models / "jet" / name).read_bytes() == data for name, data in copied.items())
    assert {p.name for p in target.iterdir()} == {
        *(DATA_DIR, MODELS_DIR, INDEX_DIR, LOG_FILE, "viewer", "viewer.html"),
        *("manifest.json", "LICENSE.txt"),
    }


def test_a_model_that_cannot_be_copied_ends_the_export(root, models, target):
    (models / "jet" / "keypoints-description.json").unlink()
    summary = export_animations([root / NAMES[0]], target, models, workers=1)
    assert (summary.done, summary.stopped) == (0, True)
    assert summary.problem == (
        "Cannot copy the aircraft models: no keypoints-description.json for jet"
    )
    for name in ("..", "../data", ""):
        with pytest.raises(ExportError, match="not the name of a model"):
            export_model(name, models, target)


# --- the target and the target ----------------------------------------------------------


def test_the_target_must_be_apart_from_the_sources(tmp_path):
    renders, models = tmp_path / "out" / "renders", tmp_path / "models"
    for folder in (renders / "anim", models):
        folder.mkdir(parents=True)
    file = tmp_path / "file.txt"
    file.write_text("", encoding="utf-8")

    def problem(path):
        return target_problem(str(path), (renders, models, None))

    assert problem(tmp_path / "dataset") == problem(tmp_path / "out" / "renders2") == ""
    for bad in (renders, renders / "anim", renders / "new" / "deep", tmp_path / "out", tmp_path):
        assert "must not be, hold or lie in" in problem(bad), bad
    assert str(models) in problem(models / "x")
    assert "must not be" in problem(tmp_path / "dataset" / ".." / "models")
    assert problem("") == problem("  ") == "Choose the folder to export to"
    assert "whole path" in problem("dataset")
    assert problem(file) == "This is not a folder"


# --- many animations ---------------------------------------------------------------------


def test_several_processes_give_the_same_as_one(root, models, target, tmp_path):
    (root / NAMES[1] / "frame20" / "render-photo.png").unlink()
    (root / NAMES[3] / "frame20" / "scene.json").write_text("{", encoding="utf-8")
    animations = [root / name for name in NAMES]
    custom = CustomKeypoints()
    custom.add("jet", 0, 0, 0, 1.0, on_plane=False)
    other = tmp_path / "other"
    done = []
    one = export_animations(animations, target, models, custom, workers=1)
    two = export_animations(
        animations, other, models, custom, report=lambda s: done.append(s.done), workers=2
    )
    assert one == two and done == [1, 2, 3, 4, 5]
    assert index_of(target) == index_of(other)
    assert (one.done, one.exported, one.stopped, one.problem) == (5, 3, False, "")
    assert one.skipped == [
        (NAMES[1], "no render-photo.png"),
        (NAMES[3], "frame20: scene.json is not valid JSON"),
    ]
    for name in (NAMES[0], NAMES[2], NAMES[4]):
        made = content(data_of(target) / name)
        assert set(made) == FILES and made == content(data_of(other) / name)
        assert b"Custom 01" in made["keypoints2d.json"]


def test_the_log_gets_an_entry_with_every_export(root, models, target):
    (root / NAMES[1] / "frame20" / "render-photo.png").unlink()
    animations = [root / name for name in NAMES[:3]]
    export_animations(animations, target, models, title="Animations 1 to 3", workers=1)
    export_animations(animations[:1], target, models, workers=1)
    first, second, rest = (target / LOG_FILE).read_text(encoding="utf-8").split("\n\n")
    lines = first.split("\n")
    assert lines[0].endswith("Export: 3 animations") and lines[1] == "Animations 1 to 3"
    assert lines[2:] == [
        "render-photo.jxl: lossy 90 %, z.jxl: lossless, stride 4, mask.jxl: lossless",
        "Exported: 2",
        "Not exported: 1",
        f"  {NAMES[1]}: no render-photo.png",
        "Aircraft models: 1",
    ]
    assert "Export: 1 animations" in second and "Not exported: 0" in second and rest == ""


def test_a_stop_keeps_what_is_exported(root, models, target):
    animations = [root / name for name in NAMES]
    done = []
    summary = export_animations(
        animations,
        target,
        models,
        report=lambda s: done.append(s.done),
        is_cancelled=lambda: len(done) == 2,
        workers=1,
    )
    assert (summary.done, summary.exported, summary.stopped) == (2, 2, True)
    assert exported_names(str(target)) == {n.casefold() for n in NAMES[:2]}
    assert "stopped after 2 of 5" in (target / LOG_FILE).read_text(encoding="utf-8")


def test_a_stop_with_several_processes_starts_no_more(root, models, target):
    animations = [root / name for name in NAMES]
    summary = export_animations(animations, target, models, is_cancelled=lambda: True, workers=2)
    assert (summary.done, summary.stopped) == (0, True)
    assert exported_names(str(target)) == frozenset()


def test_a_full_disk_ends_the_export(root, models, target, monkeypatch):
    real = export.export_animation

    def full(animation, *args):
        if animation.name == NAMES[1]:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(animation, *args)

    monkeypatch.setattr(export, "export_animation", full)
    summary = export_animations([root / name for name in NAMES], target, models, workers=1)
    assert (summary.done, summary.exported, summary.stopped) == (2, 1, True)
    assert summary.problem == "The disk is full"
    assert summary.skipped == [(NAMES[1], "No space left on device")]


# --- the models --------------------------------------------------------------------------


def test_the_check_names_models_that_are_not_complete(root, models):
    animations = [root / name for name in NAMES]
    assert check_models(animations, models).problems == {}

    write_jet(models / "more")
    shutil.move(models / "more" / "jet", models / "glider")
    scene = root / NAMES[2] / "frame3" / "scene.json"
    scene.write_text(scene.read_text(encoding="utf-8").replace('"jet"', '"ufo"', 1), "utf-8")
    before = {p: p.stat().st_mtime_ns for p in root.parent.rglob("*")}
    seen = []
    check = check_models(animations, models, lambda c: seen.append(dict(c.problems)))
    assert check.problems == {
        "glider": "no keypoints-description.json for glider; no mesh-simple.json for glider",
        "ufo": "no folder for ufo",
    }
    assert list(seen[0]) == ["glider"]  # at once
    assert check.done == 5 and check.uses(animations) == {"ufo": 1}
    assert check.uses(animations[:2]) == {}
    assert {p: p.stat().st_mtime_ns for p in root.parent.rglob("*")} == before


# --- the dialog --------------------------------------------------------------------------


@pytest.fixture
def window(qtbot, settings, tmp_path, root, models, monkeypatch):
    monkeypatch.setattr(export, "default_workers", lambda: 1)
    window = MainWindow(settings=settings, queue_dir=tmp_path / "q", prompts_dir=tmp_path / "p")
    qtbot.addWidget(window)
    window.open_root(root)
    window.animations.set_models_folder(models)
    yield window
    window.close()


def open_dialog(qtbot, window, phase=Phase.READY):
    window.export_action.trigger()
    dialog = window._export_dialog
    qtbot.waitUntil(lambda: dialog.phase is phase, timeout=10000)
    return dialog


def test_the_menu_is_next_to_file(window):
    titles = [action.text() for action in window.menuBar().actions()]
    assert titles[:2] == ["&File", "&Export"]
    assert window.export_action.text() == "&Export…"


def test_the_dialog_exports_the_range_and_remembers_the_folder(qtbot, window, target, settings):
    dialog = open_dialog(qtbot, window)
    assert dialog.isModal() and dialog.count_label.text() == "The aircraft models are complete."
    assert dialog.target.text() == ""
    assert (dialog.first.value(), dialog.last.value(), dialog.last.maximum()) == (1, 5, 5)
    assert not dialog.start_button.isEnabled()
    assert dialog.problem_label.text() == "Choose the folder to export to"

    (data_of(target) / NAMES[1]).mkdir(parents=True)
    dialog.target.setText(str(target))
    assert dialog.start_button.isEnabled() and dialog.problem_label.isHidden()
    dialog.first.setValue(2)
    dialog.last.setValue(3)
    assert dialog.stride.value() == 4
    dialog.stride.setValue(5)
    assert dialog.info_label.text().startswith("2 animations to export, 1 of the folders exist")
    dialog.start_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=10000)
    assert exported_names(str(target)) == {n.casefold() for n in NAMES[1:3]}
    assert dialog.count_label.text().startswith("Done: 2 of 2 animations.")
    assert dialog.summary.toPlainText() == "Exported: 2\nNot exported: 0"
    log = (target / LOG_FILE).read_text(encoding="utf-8")
    assert "Animations 2 to 3 of the 5 listed in " in log
    assert "z.jxl: lossless, stride 5, mask.jxl: lossless" in log
    assert decoded(data_of(target) / NAMES[1], "z.jxl").shape[:2] == (4, 8)
    dialog.close_button.click()
    assert window._export_dialog is None

    again = open_dialog(qtbot, window)
    assert again.target.text() == str(target) and again.stride.value() == 5
    assert (again.first.value(), again.last.value()) == (1, 5)
    again.close_button.click()
    assert window._export_dialog is None


def test_only_the_animations_listed_are_exported(qtbot, window, root, target):
    late = root / "2026-12-09-EGLL-flyby"
    shutil.copytree(root / NAMES[0], late)
    window.animations.reload_root()
    window.set_filter(AnimationFilter(airports=frozenset({"EGLL"})))
    assert window.animations.animations == [late]
    dialog = open_dialog(qtbot, window)
    assert dialog.chosen() == [late] and dialog.last.value() == 1
    dialog.close_button.click()


def test_a_wrong_range_or_folder_disables_export(qtbot, window, root, target):
    dialog = open_dialog(qtbot, window)
    dialog.target.setText(str(target))
    dialog.first.setValue(4)
    dialog.last.setValue(3)
    assert dialog.problem_label.text() == "From is after To"
    assert not dialog.start_button.isEnabled()
    dialog.last.setValue(4)
    assert dialog.start_button.isEnabled() and len(dialog.chosen()) == 1
    dialog.target.setText(str(root.parent))
    assert "must not be" in dialog.problem_label.text() and not dialog.start_button.isEnabled()
    dialog.close_button.click()


def test_a_model_without_a_surface_shows_at_once(qtbot, window, models, target):
    (models / "jet" / "mesh-simple.json").unlink()
    dialog = open_dialog(qtbot, window)
    dialog.target.setText(str(target))
    assert dialog.models_label.text() == "no mesh-simple.json for jet (used by 5 animations)"
    assert not dialog.models_label.isHidden() and not dialog.start_button.isEnabled()
    dialog.start()
    assert dialog.phase is Phase.READY and not target.exists()

    write_surface(models)
    dialog.check_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.READY, timeout=10000)
    assert dialog.models_label.isHidden() and dialog.check_button.isHidden()
    assert dialog.start_button.isEnabled()
    dialog.close_button.click()


def test_a_model_the_range_does_not_use_only_warns(qtbot, window, root, target):
    scene = root / NAMES[4] / "frame3" / "scene.json"
    scene.write_text(scene.read_text(encoding="utf-8").replace('"jet"', '"ufo"'), "utf-8")
    dialog = open_dialog(qtbot, window)
    dialog.target.setText(str(target))
    assert "no folder for ufo (used by 1 animation)" in dialog.models_label.text()
    assert not dialog.start_button.isEnabled()
    dialog.last.setValue(4)
    assert dialog.models_label.text() == "no folder for ufo (not used here)"
    assert dialog.start_button.isEnabled()
    dialog.close_button.click()


def test_a_target_with_another_index_disables_export(qtbot, window, target):
    path = index_path(target)
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")
    dialog = open_dialog(qtbot, window)
    dialog.target.setText(str(target))
    assert dialog.problem_label.text() == "index-extended.json in this folder is not valid JSON"
    assert not dialog.start_button.isEnabled()
    path.unlink()
    dialog.target.setText(str(target) + "2")
    assert dialog.start_button.isEnabled()
    dialog.close_button.click()


def test_esc_while_checking_closes_the_dialog(qtbot, window, monkeypatch):
    def slow(animations, models, report, is_cancelled):
        while not is_cancelled():
            time.sleep(0.01)
        return export.ModelCheck()

    monkeypatch.setattr("ai_mod_painter.ui.main_window.check_models", slow)
    dialog = open_dialog(qtbot, window, Phase.CHECKING)
    assert not dialog.start_button.isEnabled()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window._export_dialog is None, timeout=5000)


def test_stop_ends_the_export_and_a_failure_is_shown(qtbot, window, target, monkeypatch):
    def slow(animations, target, models, custom, sets, report, is_cancelled, title, stride):
        while not is_cancelled():
            time.sleep(0.01)
        return export.Summary(done=1, exported=1, stopped=True)

    monkeypatch.setattr("ai_mod_painter.ui.main_window.export_animations", slow)
    dialog = open_dialog(qtbot, window)
    dialog.target.setText(str(target))
    dialog.start_button.click()
    assert dialog.phase is Phase.RUNNING and dialog.close_button.text() == "Stop"
    dialog.close_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=5000)
    assert dialog.count_label.text().startswith("Stopped: 1 of 5 animations.")
    dialog.close_button.click()

    def fail(*_args, **_more):
        raise OSError("no such drive")

    monkeypatch.setattr("ai_mod_painter.ui.main_window.export_animations", fail)
    dialog = open_dialog(qtbot, window)
    dialog.start_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=5000)
    assert dialog.count_label.text() == "Export failed"
    assert "no such drive" in dialog.summary.toPlainText()
    dialog.close_button.click()


def test_without_a_models_folder_it_asks_for_one(window, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: asked.append(a[1]))
    window.animations.set_models_folder(None)
    window.export_action.trigger()
    assert asked == ["Export"] and window._export_dialog is None


def test_a_picture_with_a_name_in_czech_is_read(root, models, target):
    name = "žluťoučký kůň"
    shutil.move(root / NAMES[0], root / name)
    make_image(root / name / "frame20" / "render-photo.png", SIZE, (1, 2, 3, 255))
    export_animation(root / name, target, KeypointLibrary(models))
    assert {p.name for p in (data_of(target) / name).iterdir()} == FILES


def test_the_dialog_says_that_a_tag_is_needed(qtbot, window, root, target):
    toggle_tag(root / NAMES[1] / "frame20", 1)  # its only one
    dialog = open_dialog(qtbot, window)
    (box,) = dialog.findChildren(QCheckBox)
    assert box.text() == "Animation must have at least one tag"
    assert box.isChecked() and not box.isEnabled()
    dialog.target.setText(str(target))
    dialog.last.setValue(2)
    dialog.start_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=20000)
    text = dialog.summary.toPlainText()
    assert "Exported: 1" in text and f"{NAMES[1]}: no tag in frame20" in text
    assert "no tag in frame20" in (target / "export-log.txt").read_text(encoding="utf-8")
    dialog.close_button.click()


def test_how_the_images_are_packed_is_shown_and_cannot_be_changed(qtbot, window):
    dialog = open_dialog(qtbot, window)
    kinds = [box for box in dialog.findChildren(QComboBox)]
    assert [box.currentText() for box in kinds] == ["Lossy", "Lossless", "Lossless"]
    assert not any(box.isEnabled() for box in kinds)
    free = (dialog.first, dialog.last, dialog.stride)
    percents = [b for b in dialog.findChildren(QSpinBox) if b not in free]
    assert [(b.text(), b.isEnabled()) for b in percents] == [("90 %", False)] * 3
    dialog.close_button.click()
