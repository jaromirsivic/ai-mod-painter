from __future__ import annotations

import math

import numpy as np
import pytest
from PySide6.QtGui import QColor, QImage

from ai_mod_painter.core.compositor import WORK_FORMAT
from ai_mod_painter.core.focus import (
    DEFAULT_FOCUS_STEP,
    DEFAULT_SPREAD_STEP,
    INFINITY_STEP,
    MAX_RADIUS,
    SPREAD_STEPS,
    focus_distance,
    format_metres,
    format_range,
    refocus,
    sharp_range,
    spread_factor,
)

WIDTH, HEIGHT = 1000, 80  # the largest radius is 8.4 px


def stripes(alpha=None) -> QImage:
    """Black and white columns, 4 px each: any blur turns them gray."""
    column = np.where(np.arange(WIDTH) // 4 % 2 == 0, 0, 255).astype(np.uint8)
    bgra = np.empty((HEIGHT, WIDTH, 4), np.uint8)
    bgra[..., :3] = column[None, :, None]
    bgra[..., 3] = 255 if alpha is None else alpha
    return to_image(bgra)


def to_image(bgra: np.ndarray) -> QImage:
    image = QImage(bgra.data, WIDTH, HEIGHT, WIDTH * 4, QImage.Format.Format_ARGB32)
    return image.convertToFormat(WORK_FORMAT)


def pixels(image: QImage) -> np.ndarray:
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    rows = np.frombuffer(image.constBits(), np.uint8)
    return rows.reshape(image.height(), image.width(), 4).astype(int)


def contrast(image: QImage, left: int, right: int) -> float:
    return float(pixels(image)[30:50, left:right, 0].std())


def depths(*parts: tuple[int, float]) -> np.ndarray:
    """Columns of distances: (width, metres), left to right."""
    row = np.concatenate([np.full(width, metres, np.float32) for width, metres in parts])
    assert row.size == WIDTH
    return np.repeat(row[None, :], HEIGHT, axis=0)


# --- slider positions --------------------------------------------------------------------


def test_the_focus_slider_goes_from_1_m_to_infinity_logarithmically():
    assert focus_distance(0) == 1
    assert focus_distance(DEFAULT_FOCUS_STEP) == pytest.approx(100)
    assert focus_distance(INFINITY_STEP - 1) == pytest.approx(10_000)
    assert focus_distance(INFINITY_STEP) == math.inf
    steps = [focus_distance(i + 1) / focus_distance(i) for i in range(INFINITY_STEP - 1)]
    assert steps == pytest.approx([steps[0]] * len(steps))


def test_the_spread_slider():
    assert spread_factor(0) == pytest.approx(1.05)
    assert spread_factor(DEFAULT_SPREAD_STEP) == pytest.approx(1.25, abs=0.005)
    assert spread_factor(SPREAD_STEPS) == pytest.approx(20)
    values = [spread_factor(i) for i in range(SPREAD_STEPS + 1)]
    assert values == sorted(values)


def test_the_sharp_range_grows_with_the_distance():
    assert sharp_range(100, 1.25) == pytest.approx((80, 125))
    assert sharp_range(1000, 1.25) == pytest.approx((800, 1250))
    assert sharp_range(math.inf, 2) == (5000, math.inf)


def test_formats():
    assert format_metres(3.21) == "3.2 m"
    assert format_metres(133) == "133 m"
    assert format_metres(9.97) == "10 m"
    assert format_metres(999.7) == "1.0 km"
    assert format_metres(2500) == "2.5 km"
    assert format_metres(math.inf) == "∞"
    assert format_range(106.4, 166.2) == "106 – 166 m"
    assert format_range(800, 1250) == "800 m – 1.2 km"
    assert format_range(8000, math.inf) == "8.0 km – ∞"


# --- blur --------------------------------------------------------------------------------


@pytest.mark.parametrize("preview", [False, True])
def test_everything_in_the_sharp_range_stays_exactly_the_same(preview):
    image = stripes()
    out = refocus(image, depths((500, 81), (500, 124)), 100, 1.25, preview)
    assert out == image
    assert out.format() == WORK_FORMAT


@pytest.mark.parametrize("preview", [False, True])
def test_the_blur_grows_with_the_distance_from_the_sharp_range(preview):
    image = stripes()
    # 100 m sharp, then farther and farther; the same towards the camera.
    behind = refocus(image, depths((400, 100), (200, 150), (200, 250), (200, 5000)), 100, 1.25)
    parts = [contrast(behind, x, x + 100) for x in (100, 450, 650, 850)]
    assert parts == sorted(parts, reverse=True) and len(set(parts)) == 4
    front = refocus(image, depths((400, 100), (200, 70), (200, 60), (200, 10)), 100, 1.25, preview)
    parts = [contrast(front, x, x + 100) for x in (100, 450, 650, 850)]
    assert parts == sorted(parts, reverse=True) and len(set(parts)) == 4


def test_the_sky_is_blurred_unless_the_focus_is_at_infinity():
    image = stripes()
    sky = depths((500, 100), (500, math.inf))
    near = refocus(image, sky, 100, 1.25)
    assert contrast(near, 600, 900) < 10
    assert contrast(near, 100, 400) == contrast(image, 100, 400)
    far = refocus(image, sky, math.inf, 1.25)
    assert contrast(far, 600, 900) == contrast(image, 600, 900)
    assert contrast(far, 100, 400) < 10


def test_a_sharp_object_does_not_bleed_into_the_blurred_background():
    bgra = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    bgra[..., 3] = 255
    bgra[:, :500, 2] = 255  # a red object at 100 m, black far behind it
    out = pixels(refocus(to_image(bgra), depths((500, 100), (500, 5000)), 100, 1.25))
    assert (out[:, :500, 2] == 255).all()
    assert out[:, 500:, 2].max() <= 2


def test_a_blurred_foreground_spreads_over_the_sharp_part():
    bgra = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    bgra[..., 3] = 255
    bgra[:, :500, 2] = 255  # a red object at 5 m in front of the sharp black at 100 m
    out = pixels(refocus(to_image(bgra), depths((500, 5), (500, 100)), 100, 1.25))
    assert out[40, 501, 2] > 50
    reach = 4 * math.ceil(WIDTH * MAX_RADIUS)
    assert (out[:, 500 + reach :, 2] == 0).all()


def test_the_blur_keeps_one_plain_color():
    image = QImage(WIDTH, HEIGHT, WORK_FORMAT)
    image.fill(QColor(200, 100, 50))
    out = pixels(refocus(image, depths((300, 5), (300, 100), (400, 5000)), 100, 1.25))
    assert np.abs(out - np.array([50, 100, 200, 255])).max() <= 1


def test_transparent_pixels_stay_transparent_and_lend_no_color():
    bgra = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    bgra[:, :500] = (0, 0, 255, 255)  # opaque red, the rest transparent
    out = pixels(refocus(to_image(bgra), depths((1000, 5000)), 100, 1.25))
    assert (out[:, :480] == (0, 0, 255, 255)).all()
    assert (out[:, 520:, 3] == 0).all()
    edge = out[40, 495:505]
    assert 0 < edge[5, 3] < 255
    assert edge[edge[:, 3] > 20][:, 2].min() >= 250  # still red, not darkened


def test_distances_of_another_size_are_matched_without_mixing_them():
    image = stripes()
    small = depths((500, 100), (500, 5000))[::2, ::2]
    out = refocus(image, small, 100, 1.25)
    assert (pixels(out)[:, :500] == pixels(image)[:, :500]).all()
    assert contrast(out, 600, 900) < 10


def test_a_tiny_image():
    image = QImage(1, 1, WORK_FORMAT)
    image.fill(QColor(10, 20, 30))
    for preview in (False, True):
        out = refocus(image, np.full((1, 1), 5000, np.float32), 1, 1.05, preview)
        assert (out.width(), out.height()) == (1, 1)
