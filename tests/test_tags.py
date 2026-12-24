from __future__ import annotations

import json

import pytest

from ai_mod_painter.core.tags import (
    TAGS_NAME,
    TagsError,
    animation_grade,
    read_grade,
    write_grade,
)


def saved(folder):
    return json.loads((folder / TAGS_NAME).read_text(encoding="utf-8"))


def test_a_grade_is_stored_changed_and_taken_away_with_the_file(tmp_path):
    assert read_grade(tmp_path) is None
    write_grade(tmp_path, 1)
    assert saved(tmp_path) == [{"name": "grade", "value": 1}] and read_grade(tmp_path) == 1
    write_grade(tmp_path, 3)
    assert saved(tmp_path) == [{"name": "grade", "value": 3}]
    write_grade(tmp_path, None)
    assert read_grade(tmp_path) is None and list(tmp_path.iterdir()) == []
    write_grade(tmp_path, None)  # nothing to take away
    assert list(tmp_path.iterdir()) == []


def test_other_tags_are_kept_and_the_grade_is_the_first(tmp_path):
    others = [{"name": "weather", "value": "mlha"}, "odd"]
    (tmp_path / TAGS_NAME).write_text(json.dumps(others), encoding="utf-8")
    write_grade(tmp_path, 2)
    assert saved(tmp_path) == [{"name": "grade", "value": 2}, *others]
    write_grade(tmp_path, None)
    assert saved(tmp_path) == others


@pytest.mark.parametrize("content", ["no json", "", '{"grade": 2}', "5", "null"])
@pytest.mark.parametrize("grade", [1, None])
def test_a_file_with_other_content_is_never_overwritten(tmp_path, content, grade):
    path = tmp_path / TAGS_NAME
    path.write_text(content, encoding="utf-8")
    assert read_grade(tmp_path) is None
    with pytest.raises(TagsError, match=TAGS_NAME):
        write_grade(tmp_path, grade)
    assert path.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("value", [0, 4, "2", 2.0, True, None])
def test_an_odd_value_is_no_grade_and_can_be_replaced(tmp_path, value):
    text = json.dumps([{"name": "grade", "value": value}])
    (tmp_path / TAGS_NAME).write_text(text, encoding="utf-8")
    assert read_grade(tmp_path) is None
    write_grade(tmp_path, 2)
    assert read_grade(tmp_path) == 2


def test_only_the_known_grades_are_written(tmp_path):
    with pytest.raises(ValueError):
        write_grade(tmp_path, 4)
    assert list(tmp_path.iterdir()) == []


def test_an_animation_has_the_grade_of_its_first_graded_frame(tmp_path):
    for name in ("frame1", "frame2", "frame10"):
        (tmp_path / name).mkdir()
    (tmp_path / "ai-mod-config.json").write_text("{}", encoding="utf-8")
    assert animation_grade(tmp_path) is None
    write_grade(tmp_path / "frame10", 3)
    assert animation_grade(tmp_path) == 3
    write_grade(tmp_path / "frame2", 1)
    assert animation_grade(tmp_path) == 1
    assert animation_grade(tmp_path / "missing") is None
