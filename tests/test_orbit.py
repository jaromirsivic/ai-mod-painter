from __future__ import annotations

import numpy as np
import pytest

from ai_mod_painter.core.orbit import CLOSEST, FARTHEST, MAX_PITCH, Orbit

SIZE = (900, 600)
LOW, HIGH = (0, -20, 0), (40, 20, 10)
CORNERS = np.array([(x, y, z) for x in (0, 40) for y in (-20, 20) for z in (0, 10)], dtype=float)


@pytest.fixture
def orbit():
    return Orbit(LOW, HIGH)


def test_the_model_is_seen_whole_from_the_front_left_and_above(orbit):
    pixels = orbit.on_screen(CORNERS, SIZE)
    assert (pixels >= 0).all() and (pixels <= SIZE).all()
    x, y, z = orbit.eye
    assert x < 0 and y < 0 and z > 10  # the nose is at x = 0 and the left wing at negative y
    assert orbit.on_screen(np.array([(20, 0, 9)]), SIZE)[0][1] < 300  # z is up


@pytest.mark.parametrize("turned", [(0, 0), (130, -90), (-400, 1000)])
def test_the_ray_through_a_pixel_goes_through_what_is_drawn_there(orbit, turned):
    orbit.turn(*turned)
    orbit.zoom(2)
    orbit.move(30, -20, SIZE)
    for place in CORNERS:
        x, y = orbit.on_screen(place[None], SIZE)[0]
        eye, direction = orbit.ray(x, y, SIZE)
        away = place - eye
        assert np.cross(away, direction) == pytest.approx(0, abs=1e-6) and away @ direction > 0


def test_the_matrix_of_opengl_agrees_with_the_painted_points(orbit):
    orbit.turn(50, 30)
    clip = np.column_stack([CORNERS, np.ones(8)]) @ orbit.matrix(SIZE).T
    cube = clip[:, :3] / clip[:, 3:]
    assert (np.abs(cube[:, 2]) < 1).all()  # neither too near nor too far
    drawn = np.column_stack([(cube[:, 0] + 1) * SIZE[0] / 2, (1 - cube[:, 1]) * SIZE[1] / 2])
    assert drawn == pytest.approx(orbit.on_screen(CORNERS, SIZE))


def test_turning_and_zooming_have_limits_and_moving_follows_the_mouse(orbit):
    orbit.turn(0, 9999)
    assert orbit.pitch == MAX_PITCH
    orbit.zoom(999)
    assert orbit.distance == pytest.approx(CLOSEST * orbit.radius)
    orbit.zoom(-999)
    assert orbit.distance == pytest.approx(FARTHEST * orbit.radius)
    target = orbit.target[None]
    orbit.move(40, 25, SIZE)
    assert orbit.on_screen(target, SIZE)[0] == pytest.approx((340 + 150, 325))


def test_a_sphere_is_outlined_around_its_centre_unless_it_reaches_the_camera(orbit):
    outline = orbit.outline(orbit.target, 2.0, SIZE)
    reach = np.linalg.norm(outline - (450, 300), axis=1)
    assert reach == pytest.approx(reach[0]) and reach[0] > 5
    assert orbit.outline(orbit.eye, 1.0, SIZE) is None
    behind = orbit.eye - orbit.forward * 5
    assert orbit.outline(behind, 1.0, SIZE) is None and orbit.on_screen(behind[None], SIZE) is None
