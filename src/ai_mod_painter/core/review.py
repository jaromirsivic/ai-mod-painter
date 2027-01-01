"""Review of animation folders: the review log file and permanent deletion.

The log lives in ``ai-mod-config.json`` directly in the animation folder (next to its
frame folders). The library ignores it, as it ignores every file of an animation
folder. The file holds a JSON object; keys the app does not know are kept when it is
rewritten::

    {
      "approved": true,
      "approved_changed_at": "2026-11-24T06:35:12+01:00",
      "marked_for_deletion": false,
      "marked_changed_at": "2026-11-24T06:35:12+01:00",
      "prompts": [
        {"prompt": "convert_autumn.md", "frame": "frame3",
         "queued_at": "2026-11-24T06:36:40+01:00", "queue_file": "3f9a0c1d2e4b5a67.md"}
      ]
    }

An animation is approved or marked for deletion, never both. A prompt taken out of the queue
again gets ``removed_at`` and stays in the list.

Times are local ISO 8601 with the UTC offset, to the second.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

CONFIG_NAME = "ai-mod-config.json"
APPROVED_KEY = "approved"
APPROVED_CHANGED_KEY = "approved_changed_at"
MARKED_KEY = "marked_for_deletion"
MARKED_CHANGED_KEY = "marked_changed_at"
PROMPTS_KEY = "prompts"
REMOVED_KEY = "removed_at"


class Review(NamedTuple):
    """The decision about an animation: a green row, a red one, or neither (gray)."""

    approved: bool = False
    marked: bool = False
    """For deletion."""


def timestamp(now: datetime | None = None) -> str:
    """Local time with the UTC offset, to the second: ``2026-11-24T06:35:12+01:00``."""
    return (now or datetime.now()).astimezone().isoformat(timespec="seconds")


def _read_config(folder: Path) -> dict:
    try:
        data = json.loads((Path(folder) / CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_config(folder: Path, config: dict) -> None:
    folder = Path(folder)
    temp = folder / f".{CONFIG_NAME}.tmp"
    temp.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, folder / CONFIG_NAME)


def read_review(folder: Path) -> Review:
    """The decision about an animation; neither without a usable config file."""
    config = _read_config(folder)
    approved = config.get(APPROVED_KEY) is True
    return Review(approved, not approved and config.get(MARKED_KEY) is True)


def read_approved(folder: Path) -> bool:
    """``True`` only when the config file exists and says ``"approved": true``."""
    return read_review(folder).approved


def write_review(folder: Path, review: Review, now: datetime | None = None) -> None:
    """Store the decision, atomically, with the time of what changed.

    What was never set and is not set now is not written. Raises ``OSError`` when it cannot be
    written.
    """
    config = _read_config(folder)
    for key, changed_key, value in (
        (APPROVED_KEY, APPROVED_CHANGED_KEY, review.approved),
        (MARKED_KEY, MARKED_CHANGED_KEY, review.marked),
    ):
        if (config.get(key) is True) != value:
            config[key] = value
            config[changed_key] = timestamp(now)
    _write_config(folder, config)


def append_prompt_record(
    folder: Path,
    prompt: str,
    frame: str,
    queue_file: str,
    now: datetime | None = None,
) -> None:
    """Add one entry to ``prompts`` (a history: every Add adds one).

    Raises ``OSError`` when it cannot be written.
    """
    config = _read_config(folder)
    records = config.get(PROMPTS_KEY)
    if not isinstance(records, list):
        records = []
    records.append(
        {"prompt": prompt, "frame": frame, "queued_at": timestamp(now), "queue_file": queue_file}
    )
    config[PROMPTS_KEY] = records
    _write_config(folder, config)


def _queued_records(config: dict) -> list[dict]:
    """The entries of ``prompts`` that were not removed again. Broken entries are skipped."""
    records = config.get(PROMPTS_KEY)
    if not isinstance(records, list):
        return []
    return [r for r in records if isinstance(r, dict) and not r.get(REMOVED_KEY)]


def prompt_marks(folder: Path) -> dict[str, str]:
    """Frame name -> prompt file name of the last ``prompts`` entry for that frame.

    The log is in time order, so the last entry wins. Removed prompts do not count.
    """
    marks: dict[str, str] = {}
    for record in _queued_records(_read_config(folder)):
        frame, prompt = record.get("frame"), record.get("prompt")
        if isinstance(frame, str) and isinstance(prompt, str):
            marks[frame] = prompt
    return marks


def queued_files(folder: Path) -> list[str]:
    """The names of the queue files of the prompts that were not removed, each once."""
    names = [r.get("queue_file") for r in _queued_records(_read_config(folder))]
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and Path(n).name == n))


def queued_frames(folder: Path) -> list[str]:
    """The names of the frames with a prompt that was not removed, each once.

    Only plain folder names, so that a broken log never leads out of the animation folder.
    """
    names = [r.get("frame") for r in _queued_records(_read_config(folder))]
    return list(
        dict.fromkeys(
            n for n in names if isinstance(n, str) and Path(n).name == n and n.strip(". ")
        )
    )


def mark_prompts_removed(folder: Path, now: datetime | None = None) -> None:
    """Add ``removed_at`` to every prompt that has none; they stay as a history.

    Raises ``OSError`` when it cannot be written.
    """
    config = _read_config(folder)
    records = _queued_records(config)
    for record in records:
        record[REMOVED_KEY] = timestamp(now)
    if records:
        _write_config(folder, config)


def _retry_writable(function, path, error: BaseException) -> None:
    """``shutil.rmtree`` error handler: clear the read-only flag and try once more."""
    if not isinstance(error, PermissionError):
        raise error
    os.chmod(path, stat.S_IWRITE)
    function(path)


def delete_folder(folder: Path) -> None:
    """Delete the folder with everything in it, permanently (no Recycle Bin).

    Raises ``OSError`` when it cannot be deleted completely.
    """
    shutil.rmtree(Path(folder), onexc=_retry_writable)
