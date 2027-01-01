from __future__ import annotations

import math

import numpy as np
import pytest
from PySide6.QtGui import QColor, QImage

from ai_mod_painter.core.depth import (
    MAX_CM,
    distance_cm,
    distances_m,
    enlarged,
    every,
    format_distance,
    is_reduced,
    reduced_size,
)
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


# --- reduced images ----------------------------------------------------------------------


def image_with(cm) -> QImage:
    """A depth image of these distances; ``inf`` is infinity."""
    cm = np.asarray(cm, float)
    rows = np.where(np.isinf(cm), 0xFFFFFF, 0xFF000000 + np.where(np.isinf(cm), 0, cm))
    rows = rows.astype(np.uint32)
    height, width = rows.shape
    return QImage(rows.tobytes(), width, height, width * 4, QImage.Format.Format_ARGB32).copy()


def whole_cm(samples, size) -> np.ndarray:
    image = enlarged(image_with(samples), size)
    rows = np.frombuffer(image.constBits(), np.uint32).reshape(size[1], size[0])
    return np.where(rows >> 24 == 0, np.inf, rows & 0xFFFFFF)


def plane(width, height):
    y, x = np.mgrid[:height, :width]
    return 5000.0 + 30 * x + 20 * y


def noise(width, height):
    """Smooth and rough parts, edges, the sky and the largest distance."""
    random = np.random.default_rng(5)
    cm = plane(width, height) + random.integers(0, 400, (height, width))
    cm[:, width // 2 :] *= 10
    cm[: height // 4] = np.inf
    cm[-height // 5 :, : width // 4] = MAX_CM
    return np.minimum(cm, MAX_CM)


def test_what_a_reduced_image_is():
    assert reduced_size((1672, 941), 4) == (418, 236) and reduced_size((5, 4), 1) == (5, 4)
    assert every(np.zeros((941, 1672, 4)), 4).shape == (236, 418, 4)
    assert is_reduced((418, 236), (1672, 941)) and is_reduced((836, 471), (1672, 941))
    for size in ((1672, 941), (1668, 940), (1672, 236), (2000, 1000)):
        assert not is_reduced(size, (1672, 941))


@pytest.mark.parametrize(
    ("size", "stride"),
    [*(((w, h), n) for w, h in ((64, 50), (61, 53)) for n in (2, 3, 4, 7)), ((270, 259), 16)],
)
def test_a_pixel_with_a_sample_keeps_it_and_the_others_lie_between(size, stride):
    whole = noise(*size)
    samples = every(whole, stride)
    found = whole_cm(samples, size)
    assert found.shape == whole.shape
    assert np.array_equal(every(found, stride), samples)
    near = np.pad(samples, ((0, 1), (0, 1)), mode="edge")
    for y, x in np.ndindex(found.shape):
        around = near[y // stride : y // stride + 2, x // stride : x // stride + 2]
        assert around.min() <= found[y, x] <= around.max()


def test_a_plane_comes_back_exactly_but_at_the_border():
    found = whole_cm(every(plane(64, 48), 4), (64, 48))
    assert np.array_equal(found[4:41, 4:57], plane(64, 48)[4:41, 4:57])
    assert np.array_equal(found[:, 61:], np.repeat(found[:, 60:61], 3, axis=1))  # repeated


def test_the_curve_is_bicubic():
    # Between 10 000 and 11 000 of 10 000, 10 000, 11 000, 12 000: a straight mean is 10 500.
    samples = np.tile([10000.0, 10000, 11000, 12000], (4, 1))
    assert whole_cm(samples, (16, 16))[6, 4:9].tolist() == [10000, 10180, 10438, 10727, 11000]


def test_at_an_edge_and_beside_infinity_the_nearest_sample_counts():
    for far in (40000, MAX_CM, math.inf):
        samples = np.full((4, 8), 5000.0)
        samples[:, 4:] = far
        row = whole_cm(samples, (32, 16))[5]
        if far == 40000:
            assert set(row) == {5000, far}
        assert (row[:14] == 5000).all() and (row[14:] == far).all()


@pytest.mark.parametrize("height", [235, 236])  # 941 / 4 rounded down or up
def test_a_sample_is_every_fourth_pixel_however_the_size_was_rounded(height):
    samples = np.tile(np.arange(height, dtype=float)[:, None] * 40 + 10000, (1, 418))
    found = whole_cm(samples, (1672, 941))
    assert np.array_equal(found[::4, 800][:height], samples[:, 200])
    assert (found[940] == samples[-1, 0]).all()


@pytest.mark.parametrize("shape", [(1, 1), (1, 3), (2, 2), (3, 1)])
def test_an_image_with_few_samples(shape):
    samples = np.full(shape, 700.0)
    assert (whole_cm(samples, (shape[1] * 4, shape[0] * 4)) == 700).all()


@pytest.mark.parametrize("stride", [2, 4, 5])
def test_one_pixel_and_the_drawn_image_say_the_same_as_the_whole(stride):
    size = (43, 30)
    image = image_with(every(noise(*size), stride))
    metres = distances_m(image, size)
    drawn = enlarged(image, size)
    assert (drawn.width(), drawn.height()) == size
    assert np.array_equal(distances_m(drawn), metres)
    for y, x in np.ndindex(metres.shape):
        cm = distance_cm(image, x, y, size)
        assert metres[y, x] == (math.inf if cm is None else np.float32(cm / 100))


def test_an_image_that_lacks_only_a_few_rows_is_scaled():
    image = image_with(plane(8, 7))
    assert distance_cm(image, 7, 7, (8, 8)) == distance_cm(image, 7, 6)
    assert distances_m(image, (8, 8)).shape == (7, 8)
