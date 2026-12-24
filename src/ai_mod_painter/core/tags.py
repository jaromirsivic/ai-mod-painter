"""Tags of an image, in ``tags.json`` in its frame folder (next to ``scene.json``).

The file holds a list of tags. The app knows one, the grade of the image::

    [{"name": "grade", "value": 2}]

Tags it does not know are kept. The file goes away with its last tag. A file that is not such
a list is never overwritten.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from ai_mod_painter.core.library import natural_key

TAGS_NAME = "tags.json"
GRADE_TAG = "grade"
GRADES = (1, 2, 3)


class TagsError(Exception):
    """A tags file with other content than a list of tags; the message is for the user."""


def _read_tags(folder: Path) -> list:
    """The tags, none without the file. Raises ``TagsError`` or ``OSError``."""
    try:
        tags = json.loads((Path(folder) / TAGS_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError:
        raise TagsError(f"{TAGS_NAME} is not valid JSON") from None
    if not isinstance(tags, list):
        raise TagsError(f"{TAGS_NAME} is not a list of tags")
    return tags


def _is_grade(tag: object) -> bool:
    return isinstance(tag, dict) and tag.get("name") == GRADE_TAG


def read_grade(folder: Path) -> int | None:
    """The grade of the image in a frame folder; ``None`` without a valid one."""
    try:
        tags = _read_tags(folder)
    except (OSError, TagsError):
        return None
    value = next((tag.get("value") for tag in tags if _is_grade(tag)), None)
    return value if type(value) is int and value in GRADES else None


def write_grade(folder: Path, grade: int | None) -> None:
    """Store the grade atomically, or take it away (``None``).

    Raises ``TagsError`` for a file with other content, which stays as it is, and ``OSError``
    when it cannot be read or written.
    """
    if grade is not None and grade not in GRADES:
        raise ValueError(f"no such grade: {grade}")
    path = Path(folder) / TAGS_NAME
    tags = [tag for tag in _read_tags(folder) if not _is_grade(tag)]
    if grade is not None:
        tags.insert(0, {"name": GRADE_TAG, "value": grade})
    if not tags:
        path.unlink(missing_ok=True)
    else:
        temp = path.with_name(f".{TAGS_NAME}.tmp")
        temp.write_text(json.dumps(tags, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, path)


def animation_grade(folder: Path) -> int | None:
    """The grade of the first graded frame of an animation folder."""
    try:
        with os.scandir(folder) as entries:
            found = [(e.name, grade) for e in entries if (grade := read_grade(Path(e.path)))]
    except OSError:
        return None
    return min(found, key=lambda item: natural_key(item[0]))[1] if found else None
