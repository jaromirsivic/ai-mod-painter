from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage

from ai_mod_painter.core.aircraft_mask import PALETTE, MaskPart, draw_mask, visible_rectangles
from ai_mod_painter.core.compositor import straight_color

SIZE = QSize(12, 6)
CLEAR = (0, 0, 0, 0)


def picture(size=SIZE, *areas):
    """A transparent image with filled areas ``(columns, rows, (r, g, b, a))``."""
    image = QImage(size, QImage.Format.Format_ARGB32)
    image.fill(QColor(*CLEAR))
    for columns, rows, rgba in areas:
        for x in columns:
            for y in rows:
                image.setPixelColor(x, y, QColor(*rgba))
    return image


def box(columns, color, rows=range(1, 5)):
    """An aircraft: a gray box."""
    return MaskPart(picture(SIZE, (columns, rows, (90, 90, 90, 255))), color)


def color(image, x, y=2):
    return straight_color(image, x, y).getRgb()


def filled(number, alpha=255):
    return (*QColor(PALETTE[number]).getRgb()[:3], alpha)


def test_the_palette_has_25_colors_far_apart():
    assert len(set(PALETTE)) == 25
    rgb = np.array([[QColor(c).getRgbF()[:3] for c in PALETTE]], np.float32)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[0]
    apart = np.linalg.norm(lab[:, None] - lab[None], axis=2) + np.eye(25) * 1000
    assert apart.min() > 30
    assert apart[:5, :5].min() > 80


def test_the_nearest_aircraft_covers_the_one_behind_it():
    near, far = box(range(2, 6), 0), box(range(4, 9), 1)
    mask = draw_mask([near, far], SIZE)
    assert color(mask, 3) == color(mask, 5) == filled(0)
    assert color(mask, 7) == filled(1)
    assert color(mask, 0) == color(mask, 11) == color(mask, 3, 0) == CLEAR


def test_the_alpha_of_the_aircraft_is_kept():
    image = picture(SIZE, ([3], [2], (10, 200, 30, 128)), ([4], [2], (10, 200, 30, 255)))
    mask = draw_mask([MaskPart(image, 2)], SIZE)
    assert color(mask, 3) == filled(2, 128)
    assert color(mask, 4) == filled(2)
    assert image.pixelColor(4, 2).getRgb() == (10, 200, 30, 255)  # it stays as it is


def test_images_of_another_size_are_stretched():
    double = QSize(24, 12)
    mask = draw_mask([box(range(2, 8), 0)], double)
    assert mask.size() == double
    assert color(mask, 1, 5) == color(mask, 18, 5) == CLEAR
    assert color(mask, 8, 5) == color(mask, 12, 5) == filled(0)


def test_colors_start_again_after_the_palette_and_no_aircraft_is_an_empty_mask():
    assert color(draw_mask([box(range(2, 8), 26)], SIZE), 4) == filled(1)
    mask = draw_mask([], SIZE)
    assert mask.size() == SIZE and color(mask, 4) == CLEAR
    assert color(draw_mask([MaskPart(picture(), 0)], SIZE), 4) == CLEAR


def test_the_rectangles_are_around_what_is_seen_of_each_aircraft():
    near, far = box(range(2, 6), 0), box(range(4, 9), 1)
    behind = box(range(3, 5), 2, rows=range(2, 3))
    faint = MaskPart(picture(SIZE, ([11], [0], (9, 9, 9, 100))), 3)
    parts = [near, far, behind, faint]
    assert visible_rectangles(parts, SIZE) == {0: (2, 1, 6, 5), 1: (6, 1, 9, 5)}
    assert visible_rectangles([near], QSize(24, 12)) == {0: (4, 2, 12, 10)}
    more = MaskPart(picture(SIZE, ([10], [5], (9, 9, 9, 255))), 0)
    assert visible_rectangles([near, more], SIZE) == {0: (2, 1, 11, 6)}  # two of one aircraft
    assert visible_rectangles([], SIZE) == {}
