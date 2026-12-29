"""Writing a file so that nobody ever reads half of it."""

from __future__ import annotations

import os
import time
from pathlib import Path

REPLACE_TRIES = 10


def write_atomically(path: Path, content: bytes) -> None:
    """Write a file beside its place and then put it there. Raises ``OSError``."""
    temp = path.with_name(f".{path.name}.tmp")
    try:
        temp.write_bytes(content)
        _replace(temp, path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def _replace(temp: Path, path: Path) -> None:
    """On Windows a virus scanner or a browser may hold the older file for a moment."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
