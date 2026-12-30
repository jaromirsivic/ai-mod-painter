from __future__ import annotations

import struct
from xml.etree import ElementTree

import imagecodecs
import numpy as np
import pytest

from ai_mod_painter.core import jxl
from ai_mod_painter.core.jxl import Rights, decode, encode, read_size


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


def boxes(data):
    found = []
    while data:
        size, name = struct.unpack(">I4s", data[:8])
        found.append((name, data[8:size]))
        data = data[size:]
    return found


@pytest.mark.parametrize("quality", [None, 90])
def test_the_rights_are_in_the_metadata_and_the_picture_stays(quality):
    pixels = noise(4)
    url = "https://example.com/?a=1&b=2"
    data = encode(pixels, quality, Rights("www.example.com", "Free <1.0>", url))
    plain = encode(pixels, quality)
    assert np.array_equal(imagecodecs.jpegxl_decode(data), imagecodecs.jpegxl_decode(plain))
    names, contents = zip(*boxes(data), strict=True)
    assert names == (b"JXL ", b"ftyp", b"Exif", b"xml ", b"jxlc") and contents[-1] == plain

    exif = contents[2][4:]
    assert contents[2][:4] == bytes(4) and exif[:8] == b"MM\0*\0\0\0\x08"
    entries, tag, kind, length, place, following = struct.unpack(">HHHIII", exif[8:26])
    assert (entries, tag, kind, following) == (1, 0x8298, 2, 0)
    assert exif[place : place + length] == b"www.example.com\0" and place + length == len(exif)

    xmp = ElementTree.fromstring(contents[3].decode())
    dc, rights = "{http://purl.org/dc/elements/1.1/}", "{http://ns.adobe.com/xap/1.0/rights/}"
    assert "".join(xmp.find(f".//{dc}rights").itertext()) == "www.example.com"
    assert "".join(xmp.find(f".//{rights}UsageTerms").itertext()) == "Free <1.0>"
    (about,) = [e for e in xmp.iter() if f"{rights}WebStatement" in e.attrib]
    assert about.attrib[f"{rights}WebStatement"] == url
    (link,) = xmp.iter("{http://creativecommons.org/ns#}license")
    assert list(link.attrib.values()) == [url]


@pytest.mark.parametrize("quality", [0, 101, -1])
def test_another_quality_is_refused(quality):
    with pytest.raises(ValueError):
        encode(noise(3), quality)


def test_only_lossy_pictures_take_the_greatest_effort(monkeypatch):
    efforts = []
    monkeypatch.setattr(
        jxl.imagecodecs, "jpegxl_encode", lambda *_a, effort, **_more: efforts.append(effort)
    )
    encode(noise(3), 90)
    encode(noise(3), None)
    assert efforts == [10, 7]


@pytest.mark.parametrize("shape", [(30, 41), (30, 41, 2), (30, 41, 3), (30, 41, 4)])
def test_decoding_gives_the_pixels_back(shape):
    pixels = np.random.default_rng(2).integers(0, 256, shape, np.uint8)
    assert np.array_equal(decode(encode(pixels, None)), pixels)


def test_sixteen_bits_become_eight():
    pixels = np.arange(0, 60000, 100, np.uint16).reshape(20, 30)
    assert np.array_equal(decode(imagecodecs.jpegxl_encode(pixels, level=101)), pixels >> 8)


@pytest.mark.parametrize("data", [b"", b"x", b"not a picture at all", b"\xff\x0a"])
def test_what_is_no_picture_is_a_value_error(data):
    with pytest.raises(ValueError, match="not a JPEG XL"):
        decode(data)


@pytest.mark.parametrize(
    "size",
    [(8, 8), (256, 256), (40, 20), (41, 20), (1, 1), (400, 300), (1920, 1080), (600, 5)]
    + [(3840, 2160), (300, 200), (120, 100), (1300, 1000), (5, 9000)],
)
@pytest.mark.parametrize("rights", [None, Rights("a", "b", "c")])
def test_the_size_is_read_from_the_header(tmp_path, size, rights):
    path = tmp_path / "x.jxl"
    path.write_bytes(encode(np.zeros((size[1], size[0], 3), np.uint8), None, rights))
    assert read_size(path) == size


def test_a_file_without_a_size(tmp_path):
    path = tmp_path / "x.jxl"
    assert read_size(path) is None
    whole = encode(noise(3), None, Rights("a", "b", "c"))
    for data in (b"", b"\xff\x0a", b"PNG and so on, long enough", whole[:20], whole[:14]):
        path.write_bytes(data)
        assert read_size(path) is None
