"""``index.json`` in the folder of an export: what is in its folders, to search them quickly.

::

    {"version": "1.0.0",
     "folders": [{"path": "./data/<folder>", "original_folder_name": "<animation>", ...}, ...]}

``folder_entry`` makes one of the ``folders``. The names in it are those of ``scene.json`` where it
has the value; only ``location`` and ``rotation`` of the camera are other values than there (see
``keypoints.scene_facts``). A folder is known by its ``original_folder_name``, so its entry is
found again even when the folders themselves are named otherwise one day.

``ExportIndex`` reads the file, replaces or adds entries and writes it whole, one folder per line.
Everything else in the file stays as it is. A file that is no such index is never overwritten.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from ai_mod_painter.core.keypoints import WorldFacts

INDEX_FILE = "index.json"
VERSION = "1.0.0"
"""Of a new file. One with another first number has another shape."""
NAME_KEY = "original_folder_name"
REPLACE_TRIES = 10
"""Another program may be reading the file, and it cannot be replaced then."""

Rectangle = tuple[int, int, int, int]
"""Left, top, right, bottom in pixels; the last two are just outside."""


class ExportIndexError(Exception):
    """An ``index.json`` that is no index of an export; the message is for the user."""


def folder_entry(
    path: str,
    name: str,
    tags: Sequence[int],
    size: tuple[int, int],
    facts: WorldFacts,
    rectangles: Mapping[str, Rectangle],
) -> dict:
    """The entry of one exported folder.

    ``rectangles`` are those of the aircraft seen in the image, by their ``id`` in lower case; the
    others are left out. The main aircraft comes first, then the nearest ones.
    """
    seen = [a for a in facts.aircraft if a.id.casefold() in rectangles]
    seen.sort(key=lambda a: (not a.is_main, a.distance))
    return {
        "path": path,
        NAME_KEY: name,
        "tags": sorted(tags),
        "output_size_px": list(size),
        "focus_rectangle": _around(list(rectangles.values())),
        "airport": facts.airport,
        "camera": {
            "location": list(facts.camera_location),
            "rotation": list(facts.camera_rotation),
        },
        "weather": facts.weather,
        "controls": facts.controls,
        "aircraft": [
            {
                "id": aircraft.id,
                "model_id": aircraft.model_id,
                "type": aircraft.type,
                "operation": aircraft.operation,
                "livery": aircraft.livery,
                "distance": aircraft.distance,
                "rectangle": list(rectangles[aircraft.id.casefold()]),
                "location": list(aircraft.location),
                "rotation": list(aircraft.rotation),
            }
            for aircraft in seen
        ],
    }


def _around(rectangles: Sequence[Rectangle]) -> list[int] | None:
    if not rectangles:
        return None
    left, top, right, bottom = zip(*rectangles, strict=True)
    return [min(left), min(top), max(right), max(bottom)]


class ExportIndex:
    """The index in one target folder."""

    def __init__(self, target: Path) -> None:
        """Raises ``ExportIndexError`` for a file that is no index, or cannot be read."""
        self.path = Path(target) / INDEX_FILE
        self._data = _read(self.path)
        self._places = {
            str(entry[NAME_KEY]).casefold(): place
            for place, entry in enumerate(self._folders)
            if isinstance(entry, dict) and NAME_KEY in entry
        }
        self.is_changed = False
        """Whether there is something ``write`` has not written yet."""

    @property
    def _folders(self) -> list:
        return self._data["folders"]

    def put(self, entry: dict) -> None:
        """Replace the entry of the same folder where it is, or add a new one at the end."""
        key = entry[NAME_KEY].casefold()
        place = self._places.get(key)
        if place is None:
            self._places[key] = len(self._folders)
            self._folders.append(entry)
        else:
            self._folders[place] = entry
        self.is_changed = True

    def write(self) -> None:
        """Write the file when something changed, atomically. Raises ``OSError``."""
        if not self.is_changed:
            return
        temp = self.path.with_name(f".{INDEX_FILE}.tmp")
        try:
            temp.write_text(_dump(self._data), encoding="utf-8", newline="\n")
            _replace(temp, self.path)
        except OSError:
            temp.unlink(missing_ok=True)
            raise
        self.is_changed = False


def index_problem(target: str) -> str:
    """Why the index in a target folder cannot be added to; empty when it can, or is not there."""
    if not target.strip() or not Path(target).is_absolute():
        return ""
    try:
        _read(Path(target) / INDEX_FILE)
    except ExportIndexError as error:
        return str(error)
    return ""


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may have added a BOM
    except FileNotFoundError:
        return {"version": VERSION, "folders": []}
    except OSError as error:
        raise ExportIndexError(f"Cannot read {INDEX_FILE}: {error.strerror or error}") from None
    except ValueError:
        raise ExportIndexError(f"{INDEX_FILE} in this folder is not valid JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("folders"), list):
        raise ExportIndexError(f"{INDEX_FILE} in this folder is not an index of an export")
    version = str(data.get("version", ""))
    if version.split(".")[0] != VERSION.split(".")[0]:
        raise ExportIndexError(
            f"{INDEX_FILE} in this folder has the version {version or 'missing'}, not {VERSION}"
        )
    return data


def _replace(temp: Path, path: Path) -> None:
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def _dump(data: dict) -> str:
    """The file with one folder per line, so that it is small and can still be read and compared."""

    def text(value: object) -> str:
        return json.dumps(value, ensure_ascii=False)

    parts = []
    for key, value in data.items():
        if key == "folders" and value:
            lines = ",\n".join(f"    {text(entry)}" for entry in value)
            parts.append(f"  {text(key)}: [\n{lines}\n  ]")
        else:
            parts.append(f"  {text(key)}: {text(value)}")
    return "{\n" + ",\n".join(parts) + "\n}\n"
