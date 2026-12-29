from __future__ import annotations

import imagecodecs
import numpy as np
import pytest

from ai_mod_painter.core.jxl import encode


def noise(channels):
    return np.random.default_rng(1).integers(0, 256, (30, 41, channels), np.uint8)


def test_lossless_keeps_every_byte_also_under_transparent_pixels():
    pixels = noise(4)
    pixels[:10, :, 3] = 0
    assert np.array_equal(imagecodecs.jpegxl_decode(encode(pixels, None)), pixels)
    pixels = noise(3)
    assert np.array_equal(imagecodecs.jpegxl_decode(encode(pixels, None)), pixels)


@pytest.mark.parametrize("channels", [3, 4])
def test_lossy_keeps_the_shape_and_gets_smaller(channels):
    rows, columns = np.mgrid[0:200, 0:300]
    pixels = np.stack([rows, columns % 256, rows + columns // 3, rows + 50], -1).astype(np.uint8)
    pixels = pixels[..., :channels]
    good, bad = encode(pixels, 90), encode(pixels, 20)
    assert len(bad) < len(good)
    decoded = imagecodecs.jpegxl_decode(good)
    assert decoded.shape == pixels.shape and decoded.dtype == np.uint8
    assert np.abs(decoded[..., 1].astype(int) - pixels[..., 1])[:, 5:250].mean() < 5


@pytest.mark.parametrize("quality", [0, 101, -1])
def test_another_quality_is_refused(quality):
    with pytest.raises(ValueError):
        encode(noise(3), quality)
