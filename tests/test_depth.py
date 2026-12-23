from __future__ import annotations

import math

import pytest
from PySide6.QtGui import QColor, QImage

from ai_mod_painter.core.depth import MAX_CM, distance_cm, distances_m, format_distance
from ai_mod_painter.core.image_cache import decode
from tests.conftest import make_image


def one_pixel(r, g, b, a):
    image = QImage(1, 1, QImage.Format.Format_ARGB32)
    image.setPixelColor(0, 0, QColor(r, g, b, a))
    return image


def test_rgb_holds_whole_centimetres_highest_byte_first():
    assert distance_cm(one_pixel(0x01, 0x00, 0x00, 0xFF), 0, 0) == 65536
    assert distance_cm(one_pixel(0x03, 0x52, 0x81, 0xFF), 0, 0) == 217729
    assert distance_cm(one_pixel(0xFF, 0xFF, 0xFF, 0xFF), 0, 0) == MAX_CM


def test_alpha_zero_is_infinity():
    assert distance_cm(one_pixel(0xFF, 0xFF, 0xFF, 0x00), 0, 0) is None


def test_format_distance():
    assert format_distance(65536) == "655.36 m"
    assert format_distance(217729) == "2177.29 m"
    assert format_distance(5) == "0.05 m"
    assert format_distance(MAX_CM) == "≥ 167772.15 m"
    assert format_distance(None) == "∞"


def test_a_png_decoded_by_the_image_cache_keeps_the_values(tmp_path):
    path = make_image(
        tmp_path / "render.z.png",
        size=(2, 1),
        color=(0x03, 0x52, 0x81, 0xFF),
        pixels={(1, 0): (0xFF, 0xFF, 0xFF, 0x00)},
    )
    image = decode(path)
    assert distance_cm(image, 0, 0) == 217729
    assert distance_cm(image, 1, 0) is None


def test_distances_of_the_whole_image_match_the_single_pixels(tmp_path):
    path = make_image(
        tmp_path / "render.z.png",
        size=(3, 2),
        color=(0x03, 0x52, 0x81, 0xFF),
        pixels={(1, 0): (0xFF, 0xFF, 0xFF, 0x00), (2, 1): (0xFF, 0xFF, 0xFF, 0xFF)},
    )
    image = decode(path)
    metres = distances_m(image)
    assert metres.shape == (2, 3)
    for y in range(2):
        for x in range(3):
            cm = distance_cm(image, x, y)
            assert metres[y, x] == (math.inf if cm is None else pytest.approx(cm / 100))
