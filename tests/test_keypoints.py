from __future__ import annotations

import json
import math
import os
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from ai_mod_painter.core.keypoints import (
    MAX_OCCLUDERS,
    SPHERE_SEGMENTS,
    Box,
    KeypointError,
    KeypointLibrary,
    Scene,
    SceneAircraft,
    aircraft_boxes,
    aircraft_distances,
    animation_models,
    euler_xyz,
    field_of_view,
    image_points,
    invert,
    multiply,
    nearest_sample,
    parse_mesh,
    parse_samples,
    project,
    project_polygons,
    project_tic_tacs,
    read_scene,
    read_scene_facts,
    read_weather_time,
    scene_facts,
    scene_frames,
)
from ai_mod_painter.core.manual_keypoints import ManualPoint
from tests.scenes import flight_scene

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

    def add_mesh(model_id, data):
        path = folder / model_id / "mesh-simple.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    add.folder = folder
    add.mesh = add_mesh
    return add


def wall(z, x=0.0):
    """A 2 x 2 m wall across the camera axis; the camera is on its +Z side."""
    return {
        "triangles": [[0, 1, 2], [0, 2, 3]],
        "vertices": [[x - 1, -1, z], [x + 1, -1, z], [x + 1, 1, z], [x - 1, 1, z]],
        "moving": [],
        "samples": [],
    }


def positions(result):
    return [(dot.x, dot.y) for dot in result.dots]


def outlines(result):
    return [sphere.outline for sphere in result.spheres]


def hidden(result):
    return [dot.hidden for dot in result.dots]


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
    (cx, cy), (rx, ry), (ux, uy) = positions(result)
    assert (cx, cy) == pytest.approx((SIZE[0] / 2, SIZE[1] / 2))
    assert rx == pytest.approx(SIZE[0] / 2 * (1 + A / 50)) and ry == pytest.approx(cy)
    assert uy == pytest.approx(SIZE[1] / 2 * (1 - B / 50)) and ux == pytest.approx(cx)
    assert hidden(result) == [None] * 3
    assert result.notes == ["no mesh-simple.json for jet"]


def test_positions_stay_fractional_and_scale_with_the_image(models):
    models("jet", [sample(0.0, ("P", 0.37, 0.11, 0, 0))])
    library = KeypointLibrary(models.folder)
    ((x1, y1),) = positions(project(scene_of(plane()), library, SIZE))
    ((x2, y2),) = positions(project(scene_of(plane()), library, (SIZE[0] * 2, SIZE[1] * 2)))
    assert x1 != round(x1) and (x2, y2) == pytest.approx((2 * x1, 2 * y1))


def test_points_behind_the_camera_are_left_out(models):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0), ("S", 0, 0, 0, 2.0))])
    result = project(scene_of(plane(at=(0, 0, 50))), KeypointLibrary(models.folder), SIZE)
    assert result.dots == [] and result.spheres == []


def test_a_sphere_outline_has_the_projected_radius(models):
    distance, radius = 100.0, 1.5
    models("jet", [sample(0.0, ("S", 0, 0, 0, radius))])
    result = project(scene_of(plane(at=(0, 0, -distance))), KeypointLibrary(models.folder), SIZE)
    (outline,) = outlines(result)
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
    ((x_low, _),) = positions(project(scene_of(plane(bend=-0.8)), library, SIZE))
    ((x_high, _),) = positions(project(scene_of(plane(bend=4.1)), library, SIZE))
    assert x_low < SIZE[0] / 2 < x_high


def test_a_missing_model_is_a_note_once(models):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0))])
    models.mesh("jet", wall(-1))
    result = project(
        scene_of(plane(), plane("ghost"), plane("ghost")), KeypointLibrary(models.folder), SIZE
    )
    assert len(result.dots) == 1
    assert result.notes == ["no keypoints-simple.json for ghost"]


def test_an_invalid_keypoint_file_is_a_note(models):
    models("jet", {"keypoints": []})
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert result.dots == [] and "jet" in result.notes[0]


# --- a choice of names --------------------------------------------------------------------


def test_names_come_once_from_all_models_in_the_order_of_the_richest(models):
    models("a jet", [sample(0.0, ("X", 0, 0, 0, 0), ("NOSE", 0, 0, 0, 0))])
    points = [("NOSE", 0, 0, 0, 0), ("WING", 0, 0, 0, 0), ("BALL", 0, 0, 0, 1.0)]
    models("b jet", [sample(b, *points) for b in (0.0, 0.25)])
    models("broken", {"keypoints": []})
    (models.folder / "no keypoints").mkdir()
    assert KeypointLibrary(models.folder).names() == ["NOSE", "WING", "BALL", "X"]
    assert KeypointLibrary(models.folder / "missing").names() == []


def test_skipped_points_are_not_drawn_but_count_for_the_box(models):
    points = [("A", -3, 1, 0, 0), ("B", 5, -2, 0, 0), ("S", 0, 0, 0, 1.0)]
    models("jet", [sample(0.0, *points)])
    library = KeypointLibrary(models.folder)
    everything = project(scene_of(plane()), library, SIZE)
    some = project(scene_of(plane()), library, SIZE, skip={"B", "S"})
    assert some.dots == everything.dots[:1] and some.spheres == []
    none = project(scene_of(plane()), library, SIZE, skip={"A", "B", "S"})
    assert none.dots == [] and none.spheres == []
    assert everything.boxes == some.boxes == none.boxes and len(none.boxes) == 1


def test_a_skipped_name_does_not_take_another_one_at_the_same_place_with_it(models):
    points = [("M0", 0, 0, 0, 0), ("M1", 0, 0, 0, 0), ("S0", 0, 0, 0, 1.0), ("S1", 0, 0, 0, 1.0)]
    models("jet", [sample(0.0, *points)])
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE, skip={"M0", "S0"})
    assert len(result.dots) == 1 and len(result.spheres) == 1


# --- hidden points ------------------------------------------------------------------------


def test_the_aircraft_hides_the_points_behind_its_surface(models):
    models(
        "jet",
        [
            sample(
                0.0,
                ("FRONT", 0, 0, 1, 0),
                ("UNDER", 0, 0, -0.2, 0),
                ("BEHIND", 0, 0, -1, 0),
                ("BESIDE", 3, 0, -1, 0),
            )
        ],
    )
    models.mesh("jet", wall(0))
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert hidden(result) == [False, False, True, False]
    assert result.notes == []


def test_the_surface_moves_turns_and_scales_with_the_aircraft(models):
    models("jet", [sample(0.0, ("A", 0, 0, 1, 0), ("B", 0, 0, -1, 0), ("C", 0, 0, -0.2, 0))])
    models.mesh("jet", wall(0))
    library = KeypointLibrary(models.folder)

    def at(matrix):
        aircraft = SceneAircraft(id="a", model_id="jet", matrix=matrix, bend=0.0)
        return hidden(project(scene_of(aircraft), library, SIZE))

    assert at(translation(4, 2, -80)) == [False, True, False]
    # Half a turn about Y: the other side faces the camera.
    assert at(((-1, 0, 0, 4), (0, 1, 0, 2), (0, 0, -1, -80), (0, 0, 0, 1))) == [True, False, False]
    # Twice the size: 0.2 m under the surface becomes 0.4 m, more than the tolerance.
    assert at(((2, 0, 0, 0), (0, 2, 0, 0), (0, 0, 2, -80), (0, 0, 0, 1))) == [False, True, True]


def test_only_the_own_aircraft_hides_a_point(models):
    models("jet", [sample(0.0, ("P", 0, 0, 1, 0))])
    models.mesh("jet", wall(0))
    result = project(
        scene_of(plane(at=(0, 0, -80)), plane(at=(0, 0, -40))),
        KeypointLibrary(models.folder),
        SIZE,
    )
    assert hidden(result) == [False, False]


def test_the_labels_know_what_is_hidden_and_outside_also_of_spheres(models):
    points = [("FRONT", 0, 1, 0), ("BACK", 0, -1, 0), ("BALL", 0, -1, 2.0), ("FAR", 900, 0, 0)]
    models("jet", [sample(0.0, *((name, x, 0, z, r) for name, x, z, r in points))])
    models.mesh("jet", wall(0))
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert [(label.name, label.hidden, label.outside) for label in result.labels] == [
        ("FRONT", False, False),
        ("BACK", True, False),
        ("BALL", True, False),
        ("FAR", False, True),
    ]


# --- points beside the image and the rectangle --------------------------------------------


def test_the_box_is_the_smallest_one_and_complete_inside_the_image(models):
    models("jet", [sample(0.0, ("A", -3, 1, 0, 0), ("B", 5, -2, 0, 0), ("C", 0, 0, 0, 0))])
    models.mesh("jet", wall(1))  # hides C, which still counts as inside the image
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    (a, b, c), (box,) = positions(result), result.boxes
    assert hidden(result) == [False, False, True]
    assert box == Box(a[0], a[1], b[0], b[1], True, "", "aircraft-01")
    assert box.left < c[0] < box.right and box.top < c[1] < box.bottom
    assert [dot.outside for dot in result.dots] == [False] * 3


@pytest.mark.parametrize("away", [(-90, 0), (90, 0), (0, -90), (0, 90)])
def test_a_point_beside_the_image_is_kept_in_an_incomplete_box(models, away):
    models("jet", [sample(0.0, ("IN", 0, 0, 0, 0), ("OUT", *away, 0, 0))])
    result = project(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert [dot.outside for dot in result.dots] == [False, True]
    (box,) = result.boxes
    out = result.dots[1]
    assert not box.complete
    assert (out.x in (box.left, box.right)) and (out.y in (box.top, box.bottom))


def test_a_point_behind_the_camera_makes_the_box_incomplete(models):
    models("jet", [sample(0.0, ("IN", 0, 0, 0, 0), ("BACK", 0, 0, 60, 0))])
    library = KeypointLibrary(models.folder)
    result = project(scene_of(plane()), library, SIZE)
    assert len(result.dots) == 1 and [box.complete for box in result.boxes] == [False]
    assert project(scene_of(plane(at=(0, 0, 90))), library, SIZE).boxes == []


def test_every_aircraft_has_its_own_box(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 1, 1, 0, 0))])
    result = project(
        scene_of(plane(), plane(at=(500, 0, -50))), KeypointLibrary(models.folder), SIZE
    )
    assert [box.complete for box in result.boxes] == [True, False]


def test_aircraft_boxes_are_those_in_the_image_nearest_first(models):
    models("jet", [sample(0.0, ("A", -1, -1, 0, 0), ("B", 1, 1, 0, 0))])
    library = KeypointLibrary(models.folder)
    far, near = plane(at=(3, 0, -200)), plane(at=(0, 0, -50))
    edge = plane(at=(100 / A, 0, -100))  # its middle on the right edge
    scene = scene_of(far, plane(at=(500, 0, -50)), plane("ghost"), edge, near)
    scene.aircraft.append(plane(at=(0, 0, 50)))  # behind the camera
    boxes = aircraft_boxes(scene, library, SIZE)
    expected = [project(scene_of(a), library, SIZE).boxes[0] for a in (near, edge, far)]
    assert boxes == expected
    assert [box.complete for box in boxes] == [True, False, True]


def bending_wall():
    """At bend 0 before the point; every degree lifts it by 1 m."""
    data = wall(0)
    data["moving"] = [0, 1, 2, 3]
    data["samples"] = [
        {"bend_deg": bend, "vertices": [[x, y + bend, z] for x, y, z in data["vertices"]]}
        for bend in (4.0, 0.0)
    ]
    return data


def test_the_surface_bends_between_the_samples(models):
    mesh = parse_mesh(bending_wall())
    assert mesh.vertices_at(1.0)[0] == pytest.approx((-1, 0, 0))
    assert mesh.vertices_at(0.0)[2] == pytest.approx((1, 1, 0))
    assert mesh.vertices_at(9.0) == mesh.vertices_at(4.0)
    assert mesh.vertices_at(-3.0) == mesh.vertices_at(0.0)

    models("jet", [sample(b, ("P", 0, 0, -1, 0)) for b in (0.0, 0.5, 2.0)])
    models.mesh("jet", bending_wall())
    library = KeypointLibrary(models.folder)
    found = [hidden(project(scene_of(plane(bend=bend)), library, SIZE)) for bend in (0.0, 0.5, 2.0)]
    assert found == [[True], [True], [False]]


def test_only_the_moving_vertices_move():
    data = wall(0)
    data["moving"] = [2]
    data["samples"] = [
        {"bend_deg": 0.0, "vertices": [[1, 1, 0]]},
        {"bend_deg": 2.0, "vertices": [[1, 1, 3]]},
    ]
    assert parse_mesh(data).vertices_at(1.0) == [(-1, -1, 0), (1, -1, 0), (1, 1, 1.5), (-1, 1, 0)]


@pytest.mark.parametrize(
    "change",
    [
        {"triangles": []},
        {"triangles": [[0, 1, 9]]},
        {"triangles": [[0, 1, -1]]},
        {"triangles": [[0, 1]]},
        {"vertices": [["x", 0, 0]]},
        {"moving": [7]},
        {"samples": [{"bend_deg": 0, "vertices": [[0, 0, 0]]}]},
        {"samples": [{"bend_deg": 0, "vertices": []}, {"bend_deg": 0, "vertices": []}]},
        {"samples": None},
        {"see_through": [99]},
        {"see_through": [-1]},
        {"see_through": 1},
    ],
)
def test_an_invalid_mesh_leaves_the_points_unknown_with_a_note(models, change):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0))])
    models.mesh("jet", wall(0) | change)
    library = KeypointLibrary(models.folder)
    result = project(scene_of(plane(), plane()), library, SIZE)
    assert hidden(result) == [None, None]
    assert result.notes == ["jet: mesh-simple.json has an unexpected shape"]


def test_spinning_blades_are_drawn_but_hide_nothing(models):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0))])
    blades, body = wall(5), wall(3)
    count, first = len(blades["triangles"]), len(blades["vertices"])
    both = wall(5)
    both["vertices"] = blades["vertices"] + body["vertices"]
    both["triangles"] = blades["triangles"] + [[i + first for i in t] for t in body["triangles"]]

    def found(mesh):
        models.mesh("jet", mesh)
        library = KeypointLibrary(models.folder)
        assert len(library.surface("jet").corners) == len(mesh["triangles"])  # all are drawn
        return hidden(project(scene_of(plane()), library, SIZE))

    marked = {"see_through": list(range(count))}
    assert found(blades) == [True]
    assert found(blades | marked) == [False]
    assert found(both | marked) == [True]  # the body behind the blades still hides


def test_a_rewritten_mesh_is_read_again_and_a_kept_one_is_not(models):
    models("jet", [sample(0.0, ("P", 0, 0, 0, 0))])
    path = models.mesh("jet", wall(5))
    library = KeypointLibrary(models.folder)
    assert hidden(project(scene_of(plane()), library, SIZE)) == [True]
    assert library.occluder("jet", 0.0) is library.occluder("jet", 3.0)  # nothing bends
    models.mesh("jet", wall(-5))
    os.utime(path, ns=(1, 1))
    assert hidden(project(scene_of(plane()), library, SIZE)) == [False]


def test_only_the_last_used_surfaces_are_kept(models):
    models.mesh("jet", bending_wall())
    library = KeypointLibrary(models.folder)
    first, second = library.occluder("jet", 0.0), library.occluder("jet", 0.25)
    for i in range(2, MAX_OCCLUDERS):
        library.occluder("jet", i * 0.25)
    assert library.occluder("jet", 0.0) is first
    library.occluder("jet", MAX_OCCLUDERS * 0.25)  # pushes the least recently used one out
    assert library.occluder("jet", 0.0) is first
    assert library.occluder("jet", 0.25) is not second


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


def test_the_bend_of_a_helicopter_is_the_tilt_of_its_rotor(tmp_path):
    controls = {"Rotor_bend_deg": 4.0, "Rotor_tilt_deg": 3.4, "Gear": 1.0}  # the first is fixed
    place = [list(row) for row in translation(0, 0, -50)]
    write_scene(
        tmp_path / "frame0",
        aircraft=[{"model_id": "H225", "position": place, "rig_controls": controls}],
    )
    assert [a.bend for a in read_scene(tmp_path / "frame0").aircraft] == [3.4]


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


def test_the_heights_above_the_terrain(tmp_path):
    def heights(name, *values):
        scene = flight_scene(("Jet", 0, 10), heights=values or None)
        write_weather(tmp_path / name, json.loads(scene))
        scene = read_scene(tmp_path / name)
        return scene.camera_height, scene.aircraft[0].height

    assert heights("new", 290.7, 0) == (290.7, 0)
    assert heights("below", -2.5, None) == (-2.5, None)
    assert heights("old") == (None, None)
    assert heights("bad", "12", True) == (None, None)
    assert heights("not finite", float("nan"), float("inf")) == (None, None)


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


# --- distances of whole aircraft ----------------------------------------------------------


def test_the_distance_goes_to_the_middle_of_the_keypoints(models):
    corners = ("A", 0, -5, 0, 0), ("B", 40, 5, 0, 0), ("C", 20, 0, 6, 0)
    models("jet", [sample(0.0, *corners)])
    library = KeypointLibrary(models.folder)
    # Turned by 90 degrees around Z: the middle (20, 0, 3) lies at (0, 20, 3) from the root.
    turned = ((0, -1, 0, 100), (1, 0, 0, 10), (0, 0, 1, 7), (0, 0, 0, 1))
    scene = Scene(
        camera=translation(100, 0, 10),
        projection=PROJECTION,
        aircraft=[SceneAircraft("Aircraft-07", "jet", turned, 0.0)],
    )
    assert aircraft_distances(scene, library) == {"aircraft-07": pytest.approx(30)}


def test_without_a_model_the_distance_goes_to_the_position(models):
    scene = scene_of(SceneAircraft("aircraft-01", "jet", translation(0, 3, -4), 0.0))
    for library in (None, KeypointLibrary(models.folder)):
        assert aircraft_distances(scene, library) == {"aircraft-01": pytest.approx(5)}
    models("jet", [sample(0.0)])  # no points
    library = KeypointLibrary(models.folder)
    assert aircraft_distances(scene, library) == {"aircraft-01": pytest.approx(5)}


# --- names and polygons ---------------------------------------------------------------------


def names_of(result):
    return [label.name for label in result.labels]


def test_every_drawn_name_has_a_label_also_at_one_place(models):
    models("jet", [sample(0.0, ("M0", 1, 0, 0, 0), ("M1", 1, 0, 0, 0), ("S", 1, 0, 0, 2.0))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    result = project(scene, library, SIZE)
    assert names_of(result) == ["M0", "M1", "S"]
    assert len({(label.x, label.y) for label in result.labels}) == 1  # the sphere at its centre
    assert names_of(project(scene, library, SIZE, skip={"M0", "S"})) == ["M1"]


def test_labels_of_several_aircraft_keep_the_order_of_the_file(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 1, 0, 0, 0))])
    scene = scene_of(plane(), plane(at=(5, 0, -50)))
    assert names_of(project(scene, KeypointLibrary(models.folder), SIZE)) == ["A", "A", "B", "B"]


def test_labels_and_boxes_know_the_type_and_the_nearest_box_comes_first(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 1, 0, 0, 0))])
    far = replace(plane(at=(0, 0, -90)), type="Far")
    near = replace(plane(at=(2, 0, -30)), type="Near")
    beside = replace(plane(at=(-900, 0, -50)), type="Beside")
    library, scene = KeypointLibrary(models.folder), scene_of(far, beside, near)
    result = project(scene, library, SIZE)
    assert [label.aircraft for label in result.labels] == ["Far", "Beside", "Near"] * 2
    assert [box.aircraft for box in result.boxes] == ["Near", "Far", "Beside"]
    assert [box.reaches_into(SIZE) for box in result.boxes] == [True, True, False]
    assert aircraft_boxes(scene, library, SIZE) == result.boxes[:2]


@pytest.mark.parametrize(
    ("entry", "found"), [({"type": "Airbus A380-861"}, "Airbus A380-861"), ({}, "jet")]
)
def test_the_type_of_an_aircraft_is_that_of_the_scene_or_its_model(tmp_path, entry, found):
    camera = {"position": IDENTITY, "projection_matrix": PROJECTION}
    aircraft = {"id": "a", "model_id": "jet", "position": IDENTITY, **entry}
    data = {"camera": camera, "aircraft": [aircraft]}
    (tmp_path / "scene.json").write_text(json.dumps(data), encoding="utf-8")
    assert [a.type for a in read_scene(tmp_path).aircraft] == [found]
    assert read_scene_facts(tmp_path).aircraft == (found,)


def test_a_pinned_name_is_a_dot_although_skipped(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 1, 0, 0, 0), ("S", 2, 0, 0, 1.0))])
    models.mesh("jet", wall(1.0))
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    every = {"A", "B", "S"}
    result = project(scene, library, SIZE, skip=every, pinned={"B", "S"})
    assert names_of(result) == ["B", "S"] and result.spheres == []
    assert len(result.dots) == 2 and hidden(result)[0] is True
    assert result.boxes == project(scene, library, SIZE).boxes
    ticked = project(scene, library, SIZE, pinned={"S"})
    assert len(ticked.dots) == 3 and len(ticked.spheres) == 1


def test_a_polygon_joins_its_points_in_order_and_closes(models):
    points = [("A", 0, 0, 0, 0), ("B", 1, 0, 0, 0), ("C", 1, 1, 0, 0), ("D", 0, 1, 0, 0)]
    models("jet", [sample(0.0, *points)])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    at = dict(zip("ABCD", positions(project(scene, library, SIZE)), strict=True))
    ((area,), (line,), alone, empty, missing) = project_polygons(
        scene, library, SIZE, [["C", "A", "B", "X"], ["A", "X", "D"], ["B"], [], ["X", "Y"]]
    )
    assert area.corners == [at["C"], at["A"], at["B"]]
    assert area.lines == [[at["C"], at["A"], at["B"], at["C"]]]
    assert line.corners == [] and line.lines == [[at["A"], at["D"]]]
    assert alone == empty == missing == []


def test_every_aircraft_has_its_own_area_and_a_missing_model_none(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 1, 0, 0, 0), ("C", 1, 1, 0, 0))])
    scene = scene_of(plane(), plane("unknown"), plane(at=(9, 0, -50)))
    (areas,) = project_polygons(scene, KeypointLibrary(models.folder), SIZE, [["A", "B", "C"]])
    assert len(areas) == 2 and areas[0].corners[0][0] < areas[1].corners[0][0]


def test_a_polygon_is_cut_at_the_camera(models):
    # B lies behind the camera, straight to the right of the others.
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 5, 0, 60, 0), ("C", 0, 1, 0, 0))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    ((area,),) = project_polygons(scene, library, SIZE, [["A", "B", "C"]])
    a, c = positions(project(scene, library, SIZE))
    assert len(area.corners) == 4 and area.corners[0] == a and area.corners[3] == c
    ((line,),) = [area.lines]
    assert line[1:3] == [c, a] and line[0] != line[-1]  # no line along the cut
    assert min(line[0][0], line[-1][0]) > 10 * SIZE[0]  # to the right, not mirrored
    behind = scene_of(plane(at=(0, 0, 50)))
    assert project_polygons(behind, library, SIZE, [["A", "B", "C"]]) == [[]]


def distances_of(areas):
    return [area.distance for area in areas]


def test_a_shape_is_as_far_as_the_mean_of_its_points(models):
    points = [("A", 0, 0, 0, 0), ("B", 6, 0, 0, 0), ("C", 0, 9, 0, 0), ("D", 3, 0, -9, 0)]
    models("jet", [sample(0.0, *points, ("F", 0, 0, 4, 1.0), ("G", 2, 6, 0, 2.0))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    names = [["A", "B", "C"], ["A", "MISSING", "B", "C"], ["C", "B", "A"], ["A", "D"]]
    three, missing, reverse, line = project_polygons(scene, library, SIZE, names)
    expected = pytest.approx(math.dist((0, 0, 0), (2, 3, -50)), abs=1e-5)
    assert distances_of(three) == [expected]
    assert distances_of(missing) == distances_of(reverse) == distances_of(three)
    assert distances_of(line) == [pytest.approx(math.dist((0, 0, 0), (1.5, 0, -54.5)), abs=1e-5)]
    (tic_tac_areas,), _joined = project_tic_tacs(scene, library, SIZE, [["F", "G"]])
    # The middle between the centres, whatever the radii are.
    assert distances_of(tic_tac_areas) == [
        pytest.approx(math.dist((0, 0, 0), (1, 3, -48)), abs=1e-5)
    ]
    assert distances_of(project(scene, library, SIZE).spheres) == [
        pytest.approx(46, abs=1e-5),
        pytest.approx(math.dist((0, 0, 0), (2, 6, -50)), abs=1e-5),
    ]


def test_the_distance_is_that_in_the_scene(models):
    models("jet", [sample(0.0, ("A", 1, 0, 0, 0), ("B", 3, 0, 0, 0), ("S", 2, 0, 0, 0.5))])
    # Twice as large, its x axis along the scene's y axis; the camera is not at the origin.
    matrix = ((0, -2, 0, 5), (2, 0, 0, 0), (0, 0, 2, -50), (0, 0, 0, 1))
    scene = scene_of(replace(plane(), matrix=matrix))
    scene = replace(scene, camera=translation(1, 1, 2))
    library = KeypointLibrary(models.folder)
    expected = pytest.approx(math.dist((1, 1, 2), (5, 4, -50)), abs=1e-5)
    ((line,),) = project_polygons(scene, library, SIZE, [["A", "B"]])
    (sphere,) = project(scene, library, SIZE).spheres
    assert line.distance == sphere.distance == expected


def test_a_point_behind_the_camera_counts_for_the_distance(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 5, 0, 60, 0), ("C", 1, 3, 0, 0))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    ((area,),) = project_polygons(scene, library, SIZE, [["A", "B", "C"]])
    assert area.distance == pytest.approx(math.dist((0, 0, 0), (2, 1, -30)), abs=1e-5)


def test_a_change_by_hand_leaves_the_distances(models):
    engine = [("MOTOR_0", 0, 0, 0, 0), ("MOTORSPHERE_0", 0, 0, 0, 2.0)]
    models("jet", [sample(0.0, *engine, ("MOTORSPHERE_BACK_0", 4, 1, -3, 1.5))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    manual = {("aircraft-01", "MOTOR_0"): ManualPoint(5.0, 900.0, True)}
    pair = ["MOTORSPHERE_0", "MOTORSPHERE_BACK_0"]

    def found(manual):
        (line,) = project_polygons(scene, library, SIZE, [["MOTOR_0", pair[1]]], manual)
        (areas,), _joined = project_tic_tacs(scene, library, SIZE, [pair], manual)
        return distances_of([*line, *areas, *project(scene, library, SIZE, manual=manual).spheres])

    assert found(manual) == found(None) and len(found(None)) == 4


# --- points changed by hand -----------------------------------------------------------------


def dots_by_name(result):
    return {dot.key[1]: dot for dot in result.dots if dot.key is not None}


def test_a_changed_point_lies_where_it_was_put_with_its_label_and_box(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 1, 0, 0, 0))])
    models.mesh("jet", wall(1.0))
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    before = project(scene, library, SIZE)
    a, b = dots_by_name(before)["A"], dots_by_name(before)["B"]
    assert a.key == ("aircraft-01", "A") and (a.number, b.number) == (0, 1) and a.hidden is True

    manual = {("aircraft-01", "A"): ManualPoint(100.25, 1000.0, True)}
    after = project(scene, library, SIZE, manual=manual)
    moved = dots_by_name(after)["A"]
    assert (moved.x, moved.y, moved.hidden, moved.outside) == (100.25, 1000.0, False, True)
    assert moved.changed and not a.changed
    assert dots_by_name(after)["B"] == b
    assert (after.labels[0].x, after.labels[0].y) == (100.25, 1000.0)
    assert after.boxes == [Box(100.25, b.y, b.x, 1000.0, False, "", "aircraft-01")]
    assert project(scene, library, SIZE, manual={}) == before


def test_a_change_without_visibility_keeps_the_one_found(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    manual = {("aircraft-01", "A"): ManualPoint(1, 2, None)}
    assert hidden(project(scene, library, SIZE, manual=manual)) == [None]
    models.mesh("jet", wall(1.0))
    assert hidden(project(scene, library, SIZE, manual=manual)) == [True]


def test_only_aircraft_an_id_tells_apart_can_be_changed(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0))])
    library = KeypointLibrary(models.folder)
    manual = {("aircraft-01", "A"): ManualPoint(1, 2, True), ("", "A"): ManualPoint(1, 2, True)}
    twins = scene_of(plane(), plane(at=(5, 0, -50)))
    nameless = scene_of(replace(plane(), id=""))
    for scene in (twins, nameless):
        result = project(scene, library, SIZE, manual=manual)
        assert result == project(scene, library, SIZE)
        assert all(dot.key is None for dot in result.dots)


def test_a_point_behind_the_camera_stays_left_out(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0))])
    manual = {("aircraft-01", "A"): ManualPoint(1, 2, True)}
    scene, library = scene_of(plane(at=(0, 0, 50))), KeypointLibrary(models.folder)
    assert project(scene, library, SIZE, manual=manual).dots == []


def test_the_sphere_goes_with_the_point_in_its_centre(models):
    names = ("MOTOR_0", 0), ("MOTOR_1", 0), ("MOTORSPHERE_0", 2.0), ("MOTORSPHERE_1", 2.0)
    models("jet", [sample(0.0, *((name, 0, 0, 0, r) for name, r in names))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    (still,) = outlines(project(scene, library, SIZE))
    x, y = SIZE[0] / 2 + 30, SIZE[1] / 2 - 10
    manual = {("aircraft-01", "MOTOR_0"): ManualPoint(x, y, False)}
    result = project(scene, library, SIZE, pinned={"MOTORSPHERE_0"}, manual=manual)
    moved, other = outlines(result)
    assert other == still
    assert moved == [(pytest.approx(x + 30), pytest.approx(y - 10)) for x, y in still]
    sphere = [dot for dot in result.dots if dot.key is None]
    assert [(dot.x, dot.y, dot.hidden) for dot in sphere] == [(x, y, True)]


def test_a_polygon_follows_the_changed_points(models):
    points = [("A", 0, 0, 0, 0), ("B", 5, 0, 60, 0), ("C", 0, 1, 0, 0), ("D", 1, 1, 0, 0)]
    models("jet", [sample(0.0, *points)])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    names = [["A", "C", "D"], ["A", "B", "C"]]
    manual = {("aircraft-01", name): ManualPoint(100.25, 1000.0, True) for name in "AB"}
    ((area,), (cut,)) = project_polygons(scene, library, SIZE, names, manual)
    ((before,), (cut_before,)) = project_polygons(scene, library, SIZE, names)
    assert area.corners == [pytest.approx((100.25, 1000.0)), *before.corners[1:]]
    assert area.lines[0][0] == area.lines[0][-1] == area.corners[0]
    # B lies behind the camera: only A moves, and the polygon is still cut there.
    assert cut.corners[0] == pytest.approx((100.25, 1000.0))
    assert len(cut.corners) == 4 and cut.corners[3] == cut_before.corners[3]


# --- TicTacs --------------------------------------------------------------------------------


def tic_tac(models, *spheres, at=(0, 0, -50), manual=None):
    """The area of a TicTac of the first two spheres and the projection without them."""
    models("jet", [sample(0.0, ("NOSE", 0, 0, 0, 0), *spheres)])
    library, scene = KeypointLibrary(models.folder), scene_of(plane(at=at))
    names = [[sphere[0] for sphere in spheres[:2]]]
    (areas,), joined = project_tic_tacs(scene, library, SIZE, names, manual)
    return areas, project(scene, library, SIZE, manual=manual, joined=joined)


def circles(models):
    """Every sphere drawn on its own."""
    return outlines(project(scene_of(plane()), KeypointLibrary(models.folder), SIZE))


@pytest.mark.parametrize("radius", [1.0, 2.0])
def test_a_tic_tac_goes_around_both_spheres_and_replaces_them(models, radius):
    (area,), rest = tic_tac(models, ("F", -5, 0, 0, 1.0), ("B", 5, 1, 0, radius))
    front, back = circles(models)
    assert set(area.corners) < {*front, *back} and rest.spheres == []
    assert [label.name for label in rest.labels] == ["NOSE", "F", "B"]
    assert area.lines == [[*area.corners, area.corners[0]]]
    # Outer arcs only: the leftmost and rightmost points are there, the facing ones are not.
    assert min(front) in area.corners and max(back) in area.corners
    assert max(front) not in area.corners and min(back) not in area.corners
    # Everything lies on one side of every edge, so the long ones touch both circles.
    edges = list(zip(area.corners, [*area.corners[1:], area.corners[0]], strict=True))
    for (ax, ay), (bx, by) in edges:
        sides = [(bx - ax) * (y - ay) - (by - ay) * (x - ax) for x, y in (*front, *back)]
        assert min(sides) > -1e-6
    assert sum(math.dist(a, b) > 50 for a, b in edges) == 2


def test_a_sphere_inside_the_other_leaves_the_larger_one(models):
    (area,), rest = tic_tac(models, ("F", 0, 0, 0, 1.0), ("B", 0, 0, 0, 3.0))
    assert set(area.corners) == set(max(circles(models), key=lambda c: max(c)[0]))
    assert rest.spheres == []


def test_a_tic_tac_without_both_spheres_leaves_the_other_one_drawn(models):
    models("jet", [sample(0.0, ("F", 0, 0, 0, 1.0), ("NOSE", 0, 0, 0, 0))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    for names in (["F", "MISSING"], ["F", "NOSE"], ["F"], []):
        (areas,), joined = project_tic_tacs(scene, library, SIZE, [names])
        assert areas == [] and joined == frozenset()


def test_a_sphere_reaching_behind_the_camera_leaves_the_other_one_drawn(models):
    areas, rest = tic_tac(models, ("F", 0, 0, 0, 1.0), ("B", 3, 0, 50, 1.0))
    assert areas == [] and len(rest.spheres) == 1


def test_only_the_aircraft_with_the_tic_tac_loses_its_spheres(models):
    models("jet", [sample(0.0, ("F", -3, 0, 0, 1.0), ("B", 3, 0, 0, 1.0), ("C", 0, 3, 0, 1.0))])
    models("prop", [sample(0.0, ("F", 0, 0, 0, 1.0))])
    library = KeypointLibrary(models.folder)
    scene = scene_of(plane(), plane("unknown"), plane("prop", at=(9, 0, -50)))
    found, joined = project_tic_tacs(scene, library, SIZE, [["F", "B"], ["F", "C"]])
    assert [len(areas) for areas in found] == [1, 1]  # F is in both
    assert joined == {(0, "F"), (0, "B"), (0, "C")}
    assert len(project(scene, library, SIZE, joined=joined).spheres) == 1


def test_another_name_of_a_sphere_in_a_tic_tac_is_not_drawn_either(models):
    _areas, rest = tic_tac(
        models, ("F", 0, 0, 0, 1.0), ("B", 5, 0, 0, 1.0), ("ALIAS", 0, 0, 0, 1.0)
    )
    assert rest.spheres == []


def test_both_spheres_of_an_engine_move_by_as_much_as_its_point(models):
    engine = [("MOTOR_0", 0, 0, 0, 0), ("MOTORSPHERE_0", 0, 0, 0, 2.0)]
    models("jet", [sample(0.0, *engine, ("MOTORSPHERE_BACK_0", 4, 1, -3, 1.5))])
    library, scene = KeypointLibrary(models.folder), scene_of(plane())
    manual = {("aircraft-01", "MOTOR_0"): ManualPoint(SIZE[0] / 2 + 30, SIZE[1] / 2 - 10, False)}
    moved = [
        [(pytest.approx(x + 30), pytest.approx(y - 10)) for x, y in outline]
        for outline in outlines(project(scene, library, SIZE))
    ]
    pinned = {"MOTORSPHERE_BACK_0"}
    result = project(scene, library, SIZE, pinned=pinned, manual=manual)
    assert outlines(result) == moved and len(moved) == 2
    back = next(dot for dot in result.dots if dot.key is None)
    assert back.hidden is None  # the visibility of the point says nothing about the other end
    pair = [["MOTORSPHERE_0", "MOTORSPHERE_BACK_0"]]
    ((before,),), _joined = project_tic_tacs(scene, library, SIZE, pair)
    ((after,),), _joined = project_tic_tacs(scene, library, SIZE, pair, manual)
    assert (min(after.corners)[0], max(after.corners)[0]) == (
        pytest.approx(min(before.corners)[0] + 30),
        pytest.approx(max(before.corners)[0] + 30),
    )


def test_the_library_knows_the_spheres_and_the_names_of_every_model(models):
    models("jet 10", [sample(0.0, ("A", 0, 0, 0, 0), ("S", 0, 0, 0, 1.0))])
    models("jet 2", [sample(0.0, ("A", 0, 0, 0, 0))])
    broken = models.folder / "broken" / "keypoints-simple.json"
    broken.parent.mkdir()
    broken.write_text("no json", encoding="utf-8")
    library = KeypointLibrary(models.folder)
    assert library.spheres() == {"S"}
    assert list(library.names_by_model().items()) == [("jet 2", ["A"]), ("jet 10", ["A", "S"])]


# --- points added by the user ---------------------------------------------------------------


def bending_wing():
    """A plate across the camera axis; a bend of 10 lifts its right edge, at x = 2, by 4 m."""
    corners = [[-2, -1, 0], [2, -1, 0], [2, 1, 0], [-2, 1, 0]]
    return {
        "triangles": [[0, 1, 2], [0, 2, 3]],
        "vertices": corners,
        "moving": [1, 2],
        "samples": [
            {"bend_deg": 0, "vertices": [[2, -1, 0], [2, 1, 0]]},
            {"bend_deg": 10, "vertices": [[2, 3, 0], [2, 5, 0]]},
        ],
    }


@pytest.fixture
def wing(models):
    models("jet", [sample(bend, ("NOSE", 0, 0, 0, 0), ("BALL", 0, 0, 0, 1)) for bend in (0, 5, 10)])
    models.mesh("jet", bending_wing())
    return KeypointLibrary(models.folder)


def place_of(library, name, bend):
    (point,) = [p for p in library.points("jet", bend) if p.name == name]
    return point.x, point.y, point.z


def test_a_point_on_the_plane_moves_with_the_wing_and_one_in_space_stays(wing):
    wing.custom.add("jet", 2, 0, 0, 0, True)
    wing.custom.add("jet", 0, 0, 0, 1, True)
    wing.custom.add("jet", 2, 0, 0, 0, False)
    assert place_of(wing, "Custom 01", 0) == pytest.approx((2, 0, 0))
    assert place_of(wing, "Custom 01", 10) == pytest.approx((2, 4, 0))
    assert place_of(wing, "Custom 01", 5) == pytest.approx((2, 2, 0))
    assert place_of(wing, "Custom 02", 10) == pytest.approx((0, 2, 0))
    assert place_of(wing, "Custom 03", 10) == (2, 0, 0)
    wing.custom.change("jet", "Custom 01", x=-2.0)  # now at the root, which does not move
    assert place_of(wing, "Custom 01", 10) == pytest.approx((-2, 0, 0))


def test_without_a_surface_a_custom_point_stays_where_it_is(models):
    models("jet", [sample(0.0, ("NOSE", 0, 0, 0, 0))])
    library = KeypointLibrary(models.folder)
    library.custom.add("jet", 2, 0, 0, 0, True)
    assert place_of(library, "Custom 01", 10) == (2, 0, 0)
    assert library.models_with_surface() == []


def test_custom_names_come_last_and_know_their_model_and_kind(wing, models):
    models("prop", [sample(0.0, ("PROP", 0, 0, 0, 0))])
    wing.custom.add("jet", 0, 0, 0, 0, True)
    wing.custom.add("jet", 0, 0, 0, 1, True)
    assert wing.names() == ["NOSE", "BALL", "PROP", "Custom 01", "Custom 02"]
    assert wing.names_by_model()["jet"] == ["NOSE", "BALL", "Custom 01", "Custom 02"]
    assert wing.names_by_model()["prop"] == ["PROP"]
    assert wing.spheres() == {"BALL", "Custom 02"} and wing.models_with_surface() == ["jet"]


def test_custom_points_are_drawn_but_count_for_no_rectangle(wing):
    scene = scene_of(plane(at=(0, 0, -20)))
    before = project(scene, wing, SIZE)
    distances = aircraft_distances(scene, wing)
    wing.custom.add("jet", 1, 1, 0, 0, True)
    wing.custom.add("jet", 0, 500, 0, 0, False)  # beside the image
    wing.custom.add("jet", 0, 0, 90, 0, False)  # behind the camera
    wing.custom.add("jet", 1, 0, 0, 0.5, True)
    after = project(scene, wing, SIZE)
    assert after.boxes == before.boxes and after.boxes[0].complete and not after.boxes[0].behind
    assert aircraft_boxes(scene, wing, SIZE) == after.boxes
    assert aircraft_distances(scene, wing) == distances
    names = [label.name for label in after.labels]
    assert names == ["NOSE", "BALL", "Custom 01", "Custom 02", "Custom 04"]
    assert [dot.is_custom for dot in after.dots] == [False, True, True]
    assert after.spheres[:-1] == before.spheres and after.spheres[-1].is_custom
    assert [dot.key for dot in after.dots] == [("aircraft-01", "NOSE"), None, None]
    assert len(project(scene, wing, SIZE, skip={"Custom 01", "Custom 04"}).dots) == 2


def test_a_change_saved_under_the_name_of_a_custom_point_does_not_move_it(wing):
    wing.custom.add("jet", 1, 1, 0, 0, False)
    scene = scene_of(plane(at=(0, 0, -20)))
    manual = {("aircraft-01", "Custom 01"): ManualPoint(5, 5, False)}
    assert project(scene, wing, SIZE, manual=manual).dots == project(scene, wing, SIZE).dots


def test_polygons_and_tic_tacs_take_custom_points(wing):
    scene = scene_of(plane(at=(0, 0, -20)))
    shape = [["NOSE", "Custom 01", "Custom 02"]]
    assert project_polygons(scene, wing, SIZE, shape) == [[]]  # one point alone
    wing.custom.add("jet", 1, 0, 0, 0, True)
    wing.custom.add("jet", 1, 1, 0, 0, False)
    wing.custom.add("jet", 2, 0, 0, 1, False)
    ((area,),) = project_polygons(scene, wing, SIZE, shape)
    assert len(area.corners) == 3
    (areas,), joined = project_tic_tacs(scene, wing, SIZE, [["BALL", "Custom 03"]])
    assert len(areas) == 1 and joined == {(0, "BALL"), (0, "Custom 03")}


def test_the_surface_bends_as_the_points_on_it_do(wing):
    assert wing.bends("jet") == (0, 10)
    assert wing.surface("jet") is wing.surface("jet")
    assert wing.surface("jet").corners[0].tolist() == [[-2, -1, 0], [2, -1, 0], [2, 1, 0]]
    assert wing.surface("jet", 5).corners[0].tolist() == [[-2, -1, 0], [2, 1, 0], [2, 3, 0]]
    assert wing.surface("jet", 99).corners[0].tolist() == [[-2, -1, 0], [2, 3, 0], [2, 5, 0]]

    bent = wing.surface("jet", 10)
    anchor = bent.hit((1, 3.2, 9), (0, 0, -1))  # beside the wing that is not bent
    wing.custom.add("jet", *wing.surface("jet").at(anchor), 0, True)
    assert place_of(wing, "Custom 01", 10) == pytest.approx((1, 3.2, 0))
    assert place_of(wing, "Custom 01", 0) == pytest.approx((1, 0.2, 0))


def test_a_model_says_that_its_bend_is_the_tilt_of_a_rotor(models):
    for name, more in (("jet", {}), ("H225", {"bend_control": "Rotor_tilt_deg"})):
        models(name, [sample(0.0, ("NOSE", 0, 0, 0, 0))])
        models.mesh(name, {**bending_wing(), **more})
    library = KeypointLibrary(models.folder)
    assert not library.tilts_rotor("jet") and library.tilts_rotor("H225")
    assert library.bends("H225") == (0, 10)
    assert (library.surface("H225", 5).corners == library.surface("jet", 5).corners).all()


def test_the_tilted_blades_of_a_scene_hide_nothing_but_carry_their_points(models):
    """The whole wall before the point is blades."""
    models("H225", [sample(tilt / 4, ("P", 0, 0, -1, 0)) for tilt in range(17)])
    blades = {**bending_wall(), "bend_control": "Rotor_tilt_deg"}
    found = []
    for see_through in ([], list(range(len(blades["triangles"])))):
        models.mesh("H225", {**blades, "see_through": see_through})
        library = KeypointLibrary(models.folder)
        found.append(hidden(project(scene_of(plane("H225", bend=0.25)), library, SIZE)))
    assert found == [[True], [False]]
    x, y, z = blades["vertices"][0]
    library.custom.add("H225", x, y, z, 0, True)
    (_own, custom) = library.points("H225", 2.1)  # rounded to 2, and every degree lifts by 1 m
    assert (custom.x, custom.y, custom.z) == pytest.approx((x, y + 2, z))


def test_a_model_without_samples_does_not_bend(models):
    models("jet", [sample(0.0, ("NOSE", 0, 0, 0, 0))])
    models.mesh("jet", {**bending_wing(), "moving": [], "samples": []})
    library = KeypointLibrary(models.folder)
    assert library.bends("jet") == (0, 0)
    assert (library.surface("jet", 8).corners == library.surface("jet").corners).all()


def test_a_custom_sphere_at_the_place_of_another_is_one_of_its_own(wing):
    wing.custom.add("jet", 0, 0, 0, 1, False)
    result = project(scene_of(plane(at=(0, 0, -20))), wing, SIZE)
    assert [sphere.is_custom for sphere in result.spheres] == [False, True]


# --- the keypoints as data (export) ------------------------------------------------------


def by_name(aircraft):
    return {point.name: point for point in aircraft.points}


def test_the_points_as_data_are_where_they_are_drawn(models):
    points = [("A", 1, 2, 0, 0), ("B", 90, 0, 3, 0), ("S", 0, 0, 0, 2.0), ("T", 5, 0, 0, 1.0)]
    models("jet", [sample(0.0, *points)])
    models.mesh("jet", wall(1.0))
    library = KeypointLibrary(models.folder)
    library.custom.add("jet", 0, 1, 2, 0, on_plane=False)
    scene = scene_of(plane(), replace(plane(at=(3, 0, -80)), id="aircraft-02"))
    names = {"A", "B", "S", "T", "Custom 01"}

    drawn = project(scene, library, SIZE, pinned=names).dots
    first, second = image_points(scene, library, SIZE)
    assert (first.id, first.model_id, second.id) == ("aircraft-01", "jet", "aircraft-02")
    data = [*first.points, *second.points]
    assert [p.name for p in first.points] == ["A", "B", "S", "T", "Custom 01"]
    assert [(p.x, p.y, not p.visible) for p in data] == [(d.x, d.y, d.hidden) for d in drawn]
    assert by_name(first)["B"].x > SIZE[0]  # beside the image, and still there
    assert by_name(first)["A"].distance == pytest.approx(math.sqrt(1 + 4 + 2500))
    assert by_name(second)["S"].distance == pytest.approx(math.hypot(3, 80))


def test_the_centre_of_a_sphere_says_whether_it_is_visible(models):
    models("jet", [sample(0.0, ("IN", 0, 0, 0, 0.5), ("OUT", 5, 0, 0, 0.5))])
    models.mesh("jet", wall(1.0))
    (aircraft,) = image_points(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert {p.name: p.visible for p in aircraft.points} == {"IN": False, "OUT": True}


def test_the_radius_is_that_of_the_outline_in_the_middle_and_never_stretched(models):
    models("jet", [sample(0.0, ("MID", 0, 0, 0, 0.5), ("EDGE", 60, 0, 0, 0.5), ("P", 0, 0, 0, 0))])
    models.mesh("jet", wall(1.0))
    library = KeypointLibrary(models.folder)
    scene = scene_of(plane())
    points = by_name(image_points(scene, library, SIZE)[0])
    middle, edge = (outline for outline in outlines(project(scene, library, SIZE)))
    xs = [x for x, _y in middle]
    assert points["MID"].radius == pytest.approx((max(xs) - min(xs)) / 2, rel=1e-3)
    xs = [x for x, _y in edge]
    assert (max(xs) - min(xs)) / 2 > points["EDGE"].radius * 1.3
    assert points["EDGE"].radius == pytest.approx(points["MID"].radius)
    assert points["P"].radius is None


def test_a_larger_aircraft_has_larger_spheres_and_the_same_distances(models):
    models("jet", [sample(0.0, ("S", 0, 0, 0, 0.5))])
    models.mesh("jet", wall(1.0))
    library = KeypointLibrary(models.folder)
    large = replace(plane(), matrix=((2, 0, 0, 0), (0, 2, 0, 0), (0, 0, 2, -50), (0, 0, 0, 1)))
    (one,), (two,) = (image_points(scene_of(a), library, SIZE)[0].points for a in (plane(), large))
    assert two.radius == pytest.approx(2 * one.radius) and two.distance == one.distance == 50


def test_a_change_by_hand_moves_the_point_but_not_its_distance(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0), ("B", 0, 0, 0, 0))])
    models.mesh("jet", wall(1.0))
    manual = {
        ("aircraft-01", "A"): ManualPoint(12.5, 900.0, True),
        ("aircraft-01", "B"): ManualPoint(20.0, 30.0, None),
    }
    library = KeypointLibrary(models.folder)
    points = by_name(image_points(scene_of(plane()), library, SIZE, manual)[0])
    a, b = points["A"], points["B"]
    assert (a.x, a.y, a.visible, a.distance) == (12.5, 900.0, True, 50)
    assert (b.x, b.y, b.visible) == (20.0, 30.0, False)  # only moved: the surface decides


def test_points_behind_the_camera_are_left_out_of_the_data(models):
    models("jet", [sample(0.0, ("AHEAD", 0, 0, 0, 0), ("BEHIND", 0, 0, 80, 0))])
    models.mesh("jet", wall(1.0))
    (aircraft,) = image_points(scene_of(plane()), KeypointLibrary(models.folder), SIZE)
    assert [p.name for p in aircraft.points] == ["AHEAD"]


def test_the_data_need_a_surface(models):
    models("jet", [sample(0.0, ("A", 0, 0, 0, 0))])
    with pytest.raises(KeypointError, match="no mesh-simple.json for jet"):
        image_points(scene_of(plane()), KeypointLibrary(models.folder), SIZE)


def test_what_a_model_lacks(models):
    models("good", [sample(0.0, ("A", 0, 0, 0, 0))])
    models.mesh("good", wall(1.0))
    models("bare", [sample(0.0, ("A", 0, 0, 0, 0))])
    models("broken", [sample(0.0, ("A", 0, 0, 0, 0))])
    models.mesh("broken", {"triangles": 5})
    models.mesh("shell", wall(1.0))
    for model in ("good", "bare", "broken", "shell"):
        (models.folder / model / "keypoints-description.json").write_text("{}", encoding="utf-8")
    (models.folder / "photos").mkdir()
    library = KeypointLibrary(models.folder)
    assert library.model_ids() == ["bare", "broken", "good"]
    assert library.problem("good") == ""
    assert library.problem("bare") == "no mesh-simple.json for bare"
    assert library.problem("broken") == "broken: mesh-simple.json has an unexpected shape"
    assert library.problem("shell") == "no keypoints-simple.json for shell"
    assert library.problem("gone") == "no folder for gone"
    description = models.folder / "good" / "keypoints-description.json"
    description.write_text("{", encoding="utf-8")
    assert library.problem("good") == "good: keypoints-description.json is not valid JSON"
    description.unlink()
    assert library.problem("good") == "no keypoints-description.json for good"


def test_the_angles_give_the_matrix_back():
    def around(axis, angle):
        i, j = ((1, 2), (2, 0), (0, 1))[axis]
        m = [[float(r == c) for c in range(4)] for r in range(4)]
        m[i][i] = m[j][j] = math.cos(angle)
        m[i][j], m[j][i] = -math.sin(angle), math.sin(angle)
        return tuple(map(tuple, m))

    def matrix(x, y, z):
        return multiply(around(2, z), multiply(around(1, y), around(0, x)))

    for angles in ((0.3, -1.2, 3.0), (-2.5, 0.1, -0.7), (0.4, math.pi / 2, 0.2), (0, 0, 0)):
        got = matrix(*euler_xyz(matrix(*angles)))
        for row, expected in zip(got, matrix(*angles), strict=True):
            assert row == pytest.approx(expected, abs=2e-5)
    assert euler_xyz(matrix(0.3, -1.2, 3.0)) == (0.3, -1.2, 3.0)


def test_the_field_of_view_is_that_of_the_whole_image():
    def fov(x, y):
        return field_of_view(((x, 0, 0, 0), (0, y, 0, 0), (0, 0, -1, 0), (0, 0, -1, 0)))

    assert fov(1, 3**0.5) == (90.0, 60.0)
    assert fov(1.3673554865089186, 2.429562564763987) == (72.359, 44.744)  # FOV_deg 72.3589 there


def test_the_facts_of_a_scene_are_from_the_centre_of_the_airport(tmp_path):
    turned = [[0, -1, 0, 100.12345], [1, 0, 0, -20], [0, 0, 1, 700], [0, 0, 0, 1]]
    data = {
        "airport": "LKPR",
        "camera": {"location": [0, 0, 0], "position": turned, "projection_matrix": PROJECTION},
        "weather": {"visibility_km": 82.64610, "sampled_local_time": "2020-08-12T17:08+02:00"},
        "controls": {"Sun_elevation_deg": 30.30812, "Cloud_type": 2, "Camera_X_m": 5},
        "aircraft": [
            {"id": "a-1", "model_id": "jet", "position": IDENTITY, "operation": "flight"},
            {
                "id": "a-2",
                "model_id": "jet",
                "type": "Jet 2",
                "position": turned,
                "operation": "takeoff",
                "livery": {"id": "x", "name": "X Air", "rig_index": 3},
            },
        ],
        "ue_lkpr": {"generation": {"target_slot": 1}},
    }
    (tmp_path / "scene.json").write_text(json.dumps(data), encoding="utf-8")
    facts = scene_facts(data, read_scene(tmp_path), None)
    assert facts.airport == "LKPR"
    assert facts.camera_location == (100.123, -20.0, 700.0)
    assert facts.camera_rotation == (0.0, 0.0, 1.5708)
    assert facts.camera_fov == field_of_view(PROJECTION)
    assert facts.weather == {
        "visibility_km": 82.646,
        "sampled_local_time": "2020-08-12T17:08+02:00",
    }
    assert facts.controls == {
        "Sun_azimuth_deg": None,
        "Sun_elevation_deg": 30.308,
        "Cloud_type": 2,
        "Cloud_coverage_pct": None,
        "Cloud_base_m": None,
    }
    first, second = facts.aircraft
    assert (first.type, first.operation, first.livery, first.is_main) == (
        "jet",
        "flyby",
        None,
        False,
    )
    assert (second.type, second.operation, second.is_main) == ("Jet 2", "takeoff", True)
    assert second.livery == {"id": "x", "name": "X Air"}
    assert (first.distance, second.distance) == (707.407, 0.0)
    assert (second.location, second.rotation) == (facts.camera_location, facts.camera_rotation)


def test_the_models_of_an_animation_come_from_its_first_usable_scene(make_tree):
    def scene(*models):
        aircraft = [{"model_id": m, "position": IDENTITY} for m in models]
        camera = {"position": IDENTITY, "projection_matrix": PROJECTION}
        return json.dumps({"camera": camera, "aircraft": aircraft})

    root = make_tree(
        {
            "a/frame1/x.txt": "",
            "a/frame2/scene.json": "{",
            "a/frame3/scene.json": scene("jet", "glider", "jet"),
            "a/frame10/scene.json": scene("other"),
            "b/frame1/x.txt": "",
        }
    )
    assert animation_models(root / "a") == {"jet", "glider"}
    assert animation_models(root / "b") == animation_models(root / "gone") == frozenset()
