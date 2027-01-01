from __future__ import annotations

import json
import os
import stat
from datetime import datetime, timedelta

import pytest

from ai_mod_painter.core.review import (
    CONFIG_NAME,
    Review,
    append_prompt_record,
    delete_folder,
    mark_prompts_removed,
    prompt_marks,
    queued_frames,
    read_approved,
    read_review,
    timestamp,
    write_review,
)

NOW = datetime(2026, 11, 24, 6, 35, 12, 345000)


def test_missing_or_broken_config_is_not_approved(tmp_path):
    assert not read_approved(tmp_path)
    (tmp_path / CONFIG_NAME).write_text("{not json", encoding="utf-8")
    assert not read_approved(tmp_path)
    (tmp_path / CONFIG_NAME).write_text("[true]", encoding="utf-8")
    assert not read_approved(tmp_path)
    (tmp_path / CONFIG_NAME).write_text('{"approved": "yes"}', encoding="utf-8")
    assert not read_approved(tmp_path)


def read(folder):
    return json.loads((folder / CONFIG_NAME).read_text(encoding="utf-8"))


def test_write_and_read_back_with_the_time_keeping_other_keys(tmp_path):
    (tmp_path / CONFIG_NAME).write_text('{"note": "keep me"}', encoding="utf-8")
    write_review(tmp_path, Review(approved=True), now=NOW)
    assert read_approved(tmp_path)
    assert read(tmp_path) == {
        "note": "keep me",
        "approved": True,
        "approved_changed_at": timestamp(NOW),
    }

    later = NOW + timedelta(minutes=5)
    write_review(tmp_path, Review(approved=False), now=later)
    assert not read_approved(tmp_path)
    assert read(tmp_path)["approved_changed_at"] == timestamp(later)
    assert sorted(p.name for p in tmp_path.iterdir()) == [CONFIG_NAME]  # no temp file left


def test_marked_for_deletion_is_kept_and_approved_wins(tmp_path):
    assert read_review(tmp_path) == Review()
    write_review(tmp_path, Review(approved=True), now=NOW)
    later = NOW + timedelta(minutes=5)
    write_review(tmp_path, Review(marked=True), now=later)
    assert read_review(tmp_path) == Review(marked=True)
    assert read(tmp_path) == {
        "approved": False,
        "approved_changed_at": timestamp(later),
        "marked_for_deletion": True,
        "marked_changed_at": timestamp(later),
    }
    (tmp_path / CONFIG_NAME).write_text(
        '{"approved": true, "marked_for_deletion": true}', encoding="utf-8"
    )
    assert read_review(tmp_path) == Review(approved=True)


def test_timestamp_is_local_iso_with_offset_to_the_second():
    text = timestamp(NOW)
    assert text.startswith("2026-11-24T06:35:12")
    assert datetime.fromisoformat(text).utcoffset() is not None


def test_prompt_records_are_appended(tmp_path):
    write_review(tmp_path, Review(approved=True), now=NOW)
    append_prompt_record(tmp_path, "convert_autumn.md", "frame3", "aaaa.md", now=NOW)
    append_prompt_record(tmp_path, "convert_winter.md", "frame0", "bbbb.md", now=NOW)
    data = read(tmp_path)
    assert data["approved"] is True
    assert data["prompts"] == [
        {
            "prompt": "convert_autumn.md",
            "frame": "frame3",
            "queued_at": timestamp(NOW),
            "queue_file": "aaaa.md",
        },
        {
            "prompt": "convert_winter.md",
            "frame": "frame0",
            "queued_at": timestamp(NOW),
            "queue_file": "bbbb.md",
        },
    ]


def test_prompt_marks_last_entry_of_each_frame_wins(tmp_path):
    assert prompt_marks(tmp_path) == {}
    append_prompt_record(tmp_path, "convert.md", "frame0", "a.md", now=NOW)
    append_prompt_record(tmp_path, "convert_winter.md", "frame3", "b.md", now=NOW)
    append_prompt_record(tmp_path, "convert_autumn.md", "frame0", "c.md", now=NOW)
    assert prompt_marks(tmp_path) == {"frame0": "convert_autumn.md", "frame3": "convert_winter.md"}


def test_prompt_marks_skip_broken_entries(tmp_path):
    (tmp_path / CONFIG_NAME).write_text(
        '{"prompts": [1, {"frame": "frame1"}, {"frame": "frame2", "prompt": "x.md"}]}',
        encoding="utf-8",
    )
    assert prompt_marks(tmp_path) == {"frame2": "x.md"}


def test_queued_frames_are_those_with_a_prompt_each_once(tmp_path):
    assert queued_frames(tmp_path) == []
    for frame in ("frame3", "frame0", "frame3"):
        append_prompt_record(tmp_path, "convert.md", frame, "a.md", now=NOW)
    assert queued_frames(tmp_path) == ["frame3", "frame0"]
    mark_prompts_removed(tmp_path, now=NOW)
    assert queued_frames(tmp_path) == []
    append_prompt_record(tmp_path, "convert.md", "frame1", "a.md", now=NOW)
    assert queued_frames(tmp_path) == ["frame1"]


def test_queued_frames_are_only_plain_folder_names(tmp_path):
    names = ["..", ".", "", ".. ", "../x", "x/y", str(tmp_path), 1, None, "frame.1"]
    config = {"prompts": [2, {}, *({"frame": name} for name in names)]}
    (tmp_path / CONFIG_NAME).write_text(json.dumps(config), encoding="utf-8")
    assert queued_frames(tmp_path) == ["frame.1"]


def test_write_into_a_missing_folder_raises(tmp_path):
    with pytest.raises(OSError):
        write_review(tmp_path / "missing", Review(approved=True))


def test_delete_folder_removes_everything_also_read_only_files(tmp_path):
    folder = tmp_path / "anim"
    (folder / "frame0").mkdir(parents=True)
    locked = folder / "frame0" / "render.png"
    locked.write_bytes(b"x")
    os.chmod(locked, stat.S_IREAD)
    delete_folder(folder)
    assert not folder.exists()


def test_delete_missing_folder_raises(tmp_path):
    with pytest.raises(OSError):
        delete_folder(tmp_path / "missing")
