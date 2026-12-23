from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage

from ai_mod_painter.core.aircraft_mask import PALETTE, MaskPart, draw_mask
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


def at(metres):
    cm = round(metres * 100)
    return (cm >> 16, cm >> 8 & 255, cm & 255, 255)


def box(columns, metres, color, rows=range(1, 5)):
    """An aircraft: a gray box at one distance."""
    return MaskPart(
        picture(SIZE, (columns, rows, (90, 90, 90, 255))),
        picture(SIZE, (columns, rows, at(metres))),
        color,
    )


def scene(*areas):
    return picture(SIZE, *((columns, range(6), at(metres)) for columns, metres in areas))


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
    near, far = box(range(2, 6), 50, 0), box(range(4, 9), 200, 1)
    mask, gone = draw_mask([near, far], None, SIZE)
    assert color(mask, 3) == color(mask, 5) == filled(0)
    assert color(mask, 7) == filled(1)
    assert color(mask, 0) == color(mask, 11) == color(mask, 3, 0) == CLEAR
    assert gone == [False, False]


def test_the_alpha_of_the_aircraft_is_kept():
    image = picture(SIZE, ([3], [2], (10, 200, 30, 128)), ([4], [2], (10, 200, 30, 255)))
    mask, _ = draw_mask([MaskPart(image, None, 2)], None, SIZE)
    assert color(mask, 3) == filled(2, 128)
    assert color(mask, 4) == filled(2)


def test_the_part_behind_something_is_left_out():
    part = box(range(2, 8), 100, 0)
    mask, gone = draw_mask([part], scene((range(0, 5), 20), (range(5, 12), 100)), SIZE)
    assert [color(mask, x) for x in range(2, 8)] == [CLEAR] * 3 + [filled(0)] * 3
    assert gone == [False]
    assert part.image.pixelColor(2, 2).alpha() == 255  # the image itself stays as it is


def test_an_aircraft_behind_something_as_a_whole_is_reported():
    parts = [box(range(0, 3), 30, 0), box(range(6, 9), 100, 1)]
    mask, gone = draw_mask(parts, scene((range(0, 5), 30), (range(5, 12), 40)), SIZE)
    assert color(mask, 1) == filled(0) and color(mask, 7) == CLEAR
    assert gone == [False, True]


def test_something_behind_the_aircraft_or_under_a_metre_before_it_hides_nothing():
    for metres in (500, 100, 99.5):
        mask, _ = draw_mask([box(range(2, 8), 100, 0)], scene((range(12), metres)), SIZE)
        assert color(mask, 4) == filled(0)
    mask, _ = draw_mask([box(range(2, 8), 100, 0)], picture(), SIZE)  # the sky
    assert color(mask, 4) == filled(0)


def test_outline_pixels_without_a_distance_follow_their_neighbour():
    rows = range(1, 5)
    image = picture(
        SIZE,
        ([1], rows, (90, 90, 90, 100)),
        (range(2, 8), rows, (90, 90, 90, 255)),
        ([8], rows, (90, 90, 90, 100)),
    )
    part = MaskPart(image, picture(SIZE, (range(2, 8), rows, at(100))), 0)
    mask, _ = draw_mask([part], scene((range(0, 5), 20), (range(5, 12), 300)), SIZE)
    assert color(mask, 1) == CLEAR
    assert color(mask, 8) == filled(0, 100)


def test_without_one_of_the_depth_images_the_aircraft_stays_whole():
    part = box(range(2, 8), 100, 0)
    wall = scene((range(12), 5))
    without = MaskPart(part.image, None, 0)
    empty = MaskPart(part.image, picture(), 0)
    for parts, depth in (([part], None), ([without], wall), ([empty], wall)):
        mask, gone = draw_mask(parts, depth, SIZE)
        assert color(mask, 4) == filled(0) and gone == [False]


def test_images_of_another_size_are_stretched_and_distances_not_mixed():
    double = QSize(24, 12)
    part = box(range(2, 8), 100, 0)
    mask, _ = draw_mask([part], scene((range(0, 5), 20), (range(5, 12), 100)), double)
    assert mask.size() == double
    assert color(mask, 8, 5) == CLEAR
    assert color(mask, 12, 5) == filled(0)


def test_colors_start_again_after_the_palette_and_no_aircraft_is_an_empty_mask():
    mask, _ = draw_mask([box(range(2, 8), 100, 26)], None, SIZE)
    assert color(mask, 4) == filled(1)
    mask, gone = draw_mask([], None, SIZE)
    assert mask.size() == SIZE and color(mask, 4) == CLEAR and gone == []
    mask, gone = draw_mask([MaskPart(picture(), None, 0)], None, SIZE)
    assert color(mask, 4) == CLEAR and gone == [False]
