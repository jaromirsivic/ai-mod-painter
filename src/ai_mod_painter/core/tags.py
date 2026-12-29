"""Tags of an image, in ``tags.json`` in its frame folder (next to ``scene.json``).

An image can have any of the tags 1 to 9 at the same time. The file holds a list with an entry
for each of them::

    [{"name": "grade", "value": 1}, {"name": "grade", "value": 3}]

The tags 1 to 3 are also the grades of an image, which ``tagging.py`` gives to those without one.
The tag 4 beside a grade says that the agent was not sure of it, the tag 5 that the photo is
obviously unreal, whatever its grade.

Entries the app does not know are kept. The file goes away with its last entry. A file that is
not such a list is never overwritten.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from ai_mod_painter.core.library import natural_key

TAGS_NAME = "tags.json"
ENTRY_NAME = "grade"
TAGS = range(1, 10)
GRADES = range(1, 4)
"""The tags that say how well the photo fits the render; see the README."""
UNSURE = 4
"""The tag beside a grade the agent was not sure of."""
UNREAL = 5
"""The tag beside the grade of an obviously unreal photo."""

Tags = frozenset[int]


class TagsError(Exception):
    """A tags file with other content than a list of tags; the message is for the user."""


def _read_entries(folder: Path) -> list:
    """The entries, none without the file. Raises ``TagsError`` or ``OSError``."""
    try:
        entries = json.loads((Path(folder) / TAGS_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except ValueError:
        raise TagsError(f"{TAGS_NAME} is not valid JSON") from None
    if not isinstance(entries, list):
        raise TagsError(f"{TAGS_NAME} is not a list of tags")
    return entries


def _is_ours(entry: object) -> bool:
    return isinstance(entry, dict) and entry.get("name") == ENTRY_NAME


def _tags_of(entries: list) -> Tags:
    values = (entry.get("value") for entry in entries if _is_ours(entry))
    return frozenset(value for value in values if type(value) is int and value in TAGS)


def read_tags(folder: Path) -> Tags:
    """The tags of the image in a frame folder; none for a file that cannot be read."""
    try:
        return _tags_of(_read_entries(folder))
    except (OSError, TagsError):
        return frozenset()


def _write_tags(folder: Path, entries: list, tags: Tags) -> None:
    path = Path(folder) / TAGS_NAME
    ours = [{"name": ENTRY_NAME, "value": tag} for tag in sorted(tags)]
    entries = ours + [entry for entry in entries if not _is_ours(entry)]
    if not entries:
        path.unlink(missing_ok=True)
    else:
        temp = path.with_name(f".{TAGS_NAME}.tmp")
        temp.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, path)


def toggle_tag(folder: Path, tag: int) -> Tags:
    """Give the image a tag, or take it away when it has it. Returns the tags it has then.

    Written atomically. Raises ``TagsError`` for a file with other content, which stays as it
    is, and ``OSError`` when it cannot be read or written.
    """
    if tag not in TAGS:
        raise ValueError(f"no such tag: {tag}")
    entries = _read_entries(folder)
    tags = _tags_of(entries) ^ {tag}
    _write_tags(folder, entries, tags)
    return tags


def add_grade(folder: Path, grade: int, *, sure: bool = True, unreal: bool = False) -> bool:
    """Give the image a grade, unless it has one; ``False`` when it has and nothing changed.

    One that is not sure comes with the tag ``UNSURE``, that of an unreal photo with ``UNREAL``.
    Its other tags stay.
    Written and raises like ``toggle_tag``.
    """
    if grade not in GRADES:
        raise ValueError(f"no such grade: {grade}")
    entries = _read_entries(folder)
    tags = _tags_of(entries)
    if not tags.isdisjoint(GRADES):
        return False
    extra = (set() if sure else {UNSURE}) | ({UNREAL} if unreal else set())
    _write_tags(folder, entries, tags | {grade} | extra)
    return True


def clear_tags(folder: Path) -> Tags:
    """Take every tag away; raises like ``toggle_tag``."""
    _write_tags(folder, _read_entries(folder), frozenset())
    return frozenset()


def animation_tags(folder: Path) -> Tags:
    """The tags of the first tagged frame of an animation folder."""
    try:
        with os.scandir(folder) as entries:
            found = [(e.name, tags) for e in entries if (tags := read_tags(Path(e.path)))]
    except OSError:
        return frozenset()
    return min(found, key=lambda item: natural_key(item[0]))[1] if found else frozenset()
