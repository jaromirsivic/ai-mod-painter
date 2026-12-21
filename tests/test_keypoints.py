from __future__ import annotations

import json
import math
from datetime import UTC, datetime

import pytest

from ai_mod_painter.core.keypoints import (
    SPHERE_SEGMENTS,
    KeypointError,
    KeypointLibrary,
    Scene,
    SceneAircraft,
    invert,
    multiply,
    nearest_sample,
    parse_samples,
    project,
    read_scene,
    read_weather_time,
    scene_frames,
)

IDENTITY = tuple(tuple(1.0 if i == j else 0.0 for j in range(4)) for i in range(4))
# Like the renderer's matrix: w = z in camera space, negative in front of the camera.
A, B = 0.6624, 1.177
PROJECTION = ((A, 0, 0, 0), (0, B, 0, 0), (0, 0, 0, 50.0), (0, 0, 1, 0))
SIZE = (1672, 941)


def translation(x, y, z):
    return ((1, 0, 0, x), (0, 1, 0, y), (0, 0, 1, z), (0, 0, 0, 1))


def sample(bend, *points):
    return {
        "bend_deg": bend,
        "keypoints": [
            {"name": name, "x": x, "y": y, "z": z, "r": r} for name, x, y, z, r in points
        ],
    }


@pytest.fixture
def models(tmp_path):
    folder = tmp_path / "models"

    def add(model_id, samples):
        path = folder / model_id / "keypoints-simple.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(samples), encoding="utf-8")

    add.folder = folder
    return add


def scene_of(*aircraft):
    # The camera sits at the origin and looks down -Z (Blender's camera axis).
    return Scene(camera=IDENTITY, projection=PROJECTION, aircraft=list(aircraft))


def plane(model_id="jet", at=(0, 0, -50), bend=0.0):
    return SceneAircraft(id="aircraft-01", model_id=model_id, matrix=translation(*at), bend=bend)


def test_invert_and_multiply_give_the_identity():
    m = (
        (0.775, 0.031, -0.631, 5315.8),
        (-0.626, 0.167, -0.762, 3700.9),
        (0.082, 0.986, 0.149, 538.5),
        (0, 0, 0, 1),
    )
    product = multiply(m, invert(m))
    assert all(
        math.isclose(product[i][j], IDENTITY[i][j], abs_tol=1e-9)
        for i in range(4)
        for j in range(4)
    )


def test_a_point_ahead_lands_in_the_centre_and_right_is_right(models):
    models("jet", [sample(0.0, ("C", 0, 0, 0, 0), ("R", 1, 0, 0, 0), ("U", 0, 1, 0, 0))])
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    (cx, cy), (rx, ry), (ux, uy) = result.dots
    assert (cx, cy) == pytest.approx((SIZE[0] / 2, SIZE[1] / 2))
    assert rx == pytest.approx(SIZE[0] / 2 * (1 + A / 50)) and ry == pytest.approx(cy)
    assert uy == pytest.approx(SIZE[1] / 2 * (1 - B / 50)) and ux == pytest.approx(cx)
    assert result.notes == []


def test_positions_stay_fractional_and_scale_with_the_image(models):
    models("jet", [sample(0.0, ("P", 0.37, 0.11, 0, 0))])
    library = KeypointLibrary(models.folder)
    ((x1, y1),) = project(scene_of(plane()), library, SIZE).dots
    ((x2, y2),) = project(scene_of(plane()), library, (SIZE[0] * 2, SIZE[1] * 2)).dots
    assert x1 != round(x1) and (x2, y2) == pytest.approx((2 * x1, 2 * y1))


def test_points_behind_the_camera_are_left_out(models):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0), ("S", 0, 0, 0, 2.0))])
    result = project(scene_of(plane(at=(0, 0, 50))), KeypointLibrary(models.folder), SIZE)
    assert result.dots == [] and result.spheres == []


def test_a_sphere_outline_has_the_projected_radius(models):
    distance, radius = 100.0, 1.5
    models("jet", [sample(0.0, ("S", 0, 0, 0, radius))])
    result = project(scene_of(plane(at=(0, 0, -distance))), KeypointLibrary(models.folder), SIZE)
    (outline,) = result.spheres
    assert len(outline) == SPHERE_SEGMENTS
    centre = (SIZE[0] / 2, SIZE[1] / 2)
    expected_x = radius / math.sqrt(distance**2 - radius**2) * A * SIZE[0] / 2
    widths = [abs(x - centre[0]) for x, _ in outline]
    assert max(widths) == pytest.approx(expected_x, rel=1e-3)


def test_alias_spheres_are_drawn_once_and_points_twice(models):
    models(
        "jet",
        [
            sample(
                0.0, ("S0", 5, 0, 0, 1), ("S1", 5, 0, 0, 1), ("M0", 4, 0, 0, 0), ("M1", 4, 0, 0, 0)
            )
        ],
    )
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert len(result.spheres) == 1 and len(result.dots) == 2


def test_the_bend_picks_the_nearest_quarter_degree_sample(models):
    samples = [sample(b, ("W", b, 0, 0, 0)) for b in (-1.0, -0.75, 4.0, 4.25, 4.5, 5.0)]
    parsed = parse_samples(samples)
    assert nearest_sample(parsed, 4.3)[0].x == 4.25
    assert nearest_sample(parsed, 4.4)[0].x == 4.5
    assert nearest_sample(parsed, 20)[0].x == 5.0
    assert nearest_sample(parsed, -8)[0].x == -1.0
    models("jet", samples)
    library = KeypointLibrary(models.folder)
    ((x_low, _),) = project(scene_of(plane(bend=-0.8)), library, SIZE).dots
    ((x_high, _),) = project(scene_of(plane(bend=4.1)), library, SIZE).dots
    assert x_low < SIZE[0] / 2 < x_high


def test_a_missing_model_is_a_note_once(models):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0))])
    result = project(
        scene_of(plane(), plane("ghost"), plane("ghost")), KeypointLibrary(models.folder), SIZE
    )
    assert len(result.dots) == 1
    assert result.notes == ["no keypoints-simple.json for ghost"]


def test_an_invalid_keypoint_file_is_a_note(models):
    models("jet", {"keypoints": []})
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert result.dots == [] and "jet" in result.notes[0]


def write_scene(folder, **changes):
    data = {
        "camera": {
            "position": [list(row) for row in IDENTITY],
            "projection_matrix": [list(row) for row in PROJECTION],
            "optics": {"type": "PERSP"},
        },
        "aircraft": [
            {
                "id": "aircraft-01",
                "model_id": "boeing 787-9",
                "position": [list(row) for row in translation(0, 0, -50)],
                "rig_controls": {"Bend_both_deg": 4.5},
            },
            {
                "id": "aircraft-02",
                "model_id": "atr 72 600 v2",
                "position": [list(row) for row in translation(0, 0, -50)],
                "rig_controls": {"Wing flex": 0.75},
            },
        ],
    }
    data.update(changes)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "scene.json").write_text(json.dumps(data), encoding="utf-8")


def test_read_scene(tmp_path):
    assert read_scene(tmp_path / "frame0") is None
    write_scene(tmp_path / "frame0")
    scene = read_scene(tmp_path / "frame0")
    assert [(a.model_id, a.bend) for a in scene.aircraft] == [
        ("boeing 787-9", 4.5),
        ("atr 72 600 v2", 0.75),
    ]
    assert scene.camera == IDENTITY


def test_read_scene_rejects_bad_files(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "scene.json").write_text("{", encoding="utf-8")
    with pytest.raises(KeypointError, match="not valid JSON"):
        read_scene(tmp_path / "a")
    write_scene(tmp_path / "b", camera={"optics": {"type": "PANO"}})
    with pytest.raises(KeypointError, match="PANO"):
        read_scene(tmp_path / "b")
    write_scene(tmp_path / "c", aircraft=[{"model_id": "x"}])
    with pytest.raises(KeypointError, match="lacks"):
        read_scene(tmp_path / "c")


def test_scene_frames_lists_folders_with_scene_json_naturally(tmp_path):
    anim = tmp_path / "anim"
    for name in ("frame10", "frame2", "frame1"):
        (anim / name).mkdir(parents=True)
        (anim / name / "scene.json").write_text("{}", encoding="utf-8")
    (anim / "frame3").mkdir()  # images only, no scene.json
    (anim / "frame3" / "render.png").write_bytes(b"")
    (anim / "scene.json").write_text("{}", encoding="utf-8")  # a file, not a frame folder
    assert scene_frames(anim) == [
        ("frame1", anim / "frame1"),
        ("frame2", anim / "frame2"),
        ("frame10", anim / "frame10"),
    ]
    assert scene_frames(tmp_path / "missing") == []


def write_weather(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "scene.json").write_text(json.dumps(data), encoding="utf-8")


def test_read_weather_time(tmp_path):
    assert read_weather_time(tmp_path / "none") is None
    write_weather(tmp_path / "a", {"random": {"weather_time": "2020-02-01T14:37Z"}})
    assert read_weather_time(tmp_path / "a") == datetime(2020, 2, 1, 14, 37, tzinfo=UTC)
    write_weather(tmp_path / "b", {"random": {"weather_time": ""}})  # sun not drawn at random
    assert read_weather_time(tmp_path / "b") is None
    write_weather(tmp_path / "c", {"camera": {}})
    assert read_weather_time(tmp_path / "c") is None


def test_read_weather_time_rejects_bad_values(tmp_path):
    write_weather(tmp_path / "a", {"random": {"weather_time": "February"}})
    with pytest.raises(KeypointError, match="'February'"):
        read_weather_time(tmp_path / "a")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "scene.json").write_text("{", encoding="utf-8")
    with pytest.raises(KeypointError, match="not valid JSON"):
        read_weather_time(tmp_path / "b")
