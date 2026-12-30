"""Writes and reads pictures as JPEG XL. Knows no file names and needs no Qt.

The effort is a trade of time for size, measured on renders of 1672 x 941. Lossy pictures get the
greatest one, 10: they are about 4 % smaller than at 5 and take 3.5 s instead of 0.4 s. Lossless
ones get 7: a depth image is 17 % smaller at 10, but takes 47 s instead of 1.5 s.

The library writes no metadata. With ``Rights`` the picture goes into the container of ISO/IEC
18181-2 (boxes: a length, a name, the content) with two more boxes: Exif for what shows only that,
and XMP, which also has fields for a license.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from xml.sax.saxutils import escape, quoteattr

import imagecodecs
import numpy as np

LOSSLESS = 101
"""What the library takes any ``level`` above 100 for."""
LOSSY_EFFORT = 10
LOSSLESS_EFFORT = 7


CONTAINER = (
    b"\x00\x00\x00\x0cJXL \r\n\x87\n"  # what tells the format
    b"\x00\x00\x00\x14ftypjxl \x00\x00\x00\x00jxl "
)
CODESTREAM = b"\xff\x0a"
"""A picture without a container starts with it."""


@dataclass(frozen=True)
class Rights:
    """Who a picture belongs to and what others may do with it."""

    copyright: str
    license: str
    """Its name."""
    license_url: str


def encode(pixels: np.ndarray, quality: int | None, rights: Rights | None = None) -> bytes:
    """A gray, RGB or RGBA picture (rows x columns x channels, not premultiplied) as JPEG XL.

    ``quality`` is 1 to 100 as for a JPEG; 90 is visually lossless. ``None`` is lossless: every
    value comes back as it was, also the color of a fully transparent pixel. ``rights`` go into
    the metadata.
    """
    if quality is not None and not 1 <= quality <= 100:
        raise ValueError(f"the quality is 1 to 100, not {quality}")
    picture = imagecodecs.jpegxl_encode(
        np.ascontiguousarray(pixels),
        level=LOSSLESS if quality is None else quality,
        effort=LOSSLESS_EFFORT if quality is None else LOSSY_EFFORT,
        numthreads=1,  # the export runs several processes
    )
    return picture if rights is None else _with_rights(picture, rights)


def decode(data: bytes) -> np.ndarray:
    """The first picture in ``data`` with 8 bits per channel: gray, gray and alpha, RGB or RGBA.

    It is not turned as its metadata may say, so it has the size of ``read_size``. Raises
    ``ValueError`` when it cannot be read.
    """
    try:
        pixels = imagecodecs.jpegxl_decode(data, index=0, keeporientation=True)
    except (imagecodecs.JpegxlError, IndexError, NotImplementedError) as error:
        raise ValueError(f"not a JPEG XL picture: {error}") from None
    if pixels.dtype == np.uint8:
        return pixels
    if pixels.dtype == np.uint16:
        return (pixels >> 8).astype(np.uint8)
    return (np.clip(np.nan_to_num(pixels), 0, 1) * 255 + 0.5).astype(np.uint8)


# --- the size ------------------------------------------------------------------------------

_RATIOS = ((1, 1), (12, 10), (4, 3), (3, 2), (16, 9), (5, 4), (2, 1))
"""Width to height, for the numbers 1 to 7 in the header."""
_SIZE_BYTES = 12
"""More than the longest header with a size has."""


def read_size(path: Path) -> tuple[int, int] | None:
    """Width and height of a picture without decoding it; ``None`` when it has none."""
    try:
        with Path(path).open("rb") as file:
            start = _codestream_start(file)
    except (OSError, struct.error):
        return None
    if not start.startswith(CODESTREAM) or len(start) < 4:
        return None
    return _size_in(int.from_bytes(start[2:].ljust(_SIZE_BYTES, b"\0"), "little"))


def _codestream_start(file: BinaryIO) -> bytes:
    """The first bytes of the codestream, which a container has in one of its boxes."""
    start = file.read(_SIZE_BYTES)
    if start != CONTAINER[:_SIZE_BYTES]:
        return start
    while True:
        length, name = struct.unpack(">I4s", file.read(8))
        header = 8
        if length == 1:
            (length,), header = struct.unpack(">Q", file.read(8)), 16
        if name in (b"jxlc", b"jxlp"):
            if name == b"jxlp":  # the first part of several, after its number
                file.read(4)
            return file.read(_SIZE_BYTES)
        if length < header:  # up to the end of the file, or broken
            return b""
        file.seek(length - header, 1)


def _size_in(bits: int) -> tuple[int, int]:
    """The ``SizeHeader`` of ISO/IEC 18181-1; its fields start at the lowest bit."""

    def take(count: int) -> int:
        nonlocal bits
        value = bits & (1 << count) - 1
        bits >>= count
        return value

    is_small = take(1)

    def side() -> int:
        return (take(5) + 1) * 8 if is_small else take((9, 13, 18, 30)[take(2)]) + 1

    height = side()
    ratio = take(3)
    if not ratio:
        return side(), height
    across, down = _RATIOS[ratio - 1]
    return height * across // down, height


# --- the metadata --------------------------------------------------------------------------


def _with_rights(picture: bytes, rights: Rights) -> bytes:
    if not picture.startswith(CODESTREAM):
        raise ValueError("the picture has a container already")
    return b"".join(
        (
            CONTAINER,
            _box(b"Exif", bytes(4) + _exif(rights)),  # the 4 bytes: where Exif starts after them
            _box(b"xml ", _xmp(rights)),
            _box(b"jxlc", picture),
        )
    )


def _box(name: bytes, content: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(content), name) + content


def _exif(rights: Rights) -> bytes:
    """A TIFF header and one directory with one entry: Copyright. Exif has none for a license."""
    text = rights.copyright.encode("ascii", "replace").ljust(4, b" ") + b"\0"
    tag, ascii_type, entries, first, header = 0x8298, 2, 1, 8, 8
    place = header + 2 + 12 * entries + 4
    directory = struct.pack(">HHHIII", entries, tag, ascii_type, len(text), place, 0)
    return b"MM\0*" + struct.pack(">I", first) + directory + text


def _xmp(rights: Rights) -> bytes:
    def by_language(text: str) -> str:
        return f'<rdf:Alt><rdf:li xml:lang="x-default">{escape(text)}</rdf:li></rdf:Alt>'

    url = quoteattr(rights.license_url)
    return f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:xmpRights="http://ns.adobe.com/xap/1.0/rights/"
    xmlns:cc="http://creativecommons.org/ns#"
    xmpRights:WebStatement={url}>
   <dc:rights>{by_language(rights.copyright)}</dc:rights>
   <xmpRights:UsageTerms>{by_language(rights.license)}</xmpRights:UsageTerms>
   <cc:license rdf:resource={url}/>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="r"?>""".encode()
