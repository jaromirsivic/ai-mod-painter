"""The prompt queue: prompt templates filled with the current frame's ``render.png``.

The templates are the ``*.md`` files in a city folder of ``assets/prompts`` in the
repository. The city comes from the airport code in the animation folder's name (the
renderer names it ``<time stamp>[-<n>]-<ICAO code>-<operation>``, e.g.
``2026-12-06-07-58-45-EGLL-approach``); see ``AIRPORT_PROMPT_FOLDERS``. An animation
without a known code has no templates.

A template whose name has a season as a ``_`` separated word (``convert_winter_light_snow``)
is for that season. ``season_of`` turns the month of the render's weather time into a
meteorological season at the airport (the seasons of ``SOUTHERN_AIRPORTS`` are half a year
away from those of the others), and ``season_prompts`` picks the templates for it (what S
chooses from). It leaves out the templates with the word
``rain`` outside ``RAIN_SEASONS`` (winter); they can still be chosen in the combo.
``weather_of`` reads from the name what weather a template asks for (``custom_weather.py``).

A template names the input image ``{SOURCE_IMAGE}``, the output image
``{DESTINATION_IMAGE}`` and the render's weather time ``{UTC_TIME}``. The images are
replaced with absolute paths and the time with ``YYYY-MM-DD HH:MM`` in UTC (the template
writes "UTC" after it). ``{CAMERA_AND_AIRCRAFT}`` becomes what ``scene_text`` says of a
``PromptScene``: the height of the camera and, of every aircraft seen, its rectangle and height.
When it says nothing, the whole paragraph with the placeholder is left out. The result is written to
``prompt_queue/to_process/<hash>.md`` for another program to pick up; that program
moves a finished file to ``prompt_queue/processed`` (the app never touches it). The
hash is the first 16 hex characters of the SHA-256 of
``<absolute render.png path>,<absolute template path>``, so the same image with the
same prompt always gets the same queue file. A copy of the queue file is also written
into the frame folder as ``prompt.md`` (next to ``render.png``), with the weather the template
asks for in ``custom_weather.json``; every Add replaces both, so they are those of the last prompt
queued for that frame.

The processed image is written next to ``render.png`` as ``render-photo.png``;
Compress leaves no ``render.png``, so no prompt can be queued for a compressed animation, and it
leaves alone those whose prompt still waits (``waiting_prompts``).
``first_source_frame`` finds the first frame with ``render.png`` (Alt+S stops on an animation
without one). ``withdraw`` takes the prompts of an animation out of the queue again, with the two
files in its frames, when it is no longer approved.

This module (with ``layer_presets.py``) is the only place where layer names, the airport
codes in folder names, the hemisphere of an airport and the season, rain and snow words in
template names matter; see CLAUDE.md.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

from ai_mod_painter.core.custom_weather import (
    CUSTOM_WEATHER_NAME,
    CustomWeather,
    SnowDepth,
    write_custom_weather,
)
from ai_mod_painter.core.layer_presets import RENDER_LAYER, is_compressed
from ai_mod_painter.core.library import Animation, Frame, natural_key
from ai_mod_painter.core.review import (
    append_prompt_record,
    mark_prompts_removed,
    queued_files,
    queued_frames,
)

PROJECT_DIR = Path(__file__).resolve().parents[3]
PROMPTS_DIR = PROJECT_DIR / "assets" / "prompts"
QUEUE_ROOT = PROJECT_DIR / "prompt_queue"
QUEUE_DIR = QUEUE_ROOT / "to_process"
"""Where Add writes; the processing program reads from here."""
IN_PROGRESS_NAME = "in_progress"
"""The folder next to it where that program keeps what it works on, in folders of its own."""

SOURCE_PLACEHOLDER = "{SOURCE_IMAGE}"
DESTINATION_PLACEHOLDER = "{DESTINATION_IMAGE}"
UTC_PLACEHOLDER = "{UTC_TIME}"
SCENE_PLACEHOLDER = "{CAMERA_AND_AIRCRAFT}"
UTC_FORMAT = "%Y-%m-%d %H:%M"
PROMPT_EXTENSION = ".md"
SOURCE_LAYER = RENDER_LAYER
DESTINATION_SUFFIX = "-photo"
HASH_LENGTH = 16
FRAME_PROMPT_NAME = "prompt.md"
"""The copy of the last queued prompt in the frame folder."""


AIRPORT_PROMPT_FOLDERS: dict[str, str] = {
    "EGLL": "london",  # London Heathrow
    "FACT": "cape_town",  # Cape Town International
    "GCRR": "lanzarote",  # Lanzarote
    "LKPR": "prague",  # Praha
    "LOWI": "insbruck",  # Innsbruck
    "LSZH": "zurich",  # Zurich
    "OMDB": "dubai",  # Dubai International
}
"""ICAO code in the animation folder's name -> the city folder in ``assets/prompts``."""

SOUTHERN_AIRPORTS = frozenset({"FACT"})
"""The airports of the southern hemisphere, where December to February is summer."""

SEASONS = ("spring", "summer", "autumn", "winter")
_SEASON_OF_MONTH = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}  # fmt: skip
RAIN_WORD = "rain"
RAIN_SEASONS = ("winter",)
"""The seasons in which ``season_prompts`` keeps the templates with ``rain`` in the name."""
LIGHT_SNOW_DEPTH = SnowDepth(min=None, max=10)
DEEP_SNOW_DEPTH = SnowDepth(min=50, max=None)
"""The depths the texts of the templates with ``light_snow`` and ``deep_snow`` ask for."""
_NAME_WORDS = re.compile(r"[-_ ]+")
_BETWEEN_PARAGRAPHS = re.compile(r"((?:\r?\n){2,})")
_AIRPORT_AND_FLIGHT = re.compile(r"(?:^|[-_ ])([A-Z]{4})(?:[-_ ]+(.*))?$")


def airport_code(animation_name: str) -> str | None:
    """The known ICAO code among the ``-`` separated words of ``animation_name``."""
    for word in _NAME_WORDS.split(animation_name):
        if word in AIRPORT_PROMPT_FOLDERS:
            return word
    return None


def airport_and_flight(animation_name: str) -> tuple[str | None, str | None]:
    """``EGLL`` and ``approach`` of ``2026-12-06-07-58-45-EGLL-approach``.

    Any word of four capital letters is an airport, not only those with prompts; the flight is
    what follows it. ``None`` for what the name does not have.
    """
    found = _AIRPORT_AND_FLIGHT.search(animation_name)
    return (found[1], found[2] or None) if found is not None else (None, None)


def prompt_folder(animation_name: str, prompts_root: Path = PROMPTS_DIR) -> Path | None:
    """The city folder with the templates for an animation; ``None`` without a known code."""
    code = airport_code(animation_name)
    return None if code is None else Path(prompts_root) / AIRPORT_PROMPT_FOLDERS[code]


def season_of(month: int, airport: str | None = None) -> str:
    """Month 1-12 -> ``spring``, ``summer``, ``autumn`` or ``winter`` at ``airport``.

    December is winter, but summer at ``SOUTHERN_AIRPORTS``.
    """
    if airport in SOUTHERN_AIRPORTS:
        month = (month + 5) % 12 + 1  # half a year later
    return _SEASON_OF_MONTH[month]


def _name_words(template: Path) -> list[str]:
    return _NAME_WORDS.split(template.stem.casefold())


def prompt_season(template: Path) -> str | None:
    """The season a template is for (a word of its name), ``None`` for none."""
    words = _name_words(template)
    return next((season for season in SEASONS if season in words), None)


def weather_of(template: Path) -> CustomWeather:
    """What a template asks for, from the words of its name.

    ``convert_winter_deep_snow`` is winter with deep snow. What the name does not say is ``None``.
    """
    words = _name_words(template)
    pairs = set(pairwise(words))
    season = prompt_season(template)
    is_rain = ("light", RAIN_WORD) in pairs
    cover, depth = None, None
    if ("light", "snow") in pairs:
        cover, depth = "light", LIGHT_SNOW_DEPTH
    elif ("deep", "snow") in pairs:
        cover, depth = "deep", DEEP_SNOW_DEPTH
    elif ("no", "snow") in pairs or (is_rain and season == "winter"):
        cover = "none"  # a winter rain falls without snow, also where the text (Dubai) is silent
    return CustomWeather(
        prompt=template.stem,
        season=season,
        precipitation="light_rain" if is_rain else None,
        snow_cover=cover,
        snow_depth=depth,
    )


def season_prompts(prompts: Sequence[Path], season: str) -> list[Path]:
    """The templates for ``season`` that S may pick: no rain outside ``RAIN_SEASONS``."""
    return [
        p
        for p in prompts
        if prompt_season(p) == season
        and (season in RAIN_SEASONS or RAIN_WORD not in _name_words(p))
    ]


def pick_season_prompt(
    animation_name: str, weather_time: datetime, prompts: Sequence[Path], rng: random.Random
) -> tuple[Path | None, str]:
    """A random template for the season at the airport of the animation, and that season."""
    season = season_of(weather_time.month, airport_code(animation_name))
    candidates = season_prompts(prompts, season)
    return (rng.choice(candidates) if candidates else None), season


def format_utc(time: datetime) -> str:
    """``YYYY-MM-DD HH:MM`` in UTC; a time without a zone is taken as UTC."""
    if time.tzinfo is not None:
        time = time.astimezone(UTC)
    return time.strftime(UTC_FORMAT)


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


def first_source_frame(animation: Animation) -> int | None:
    """Index of the first frame with ``render.png`` (what a prompt is queued for);
    ``None`` when no frame has one."""
    for index, frame in enumerate(animation.frames):
        if SOURCE_LAYER in frame.files:
            return index
    return None


def why_no_source(frames: Sequence[Frame]) -> str:
    """Why none of these frames has ``render.png``, for a message."""
    if any(is_compressed(frame) for frame in frames):
        return f"no {SOURCE_LAYER}, the animation is compressed"
    return f"no {SOURCE_LAYER}"


def waiting_prompts(queue_dir: Path = QUEUE_DIR) -> frozenset[str]:
    """The names of the queue files that wait or are being processed."""
    # In this order: a file that moves meanwhile is seen at least once.
    folders = (Path(queue_dir), Path(queue_dir).parent / IN_PROGRESS_NAME)
    return frozenset(
        name
        for folder in folders
        for _path, _folders, names in os.walk(folder)
        for name in names
        if os.path.splitext(name)[1].casefold() == PROMPT_EXTENSION
    )


@dataclass(frozen=True)
class SeenAircraft:
    """An aircraft seen in ``render.png``."""

    type: str
    rectangle: tuple[int, int, int, int]
    """Left, top, right and bottom in pixels; the last two are just outside."""
    height: float | None = None
    """Metres above the terrain."""


@dataclass(frozen=True)
class PromptScene:
    """What a prompt says of the scene (``prompt_scene.py``); ``None`` is not known."""

    camera_height: float | None = None
    """Metres above the terrain."""
    image_size: tuple[int, int] = (0, 0)
    aircraft: tuple[SeenAircraft, ...] = ()
    """Nearest first."""


NO_SCENE = PromptScene()


def format_height(height: float | None) -> str | None:
    """``734 m``, below 10 m ``2,7 m``; ``None`` for one not known or below the terrain."""
    if height is None or height < -0.05:
        return None
    tenths = f"{abs(height):.1f}"
    if float(tenths) >= 10:
        return f"{height:.0f} m"
    return "0 m" if tenths == "0.0" else f"{tenths.replace('.', ',')} m"


def scene_text(scene: PromptScene) -> str:
    """The Czech text for ``{CAMERA_AND_AIRCRAFT}``; empty when nothing is known."""
    sentences = []
    camera = format_height(scene.camera_height)
    if camera is not None:
        sentences.append(f"Kamera je {camera} nad terénem.")
    if not scene.aircraft:
        return " ".join(sentences)
    width, height = scene.image_size
    seen = "je vidět toto letadlo" if len(scene.aircraft) == 1 else "jsou vidět tato letadla"
    sentences.append(
        f"V obraze o velikosti {width} × {height} px {seen} "
        "(souřadnice v pixelech od levého horního rohu):"
    )
    lines = [" ".join(sentences), ""]
    for aircraft in scene.aircraft:
        left, top, right, bottom = aircraft.rectangle
        line = f"- {aircraft.type}: vlevo {left}, nahoře {top}, vpravo {right}, dole {bottom}"
        above = format_height(aircraft.height)
        lines.append(line if above is None else f"{line}, výška {above} nad terénem")
    return "\n".join([*lines, ""])  # what follows in the template is no part of the list


def _fill_scene(text: str, scene: PromptScene) -> str:
    said = scene_text(scene)
    if said:
        newline = "\r\n" if "\r\n" in text else "\n"
        return text.replace(SCENE_PLACEHOLDER, said.replace("\n", newline))
    parts = _BETWEEN_PARAGRAPHS.split(text)  # paragraphs and, between them, what parts them
    kept = ""
    for index in range(0, len(parts), 2):
        if SCENE_PLACEHOLDER not in parts[index]:
            kept += "".join(parts[index : index + 2])
    return kept


def fill_template(
    text: str,
    source: Path,
    destination: Path,
    utc_time: datetime,
    scene: PromptScene = NO_SCENE,
) -> str:
    return (
        _fill_scene(text, scene)
        .replace(SOURCE_PLACEHOLDER, str(source))
        .replace(DESTINATION_PLACEHOLDER, str(destination))
        .replace(UTC_PLACEHOLDER, format_utc(utc_time))
    )


def queue_file_name(source: Path, template: Path) -> str:
    """``<16 hex>.md`` from SHA-256 of ``"<source>,<template>"`` (both absolute paths)."""
    key = f"{os.path.abspath(source)},{os.path.abspath(template)}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"{digest[:HASH_LENGTH]}{PROMPT_EXTENSION}"


def enqueue(
    template: Path,
    source: Path,
    utc_time: datetime,
    queue_dir: Path = QUEUE_DIR,
    scene: PromptScene = NO_SCENE,
) -> Path:
    """Fill ``template`` for the image ``source``, its weather time ``utc_time`` and its ``scene``,
    then write it into ``queue_dir``.

    The same ``source`` and ``template`` give the same file name, so a second call
    replaces the earlier file. The file appears atomically (written under a temporary
    name first). Returns its path. Raises ``OSError`` or ``UnicodeDecodeError`` when
    the template cannot be read or the queue file cannot be written.
    """
    source = Path(os.path.abspath(source))
    template = Path(os.path.abspath(template))
    text = template.read_bytes().decode("utf-8")
    filled = fill_template(text, source, destination_for(source), utc_time, scene)

    queue_dir = Path(queue_dir)
    queue_dir.mkdir(parents=True, exist_ok=True)
    target = queue_dir / queue_file_name(source, template)
    _write_atomic(target, filled.encode("utf-8"))
    return target


def copy_to_frame(queued: Path, folder: Path) -> Path:
    """Copy the queue file ``queued`` into the frame ``folder`` as ``prompt.md``.

    The copy is the same bytes and replaces an earlier ``prompt.md`` atomically.
    Returns its path. Raises ``OSError`` when it cannot be read or written.
    """
    target = Path(folder) / FRAME_PROMPT_NAME
    _write_atomic(target, Path(queued).read_bytes())
    return target


class Added(NamedTuple):
    queue_file: str
    problem: str
    """What could not be written after the prompt was in the queue, or nothing."""


def add_prompt(
    template: Path,
    source: Path,
    utc_time: datetime,
    queue_dir: Path = QUEUE_DIR,
    scene: PromptScene = NO_SCENE,
) -> Added:
    """Queue ``template`` for the image ``source``, log it and write it into the frame folder.

    The frame folder gets ``prompt.md`` and the weather the template asks for.

    Raises as ``enqueue`` does; then nothing is queued.
    """
    queued = enqueue(template, source, utc_time, queue_dir, scene)
    frame = Path(source).parent
    what = "the log in the animation folder"
    try:
        append_prompt_record(frame.parent, Path(template).name, frame.name, queued.name)
        what = f"{FRAME_PROMPT_NAME} in {frame.name}"
        copy_to_frame(queued, frame)
        what = f"{CUSTOM_WEATHER_NAME} in {frame.name}"
        write_custom_weather(frame, weather_of(Path(template)))
    except OSError as error:
        reason = error.strerror or error
        return Added(queued.name, f"cannot write {what}: {reason}")
    return Added(queued.name, "")


def withdraw(folder: Path, queue_dir: Path = QUEUE_DIR) -> None:
    """Take the prompts of the animation ``folder`` out of the queue.

    ``prompt.md`` and ``custom_weather.json`` go from every frame the log has a prompt for.

    Those already processed are no longer in ``queue_dir`` and stay as they are. Raises
    ``OSError`` when a file cannot be deleted or the log not written; it can be called again.
    """
    names = queued_files(folder)
    if not names:
        return
    for name in names:
        (Path(queue_dir) / name).unlink(missing_ok=True)
    for frame in queued_frames(folder):
        for name in (FRAME_PROMPT_NAME, CUSTOM_WEATHER_NAME):
            (Path(folder) / frame / name).unlink(missing_ok=True)
    mark_prompts_removed(folder)


def _write_atomic(target: Path, data: bytes) -> None:
    temp = target.with_name(f".{target.name}.tmp")
    temp.write_bytes(data)
    os.replace(temp, target)
