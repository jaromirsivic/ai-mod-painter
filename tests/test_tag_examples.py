from __future__ import annotations

from itertools import combinations

import pytest

from ai_mod_painter.core.tag_expression import TagExpression, TagExpressionError
from ai_mod_painter.core.tags import TAGS
from ai_mod_painter.ui.tag_examples import EXAMPLES, MISTAKES, TagExamples

ALL_TAGS = [frozenset(c) for size in range(len(TAGS) + 1) for c in combinations(TAGS, size)]
WRITTEN = {text: description for _, rows in EXAMPLES for text, description in rows}


def found(text):
    expression = TagExpression(text)
    return {tags for tags in ALL_TAGS if expression.matches(tags)}


def test_every_example_finds_some_images_but_not_all():
    assert len(WRITTEN) == sum(len(rows) for _, rows in EXAMPLES)  # none is there twice
    for text in WRITTEN:
        assert 0 < len(found(text)) < len(ALL_TAGS), text


def test_the_examples_find_what_they_say():
    says = {
        "[1,2] and not (1 and 2)": lambda t: len(t & {1, 2}) == 1,
        "[1,2] and [4,5]": lambda t: t & {1, 2} and t & {4, 5},
        "[4,none]": lambda t: 4 in t or not t,
        "not [4,7] and not none": lambda t: t and not t & {4, 7},
        "1 and not [2,3,4,5,6,7,8,9]": lambda t: t == {1},
        "1 or 2 and 4": lambda t: 1 in t or t >= {2, 4},
        "not 1 and 4": lambda t: 4 in t and 1 not in t,
        "([1,2] and [3]) and (not([4,7]))": lambda t: 3 in t and t & {1, 2} and not t & {4, 7},
        "(1 and 2) or (1 and 3) or (2 and 3)": lambda t: len(t & {1, 2, 3}) > 1,
    }
    for text, fits in says.items():
        assert text in WRITTEN and found(text) == {tags for tags in ALL_TAGS if fits(tags)}, text


def test_the_same_is_the_same_as_the_example_before():
    texts = list(WRITTEN)
    same = [n for n, text in enumerate(texts) if WRITTEN[text].startswith("The same")]
    assert len(same) == 3
    for number in same:
        assert found(texts[number]) == found(texts[number - 1])


def test_the_mistakes_are_wrong_and_the_advice_is_right():
    for wrong, right in MISTAKES:
        with pytest.raises(TagExpressionError):
            TagExpression(wrong)
        TagExpression(right)


def test_the_window_shows_all_of_it(qtbot):
    window = TagExamples()
    qtbot.addWidget(window)
    text = window.text.toPlainText()
    for shown in (*WRITTEN, *WRITTEN.values(), *(wrong for wrong, _ in MISTAKES)):
        assert shown in text
    assert "“and” or “or” is missing before “2” (position 3)" in text
