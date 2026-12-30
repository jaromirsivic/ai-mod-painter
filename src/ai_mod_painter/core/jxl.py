"""Writes pictures as JPEG XL. Knows no file names and needs no Qt.

The effort is a trade of time for size, measured on renders of 1672 x 941: lossy pictures do not
get smaller above 5, lossless ones are about 7 % smaller at 7 than at 5.

The library writes no metadata. With ``Rights`` the picture goes into the container of ISO/IEC
18181-2 (boxes: a length, a name, the content) with two more boxes: Exif for what shows only that,
and XMP, which also has fields for a license.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr

import imagecodecs
import numpy as np

LOSSLESS = 101
"""What the library takes any ``level`` above 100 for."""
LOSSY_EFFORT = 5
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
