# ruff: noqa: F811 (the fixtures of test_export.py)
"""What an export writes for the web viewer of a dataset."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from ai_mod_painter.core import export_viewer
from ai_mod_painter.core.custom_keypoints import CustomKeypoints
from ai_mod_painter.core.export import LOG_FILE, RIGHTS, Options, export_animations
from ai_mod_painter.core.export_index import EXTENDED_FILE, INDEX_DIR, INDEX_FILE, ExportIndex
from ai_mod_painter.core.export_viewer import NOT_BUILT, PART_SIZE
from ai_mod_painter.core.keypoint_polygons import KeypointPolygon, TicTac
from ai_mod_painter.core.keypoint_sets import KeypointSet
from ai_mod_painter.core.keypoints import KeypointLibrary, aircraft_boxes, project, read_scene
from ai_mod_painter.core.manual_keypoints import Manual, ManualPoint, write_manual
from tests.test_export import (  # noqa: F401  (fixtures)
    NAMES,
    SIZE,
    animation,
    built_viewer,
    data_of,
    index_of,
    models,
    options,
    read,
    root,
    write_jet,
    write_surface,
)

IMAGES = ("render-photo.jxl", "render.z.jxl", "mask.jxl")


def data(options, name):
    """What the page gets when it runs one of the scripts."""
    path = Path(options.target) / "viewer" / "data" / f"{name}.js"
    text = path.read_text(encoding="utf-8")
    start = f"(window.aiModViewer ??= {{}})[{json.dumps(name)}] = "
    assert text.startswith(start) and text.endswith(";\n")
    return json.loads(text[len(start) : -2])


def run(root, options, models, *names, **more):
    return export_animations([root / n for n in names], options, models, workers=1, **more)


def test_the_page_and_its_data_are_beside_the_dataset(root, models, options):
    summary = run(root, options, models, *NAMES[:2])
    target = Path(options.target)
    assert summary.viewer_problem == ""
    assert {p.name for p in target.iterdir()} == {
        "data",
        "aircraft",
        "viewer",
        "viewer.html",
        "index",
        "manifest.json",
        "LICENSE.txt",
        LOG_FILE,
    }
    assert (target / "viewer.html").read_text(encoding="utf-8") == "<html>"
    assert (target / "viewer" / "js" / "viewer.js").is_file()
    found = {
        p.relative_to(target / "viewer" / "data").as_posix()
        for p in target.rglob("*.js")
        if "data" in p.parts
    }
    assert found == {
        "manifest.js",
        "index.js",
        "index-extended/0.js",
        "models.js",
        "sets.js",
        "models/jet.js",
        *(f"{kind}/{n}.js" for kind in ("folders", "animations") for n in NAMES[:2]),
        *(f"pixels/{n}/{image}.js" for n in NAMES[:2] for image in IMAGES),
    }
    for image in IMAGES:
        content = (data_of(options) / NAMES[0] / image).read_bytes()
        assert base64.b64decode(data(options, f"pixels/{NAMES[0]}/{image}")) == content
        assert b"www.pilandrome.com\0" in content and RIGHTS.license_url.encode() in content
    assert data(options, "index") == read(target / "index", "index.json")
    assert data(options, "index-extended/0") == index_of(options)["folders"]
    assert data(options, "manifest") == {"projectName": "Jets", "license": "Do what\nyou want"}
    assert data(options, "models/jet") == read(models / "jet", "mesh-simple.json")
    assert data(options, "models") == {"models": {"jet": ["A", "B"]}, "spheres": []}


def test_the_page_gets_the_saved_keypoints_default_and_basic(root, models, options):
    shapes = (
        KeypointPolygon(("A", "B"), "#FFFF3B30", "#4DFF3B30", "wing"),
        TicTac(("A", "B"), "#FF00B7FF", "#4D00B7FF"),
    )
    default = KeypointSet(frozenset({"B", "A"}), shapes)
    run(root, options, models, NAMES[0], sets={"mine": KeypointSet(), "default": default})
    assert data(options, "sets") == {
        "default": {
            "unticked": ["A", "B"],
            "polygons": [
                {"points": ["A", "B"], "line": "#FFFF3B30", "fill": "#4DFF3B30", "title": "wing"},
                {"spheres": ["A", "B"], "line": "#FF00B7FF", "fill": "#4D00B7FF", "title": ""},
            ],
        }
    }
    basic = KeypointSet(frozenset({"A"}))
    run(root, options, models, NAMES[1], sets={"basic": basic, "default": KeypointSet()})
    assert list(data(options, "sets")) == ["default", "basic"]
    run(root, options, models, NAMES[1])
    assert data(options, "sets") == {}


def test_a_folder_has_the_points_of_the_export_and_the_rectangles_of_the_app(root, models, options):
    frame = root / NAMES[0] / "frame20"
    moved = {("aircraft-1", "A"): ManualPoint(3.0, 2.0, False)}
    write_manual(frame, Manual(SIZE, moved))
    custom = CustomKeypoints()
    custom.add("jet", 0, 0, 0, 0.5, on_plane=False)
    run(root, options, models, NAMES[0], custom=custom)
    folder = data(options, f"folders/{NAMES[0]}")
    points = read(data_of(options) / NAMES[0], "keypoints2d.json")

    scene, library = read_scene(frame), KeypointLibrary(models)
    assert folder["image_size"] == list(SIZE)
    assert folder["camera"] == [list(row) for row in scene.camera]
    for aircraft, exported, plane in zip(
        folder["aircraft"], points["aircraft"], scene.aircraft, strict=True
    ):
        assert aircraft["matrix"] == [list(row) for row in plane.matrix]
        assert (aircraft["id"], aircraft["type"], aircraft["bend"]) == (plane.id, plane.type, 0)
        keys = ("name", "x", "y", "visible")
        assert [{k: p[k] for k in keys} for p in aircraft["keypoints"]] == [
            {k: p[k] for k in keys} for p in exported["keypoints"]
        ]
        first, _second, last = aircraft["keypoints"]
        assert first["place"] == [-1, -0.5, 0] and "r" not in first and "custom" not in first
        assert last["name"] == "Custom 01" and last["r"] == 0.5 and last["custom"] is True
    assert folder["aircraft"][1]["keypoints"][0]["x"] == 3.0
    assert folder["aircraft"][1]["keypoints"][0]["visible"] is False

    boxes = project(scene, library, SIZE, find_hidden=False, manual=moved).boxes
    assert [box["rectangle"] for box in folder["boxes"]] == [
        pytest.approx([b.left, b.top, b.right, b.bottom], abs=1e-3) for b in boxes
    ]
    assert [box["complete"] for box in folder["boxes"]] == [box.complete for box in boxes]
    assert [box["aircraft"] for box in folder["boxes"]] == [box.aircraft for box in boxes]
    near = aircraft_boxes(scene, library, SIZE)[0]  # it holds the farther one; without the change
    expected = [near.left, near.top, near.right, near.bottom]
    assert folder["focus"] == pytest.approx(expected, abs=1e-3)


def test_the_animation_has_the_points_of_every_frame(root, models, options):
    for name, offset in (("frame3", 300), ("frame20", 2000), ("frame100", 3900)):
        path = root / NAMES[0] / name / "scene.json"
        scene = {**read(path.parent, path.name), "offset_ms": offset}
        if name == "frame100":
            del scene["aircraft"][0]
        path.write_text(json.dumps(scene), encoding="utf-8")
    run(root, options, models, NAMES[0])
    frames = data(options, f"animations/{NAMES[0]}")["frames"]
    folder = data(options, f"folders/{NAMES[0]}")
    exported = read(data_of(options) / NAMES[0], "keypoints2d-animation.json")["frames"]
    assert [frame["time"] for frame in frames] == [-1.7, 0, 1.9]
    assert frames[2]["aircraft"][0] is None and len(exported[2]["aircraft"]) == 1
    for frame, points in zip(frames, exported, strict=True):
        assert frame["camera"] == folder["camera"]
        there = [aircraft for aircraft in frame["aircraft"] if aircraft]
        for aircraft, entry in zip(there, points["aircraft"], strict=True):
            assert "places" not in aircraft  # nothing bends
            assert aircraft["points"] == [
                [point["x"], point["y"], point["visible"]] for point in entry["keypoints"]
            ]
    photo = [aircraft["matrix"] for aircraft in folder["aircraft"]]
    assert [aircraft["matrix"] for aircraft in frames[1]["aircraft"]] == photo
    assert frames[0]["aircraft"][0]["matrix"] != photo[0]


def test_scenes_without_times_are_no_animation(root, models, options):
    run(root, options, models, NAMES[0])
    assert data(options, f"animations/{NAMES[0]}") == {"frames": []}


def test_a_point_behind_the_camera_has_only_its_place(root, models, options):
    frame = root / NAMES[0] / "frame20"
    scene = read(frame, "scene.json")
    scene["aircraft"][1]["position"][2][3] = 5  # behind the camera
    for name in ("frame20", "frame3", "frame100"):
        (root / NAMES[0] / name / "scene.json").write_text(json.dumps(scene), encoding="utf-8")
    run(root, options, models, NAMES[0])
    behind = data(options, f"folders/{NAMES[0]}")["aircraft"][1]["keypoints"]
    assert [set(point) for point in behind] == [{"name", "place"}] * 2


def test_without_an_aircraft_in_the_image_there_is_nothing_to_focus_on(make_tree, models, options):
    root = make_tree(animation(NAMES[0], x=5000.0))
    run(root, options, models, NAMES[0])
    assert data(options, f"folders/{NAMES[0]}")["focus"] is None


def test_another_export_replaces_its_data_and_keeps_the_others(root, models, options):
    run(root, options, models, *NAMES[:2])
    folders = Path(options.target) / "viewer" / "data" / "folders"
    before = {p.name: p.read_bytes() for p in folders.iterdir()}
    mine = folders.parent / "mine.txt"
    mine.write_text("x", encoding="utf-8")
    write_jet(models / "more")
    (models / "more" / "jet").rename(models / "other jet")
    write_surface(models, "other jet")
    for scene in (root / NAMES[1]).glob("*/scene.json"):
        text = scene.read_text(encoding="utf-8").replace('"jet"', '"other jet"')
        scene.write_text(text, encoding="utf-8")
    run(root, options, models, NAMES[1])
    after = {p.name: p.read_bytes() for p in folders.iterdir()}
    assert set(after) == set(before) and mine.is_file()
    assert after[f"{NAMES[0]}.js"] == before[f"{NAMES[0]}.js"]
    assert after[f"{NAMES[1]}.js"] != before[f"{NAMES[1]}.js"]
    assert len(data(options, "index")["folders"]) == 2
    assert set(data(options, "models")["models"]) == {"jet", "other jet"}


@pytest.mark.parametrize("name", ["a b #1 100%", "Letadlo ěščř"])
def test_unusual_names(make_tree, models, options, name):
    root = make_tree(animation(name))
    assert run(root, options, models, name).exported == 1
    assert data(options, f"folders/{name}")["image_size"] == list(SIZE)
    assert data(options, "index")["folders"] == [name]


@pytest.mark.parametrize("empty", [True, False])
def test_without_a_built_viewer_the_data_are_exported(
    root,
    models,
    options,
    built_viewer,
    empty,
):
    page = built_viewer / "viewer.html"
    page.write_text("", encoding="utf-8") if empty else page.unlink()
    summary = run(root, options, models, NAMES[0])
    assert (summary.exported, summary.problem, summary.viewer_problem) == (1, "", NOT_BUILT)
    assert NOT_BUILT in (Path(options.target) / LOG_FILE).read_text(encoding="utf-8")
    assert not (Path(options.target) / "viewer.html").exists()
    assert data(options, f"folders/{NAMES[0]}")


def test_the_extended_index_is_in_parts(tmp_path):
    index = ExportIndex(tmp_path)
    names = [f"a{number}" for number in range(2 * PART_SIZE + 1)]
    for name in names:
        index.put({"path": f"./data/{name}", "original_folder_name": name})
    index.write()
    options = Options(str(tmp_path))
    parts = [data(options, f"index-extended/{number}") for number in range(3)]
    assert [len(part) for part in parts] == [PART_SIZE, PART_SIZE, 1]
    assert [e["original_folder_name"] for part in parts for e in part] == names
    assert data(options, "index")["folders"] == names


@pytest.mark.parametrize(
    ("file", "text", "why"),
    [
        ("manifest.json", None, "cannot read manifest.json"),
        ("manifest.json", "{", "manifest.json is not valid"),
        ("manifest.json", "[]", "manifest.json is not valid"),
        ("manifest.json", '{"projectName": "Jets"}', "manifest.json is not valid"),
        ("LICENSE.txt", None, "cannot read LICENSE.txt"),
    ],
)
def test_without_a_manifest_or_a_license_the_rest_is_exported(
    root, models, options, built_viewer, file, text, why
):
    path = built_viewer / file
    path.write_text(text, encoding="utf-8") if text else path.unlink()
    summary = run(root, options, models, NAMES[0])
    assert (summary.exported, summary.problem) == (1, "") and why in summary.viewer_problem
    target = Path(options.target)
    assert (target / "viewer.html").is_file()
    assert not (target / "viewer" / "data" / "manifest.js").exists()


def test_the_manifest_in_the_repository_names_the_files_of_an_export():
    html = Path(__file__).parents[1] / "html"
    manifest = read(html, "manifest.json")
    assert manifest["index"] == f"./{INDEX_DIR}/{INDEX_FILE}"
    assert manifest["indexExtended"] == f"./{INDEX_DIR}/{EXTENDED_FILE}"
    assert manifest["projectName"]
    assert RIGHTS.license in (html / manifest["license"]).read_text(encoding="utf-8")


def test_a_viewer_that_cannot_be_copied_is_reported(root, models, options, monkeypatch):
    def fail(path, content):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(export_viewer, "write_atomically", fail)
    assert export_viewer.copy_viewer(Path(options.target)) == "Cannot copy the viewer: in use"
