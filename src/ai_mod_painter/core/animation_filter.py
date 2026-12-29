"""The filter of the animation list: which animations it shows.

A filter compares what is known about an animation (``AnimationFacts``, gathered by
``animation_index.py``). An empty field does not limit anything. Of several values in a field
one is enough, except for the aircraft in the image: all of them must be there. The tags are
compared with an expression (``tag_expression.py``). All fields must fit. An animation without
something a used field asks for does not fit.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, replace
from datetime import datetime

from ai_mod_painter.core.tag_expression import TagExpression

MANY_AIRCRAFT = 3
"""The value among ``AnimationFilter.counts`` for this many aircraft or more."""

Day = tuple[int, int]
"""Month and day."""
Clock = tuple[int, int]
"""Hour and minute."""


@dataclass(frozen=True)
class AnimationFacts:
    """What the filter knows about an animation."""

    airport: str | None = None
    flight: str | None = None
    """The type of the flight: approach, takeoff, flyby."""
    frames: tuple[str, ...] = ()
    """The names of the frame folders with images; the first one gives the rest."""
    scene_mtime: int | None = None
    """The modification time of its ``scene.json``; ``None`` without a usable one."""
    aircraft: tuple[str, ...] | None = None
    """The type of every aircraft of the scene."""
    main: str | None = None
    """The type of the aircraft the picture was made of."""
    time: datetime | None = None
    """The local time of the scene."""
    measured: bool = False
    """``size`` is known, or known to be missing."""
    size: tuple[int, int] | None = None
    """Width and height of the main aircraft within the image, in pixels."""
    tags: frozenset[int] = frozenset()


@dataclass(frozen=True)
class AnimationFilter:
    airports: frozenset[str] = frozenset()
    flights: frozenset[str] = frozenset()
    main: frozenset[str] = frozenset()
    aircraft: frozenset[str] = frozenset()
    counts: frozenset[int] = frozenset()
    min_width: int = 0
    min_height: int = 0
    tags: TagExpression | None = None
    days: tuple[Day, Day] | None = None
    """From and to, both included; from November to February goes over the new year."""
    hours: tuple[Clock, Clock] | None = None
    """From and to, both included; it may go over midnight."""

    def is_active(self) -> bool:
        return self != AnimationFilter()

    def needs_sizes(self) -> bool:
        return self.min_width > 0 or self.min_height > 0

    def needs_files(self) -> bool:
        """Something else than the airport and the flight, which are in the folder's name."""
        return replace(self, airports=frozenset(), flights=frozenset()).is_active()

    def matches(self, facts: AnimationFacts) -> bool:
        return (
            (not self.airports or facts.airport in self.airports)
            and (not self.flights or facts.flight in self.flights)
            and (not self.main or facts.main in self.main)
            and (not self.aircraft or self.aircraft <= set(facts.aircraft or ()))
            and (not self.counts or self._count_fits(facts))
            and (not self.needs_sizes() or self._size_fits(facts))
            and (self.tags is None or self.tags.matches(facts.tags))
            and (self.days is None or self._day_fits(facts))
            and (self.hours is None or self._hour_fits(facts))
        )

    def _count_fits(self, facts: AnimationFacts) -> bool:
        if facts.aircraft is None:
            return False
        return min(len(facts.aircraft), MANY_AIRCRAFT) in self.counts

    def _size_fits(self, facts: AnimationFacts) -> bool:
        if facts.size is None:
            return False
        return facts.size[0] >= self.min_width and facts.size[1] >= self.min_height

    def _day_fits(self, facts: AnimationFacts) -> bool:
        return facts.time is not None and _within(self.days, (facts.time.month, facts.time.day))

    def _hour_fits(self, facts: AnimationFacts) -> bool:
        return facts.time is not None and _within(self.hours, (facts.time.hour, facts.time.minute))


def _within(limits: tuple, value: tuple[int, int]) -> bool:
    first, last = limits
    if first <= last:
        return first <= value <= last
    return value >= first or value <= last


# --- saving ---------------------------------------------------------------------------------


def _to_plain(chosen: AnimationFilter) -> dict:
    """The used fields, as JSON knows them."""
    plain = {}
    for item in fields(AnimationFilter):
        value = getattr(chosen, item.name)
        if value == item.default:
            continue
        if isinstance(value, frozenset):
            value = sorted(value)
        elif isinstance(value, TagExpression):
            value = value.text
        plain[item.name] = value
    return plain


def _names(value: object) -> frozenset[str]:
    if not isinstance(value, list) or not all(isinstance(name, str) for name in value):
        raise ValueError
    return frozenset(value)


def _numbers(allowed: range) -> Callable[[object], frozenset[int]]:
    def read(value: object) -> frozenset[int]:
        if not isinstance(value, list) or not all(type(n) is int and n in allowed for n in value):
            raise ValueError
        return frozenset(value)

    return read


def _pixels(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError
    return value


def _expression(value: object) -> TagExpression:
    if not isinstance(value, str):
        raise ValueError
    return TagExpression(value)


def _limits(check: Callable[[int, int], object]) -> Callable[[object], tuple]:
    def read(value: object) -> tuple:
        (a, b), (c, d) = value  # type: ignore[misc]
        check(a, b)
        check(c, d)
        return (a, b), (c, d)

    return read


_READERS: dict[str, Callable] = {
    "airports": _names,
    "flights": _names,
    "main": _names,
    "aircraft": _names,
    "counts": _numbers(range(1, MANY_AIRCRAFT + 1)),
    "min_width": _pixels,
    "min_height": _pixels,
    "tags": _expression,
    "days": _limits(lambda month, day: datetime(2020, month, day)),  # with 29 February
    "hours": _limits(lambda hour, minute: datetime(2020, 1, 1, hour, minute)),
}


def _from_plain(plain: object) -> AnimationFilter:
    """Raises ``ValueError`` or ``TypeError`` for anything ``_to_plain`` does not make."""
    if not isinstance(plain, dict) or not plain.keys() <= _READERS.keys():
        raise ValueError
    return AnimationFilter(**{name: _READERS[name](value) for name, value in plain.items()})


def dump_filter(chosen: AnimationFilter) -> str:
    return json.dumps(_to_plain(chosen))


def load_filter(text: str) -> AnimationFilter:
    """The saved filter; the empty one for a text that is none."""
    try:
        return _from_plain(json.loads(text))
    except (ValueError, TypeError):
        return AnimationFilter()


def dump_saved(saved: Mapping[str, AnimationFilter]) -> str:
    return json.dumps({name: _to_plain(chosen) for name, chosen in saved.items()})


def load_saved(text: str) -> dict[str, AnimationFilter]:
    """The filters saved under a name; those that cannot be read are left out."""
    try:
        plain = json.loads(text)
    except ValueError:
        return {}
    saved = {}
    for name, value in plain.items() if isinstance(plain, dict) else ():
        try:
            saved[name] = _from_plain(value)
        except (ValueError, TypeError):
            continue
    return saved
