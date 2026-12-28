from __future__ import annotations

import json
import random
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from ai_mod_painter.core.auto_approve import (
    NO_AIRCRAFT,
    AutoApprover,
    Limits,
    dump_limits,
    judge,
    load_limits,
    problem_of,
)
from ai_mod_painter.core.keypoints import Box
from ai_mod_painter.core.manual_keypoints import Manual, ManualPoint, write_manual
from ai_mod_painter.core.review import Review, prompt_marks, read_review, write_review
from ai_mod_painter.ui.main_window import MainWindow
from tests.scenes import flight_scene, write_jet

SIZE = (2000, 1000)
LIMITS = Limits()


def box(left, top, width, height, **more):
    return Box(left, top, left + width, top + height, True, **more)


@pytest.mark.parametrize(
    ("found", "why"),
    [
        (box(0, 0, 256, 256), ""),
        (box(-1, 0, 256, 256), "small and not entirely inside"),
        (box(1745, 0, 256, 256), "small and not entirely inside"),
        (box(-1, 0, 257, 256), ""),  # not small any more: less than 20 % outside
        (box(-1, 0, 256, 257), ""),
        (box(-200, 0, 1000, 500), ""),  # exactly 20 %
        (box(-201, 0, 1000, 500), "20 % outside"),
        (box(1700, 800, 500, 300), "60 % outside"),  # a corner: the share of the area
        (box(-1000, -1000, 10000, 10000), "7000 px outside at the right"),
        (box(500, 100, 400, 300, behind=True), "reaches behind the camera"),
        (box(100, 100, 300, 0), ""),
    ],
)
def test_the_rules_for_one_aircraft(found, why):
    said = problem_of(found, SIZE, LIMITS)
    assert why in said and bool(said) == bool(why)


@pytest.mark.parametrize("side", ["top", "right", "bottom", "left"])
def test_every_side_has_its_own_limit(side):
    def reaching(pixels):
        over = {"top": 0, "right": 0, "bottom": 0, "left": 0, side: pixels}
        return Box(-over["left"], -over["top"], 2000 + over["right"], 1000 + over["bottom"], True)

    limits = Limits(percent=100, **{side: 50})
    assert problem_of(reaching(50), SIZE, limits) == ""
    assert problem_of(reaching(51), SIZE, limits) == f"51 px outside at the {side}"
    assert problem_of(reaching(51), SIZE, Limits(percent=100)) == ""


def test_every_aircraft_must_fit_and_there_must_be_one():
    good, bad = box(10, 10, 100, 100), box(-10, 10, 100, 100)
    assert judge([good, good], SIZE, LIMITS) == ""
    assert judge([good, bad], SIZE, LIMITS) == "small and not entirely inside"
    assert judge([], SIZE, LIMITS) == NO_AIRCRAFT


def test_limits_are_saved_and_bad_ones_are_the_default():
    limits = Limits(width=100, percent=5, left=7)
    assert load_limits(dump_limits(limits)) == limits
    for text in ("", "[]", "{", '{"percent": 101, "width": "x", "top": true, "left": -1}'):
        assert load_limits(text) == Limits()


# --- a folder of animations -------------------------------------------------------------------

GOOD, CUT, EMPTY, NO_SCENE, NO_CODE, DONE = (
    "1-EGLL-approach",
    "2-EGLL-approach",
    "3-EGLL-approach",
    "4-EGLL-approach",
    "5-PANC-approach",
    "6-EGLL-approach",
)


def scene(x=0.0):
    data = json.loads(flight_scene(("Jet", x, 10)))
    data["random"] = {"weather_time": "2020-06-01T12:00Z"}
    return json.dumps(data)


@pytest.fixture
def root(make_tree):
    names = (GOOD, CUT, EMPTY, NO_SCENE, NO_CODE, DONE)
    spec: dict[str, object] = {f"{n}/f/render.png": {"size": (400, 200)} for n in names}
    for name, x in ((GOOD, 0), (CUT, 15), (EMPTY, 100), (NO_CODE, 0), (DONE, 15)):
        spec[f"{name}/f/scene.json"] = scene(x)
    root = make_tree(spec)
    write_review(root / DONE, Review(approved=True))
    return root


@pytest.fixture
def folders(tmp_path):
    london = tmp_path / "prompts" / "london"
    london.mkdir(parents=True)
    (london / "convert_summer.md").write_text("{SOURCE_IMAGE}", encoding="utf-8")
    return write_jet(tmp_path / "models"), tmp_path / "prompts", tmp_path / "queue"


def test_run_decides_and_queues(root, folders):
    approver = AutoApprover(LIMITS, *folders, random.Random(1))
    seen = []
    summary = approver.run(sorted(root.iterdir()), lambda s: seen.append(s.done))
    assert seen == [1, 2, 3, 4, 5, 6]
    assert (summary.approved, summary.rejected, summary.stopped) == (2, 2, False)
    assert read_review(root / GOOD) == read_review(root / NO_CODE) == Review(approved=True)
    assert read_review(root / CUT) == read_review(root / EMPTY) == Review(marked=True)
    assert read_review(root / NO_SCENE) == Review()
    assert read_review(root / DONE) == Review(approved=True)
    assert summary.without_aircraft == [EMPTY]
    assert summary.without_prompt == [(NO_CODE, "no known airport code in the name")]
    assert summary.not_judged == [(NO_SCENE, "no scene.json"), (DONE, "already decided")]
    assert len(list(folders[2].iterdir())) == 1
    assert prompt_marks(root / GOOD) == {"f": "convert_summer.md"}
    assert (root / GOOD / "prompt.md").exists()


def test_the_points_moved_by_hand_count(root, folders):
    moved = {("aircraft-0", "A"): ManualPoint(-90.0, 100.0, None)}
    write_manual(root / GOOD / "f", Manual((400, 200), moved))
    summary = AutoApprover(LIMITS, *folders, random.Random(1)).run([root / GOOD])
    assert summary.rejected == 1


def test_cancel_stops_before_the_next_one(root, folders):
    done = []
    approver = AutoApprover(LIMITS, *folders, random.Random(1))
    animations = [root / GOOD, root / CUT]
    summary = approver.run(animations, done.append, lambda: bool(done))
    assert summary.stopped and summary.done == 1
    assert read_review(root / CUT) == Review()


# --- the window -------------------------------------------------------------------------------


@pytest.fixture
def window(qtbot, settings, folders):
    models, prompts, queue = folders
    win = MainWindow(settings=settings, prompts_dir=prompts, queue_dir=queue)
    qtbot.addWidget(win)
    win.show()
    win.animations.set_models_folder(models)
    yield win
    win.close()


def open_dialog(qtbot, window):
    window.animations.auto_approve_button.click()
    dialog = window._auto_approve_dialog
    qtbot.waitUntil(lambda: "Counting" not in dialog.count_label.text(), timeout=5000)
    return dialog


def test_the_button_sits_between_reload_and_delete(window, root):
    panel = window.animations
    assert not panel.auto_approve_button.isEnabled()
    window.open_root(root)
    assert panel.auto_approve_button.isEnabled()
    row = [panel.reload_button, panel.auto_approve_button, panel.delete_button]
    xs = [button.x() for button in row]
    assert xs == sorted(xs)


def test_without_a_models_folder_it_asks_for_one(window, root, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: asked.append(a[1]))
    window.animations.set_models_folder(None)
    window.open_root(root)
    window.animations.auto_approve_button.click()
    assert asked == ["Auto Approve"] and window._auto_approve_dialog is None


def test_the_dialog_decides_all_pages_and_the_rows_follow(qtbot, window, root, monkeypatch):
    monkeypatch.setattr("ai_mod_painter.ui.animation_panel.PAGE_SIZE", 2)
    window.open_root(root)
    panel = window.animations
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        panel.select_row(0)
    dialog = open_dialog(qtbot, window)
    assert dialog.isModal() and dialog.count_label.text() == "5 animations to decide"
    assert dialog.limits() == Limits()
    dialog.boxes["left"].setValue(900)
    dialog.start_button.click()
    qtbot.waitUntil(lambda: not dialog.is_running, timeout=10000)

    text = dialog.summary.toPlainText()
    assert "Approved: 2" in text and "Marked for deletion: 2" in text
    assert text.count(EMPTY) == 1 and NO_SCENE in text and NO_CODE in text
    assert dialog.close_button.text() == "Close"
    assert panel.is_approved(root / GOOD) and panel.is_marked(root / CUT)
    assert panel.delete_button.text() == "Delete Selected (2)"
    assert list(window.master.slider.marks()) == [0]
    dialog.close_button.click()
    assert window._auto_approve_dialog is None

    again = open_dialog(qtbot, window)
    assert again.count_label.text() == "1 animation to decide"
    assert again.limits() == Limits(left=900)
    again.close_button.click()

    window.open_root(root)  # the marks are stored
    qtbot.waitUntil(panel.are_reviews_loaded, timeout=5000)
    assert panel.marked_animations() == [root / CUT, root / EMPTY]

    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_Down)
    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_D)  # the user decides otherwise
    assert read_review(root / GOOD) == Review(marked=True)
    assert list((window._queue_dir).iterdir()) == []


def test_stop_keeps_what_is_decided(qtbot, window, root, monkeypatch):
    window.open_root(root)
    dialog = open_dialog(qtbot, window)
    decide = AutoApprover._decide

    def slowly(self, animation, summary):
        if animation.name != GOOD:
            wait_for_stop(dialog)
        decide(self, animation, summary)

    monkeypatch.setattr(AutoApprover, "_decide", slowly)
    dialog.start_button.click()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert dialog.isVisible()
    qtbot.waitUntil(lambda: not dialog.is_running, timeout=10000)
    assert dialog.count_label.text().startswith("Stopped: ")
    assert read_review(root / NO_CODE) == Review()
    dialog.close_button.click()


def wait_for_stop(dialog):
    end = time.monotonic() + 5
    while not dialog._stop and time.monotonic() < end:
        time.sleep(0.005)


def test_a_prompt_that_cannot_be_withdrawn_is_named_and_d_stays(qtbot, window, root, monkeypatch):
    window.open_root(root)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(0)
    window.layers.list_widget.setFocus()  # a text field keeps the letters
    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_S)
    window.animations.select_row(0)

    def fail(path, queue_dir):
        raise PermissionError(13, "locked")

    monkeypatch.setattr("ai_mod_painter.ui.main_window.withdraw", fail)
    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_D)
    assert window.animations.is_marked(root / GOOD)
    assert window.animations.selected_animation() == root / GOOD
    assert "out of the queue: locked" in window.message_label.text()


@pytest.mark.parametrize("action", ["toggle_approved", "toggle_marked"])
def test_the_icons_withdraw_the_prompt_too(qtbot, window, root, folders, action):
    window.open_root(root)
    AutoApprover(LIMITS, *folders, random.Random(1)).run([root / GOOD])
    window.reload()
    qtbot.waitUntil(window.animations.are_reviews_loaded, timeout=5000)
    assert window.animations.is_approved(root / GOOD)
    getattr(window.animations, action)(root / GOOD)
    assert list(folders[2].iterdir()) == [] and prompt_marks(root / GOOD) == {}
