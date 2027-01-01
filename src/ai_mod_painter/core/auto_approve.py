"""Auto Approve: decides by the rectangles of the aircraft which animations are approved.

The rectangle is the one of Show rectangle. An animation is judged by its first frame with
``render.png``, the one S would queue. It fits when every aircraft in the image does:

- one whose rectangle is at most ``width`` x ``height`` must be entirely inside the image;
- of a larger one at most ``percent`` of the rectangle's area may be outside;
- no side of it may be further outside than ``top``, ``right``, ``bottom`` or ``left``.

An image without an aircraft does not fit. An animation that cannot be judged (no scene, no
model) is left as it is. One that fits is approved and gets a prompt as with S, any other is
marked for deletion. Nothing is deleted.

It takes three steps, so that the user sees the result before anything is written:
``measure_animations`` reads the rectangles (slow, writes nothing), ``decide`` compares them with
the limits (fast, so it can be repeated for other limits) and ``apply_decisions`` stores the result.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from PySide6.QtGui import QImageReader

from ai_mod_painter.core.keypoints import (
    Box,
    KeypointError,
    KeypointLibrary,
    read_weather_time,
    shown_boxes,
)
from ai_mod_painter.core.library import Frame, scan_animation
from ai_mod_painter.core.prompt_queue import (
    SOURCE_LAYER,
    add_prompt,
    first_source_frame,
    list_prompts,
    pick_season_prompt,
    prompt_folder,
    why_no_source,
    withdraw,
)
from ai_mod_painter.core.prompt_scene import prompt_scene
from ai_mod_painter.core.review import Review, read_review, write_review

NO_AIRCRAFT = "no aircraft in the image"
MAX_PIXELS = 20_000


@dataclass(frozen=True)
class Limits:
    width: int = 256
    height: int = 256
    percent: int = 20
    top: int = 1000
    right: int = 1000
    bottom: int = 1000
    left: int = 1000


class CannotJudgeError(Exception):
    """The animation cannot be judged; the message is for the user."""


def dump_limits(limits: Limits) -> str:
    return json.dumps(asdict(limits))


def load_limits(text: str) -> Limits:
    """The saved limits; the default for each that is missing or cannot be used."""
    try:
        data = json.loads(text)
    except ValueError:
        return Limits()
    if not isinstance(data, dict):
        return Limits()
    known = {}
    for name in (f.name for f in fields(Limits)):
        value, highest = data.get(name), 100 if name == "percent" else MAX_PIXELS
        if type(value) is int and 0 <= value <= highest:
            known[name] = value
    return Limits(**known)


def problem_of(box: Box, image_size: tuple[int, int], limits: Limits) -> str:
    """Why an aircraft does not fit, or nothing."""
    if box.behind:
        return "reaches behind the camera"
    width, height = image_size
    over = {
        "top": -box.top,
        "right": box.right - width,
        "bottom": box.bottom - height,
        "left": -box.left,
    }
    for side, pixels in over.items():
        if pixels > getattr(limits, side):
            return f"{pixels:.0f} px outside at the {side}"
    box_width, box_height = box.right - box.left, box.bottom - box.top
    if box_width <= limits.width and box_height <= limits.height:
        return "small and not entirely inside" if max(over.values()) > 0 else ""
    area = box_width * box_height
    if area <= 0:  # seen exactly from the side: a line
        return ""
    inside = (min(box.right, width) - max(box.left, 0)) * (
        min(box.bottom, height) - max(box.top, 0)
    )
    percent = 100 * (1 - inside / area)
    return f"{percent:.0f} % outside" if percent > limits.percent + 1e-9 else ""


def judge(boxes: Sequence[Box], image_size: tuple[int, int], limits: Limits) -> str:
    """Why an image does not fit (its first aircraft that does not), or nothing."""
    if not boxes:
        return NO_AIRCRAFT
    return next((why for box in boxes if (why := problem_of(box, image_size, limits))), "")


@dataclass(frozen=True)
class Measured:
    """What an animation is judged by."""

    animation: Path
    frame: Frame
    """The one that is judged and gets the prompt."""
    image_size: tuple[int, int]
    boxes: tuple[Box, ...]


@dataclass
class Measurement:
    measured: list[Measured] = field(default_factory=list)
    not_judged: list[tuple[str, str]] = field(default_factory=list)
    """The names of those that cannot be judged, and why."""

    @property
    def done(self) -> int:
        return len(self.measured) + len(self.not_judged)


@dataclass(frozen=True)
class Decision:
    measured: Measured
    why: str
    """Why it is marked for deletion, or nothing when it is approved."""


@dataclass
class Summary:
    approved: int = 0
    rejected: int = 0
    reviews: dict[Path, Review] = field(default_factory=dict)
    """The new decision of every animation that got one."""
    without_aircraft: list[str] = field(default_factory=list)
    """The names of those marked for deletion because no aircraft is in the image."""
    without_prompt: list[tuple[str, str]] = field(default_factory=list)
    """Approved, but not queued, and why."""
    incomplete_prompts: list[tuple[str, str]] = field(default_factory=list)
    """Approved and queued, and what the prompt does not say of the scene."""
    not_changed: list[tuple[str, str]] = field(default_factory=list)
    """Left as they were, and why."""
    still_queued: list[tuple[str, str]] = field(default_factory=list)
    """Marked for deletion, but an earlier prompt could not be taken out of the queue, and why."""
    stopped: bool = False

    @property
    def done(self) -> int:
        return self.approved + self.rejected + len(self.not_changed)


def _reason(error: Exception) -> str:
    return str(getattr(error, "strerror", None) or error)


def measure_animations(
    animations: Sequence[Path],
    models_folder: Path,
    report: Callable[[Measurement], None] = lambda measurement: None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> Measurement:
    """The rectangles of every gray animation; for a worker thread. Writes nothing.

    A cancel stops it before the next one.
    """
    library = KeypointLibrary(models_folder)
    measurement = Measurement()
    for animation in animations:
        if is_cancelled():
            break
        try:
            measurement.measured.append(_measure(animation, library))
        except (CannotJudgeError, KeypointError, OSError) as error:
            measurement.not_judged.append((animation.name, _reason(error)))
        report(measurement)
    return measurement


def _measure(animation: Path, library: KeypointLibrary) -> Measured:
    if any(read_review(animation)):
        raise CannotJudgeError("already decided")
    scanned = scan_animation(animation)
    index = first_source_frame(scanned)
    if index is None:
        raise CannotJudgeError(why_no_source(scanned.frames))
    frame = scanned.frames[index]
    size = QImageReader(str(frame.files[SOURCE_LAYER])).size()
    if not size.isValid() or size.isEmpty():
        raise CannotJudgeError(f"cannot read {SOURCE_LAYER}")
    image_size = size.width(), size.height()
    boxes = tuple(shown_boxes(frame.path, library, image_size))
    return Measured(animation, frame, image_size, boxes)


def decide(measured: Sequence[Measured], limits: Limits) -> list[Decision]:
    """What becomes of the animations with these limits. Writes nothing."""
    return [Decision(m, judge(m.boxes, m.image_size, limits)) for m in measured]


def apply_decisions(
    decisions: Sequence[Decision],
    models_folder: Path,
    prompts_dir: Path,
    queue_dir: Path,
    rng: random.Random,
    report: Callable[[Summary], None] = lambda summary: None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> Summary:
    """Store the decisions and queue the prompts; for a worker thread.

    An animation decided about since it was measured is left as it is. A cancel stops it before
    the next one.
    """
    summary = Summary()
    library = KeypointLibrary(models_folder)
    for decision in decisions:
        if is_cancelled():
            summary.stopped = True
            break
        _apply(decision, library, prompts_dir, queue_dir, rng, summary)
        report(summary)
    return summary


def _apply(
    decision: Decision,
    library: KeypointLibrary,
    prompts_dir: Path,
    queue_dir: Path,
    rng: random.Random,
    summary: Summary,
) -> None:
    animation, why = decision.measured.animation, decision.why
    if any(read_review(animation)):
        summary.not_changed.append((animation.name, "already decided"))
        return
    review = Review(approved=not why, marked=bool(why))
    try:
        write_review(animation, review)
    except OSError as error:
        summary.not_changed.append((animation.name, _reason(error)))
        return
    summary.reviews[animation] = review
    if not why:
        summary.approved += 1
        problem, missing = _queue(decision.measured, library, prompts_dir, queue_dir, rng)
        if problem:
            summary.without_prompt.append((animation.name, problem))
        if missing:
            summary.incomplete_prompts.append((animation.name, missing))
        return
    summary.rejected += 1
    if why == NO_AIRCRAFT:
        summary.without_aircraft.append(animation.name)
    try:
        withdraw(animation, queue_dir)  # one added by hand
    except OSError as error:
        summary.still_queued.append((animation.name, _reason(error)))


def _queue(
    measured: Measured,
    library: KeypointLibrary,
    prompts_dir: Path,
    queue_dir: Path,
    rng: random.Random,
) -> tuple[str, str]:
    """Queue a prompt for the season.

    What went wrong, or nothing, and what the queued prompt does not say of the scene, or nothing.
    """
    name, frame = measured.animation.name, measured.frame
    folder = prompt_folder(name, prompts_dir)
    prompts = list_prompts(folder) if folder is not None else []
    if not prompts:
        return (f"no prompts in {folder}" if folder else "no known airport code in the name"), ""
    try:
        time = read_weather_time(frame.path)
        if time is None:
            return "no weather_time in the scene", ""
        template, season = pick_season_prompt(name, time, prompts, rng)
        if template is None:
            return f"no prompt for {season} in {folder}", ""
        scene, missing = prompt_scene(frame, library)
        added = add_prompt(template, frame.files[SOURCE_LAYER], time, queue_dir, scene)
        return added.problem, missing
    except (KeypointError, OSError, UnicodeDecodeError) as error:
        return _reason(error), ""
