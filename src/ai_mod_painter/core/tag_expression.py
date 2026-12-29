"""The expression the filter compares the tags of an image with, such as ``[1,2] and not 4``.

- ``3``: the image has the tag 3.
- ``[1,2]``: it has at least one of these tags. ``none`` may stand in the list too.
- ``none``: it has no tag.
- ``not``, ``and``, ``or`` and round brackets. ``not`` binds the most and ``or`` the least.

Upper and lower case are the same, and spaces are needed only between two words.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ai_mod_painter.core.tags import TAGS, Tags

MAX_DEPTH = 20
"""Round brackets inside each other."""
LONGEST_QUOTE = 12

_TOKEN = re.compile(r"\d+|[^\W\d_]+|\S")
_END = ""

Test = Callable[[Tags], bool]


class TagExpressionError(ValueError):
    """A text that is no expression; the message is for the user."""


@dataclass(frozen=True)
class TagExpression:
    """Raises ``TagExpressionError`` for a text that is none. Equal texts are equal."""

    text: str
    _test: Test = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        text = self.text.strip()
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "_test", _Parser(text).parse())

    def matches(self, tags: Tags) -> bool:
        return self._test(tags)


def _has(tag: int) -> Test:
    return lambda tags: tag in tags


def _has_none(tags: Tags) -> bool:
    return not tags


def _not(test: Test) -> Test:
    return lambda tags: not test(tags)


def _all(tests: list[Test]) -> Test:
    return tests[0] if len(tests) == 1 else lambda tags: all(test(tags) for test in tests)


def _any(tests: list[Test]) -> Test:
    return tests[0] if len(tests) == 1 else lambda tags: any(test(tags) for test in tests)


class _Parser:
    def __init__(self, text: str) -> None:
        self._tokens = [(m.group().lower(), m.start() + 1) for m in _TOKEN.finditer(text)]
        self._tokens.append((_END, 0))
        self._next = 0
        self._depth = 0

    def parse(self) -> Test:
        test = self._or()
        if self._token == ")":
            raise self._error("“)” without “(”")
        if self._token == ",":
            raise self._error("a list needs square brackets, as in [1,2]")
        if self._token != _END:
            raise self._error(f"“and” or “or” is missing before {self._quoted()}")
        return test

    # --- tokens ------------------------------------------------------------------------

    @property
    def _token(self) -> str:
        return self._tokens[self._next][0]

    def _take(self, token: str) -> bool:
        if self._token != token:
            return False
        self._next += 1
        return True

    def _quoted(self) -> str:
        token = self._token
        return f"“{token if len(token) <= LONGEST_QUOTE else token[:LONGEST_QUOTE] + '…'}”"

    def _error(self, message: str) -> TagExpressionError:
        place = "at the end" if self._token == _END else f"position {self._tokens[self._next][1]}"
        return TagExpressionError(f"{message} ({place})")

    # --- grammar -----------------------------------------------------------------------

    def _or(self) -> Test:
        tests = [self._and()]
        while self._take("or"):
            tests.append(self._and())
        return _any(tests)

    def _and(self) -> Test:
        tests = [self._not()]
        while self._take("and"):
            tests.append(self._not())
        return _all(tests)

    def _not(self) -> Test:
        negative = False
        while self._take("not"):
            negative = not negative
        test = self._group()
        return _not(test) if negative else test

    def _group(self) -> Test:
        if self._take("["):
            return self._list()
        if self._token != "(":
            return self._tag()
        if self._depth == MAX_DEPTH:
            raise self._error("too many brackets inside each other")
        self._next += 1
        self._depth += 1
        test = self._or()
        if not self._take(")"):
            raise self._error("“)” is missing")
        self._depth -= 1
        return test

    def _list(self) -> Test:
        tests = [self._tag()]
        while self._take(","):
            tests.append(self._tag())
        if not self._take("]"):
            raise self._error("a list needs “,” between the tags and “]” behind them")
        return _any(tests)

    def _tag(self) -> Test:
        token = self._token
        if token == "none":
            self._next += 1
            return _has_none
        if not (token.isascii() and token.isdigit()):
            before = "" if token == _END else f" before {self._quoted()}"
            raise self._error(f"a tag is missing{before}")
        # Compared as texts: a number can be too long for ``int``.
        tag = next((tag for tag in TAGS if str(tag) == token), None)
        if tag is None:
            raise self._error(f"there is no tag {self._quoted()}, only {TAGS[0]} to {TAGS[-1]}")
        self._next += 1
        return _has(tag)
