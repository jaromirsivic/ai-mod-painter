"""Auto Approve: decides by the rectangles of the aircraft which animations are approved.

The rectangle is the one of Show rectangle. An animation is judged by its first frame with
``render.png``, the one S would queue. It fits when every aircraft in the image does:

- one whose rectangle is at most ``width`` x ``height`` must be entirely inside the image;
- of a larger one at most ``percent`` of the rectangle's area may be outside;
- no side of it may be further outside than ``top``, ``right``, ``bottom`` or ``left``.

An image without an aircraft does not fit. An animation that cannot be judged (no scene, no
model) is left as it is. One that fits is approved and gets a prompt as with S, any other is
marked for deletion. Nothing is deleted.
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
from ai_mod_painter.core.library import scan_animation
from ai_mod_painter.core.prompt_queue import (
    SOURCE_LAYER,
    add_prompt,
    first_source_frame,
    list_prompts,
    pick_season_prompt,
    prompt_folder,
    withdraw,
)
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
    not_judged: list[tuple[str, str]] = field(default_factory=list)
    """Left as they were, and why."""
    still_queued: list[tuple[str, str]] = field(default_factory=list)
    """Marked for deletion, but an earlier prompt could not be taken out of the queue, and why."""
    stopped: bool = False

    @property
    def done(self) -> int:
        return self.approved + self.rejected + len(self.not_judged)


def _reason(error: Exception) -> str:
    return str(getattr(error, "strerror", None) or error)


class AutoApprover:
    """Judges animations one by one and stores the decisions; for a worker thread."""

    def __init__(
        self,
        limits: Limits,
        models_folder: Path,
        prompts_dir: Path,
        queue_dir: Path,
        rng: random.Random,
    ) -> None:
        self._limits = limits
        self._library = KeypointLibrary(models_folder)
        self._prompts_dir, self._queue_dir, self._rng = prompts_dir, queue_dir, rng

    def run(
        self,
        animations: Sequence[Path],
        report: Callable[[Summary], None] = lambda summary: None,
        is_cancelled: Callable[[], bool] = lambda: False,
    ) -> Summary:
        """Decide about every gray animation. A cancel stops it before the next one."""
        summary = Summary()
        for animation in animations:
            if is_cancelled():
                summary.stopped = True
                break
            try:
                self._decide(animation, summary)
            except (CannotJudgeError, KeypointError, OSError) as error:
                summary.not_judged.append((animation.name, _reason(error)))
            report(summary)
        return summary

    def _decide(self, animation: Path, summary: Summary) -> None:
        if any(read_review(animation)):
            raise CannotJudgeError("already decided")
        scanned = scan_animation(animation)
        index = first_source_frame(scanned)
        if index is None:
            raise CannotJudgeError(f"no frame with {SOURCE_LAYER}")
        frame = scanned.frames[index]
        source = frame.files[SOURCE_LAYER]
        size = QImageReader(str(source)).size()
        if not size.isValid() or size.isEmpty():
            raise CannotJudgeError(f"cannot read {SOURCE_LAYER}")
        image_size = size.width(), size.height()
        why = judge(shown_boxes(frame.path, self._library, image_size), image_size, self._limits)

        review = Review(approved=not why, marked=bool(why))
        write_review(animation, review)
        summary.reviews[animation] = review
        if not why:
            summary.approved += 1
            problem = self._queue(animation, frame.path, source)
            if problem:
                summary.without_prompt.append((animation.name, problem))
            return
        summary.rejected += 1
        if why == NO_AIRCRAFT:
            summary.without_aircraft.append(animation.name)
        try:
            withdraw(animation, self._queue_dir)  # one added by hand
        except OSError as error:
            summary.still_queued.append((animation.name, _reason(error)))

    def _queue(self, animation: Path, frame: Path, source: Path) -> str:
        """Queue a prompt for the season; what went wrong, or nothing."""
        folder = prompt_folder(animation.name, self._prompts_dir)
        prompts = list_prompts(folder) if folder is not None else []
        if not prompts:
            return f"no prompts in {folder}" if folder else "no known airport code in the name"
        try:
            time = read_weather_time(frame)
            if time is None:
                return "no weather_time in the scene"
            template, season = pick_season_prompt(animation.name, time, prompts, self._rng)
            if template is None:
                return f"no prompt for {season} in {folder}"
            return add_prompt(template, source, time, self._queue_dir).problem
        except (KeypointError, OSError, UnicodeDecodeError) as error:
            return _reason(error)
