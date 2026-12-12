"""The prompt queue: prompt templates filled with the current frame's ``render.png``.

The templates are the ``*.md`` files in a city folder of ``assets/prompts`` in the
repository. The city comes from the airport code in the animation folder's name (the
renderer names it ``<time stamp>[-<n>]-<ICAO code>-<operation>``, e.g.
``2026-12-06-07-58-45-EGLL-approach``); see ``AIRPORT_PROMPT_FOLDERS``. An animation
without a known code has no templates.

A template whose name has a season as a ``_`` separated word (``convert_winter_light_snow``)
is for that season; one without (``convert``) is for any season. ``season_of`` turns the
month of the render's weather time into a meteorological season of the northern
hemisphere, and ``season_prompts`` picks the templates for it.

A template names the input image ``{SOURCE_IMAGE}`` and the output image ``{DESTINATION_IMAGE}``;
both are replaced with absolute paths, and the result is written to
``prompt_queue/to_process/<hash>.md`` for another program to pick up; that program
moves a finished file to ``prompt_queue/processed`` (the app never touches it). The
hash is the first 16 hex characters of the SHA-256 of
``<absolute render.png path>,<absolute template path>``, so the same image with the
same prompt always gets the same queue file. A copy of the queue file is also written
into the animation folder as ``prompt.md`` (next to ``ai-mod-config.json``); every Add
replaces it, so it holds the last prompt queued for that animation.

The processed image is written next to ``render.png`` as ``render-photo.png``;
``first_photo_frame`` finds the first frame that already has one.

This module (with ``layer_presets.py``) is the only place where layer names and the
airport codes in folder names matter; see CLAUDE.md.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Sequence
from pathlib import Path

from ai_mod_painter.core.layer_presets import PHOTO_LAYER, RENDER_LAYER
from ai_mod_painter.core.library import Animation, natural_key

PROJECT_DIR = Path(__file__).resolve().parents[3]
PROMPTS_DIR = PROJECT_DIR / "assets" / "prompts"
QUEUE_ROOT = PROJECT_DIR / "prompt_queue"
QUEUE_DIR = QUEUE_ROOT / "to_process"
"""Where Add writes; the processing program reads from here."""

SOURCE_PLACEHOLDER = "{SOURCE_IMAGE}"
DESTINATION_PLACEHOLDER = "{DESTINATION_IMAGE}"
PROMPT_EXTENSION = ".md"
SOURCE_LAYER = RENDER_LAYER
DESTINATION_SUFFIX = "-photo"
HASH_LENGTH = 16
ANIMATION_PROMPT_NAME = "prompt.md"
"""The copy of the last queued prompt in the animation folder."""


AIRPORT_PROMPT_FOLDERS: dict[str, str] = {
    "EGLL": "london",  # London Heathrow
    "LKPR": "prague",  # Praha
    "LOWI": "insbruck",  # Innsbruck
    "OMDB": "dubai",  # Dubai International
}
"""ICAO code in the animation folder's name -> the city folder in ``assets/prompts``."""

SEASONS = ("spring", "summer", "autumn", "winter")
_SEASON_OF_MONTH = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}  # fmt: skip
_NAME_WORDS = re.compile(r"[-_ ]+")


def airport_code(animation_name: str) -> str | None:
    """The known ICAO code among the ``-`` separated words of ``animation_name``."""
    for word in _NAME_WORDS.split(animation_name):
        if word in AIRPORT_PROMPT_FOLDERS:
            return word
    return None


def prompt_folder(animation_name: str, prompts_root: Path = PROMPTS_DIR) -> Path | None:
    """The city folder with the templates for an animation; ``None`` without a known code."""
    code = airport_code(animation_name)
    return None if code is None else Path(prompts_root) / AIRPORT_PROMPT_FOLDERS[code]


def season_of(month: int) -> str:
    """Month 1-12 -> ``spring``, ``summer``, ``autumn`` or ``winter`` (December is winter)."""
    return _SEASON_OF_MONTH[month]


def prompt_season(template: Path) -> str | None:
    """The season a template is for (a word of its name), ``None`` for any season."""
    words = _NAME_WORDS.split(template.stem.casefold())
    return next((season for season in SEASONS if season in words), None)


def season_prompts(prompts: Sequence[Path], season: str | None) -> list[Path]:
    """The templates for ``season``; for ``None`` (season unknown) those for any season."""
    return [p for p in prompts if prompt_season(p) == season]


def list_prompts(folder: Path = PROMPTS_DIR) -> list[Path]:
    """The ``*.md`` templates of ``folder``, sorted naturally; empty when it is missing."""
    try:
        with os.scandir(folder) as entries:
            prompts = [
                Path(e.path)
                for e in entries
                if os.path.splitext(e.name)[1].casefold() == PROMPT_EXTENSION and e.is_file()
            ]
    except OSError:
        return []
    prompts.sort(key=lambda p: natural_key(p.name))
    return prompts


def destination_for(source: Path) -> Path:
    """``render.png`` -> ``render-photo.png`` in the same folder."""
    return source.with_name(f"{source.stem}{DESTINATION_SUFFIX}{source.suffix}")


def first_photo_frame(animation: Animation) -> int | None:
    """Index of the first frame with ``render-photo.png``; ``None`` when no frame has one."""
    for index, frame in enumerate(animation.frames):
        if PHOTO_LAYER in frame.files:
            return index
    return None


def fill_template(text: str, source: Path, destination: Path) -> str:
    return text.replace(SOURCE_PLACEHOLDER, str(source)).replace(
        DESTINATION_PLACEHOLDER, str(destination)
    )


def queue_file_name(source: Path, template: Path) -> str:
    """``<16 hex>.md`` from SHA-256 of ``"<source>,<template>"`` (both absolute paths)."""
    key = f"{os.path.abspath(source)},{os.path.abspath(template)}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"{digest[:HASH_LENGTH]}{PROMPT_EXTENSION}"


def enqueue(template: Path, source: Path, queue_dir: Path = QUEUE_DIR) -> Path:
    """Fill ``template`` for the image ``source`` and write it into ``queue_dir``.

    The same ``source`` and ``template`` give the same file name, so a second call
    replaces the earlier file. The file appears atomically (written under a temporary
    name first). Returns its path. Raises ``OSError`` or ``UnicodeDecodeError`` when
    the template cannot be read or the queue file cannot be written.
    """
    source = Path(os.path.abspath(source))
    template = Path(os.path.abspath(template))
    text = template.read_bytes().decode("utf-8")
    filled = fill_template(text, source, destination_for(source))

    queue_dir = Path(queue_dir)
    queue_dir.mkdir(parents=True, exist_ok=True)
    target = queue_dir / queue_file_name(source, template)
    _write_atomic(target, filled.encode("utf-8"))
    return target


def copy_to_animation(queued: Path, folder: Path) -> Path:
    """Copy the queue file ``queued`` into the animation ``folder`` as ``prompt.md``.

    The copy is the same bytes and replaces an earlier ``prompt.md`` atomically.
    Returns its path. Raises ``OSError`` when it cannot be read or written.
    """
    target = Path(folder) / ANIMATION_PROMPT_NAME
    _write_atomic(target, Path(queued).read_bytes())
    return target


def _write_atomic(target: Path, data: bytes) -> None:
    temp = target.with_name(f".{target.name}.tmp")
    temp.write_bytes(data)
    os.replace(temp, target)
