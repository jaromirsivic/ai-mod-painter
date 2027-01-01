from __future__ import annotations

import pytest

from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.library import scan_animation
from ai_mod_painter.core.prompt_queue import PromptScene, SeenAircraft
from ai_mod_painter.core.prompt_scene import prompt_scene
from tests.scenes import flight_scene, write_jet

SIZE = (400, 200)


def jet(left, top, right, bottom):
    """The image of an aircraft alone, seen in a rectangle."""
    pixels = {(x, y): (9, 9, 9, 255) for x in range(left, right) for y in range(top, bottom)}
    return {"size": SIZE, "color": (0, 0, 0, 0), "pixels": pixels}


@pytest.fixture
def scene_of(make_tree, tmp_path):
    library = KeypointLibrary(write_jet(tmp_path / "models"))

    def make(scene, **images):
        spec = {f"a/f/{name.replace('_', '-')}.png": image for name, image in images.items()}
        root = make_tree({"a/f/render.png": {"size": SIZE}, "a/f/scene.json": scene, **spec})
        return prompt_scene(scan_animation(root / "a").frames[0], library)

    return make


def test_what_is_seen_of_each_aircraft_nearest_first(scene_of):
    aircraft = (("Far", 0, 50), ("Near", 0, 10), ("Away", 99, 20), ("Covered", 0, 90))
    found, missing = scene_of(
        flight_scene(*aircraft, heights=[120.5, 300.0, 0.0, 7.0, 8.0]),
        aircraft_0=jet(20, 10, 60, 30),
        aircraft_1=jet(40, 0, 80, 40),  # covers the right half of the far one
        aircraft_2=jet(0, 0, 0, 0),
        aircraft_3=jet(50, 10, 60, 20),
    )
    near = SeenAircraft("Near", (40, 0, 80, 40), 0.0)
    far = SeenAircraft("Far", (20, 10, 40, 30), 300.0)
    assert found == PromptScene(120.5, SIZE, (near, far))
    assert missing == ""


def test_one_height_that_is_not_known_is_no_problem(scene_of):
    scene = flight_scene(("Jet", 0, 10), heights=[None, 5.0])
    found, missing = scene_of(scene, aircraft_0=jet(1, 2, 3, 4))
    assert found == PromptScene(None, SIZE, (SeenAircraft("Jet", (1, 2, 3, 4), 5.0),))
    assert missing == ""


def test_what_is_missing_is_named_and_the_rest_stays(scene_of):
    found, missing = scene_of(flight_scene(("Jet", 0, 10)), aircraft_0=jet(1, 2, 3, 4))
    assert [a.rectangle for a in found.aircraft] == [(1, 2, 3, 4)]
    assert missing == "no heights above the terrain in scene.json"


def test_without_the_images_of_the_aircraft_there_is_only_the_camera(scene_of):
    found, missing = scene_of(flight_scene(("Jet", 0, 10), heights=[120.5, 5.0]))
    assert found == PromptScene(120.5, SIZE)
    assert missing.startswith("no rectangles of the aircraft (")


def test_a_scene_without_aircraft_lacks_nothing(scene_of):
    assert scene_of(flight_scene(main=None, heights=[9.0])) == (PromptScene(9.0, SIZE), "")


def test_a_scene_that_cannot_be_used_is_named(scene_of):
    assert scene_of("{}") == (PromptScene(), "scene.json lacks the camera or aircraft data")
