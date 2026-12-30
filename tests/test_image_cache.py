from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSize

from ai_mod_painter.core import jxl
from ai_mod_painter.core.image_cache import ImageCache, decode
from tests.conftest import make_image


def test_lru_eviction_by_bytes(qapp, tmp_path):
    paths = [make_image(tmp_path / f"{i}.png", size=(10, 10)) for i in range(4)]
    one = 10 * 10 * 4
    cache = ImageCache(cap_bytes=one * 2)
    cache.load_now(paths[0])
    cache.load_now(paths[1])
    cache.get(paths[0])  # touch: 1 is now the least recently used
    cache.load_now(paths[2])
    assert paths[0] in cache and paths[2] in cache
    assert paths[1] not in cache
    assert cache.used_bytes == one * 2


def test_size_of_without_decoding(qapp, tmp_path):
    path = make_image(tmp_path / "a.png", size=(7, 3))
    cache = ImageCache()
    assert cache.size_of(path) == QSize(7, 3)
    assert path not in cache
    assert not cache.size_of(tmp_path / "missing.png").isValid()


def test_background_request_loads_and_signals(qtbot, tmp_path):
    paths = [make_image(tmp_path / f"{i}.png") for i in range(6)]
    cache = ImageCache(workers=2)
    loaded = []
    cache.image_loaded.connect(loaded.append)
    cache.request(paths + [paths[0]])
    qtbot.waitUntil(lambda: len(loaded) == 6, timeout=5000)
    assert set(loaded) == set(paths)
    assert all(cache.is_ready(p) for p in paths)
    cache.shutdown()


def test_request_replaces_the_queue(qtbot, tmp_path):
    paths = [make_image(tmp_path / f"{i}.png") for i in range(8)]
    cache = ImageCache(workers=1)
    loaded = []
    cache.image_loaded.connect(loaded.append)
    cache.request(paths[:4])  # the first one starts decoding at once
    cache.request(paths[6:])  # the rest of the old queue is dropped
    qtbot.waitUntil(lambda: len(loaded) == 3, timeout=5000)
    qtbot.wait(100)
    assert set(loaded) == {paths[0], paths[6], paths[7]}
    cache.shutdown()


def test_a_jpeg_xl_image_is_like_the_png_one(qapp, tmp_path):
    colors = {(1, 0): (10, 20, 30, 255), (2, 1): (200, 0, 7, 128), (0, 1): (9, 9, 9, 0)}
    png = decode(make_image(tmp_path / "a.png", (3, 2), (1, 2, 3, 255), colors))
    pixels = np.full((2, 3, 4), (1, 2, 3, 255), np.uint8)
    for (x, y), color in colors.items():
        pixels[y, x] = color
    path = tmp_path / "a.JXL"
    path.write_bytes(jxl.encode(pixels, None))
    assert ImageCache().size_of(path) == QSize(3, 2)
    image = decode(path)
    assert image.format() == png.format() and image == png
    path.write_bytes(jxl.encode(pixels[..., 0], None))  # gray
    assert decode(path).pixelColor(1, 0).getRgb() == (10, 10, 10, 255)


def test_a_broken_jpeg_xl_image_is_no_image(qapp, tmp_path):
    path = tmp_path / "a.jxl"
    for data in (b"", b"no image", jxl.encode(np.zeros((9, 9, 3), np.uint8), None)[:12]):
        path.write_bytes(data)
        assert decode(path).isNull()
    assert decode(tmp_path / "missing.jxl").isNull()
    assert not ImageCache().size_of(tmp_path / "missing.jxl").isValid()
