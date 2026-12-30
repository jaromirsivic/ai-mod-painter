from __future__ import annotations

import pytest

from ai_mod_painter.core.keypoints import Box
from ai_mod_painter.core.status import (
    LONGEST_PIXEL,
    following,
    format_boxes,
    format_fov,
    format_pixel,
    format_pixel_distance,
    format_zoom,
)


@pytest.mark.parametrize(
    ("zoom", "text"),
    [(1, "100 %"), (0.594, "59 %"), (0.125, "13 %"), (0.0625, "6.3 %"), (1 / 64, "1.6 %")],
)
def test_the_zoom(zoom, text):
    assert format_zoom(zoom) == f"zoom {text}"


def test_a_pixel_and_its_distance():
    assert format_pixel(836, 0, (110, 143, 180, 5)) == "X: 836, Y: 0 | #6E8FB405"
    assert format_pixel_distance(217729) == "distance 2177.29 m from camera"
    assert format_pixel_distance(None) == "distance ∞ from camera"
    assert format_pixel_distance(0xFFFFFF) == "distance ≥ 167772.15 m from camera"


def test_every_value_after_the_first_begins_with_a_separator():
    assert following("") == ""
    pixel = format_pixel(1671, 1000, (0xDD,) * 4)
    text = following(pixel) + following(format_pixel_distance(1234567))
    assert text == " | X: 1671, Y: 1000 | #DDDDDDDD | distance 12345.67 m from camera"
    assert len(text) == len(LONGEST_PIXEL)


@pytest.mark.parametrize(
    ("fov", "diagonal"),
    # Those of the renders.
    [
        ((67.548, 41.252), 75),
        ((70.43, 43.33), 78),
        ((72.359, 44.744), 80),
        ((77.23, 48.41), 85),
        ((112.957, 80.703), 120),
    ],
)
def test_the_field_of_view_is_the_diagonal_one(fov, diagonal):
    assert format_fov(fov) == f"FOV {diagonal}°"


def test_the_sizes_of_several_rectangles_name_the_aircraft():
    boxes = [
        Box(-50, 0, -10.4, 9.6, False, "Beside"),
        Box(-10, 0, 300.4, 95, False, "Boeing 747-400"),
        *(Box(0, 0, 20 + i, 10, True, f"Jet {i}") for i in range(3)),
    ]
    size = (400, 200)
    assert format_boxes([], size) == ""
    assert format_boxes(boxes[:1], size) == "rectangle 40 x 10 px"
    two = "rectangles: Boeing 747-400 310 x 95, Beside 40 x 10 px"
    assert format_boxes(boxes[:2], size) == two
    five = "rectangles: Boeing 747-400 310 x 95, Jet 0 20 x 10, Jet 1 21 x 10 px  +2"
    assert format_boxes(boxes, size) == five
