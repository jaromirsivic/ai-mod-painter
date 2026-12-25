from __future__ import annotations

import json
import os

import pytest

from ai_mod_painter.core.manual_keypoints import (
    MANUAL_FILE,
    Manual,
    ManualError,
    ManualPoint,
    has_changes,
    read_manual,
    write_manual,
)

SIZE = (1672, 941)
TIP, ROOT = ("aircraft-16", "WINGRIGHT_3"), ("aircraft-16", "WINGRIGHT_0")
OTHER = ("aircraft-2", "WINGRIGHT_3")


def test_the_points_are_written_by_aircraft_and_read_back(tmp_path):
    points = {
        TIP: ManualPoint(897.3124, 490.7256, True),
        OTHER: ManualPoint(-12.0, 1000.5, None),
        ROOT: ManualPoint(1.0, 2.0, False),
    }
    manual = read_manual(tmp_path, SIZE).with_points(points, SIZE)
    write_manual(tmp_path, manual)
    assert os.listdir(tmp_path) == [MANUAL_FILE]
    text = (tmp_path / MANUAL_FILE).read_text(encoding="utf-8")
    assert json.loads(text) == {
        "image_size": [1672, 941],
        "aircraft": [
            {
                "id": "aircraft-16",
                "keypoints": [
                    {"name": "WINGRIGHT_3", "x": 897.312, "y": 490.726, "visible": True},
                    {"name": "WINGRIGHT_0", "x": 1.0, "y": 2.0, "visible": False},
                ],
            },
            {
                "id": "aircraft-2",
                "keypoints": [{"name": "WINGRIGHT_3", "x": -12.0, "y": 1000.5, "visible": None}],
            },
        ],
    }
    assert '        {"name": "WINGRIGHT_0", "x": 1.0, "y": 2.0, "visible": false}\n' in text
    assert read_manual(tmp_path, (4, 4)) == manual  # the size of the file counts


def test_the_file_goes_away_with_its_last_point(tmp_path):
    manual = Manual(SIZE).with_points({TIP: ManualPoint(1, 2, True)}, SIZE)
    write_manual(tmp_path, manual)
    write_manual(tmp_path, manual.without({TIP, ROOT}))
    assert os.listdir(tmp_path) == []
    write_manual(tmp_path, Manual(SIZE))  # nothing to remove
    assert read_manual(tmp_path, SIZE) == Manual(SIZE)


def test_points_are_scaled_to_the_image_shown_and_back():
    manual = Manual((100, 50)).with_points({TIP: ManualPoint(20, 30, True)}, (200, 150))
    assert manual.points[TIP] == ManualPoint(10, 10, True)
    assert manual.points_in((400, 100)) == {TIP: ManualPoint(40, 20, True)}


GOOD = {"name": "A", "x": 1, "y": 2.5, "visible": True}


def data(*keypoints, **changes):
    aircraft = [{"id": "a", "keypoints": list(keypoints)}]
    return json.dumps({"image_size": [4, 4], "aircraft": aircraft, **changes})


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "[]",
        "{}",
        data(GOOD, image_size=[4, 0]),
        data(GOOD, image_size=None),
        data(GOOD, more=1),
        data(GOOD, GOOD),
        data({**GOOD, "r": 3}),
        data({**GOOD, "x": "1"}),
        data({**GOOD, "x": float("nan")}),
        data({**GOOD, "name": 1}),
        data({**GOOD, "visible": 1}),
        data({"name": "A"}),
    ],
)
def test_a_file_with_other_content_is_refused(tmp_path, text):
    (tmp_path / MANUAL_FILE).write_text(text, encoding="utf-8")
    with pytest.raises(ManualError, match=MANUAL_FILE):
        read_manual(tmp_path, SIZE)


def test_an_animation_has_changes_when_any_frame_has_a_changed_point(tmp_path):
    for name in ("frame1", "frame2", "frame10"):
        (tmp_path / name).mkdir()
    (tmp_path / "animation.json").write_text("{}", encoding="utf-8")
    assert not has_changes(tmp_path) and not has_changes(tmp_path / "missing")
    (tmp_path / "frame1" / MANUAL_FILE).write_text("[]", encoding="utf-8")  # not ours
    (tmp_path / "frame2" / MANUAL_FILE).write_text(data(), encoding="utf-8")  # no point
    assert not has_changes(tmp_path)
    manual = Manual(SIZE).with_points({TIP: ManualPoint(1, 2, True)}, SIZE)
    write_manual(tmp_path / "frame10", manual)
    assert has_changes(tmp_path)
    write_manual(tmp_path / "frame10", manual.without({TIP}))
    assert not has_changes(tmp_path)


def test_a_failed_write_keeps_the_file(tmp_path, monkeypatch):
    manual = Manual(SIZE).with_points({TIP: ManualPoint(1, 2, True)}, SIZE)
    write_manual(tmp_path, manual)

    def fail(*_args):
        raise PermissionError("no")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        write_manual(tmp_path, manual.without({TIP}).with_points({ROOT: manual.points[TIP]}, SIZE))
    assert read_manual(tmp_path, SIZE) == manual
