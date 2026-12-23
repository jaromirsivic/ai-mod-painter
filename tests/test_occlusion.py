from __future__ import annotations

import random

import pytest

from ai_mod_painter.core.occlusion import Occluder

EYE = (0.0, 0.0, 10.0)


def wall(z):
    return Occluder([(-1, -1, z), (1, -1, z), (1, 1, z), (-1, 1, z)], [(0, 1, 2), (0, 2, 3)])


@pytest.mark.parametrize(
    ("point", "hidden"),
    [
        ((0.1, 0.2, 1), False),  # before the wall
        ((0.1, 0.2, -5), True),
        ((0.1, 0.2, -0.2), False),  # under the surface, within the tolerance
        ((0.1, 0.2, -0.4), True),
        ((5, 0, -5), False),  # the line passes beside the wall
        ((0.1, 0.2, 15), False),  # the wall is behind the eye
    ],
)
def test_a_wall_hides_what_is_behind_it(point, hidden):
    assert wall(0).hides(EYE, point, 0.3) is hidden


def test_both_sides_of_a_triangle_hide():
    assert wall(0).hides((0, 0, -10), (0.1, 0.2, 5), 0.3)
    assert wall(0).hides(EYE, (0.1, 0.2, -5), 0.3)


def test_an_eye_closer_than_the_tolerance_sees_the_point():
    assert not wall(0).hides((0, 0, 0.1), (0, 0, -0.1), 0.3)
    assert not wall(0).hides(EYE, EYE, 0.3)


def test_a_line_along_an_axis_works_beside_and_through_the_wall():
    assert wall(0).hides((0.5, 0.25, 10), (0.5, 0.25, -5), 0.3)
    assert not wall(0).hides((1.5, 0.25, 10), (1.5, 0.25, -5), 0.3)


def test_triangles_without_an_area_and_an_empty_surface_hide_nothing():
    assert not Occluder([(0, 0, 0), (1, 0, 0), (2, 0, 0)], [(0, 1, 2), (0, 0, 0)]).hides(
        (0.5, 0, 5), (0.5, 0, -5), 0.3
    )
    assert not Occluder([], []).hides(EYE, (0, 0, 0), 0.3)


def test_the_tree_answers_like_testing_every_triangle():
    rng = random.Random(4)
    vertices, triangles = [], []
    for i in range(400):
        centre = [rng.uniform(-10, 10) for _ in range(3)]
        vertices += [[c + rng.uniform(-1.5, 1.5) for c in centre] for _ in range(3)]
        triangles.append((3 * i, 3 * i + 1, 3 * i + 2))
    whole = Occluder(vertices, triangles)
    single = [Occluder(vertices, [triangle]) for triangle in triangles]
    answers = []
    for _ in range(150):
        eye = [rng.uniform(-15, 15) for _ in range(3)]
        point = [rng.uniform(-10, 10) for _ in range(3)]
        expected = any(one.hides(eye, point, 0.3) for one in single)
        assert whole.hides(eye, point, 0.3) is expected
        answers.append(expected)
    assert 20 < sum(answers) < 130
