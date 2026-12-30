from __future__ import annotations

import cv2
import numpy as np
import pytest

from ai_mod_painter.core import jxl
from ai_mod_painter.core.comparison import CELL, MARK, ComparisonError, compare
from ai_mod_painter.core.keypoints import Box

WIDTH, HEIGHT = 300, 200
BOX = Box(100, 80, 180, 120, True)


def write(path, image):
    cv2.imencode(".png", image)[1].tofile(path)
    return path


def scene(dx=0, dy=0, extra=False):
    """A white cross on gray, 80 x 40 pixels at (100, 80) without a shift."""
    image = np.full((HEIGHT, WIDTH, 3), 90, np.uint8)
    cv2.rectangle(image, (100 + dx, 95 + dy), (179 + dx, 104 + dy), (255,) * 3, -1)
    cv2.rectangle(image, (130 + dx, 80 + dy), (145 + dx, 119 + dy), (255,) * 3, -1)
    if extra:
        cv2.rectangle(image, (180, 95), (190, 104), (255,) * 3, -1)
    return image


@pytest.fixture
def images(tmp_path):
    """The render and the cut out aircraft; the name of the folder is not plain ASCII."""
    folder = tmp_path / "snímek"
    folder.mkdir()
    render = scene()
    alpha = np.where(render[:, :, :1] == 255, 255, 0).astype(np.uint8)
    cutout = np.concatenate([render, alpha], axis=2)
    return folder, write(folder / "render.png", render), write(folder / "cutout.png", cutout)


@pytest.mark.parametrize(
    ("dx", "dy", "shift"), [(0, 0, 0.0), (4, 0, 5.0), (0, -4, 5.0), (3, 4, 6.2)]
)
def test_the_shift_is_measured_in_percent_of_the_aircraft(images, dx, dy, shift):
    folder, render, cutout = images
    found = compare(render, write(folder / "photo.png", scene(dx, dy)), cutout, BOX)
    assert (found.seen, found.shift) == (80, shift)


def test_other_light_is_no_shift(images):
    folder, render, cutout = images
    dark = (scene() * 0.4 + 30).astype(np.uint8)
    assert compare(render, write(folder / "photo.png", dark), cutout, BOX).shift == 0


def test_a_photo_of_another_size_is_stretched(images):
    folder, render, cutout = images
    photo = write(folder / "photo.png", cv2.resize(scene(), (WIDTH - 1, HEIGHT)))
    found = compare(render, photo, cutout, BOX)
    assert found.shift < 2 and found.picture.shape[1] > 2 * CELL


def test_the_picture_shows_what_was_made_up_and_the_outline(images):
    folder, render, cutout = images
    photo = write(folder / "photo.png", scene(extra=True))
    picture = compare(render, photo, cutout, BOX).picture
    half = picture.shape[1] // 2
    bright = (picture == 255).all(axis=2)
    top = slice(30, picture.shape[0] // 2 - 20)
    assert bright[top, half:].sum() > 1.05 * bright[top, :half].sum()
    marked = (picture == MARK).all(axis=2)
    assert not marked[top].any()
    assert marked[picture.shape[0] // 2 :, :half].any()
    assert marked[picture.shape[0] // 2 :, half:].any()


def test_an_aircraft_that_nearly_fills_the_image_has_no_shift(images):
    _folder, render, cutout = images
    found = compare(render, render, cutout, Box(-500, 192, 900, 400, False))
    assert found.seen == WIDTH and found.shift is None


def test_what_cannot_be_compared_is_said(images):
    folder, render, cutout = images
    with pytest.raises(ComparisonError, match="beside the image"):
        compare(render, render, cutout, Box(400, 0, 500, 50, False))
    with pytest.raises(ComparisonError, match="no transparency"):
        compare(render, render, render, BOX)
    (folder / "bad.png").write_text("no image", encoding="utf-8")
    for bad in (folder / "bad.png", folder / "missing.png"):
        with pytest.raises(ComparisonError, match=bad.name):
            compare(render, bad, cutout, BOX)


def test_jpeg_xl_images_give_the_same(images):
    folder, render, cutout = images
    photo = write(folder / "photo.png", scene(3, 4))

    def packed(path):
        pixels = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
        code = cv2.COLOR_BGRA2RGBA if pixels.shape[2] == 4 else cv2.COLOR_BGR2RGB
        target = path.with_suffix(".jxl")
        target.write_bytes(jxl.encode(cv2.cvtColor(pixels, code), None))
        return target

    one = compare(render, photo, cutout, BOX)
    two = compare(packed(render), packed(photo), packed(cutout), BOX)
    assert (one.shift, one.seen) == (two.shift, two.seen)
    assert np.array_equal(one.picture, two.picture)
    (folder / "photo.jxl").write_bytes(b"broken")
    with pytest.raises(ComparisonError, match=r"photo\.jxl"):
        compare(render, folder / "photo.jxl", cutout, BOX)
