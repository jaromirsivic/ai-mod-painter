from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from ai_mod_painter.core.animation_filter import (
    AnimationFacts,
    AnimationFilter,
    dump_filter,
    dump_saved,
    load_filter,
    load_saved,
)
from ai_mod_painter.core.tag_expression import TagExpression

A380, B747, CESSNA = "Airbus A380-861", "Boeing 747-400", "Cessna 182"
FACTS = AnimationFacts(
    airport="EGLL",
    flight="approach",
    aircraft=(A380, B747),
    main=B747,
    time=datetime(2020, 2, 10, 9, 30),
    measured=True,
    size=(300, 80),
    tags=frozenset({2, 5}),
)
FULL = AnimationFilter(
    airports=frozenset({"EGLL"}),
    flights=frozenset({"approach", "flyby"}),
    main=frozenset({B747}),
    aircraft=frozenset({A380, B747}),
    counts=frozenset({2}),
    min_width=300,
    min_height=80,
    tags=TagExpression("[2,none,9] and not 1"),
    days=((2, 1), (3, 31)),
    hours=((8, 0), (10, 0)),
)


def make(**used):
    return AnimationFilter(
        **{k: frozenset(v) if isinstance(v, set) else v for k, v in used.items()}
    )


def test_the_empty_filter_lets_everything_through():
    empty = AnimationFilter()
    assert not empty.is_active() and not empty.needs_files() and not empty.needs_sizes()
    assert empty.matches(AnimationFacts()) and empty.matches(FACTS)


@pytest.mark.parametrize(
    ("used", "fits"),
    [
        ({"airports": {"EGLL", "LKPR"}}, True),
        ({"airports": {"LKPR"}}, False),
        ({"flights": {"approach"}}, True),
        ({"flights": {"takeoff"}}, False),
        ({"main": {B747, CESSNA}}, True),
        ({"main": {A380}}, False),  # there, but not the main one
        ({"aircraft": {A380}}, True),
        ({"aircraft": {A380, B747}}, True),
        ({"aircraft": {A380, CESSNA}}, False),  # all of them must be there
        ({"counts": {2, 3}}, True),
        ({"counts": {1, 3}}, False),
        ({"min_width": 300}, True),
        ({"min_width": 301}, False),
        ({"min_height": 80}, True),
        ({"min_width": 1, "min_height": 81}, False),
        ({"tags": TagExpression("[1,2] and 5")}, True),
        ({"tags": TagExpression("2 and not 5")}, False),
        ({"tags": TagExpression("none")}, False),
        ({"days": ((2, 10), (2, 10))}, True),
        ({"days": ((2, 11), (12, 31))}, False),
        ({"days": ((11, 1), (2, 28))}, True),  # over the new year
        ({"days": ((11, 1), (2, 9))}, False),
        ({"hours": ((9, 30), (10, 0))}, True),
        ({"hours": ((8, 0), (9, 30))}, True),
        ({"hours": ((8, 0), (9, 29))}, False),
        ({"hours": ((22, 0), (9, 30))}, True),  # over midnight
        ({"hours": ((22, 0), (6, 0))}, False),
        ({"airports": {"EGLL"}, "tags": TagExpression("1")}, False),  # all fields must fit
    ],
)
def test_every_field(used, fits):
    chosen = make(**used)
    assert chosen.is_active()
    assert chosen.matches(FACTS) is fits


def test_three_or_more_aircraft_and_no_tags():
    many = make(counts={3})
    assert not many.matches(FACTS)
    assert many.matches(replace(FACTS, aircraft=(A380,) * 3))
    assert many.matches(replace(FACTS, aircraft=(A380,) * 5))
    untagged = make(tags=TagExpression("none"))
    assert not untagged.matches(FACTS) and untagged.matches(replace(FACTS, tags=frozenset()))


def test_an_animation_without_what_is_asked_for_does_not_fit():
    nothing = AnimationFacts()
    for name in ("airports", "main", "aircraft", "counts", "min_width", "days", "hours"):
        one = replace(AnimationFilter(), **{name: getattr(FULL, name)})
        assert not one.matches(nothing), name


def test_what_a_filter_needs_to_know():
    assert not make(airports={"EGLL"}, flights={"flyby"}).needs_files()
    tagged = make(tags=TagExpression("1"))
    assert tagged.needs_files() and not tagged.needs_sizes()
    assert make(min_height=5).needs_files() and make(min_height=5).needs_sizes()


def test_filters_are_saved_and_loaded():
    assert FULL.matches(FACTS)
    assert load_filter(dump_filter(FULL)) == FULL
    assert load_filter(dump_filter(AnimationFilter())) == AnimationFilter()
    leap = make(days=((2, 29), (2, 29)))
    saved = {"Ranní approach": FULL, "b": leap, "all": AnimationFilter()}
    assert load_saved(dump_saved(saved)) == saved


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "null",
        '{"airports": "EGLL"}',
        '{"airports": [1]}',
        '{"counts": [7]}',
        '{"tags": [1]}',
        '{"tags": ""}',
        '{"tags": "10"}',
        '{"min_width": -1}',
        '{"days": [[2, 30], [3, 1]]}',
        '{"hours": [[24, 0], [3, 1]]}',
        '{"hours": 5}',
        '{"color": 1}',
    ],
)
def test_a_text_that_is_no_filter_gives_the_empty_one(text):
    assert load_filter(text) == AnimationFilter()
    assert load_saved('{"bad": ' + (text or "0") + ', "good": {"min_width": 5}}') == (
        {"good": make(min_width=5)}
    )


def test_saved_filters_that_are_no_list_of_them():
    assert load_saved("") == load_saved("[1]") == load_saved("no") == {}
