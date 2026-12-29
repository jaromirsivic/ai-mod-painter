from __future__ import annotations

import json

import pytest

from ai_mod_painter.core.tags import (
    TAGS_NAME,
    TagsError,
    add_grade,
    animation_tags,
    clear_tags,
    read_tags,
    toggle_tag,
)


def entries(*tags):
    return [{"name": "grade", "value": tag} for tag in tags]


def saved(folder):
    return json.loads((folder / TAGS_NAME).read_text(encoding="utf-8"))


def test_tags_are_switched_on_and_off_independently(tmp_path):
    assert read_tags(tmp_path) == frozenset()
    assert toggle_tag(tmp_path, 9) == {9}
    assert toggle_tag(tmp_path, 1) == read_tags(tmp_path) == {1, 9}
    assert toggle_tag(tmp_path, 3) == {1, 3, 9}
    assert saved(tmp_path) == entries(1, 3, 9)
    assert toggle_tag(tmp_path, 1) == read_tags(tmp_path) == {3, 9}
    assert saved(tmp_path) == entries(3, 9)


def test_all_nine_and_the_file_goes_with_the_last_one(tmp_path):
    for tag in range(1, 10):
        toggle_tag(tmp_path, tag)
    assert read_tags(tmp_path) == set(range(1, 10))
    for tag in range(1, 10):
        toggle_tag(tmp_path, tag)
    assert list(tmp_path.iterdir()) == []


def test_all_are_taken_away_at_once(tmp_path):
    toggle_tag(tmp_path, 2)
    toggle_tag(tmp_path, 5)
    assert clear_tags(tmp_path) == frozenset() and list(tmp_path.iterdir()) == []
    clear_tags(tmp_path)  # nothing to take away
    assert list(tmp_path.iterdir()) == []


def test_other_entries_are_kept_behind_the_tags(tmp_path):
    others = [{"name": "weather", "value": "mlha"}, "odd"]
    (tmp_path / TAGS_NAME).write_text(json.dumps(others), encoding="utf-8")
    toggle_tag(tmp_path, 4)
    toggle_tag(tmp_path, 2)
    assert saved(tmp_path) == [*entries(2, 4), *others]
    clear_tags(tmp_path)
    assert saved(tmp_path) == others


@pytest.mark.parametrize("content", ["no json", "", '{"grade": 2}', "5", "null"])
@pytest.mark.parametrize(
    "change",
    [lambda folder: toggle_tag(folder, 1), lambda folder: add_grade(folder, 1), clear_tags],
)
def test_a_file_with_other_content_is_never_overwritten(tmp_path, content, change):
    path = tmp_path / TAGS_NAME
    path.write_text(content, encoding="utf-8")
    assert read_tags(tmp_path) == frozenset()
    with pytest.raises(TagsError, match=TAGS_NAME):
        change(tmp_path)
    assert path.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("value", [0, 10, "2", 2.0, True, None, [2]])
def test_an_odd_value_is_no_tag_and_goes_away(tmp_path, value):
    text = json.dumps(entries(value, 7))
    (tmp_path / TAGS_NAME).write_text(text, encoding="utf-8")
    assert read_tags(tmp_path) == {7}
    assert toggle_tag(tmp_path, 2) == {2, 7} and saved(tmp_path) == entries(2, 7)


@pytest.mark.parametrize("tag", [0, 10])
def test_only_1_to_9_are_written(tmp_path, tag):
    with pytest.raises(ValueError):
        toggle_tag(tmp_path, tag)
    assert list(tmp_path.iterdir()) == []


def test_an_animation_has_the_tags_of_its_first_tagged_frame(tmp_path):
    for name in ("frame1", "frame2", "frame10"):
        (tmp_path / name).mkdir()
    (tmp_path / "ai-mod-config.json").write_text("{}", encoding="utf-8")
    assert animation_tags(tmp_path) == frozenset()
    toggle_tag(tmp_path / "frame10", 3)
    assert animation_tags(tmp_path) == {3}
    toggle_tag(tmp_path / "frame2", 1)
    toggle_tag(tmp_path / "frame2", 8)
    assert animation_tags(tmp_path) == {1, 8}
    assert animation_tags(tmp_path / "missing") == frozenset()


def test_a_grade_is_only_given_to_an_image_without_one(tmp_path):
    others = [{"name": "weather", "value": "mlha"}]
    (tmp_path / TAGS_NAME).write_text(json.dumps(entries(5) + others), encoding="utf-8")
    assert add_grade(tmp_path, 2)
    assert saved(tmp_path) == [*entries(2, 5), *others]
    before = (tmp_path / TAGS_NAME).read_bytes()
    assert not add_grade(tmp_path, 2) and not add_grade(tmp_path, 3)
    assert (tmp_path / TAGS_NAME).read_bytes() == before


def test_an_unsure_grade_comes_with_the_tag_4(tmp_path):
    (tmp_path / TAGS_NAME).write_text(json.dumps(entries(5)), encoding="utf-8")
    assert add_grade(tmp_path, 1, sure=False)
    assert saved(tmp_path) == entries(1, 4, 5)
    assert not add_grade(tmp_path, 2, sure=True)
    assert saved(tmp_path) == entries(1, 4, 5)


def test_the_grade_of_an_unreal_photo_comes_with_the_tag_5(tmp_path):
    assert add_grade(tmp_path, 1, unreal=True)
    assert saved(tmp_path) == entries(1, 5)


@pytest.mark.parametrize("grade", [0, 4])
def test_only_1_to_3_are_grades(tmp_path, grade):
    with pytest.raises(ValueError):
        add_grade(tmp_path, grade)
    assert list(tmp_path.iterdir()) == []
