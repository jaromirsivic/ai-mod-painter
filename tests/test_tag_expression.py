from __future__ import annotations

import pytest

from ai_mod_painter.core.tag_expression import MAX_DEPTH, TagExpression, TagExpressionError


def found(text, *images):
    """Those of the images, given as strings of their tags, that fit."""
    expression = TagExpression(text)
    return [tags for tags in images if expression.matches(frozenset(map(int, tags)))]


@pytest.mark.parametrize(
    ("text", "fits"),
    [
        ("3", ["3", "13", "134", "37"]),
        ("none", [""]),
        ("not none", ["1", "3", "13", "134", "4", "37"]),
        ("not 3", ["", "1", "4"]),
        ("not not 3", ["3", "13", "134", "37"]),
        ("[1,4]", ["1", "13", "134", "4"]),
        ("[4, none]", ["", "134", "4"]),
        ("1 and 3", ["13", "134"]),
        ("1 or 4", ["1", "13", "134", "4"]),
        ("1 or 3 and 4", ["1", "13", "134"]),  # and before or
        ("4 and 3 or 1", ["1", "13", "134"]),
        ("(1 or 3) and 4", ["134"]),
        ("not 1 and 3", ["3", "37"]),  # not before and
        ("not (1 and 3)", ["", "1", "3", "4", "37"]),
        ("not 1 or 3", ["", "3", "13", "134", "4", "37"]),
        ("([1,2] and [3]) and (not([4,7]))", ["13"]),
        ("(1 or 2) and 3 and not (4 or 7)", ["13"]),
        (" NOT(1)AND 3 ", ["3", "37"]),
        ("1or 4", ["1", "13", "134", "4"]),
    ],
)
def test_what_fits(text, fits):
    assert found(text, "", "1", "3", "13", "134", "4", "37") == fits


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "a tag is missing (at the end)"),
        ("1 and", "a tag is missing (at the end)"),
        ("and 1", "a tag is missing before “and” (position 1)"),
        ("not", "a tag is missing (at the end)"),
        ("()", "a tag is missing before “)” (position 2)"),
        ("[]", "a tag is missing before “]” (position 2)"),
        ("[1,]", "a tag is missing before “]” (position 4)"),
        ("[1", "a list needs “,” between the tags and “]” behind them (at the end)"),
        ("[1 or 2]", "a list needs “,” between the tags and “]” behind them (position 4)"),
        ("(1 or 2", "“)” is missing (at the end)"),
        ("1)", "“)” without “(” (position 2)"),
        ("1, 2", "a list needs square brackets, as in [1,2] (position 2)"),
        ("1 2", "“and” or “or” is missing before “2” (position 3)"),
        ("10", "there is no tag “10”, only 1 to 9 (position 1)"),
        ("[1,0]", "there is no tag “0”, only 1 to 9 (position 4)"),
        ("9" * 5000, "there is no tag “999999999999…”, only 1 to 9 (position 1)"),
        ("1 & 2", "“and” or “or” is missing before “&” (position 3)"),
        ("good", "a tag is missing before “good” (position 1)"),
        ("²", "a tag is missing before “²” (position 1)"),
    ],
)
def test_what_is_wrong_is_said(text, message):
    with pytest.raises(TagExpressionError) as error:
        TagExpression(text)
    assert str(error.value) == message


def test_brackets_inside_each_other_have_a_limit():
    assert found("(" * MAX_DEPTH + "1" + ")" * MAX_DEPTH, "1", "2") == ["1"]
    assert found(" or ".join(["(1)"] * 3 * MAX_DEPTH), "1", "2") == ["1"]
    with pytest.raises(TagExpressionError, match="too many brackets"):
        TagExpression("(" * 100_000)
    assert found("not " * 100_000 + "1", "1", "2") == ["1"]


def test_equal_texts_are_equal():
    assert TagExpression(" 1 or 2 ") == TagExpression("1 or 2") != TagExpression("[1,2]")
    assert len({TagExpression("1"), TagExpression("1")}) == 1
