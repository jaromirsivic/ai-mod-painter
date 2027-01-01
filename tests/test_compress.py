from __future__ import annotations

import errno
import json
import os
import shutil
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QCheckBox, QComboBox, QMessageBox

from ai_mod_painter.core import compress, export, jxl
from ai_mod_painter.core.compress import (
    IMAGES,
    INFO_FILE,
    CompressError,
    NoPhotoError,
    compress_animation,
    compress_animations,
    read_compressed,
    read_small_depth,
)
from ai_mod_painter.core.custom_weather import CUSTOM_WEATHER_NAME
from ai_mod_painter.core.depth import distances_m
from ai_mod_painter.core.export import DATA_DIR, ExportError, export_animation, export_animations
from ai_mod_painter.core.frame_pictures import PictureError
from ai_mod_painter.core.image_cache import decode
from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.library import scan_animation
from ai_mod_painter.core.prompt_queue import FRAME_PROMPT_NAME
from ai_mod_painter.core.review import append_prompt_record
from ai_mod_painter.core.tags import toggle_tag
from ai_mod_painter.ui.animations_dialog import Phase
from ai_mod_painter.ui.compress_dialog import time_left
from ai_mod_painter.ui.main_window import MainWindow
from tests.conftest import make_image
from tests.test_export import (  # noqa: F401  (fixtures)
    NAMES,
    SIZE,
    built_viewer,
    content,
    index_of,
    models,
    root,
    target,
)
from tests.test_jxl import boxes

NEW = {*IMAGES, "z.jxl", INFO_FILE}


def files_of(folder):
    """Everything below a folder, by its path."""
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def library(models):  # noqa: F811
    return KeypointLibrary(models)


@pytest.fixture
def one(root):  # noqa: F811
    return root / NAMES[0]


# --- one animation -----------------------------------------------------------------------


def test_the_png_images_become_five_files(one, library):
    frame = one / "frame20"
    toggle_tag(frame, 3)
    for name in (FRAME_PROMPT_NAME, CUSTOM_WEATHER_NAME):
        (frame / name).write_text("of the photo", encoding="utf-8")
    make_image(frame / "render_scene.png", SIZE)
    before = files_of(one)
    depth = distances_m(decode(frame / "render.z.png"))
    images = sum(len(data) for path, data in before.items() if path.suffix == ".png")

    saved = compress_animation(one, library)
    after = files_of(one)
    others = {"scene.json", "tags.json", FRAME_PROMPT_NAME, CUSTOM_WEATHER_NAME}
    assert {p.name for p in frame.iterdir()} == {*others, *NEW}
    kept = {path: data for path, data in before.items() if path.suffix != ".png"}
    assert {path: after[path] for path in kept} == kept
    assert saved == images - sum(len((frame / name).read_bytes()) for name in NEW)

    assert np.array_equal(distances_m(decode(frame / "render.z.jxl")), depth)
    small = distances_m(decode(frame / "z.jxl"))
    assert small.shape == (5, 10) and np.array_equal(small, depth[::4, ::4])
    photo = jxl.decode((frame / "render-photo.jxl").read_bytes())
    assert np.abs(photo[..., :3].astype(int) - (200, 100, 50)).max() <= 6
    seen = read_compressed(frame)
    assert seen.missing == (0, 0)
    assert seen.rectangles == {"aircraft-1": (8, 4, 20, 12), "aircraft-0": (2, 4, 8, 12)}
    colors = [a["color"] for a in json.loads((frame / INFO_FILE).read_text())["aircraft"]]
    assert colors == ["#FF0000", "#3C0FFF"]  # the nearest one first

    assert compress_animation(one, library) is None and files_of(one) == after


@pytest.mark.parametrize(
    ("gone", "error", "why"),
    [
        ("render-photo.png", NoPhotoError, "no render-photo.png"),
        ("render.png", CompressError, "no render.png in frame20"),
        ("render.z.png", CompressError, "no render.z.png in frame20"),
        ("scene.json", CompressError, "no scene.json in frame20"),
    ],
)
def test_without_a_file_the_animation_stays(one, library, gone, error, why):
    (one / "frame20" / gone).unlink()
    before = files_of(one)
    with pytest.raises(error, match=why):
        compress_animation(one, library)
    assert files_of(one) == before


def test_without_images_of_the_aircraft_the_animation_stays(one, library):
    for path in (one / "frame20").glob("aircraft_*"):
        path.unlink()
    before = files_of(one)
    with pytest.raises(CompressError, match="no images of single aircraft"):
        compress_animation(one, library)
    assert files_of(one) == before


def test_another_stride_changes_only_the_small_depth_image(one, library):
    frame = one / "frame20"
    depth = distances_m(decode(frame / "render.z.png"))
    compress_animation(one, library, stride=2)
    before = files_of(one)
    small = frame.relative_to(one) / "z.jxl"
    assert read_small_depth(frame, 2) == before[small] and read_small_depth(frame, 3) is None
    assert compress_animation(one, library, stride=2) is None

    for stride, shape in ((3, (7, 14)), (1, (20, 40)), (16, (2, 3))):
        size = len(files_of(one)[small])
        assert compress_animation(one, library, stride=stride) == size - (
            size := (frame / "z.jxl").stat().st_size
        )
        made = distances_m(decode(frame / "z.jxl"))
        assert made.shape == shape and np.array_equal(made, depth[::stride, ::stride])
    (frame / "z.jxl").unlink()  # compressed before there was one
    assert compress_animation(one, library, stride=2) == -len(before[small])
    assert files_of(one) == before


def test_a_small_depth_image_that_cannot_be_made_again_stays(one, library, monkeypatch):
    compress_animation(one, library)
    before = files_of(one)

    def full(path, data):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(compress, "_write", full)
    with pytest.raises(OSError):
        compress_animation(one, library, stride=2)
    monkeypatch.undo()
    assert files_of(one) == before
    (one / "frame20" / "render.z.jxl").write_bytes(
        before[Path("frame20/render.z.jxl")][:200]  # its size can still be read
    )
    with pytest.raises(CompressError, match="render.z.jxl in frame20: not a JPEG XL picture"):
        compress_animation(one, library, stride=2)


def test_a_depth_image_that_is_small_already_is_refused(one, library, target):  # noqa: F811
    make_image(one / "frame20" / "render.z.png", (10, 5), (0, 1, 2, 255))
    before = files_of(one)
    why = "render.z.png is 10 x 5, much smaller than 40 x 20"
    with pytest.raises(CompressError, match=why):
        compress_animation(one, library)
    with pytest.raises(PictureError, match=why):
        export._made_images(scan_animation(one).frames[0], SIZE, library, 4)
    assert files_of(one) == before


def test_every_frame_with_images_is_compressed_or_none(one, library):
    for image in (one / "frame20").glob("*.png"):
        shutil.copy(image, one / "frame3" / image.name)
    (one / "frame3" / "render-photo.png").unlink()
    before = files_of(one)
    with pytest.raises(NoPhotoError, match="no render-photo.png in frame3"):
        compress_animation(one, library)
    assert files_of(one) == before
    shutil.copy(one / "frame20" / "render-photo.png", one / "frame3")
    assert compress_animation(one, library) is not None
    assert not list(one.rglob("*.png"))
    assert all(read_compressed(one / name) for name in ("frame3", "frame20"))


def test_a_broken_image_or_a_new_file_that_differs_deletes_nothing(one, library, monkeypatch):
    before = files_of(one)
    monkeypatch.setattr(jxl, "decode", lambda data: np.zeros((*SIZE[::-1], 4), np.uint8))
    with pytest.raises(CompressError, match="render.z.jxl in frame20 differs from the original"):
        compress_animation(one, library)
    monkeypatch.undo()
    assert files_of(one) == before
    (one / "frame20" / "render.png").write_bytes(b"broken")
    before = files_of(one)
    with pytest.raises(CompressError, match="cannot read render.png"):
        compress_animation(one, library)
    assert files_of(one) == before


@pytest.mark.parametrize("name", ["render.jxl", "mask.jxl", INFO_FILE])
def test_a_file_that_cannot_be_written_deletes_nothing(one, library, monkeypatch, name):
    before = files_of(one)
    real = compress._write

    def full(path, data):
        if path.name.startswith(name):
            path.write_bytes(data[:5])
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, data)

    monkeypatch.setattr(compress, "_write", full)
    with pytest.raises(OSError, match="No space left"):
        compress_animation(one, library)
    assert files_of(one) == before


def test_a_file_that_gets_no_name_deletes_nothing(one, library, monkeypatch):
    before = files_of(one)
    real = compress.os.replace

    def replace(part, final):
        if Path(final).name == "mask.jxl":
            raise OSError(errno.EIO, "broken disk")
        real(part, final)

    monkeypatch.setattr(compress.os, "replace", replace)
    with pytest.raises(OSError, match="broken disk"):
        compress_animation(one, library)
    assert files_of(one) == before


def test_an_interrupted_run_is_finished(one, library, monkeypatch):
    frame = one / "frame20"
    monkeypatch.setattr(compress, "_delete", lambda path: 1 / 0)
    with pytest.raises(ZeroDivisionError):  # killed before the first image is deleted
        compress_animation(one, library)
    monkeypatch.undo()
    made = {name: (frame / name).read_bytes() for name in NEW}
    (frame / "aircraft_aircraft-0_sun.png").unlink()  # one of them was deleted
    (frame / "render-photo.png").unlink()
    assert compress_animation(one, library) > 0
    assert not list(frame.glob("*.png"))
    assert {name: (frame / name).read_bytes() for name in NEW} == made


def test_a_png_image_that_came_later_is_not_deleted(one, library):
    compress_animation(one, library)
    frame = one / "frame20"
    photo = make_image(frame / "render-photo.png", SIZE)
    later = (frame / INFO_FILE).stat().st_mtime + 5
    os.utime(photo, (later, later))
    with pytest.raises(CompressError, match="render-photo.png in frame20 is newer than the comp"):
        compress_animation(one, library)
    assert photo.is_file()


def test_the_export_does_not_use_a_mask_left_by_an_interrupted_run(
    one,
    library,
    target,  # noqa: F811
):
    export_animation(one, target, library)
    before = content(target / DATA_DIR / one.name)
    (one / "frame20" / "mask.jxl").write_bytes(jxl.encode(np.zeros((20, 40, 4), np.uint8), None))
    export_animation(one, target, library)
    assert content(target / DATA_DIR / one.name) == before


def test_a_mask_without_the_info_file_is_made_again(one, library):
    make_image(one / "frame20" / "x.png", SIZE)
    (one / "frame20" / "mask.jxl").write_bytes(jxl.encode(np.zeros((20, 40, 4), np.uint8), None))
    compress_animation(one, library)
    assert decode(one / "frame20" / "mask.jxl").pixelColor(4, 5).name() == "#3c0fff"


def test_an_image_that_cannot_be_deleted_is_named(one, library, monkeypatch):
    def held(path):
        if path.name == "render.png":
            raise PermissionError(errno.EACCES, "in use")
        path.unlink()

    monkeypatch.setattr(compress, "_delete", held)
    monkeypatch.setattr(compress, "TRIES", 1)
    with pytest.raises(CompressError, match="compressed, but render.png in frame20 cannot be del"):
        compress_animation(one, library)
    monkeypatch.undo()
    assert compress_animation(one, library) is not None
    assert not list(one.rglob("*.png"))


def test_a_read_only_image_is_deleted(one, library):
    (one / "frame20" / "render.png").chmod(0o444)
    compress_animation(one, library)
    assert not list(one.rglob("*.png"))


def test_the_metadata_are_the_copyright_and_the_license_only(one, library):
    compress_animation(one, library)
    for name in (*IMAGES, "z.jxl"):
        found = dict(boxes((one / "frame20" / name).read_bytes()))
        assert list(found) == [b"JXL ", b"ftyp", b"Exif", b"xml ", b"jxlc"]
        assert found[b"Exif"].endswith(b"\0www.pilandrome.com\0")
        texts = [
            e.text.strip() for e in ElementTree.fromstring(found[b"xml "].decode()).iter() if e.text
        ]
        assert [text for text in texts if text] == ["www.pilandrome.com", "CC0 1.0 Universal"]


def test_an_info_file_alone_is_no_proof(one, library):
    compress_animation(one, library)
    frame = one / "frame20"
    good = (frame / INFO_FILE).read_text(encoding="utf-8")
    for bad in ("", "[]", "{}", good.replace('"version": 1', '"version": 2')):
        (frame / INFO_FILE).write_text(bad, encoding="utf-8")
        assert read_compressed(frame) is None
    (frame / INFO_FILE).write_text(good, encoding="utf-8")
    assert read_compressed(frame) is not None
    (frame / "mask.jxl").unlink()
    assert read_compressed(frame) is None


# --- many animations ---------------------------------------------------------------------


@pytest.mark.parametrize("folder", ["to_process", "in_progress/20261230-101512"])
def test_an_animation_whose_prompt_waits_stays(root, models, tmp_path, folder):  # noqa: F811
    queue = tmp_path / "queue" / "to_process"
    waiting = tmp_path / "queue" / folder / "abc.md"
    waiting.parent.mkdir(parents=True)
    waiting.write_text("prompt", encoding="utf-8")
    append_prompt_record(root / NAMES[0], "convert.md", "frame20", "abc.md")
    before = files_of(root / NAMES[0])
    summary = compress_animations([root / n for n in NAMES[:2]], models, queue, workers=1)
    assert summary.skipped == [(NAMES[0], "its prompt is still in the queue")]
    assert summary.compressed == 1 and files_of(root / NAMES[0]) == before
    waiting.unlink()
    summary = compress_animations([root / n for n in NAMES[:2]], models, queue, workers=1)
    assert (summary.compressed, summary.before, summary.skipped) == (1, 1, [])


def test_several_processes_give_the_same_as_one(root, models, tmp_path):  # noqa: F811
    (root / NAMES[1] / "frame20" / "render-photo.png").unlink()
    (root / NAMES[3] / "frame20" / "scene.json").write_text("{", encoding="utf-8")
    other = tmp_path / "other"
    shutil.copytree(root, other)
    done = []
    one = compress_animations([root / n for n in NAMES], models, tmp_path, workers=1)
    two = compress_animations(
        [other / n for n in NAMES], models, tmp_path, lambda s: done.append(s.done), workers=2
    )
    assert one == two and done == [1, 2, 3, 4, 5]
    assert (one.compressed, one.before, one.stopped, one.problem) == (3, 0, False, "")
    assert one.without_photo == [NAMES[1]]
    assert one.skipped == [(NAMES[3], "scene.json is not valid JSON")]
    assert files_of(root) == files_of(other)


def test_a_stop_and_a_full_disk_start_no_more(root, models, tmp_path, monkeypatch):  # noqa: F811
    animations, done = [root / n for n in NAMES], []
    summary = compress_animations(
        animations, models, tmp_path, lambda s: done.append(1), lambda: len(done) == 2, workers=1
    )
    assert (summary.done, summary.compressed, summary.stopped) == (2, 2, True)

    def full(*_args):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(compress, "compress_animation", full)
    summary = compress_animations(animations, models, tmp_path, workers=1)
    assert (summary.done, summary.stopped, summary.problem) == (1, True, "The disk is full")
    assert summary.skipped == [(NAMES[0], "No space left on device")]


# --- the export of it --------------------------------------------------------------------


def test_the_export_is_the_same_as_before(root, models, target, tmp_path):  # noqa: F811
    make_image(root / NAMES[1] / "frame20" / "render-photo.png", (30, 20), (1, 2, 3, 255))
    original = shutil.copytree(root, tmp_path / "original")
    animations = [root / name for name in NAMES[:2]]
    first = export_animations(animations, target, models, workers=1)
    compress_animations(animations, models, tmp_path, workers=1)
    assert not [p for a in animations for p in a.rglob("*.png")]
    again = tmp_path / "again"
    second = export_animations(animations, again, models, workers=1)
    assert first == second and first.much_filled == [(NAMES[1], "lacked 10 columns and 0 rows")]
    for name in NAMES[:2]:
        made = content(again / DATA_DIR / name)
        assert made == content(target / DATA_DIR / name)
        for image in ("render-photo.jxl", "z.jxl", "mask.jxl"):
            assert made[image] == (root / name / "frame20" / image).read_bytes()
    assert index_of(target) == index_of(again)

    before = files_of(root)
    export_animations(animations[:1], again, models, workers=1, stride=3)  # not that of z.jxl
    shutil.rmtree(target)
    shutil.copytree(original, root, dirs_exist_ok=True)
    (root / NAMES[0] / "frame20" / INFO_FILE).unlink()
    export_animations(animations[:1], target, models, workers=1, stride=3)
    made = content(again / DATA_DIR / NAMES[0])
    assert made == content(target / DATA_DIR / NAMES[0])
    assert jxl.decode(made["z.jxl"]).shape[:2] == (7, 14)
    assert before[Path(NAMES[0]) / "frame20" / "z.jxl"] != made["z.jxl"]


def test_a_compressed_frame_that_is_not_whole_is_not_exported(one, library, target):  # noqa: F811
    compress_animation(one, library)
    frame = one / "frame20"
    whole = (frame / "mask.jxl").read_bytes()
    (frame / "mask.jxl").write_bytes(jxl.encode(np.zeros((5, 5, 4), np.uint8), None))
    with pytest.raises(ExportError, match="do not have the size of the scene"):
        export_animation(one, target, library)
    (frame / "mask.jxl").write_bytes(whole)
    (frame / INFO_FILE).unlink()
    with pytest.raises(ExportError, match="no render-photo.png and no complete compressed.json"):
        export_animation(one, target, library)


# --- the window --------------------------------------------------------------------------


@pytest.fixture
def window(qtbot, settings, tmp_path, root, models, monkeypatch):  # noqa: F811
    monkeypatch.setattr(compress, "default_workers", lambda: 1)
    window = MainWindow(settings=settings, queue_dir=tmp_path / "q", prompts_dir=tmp_path / "p")
    qtbot.addWidget(window)
    window.open_root(root)
    window.animations.set_models_folder(models)
    qtbot.waitUntil(lambda: window.shown_index is not None, timeout=5000)
    yield window
    window.close()


def answer(monkeypatch, button):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or button)
    return asked


def open_dialog(qtbot, window):
    window.animations.compress_button.click()
    dialog = window._compress_dialog
    qtbot.waitUntil(lambda: dialog.phase is Phase.READY, timeout=10000)
    return dialog


def test_the_dialog_shows_what_is_fixed(qtbot, window):
    dialog = open_dialog(qtbot, window)
    kinds = dialog.findChildren(QComboBox)
    assert [k.currentText() for k in kinds] == ["Lossy", "Lossy", "Lossless", "Lossless"]
    assert not any(k.isEnabled() for k in kinds)
    (box,) = dialog.findChildren(QCheckBox)
    assert box.text() == "File render-photo.png must exist"
    assert box.isChecked() and not box.isEnabled()
    qtbot.mouseClick(box, Qt.MouseButton.LeftButton)
    assert box.isChecked()
    assert (dialog.first.value(), dialog.last.value()) == (1, 5)
    assert dialog.info_label.text().startswith("5 animations to compress. Free space: ")
    assert dialog.stride.isEnabled() and dialog.stride.value() == 4
    assert (dialog.stride.minimum(), dialog.stride.maximum()) == (1, 16)
    dialog.close_button.click()
    assert window._compress_dialog is None


def test_nothing_happens_without_the_confirmation(qtbot, window, root, monkeypatch):  # noqa: F811
    before = files_of(root)
    asked = answer(monkeypatch, QMessageBox.StandardButton.No)
    dialog = open_dialog(qtbot, window)
    dialog.last.setValue(2)
    dialog.start_button.click()
    assert len(asked) == 1 and "Compress 2 animations and permanently delete" in asked[0]
    assert dialog.phase is Phase.READY and files_of(root) == before
    dialog.close_button.click()


def test_the_range_is_compressed_and_shown_at_once(qtbot, window, root, monkeypatch):  # noqa: F811
    (root / NAMES[1] / "frame20" / "render-photo.png").unlink()
    answer(monkeypatch, QMessageBox.StandardButton.Yes)
    assert "render.png" in {s.key for s in window.layers.states()}
    dialog = open_dialog(qtbot, window)
    dialog.last.setValue(2)
    dialog.stride.setValue(2)
    dialog.start_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=10000)
    text = dialog.summary.toPlainText()
    assert "Compressed: 1, saved" in text and NAMES[1] in text
    assert "Without render-photo.png, left as they are: 1" in text
    assert dialog.count_label.text() == "Done: 2 of 2 animations."
    dialog.close_button.click()
    qtbot.waitUntil(lambda: not window._loading, timeout=5000)
    qtbot.waitUntil(lambda: window.shown_index is not None, timeout=5000)
    states = [(s.key, s.visible, s.red) for s in reversed(window.layers.states())]
    assert states == [
        ("mask.jxl", False, False),
        ("render-photo.jxl", True, False),
        ("render.jxl", True, False),
        ("z.jxl", False, False),
        ("render.z.jxl", False, False),
    ]
    assert jxl.read_size(root / NAMES[0] / "frame20" / "z.jxl") == (20, 10)
    assert window._image.size().toTuple() == SIZE and window.layers.size_warning() is None
    assert open_dialog(qtbot, window).stride.value() == 2
    assert list((root / NAMES[2]).rglob("*.png"))  # beside the range


def test_a_compressed_animation_works_like_before(qtbot, window, one, library):
    def look():
        window.reload()
        qtbot.waitUntil(lambda: not window._loading, timeout=5000)
        qtbot.waitUntil(lambda: window.shown_index is not None, timeout=5000)
        qtbot.waitUntil(lambda: window.cache.is_ready(window._depth_path()), timeout=5000)
        if not window.layers.mask_button.isChecked():
            window.layers.mask_button.click()
        qtbot.waitUntil(lambda: window._mask is not None, timeout=5000)
        mask = window._mask.convertToFormat(QImage.Format.Format_RGBA8888)
        return bytes(mask.constBits()), window._distance_at(10, 5), window._distance_at(30, 5)

    before = look()
    compress_animation(one, library)
    window.cache.clear()
    assert look() == before and before[1] == "distance 50.00 m from camera"
    frame = scan_animation(one).frames[0]
    assert set(frame.files) == {*IMAGES, "z.jxl"}

    window.toggle_aircraft_layer()
    assert "the animation is compressed" in window.message_label.text()
    assert not window.master.add_button.isEnabled()
    assert "the animation is compressed" in window.master.add_button.toolTip()


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(10, "less than a minute left"), (300, "about 5 min left"), (12000, "about 3 h 20 min left")],
)
def test_the_time_left(seconds, text):
    assert time_left(seconds) == text


def test_a_mask_with_a_problem_says_so(one, library):
    (one / "frame20" / "aircraft_aircraft-0_sun.png").write_bytes(b"x")
    with pytest.raises(CompressError, match="mask: cannot read aircraft_aircraft-0_sun.png"):
        compress_animation(one, library)
    assert issubclass(NoPhotoError, CompressError) and not issubclass(PictureError, CompressError)
