from __future__ import annotations

import json
import random
import shutil
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from ai_mod_painter.core import auto_approve
from ai_mod_painter.core.auto_approve import (
    NO_AIRCRAFT,
    Limits,
    apply_decisions,
    decide,
    dump_limits,
    judge,
    load_limits,
    measure_animations,
    problem_of,
)
from ai_mod_painter.core.custom_weather import CUSTOM_WEATHER_NAME
from ai_mod_painter.core.keypoints import Box
from ai_mod_painter.core.manual_keypoints import Manual, ManualPoint, write_manual
from ai_mod_painter.core.review import Review, prompt_marks, read_review, write_review
from ai_mod_painter.ui.auto_approve_dialog import Phase, describe
from ai_mod_painter.ui.main_window import MainWindow
from tests.conftest import make_image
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


def run(animations, folders, limits=LIMITS):
    models, prompts, queue = folders
    decisions = decide(measure_animations(animations, models).measured, limits)
    return apply_decisions(decisions, models, prompts, queue, random.Random(1))


def files_in(*folders):
    """Every file with its content and time of change."""
    return {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for folder in folders
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_measuring_and_deciding_write_nothing(root, folders):
    before = files_in(root)
    seen = []
    found = measure_animations(sorted(root.iterdir()), folders[0], lambda m: seen.append(m.done))
    assert seen == [1, 2, 3, 4, 5, 6]
    assert found.not_judged == [(NO_SCENE, "no scene.json"), (DONE, "already decided")]
    decisions = decide(found.measured, LIMITS)
    assert [(d.measured.animation.name, bool(d.why)) for d in decisions] == [
        (GOOD, False),
        (CUT, True),
        (EMPTY, True),
        (NO_CODE, False),
    ]
    assert files_in(root) == before and not folders[2].exists()


def test_other_limits_decide_otherwise_about_the_same_measurement(root, folders):
    measured = measure_animations([root / CUT, root / EMPTY], folders[0]).measured
    generous = Limits(width=0, height=0, percent=100)
    assert [bool(d.why) for d in decide(measured, LIMITS)] == [True, True]
    assert [d.why for d in decide(measured, generous)] == ["", NO_AIRCRAFT]


def test_applying_stores_the_decisions_and_queues(root, folders):
    models, prompts, queue = folders
    measured = measure_animations(sorted(root.iterdir()), models).measured
    seen = []
    summary = apply_decisions(
        decide(measured, LIMITS),
        models,
        prompts,
        queue,
        random.Random(1),
        lambda s: seen.append(s.done),
    )
    assert seen == [1, 2, 3, 4]
    assert (summary.approved, summary.rejected, summary.stopped) == (2, 2, False)
    assert read_review(root / GOOD) == read_review(root / NO_CODE) == Review(approved=True)
    assert read_review(root / CUT) == read_review(root / EMPTY) == Review(marked=True)
    assert read_review(root / NO_SCENE) == Review()
    assert read_review(root / DONE) == Review(approved=True)
    assert summary.without_aircraft == [EMPTY] and summary.not_changed == []
    assert summary.without_prompt == [(NO_CODE, "no known airport code in the name")]
    assert len(list(queue.iterdir())) == 1
    assert prompt_marks(root / GOOD) == {"f": "convert_summer.md"}
    written = {"prompt.md", CUSTOM_WEATHER_NAME}
    assert written <= {p.name for p in (root / GOOD / "f").iterdir()}
    assert not written & {p.name for p in (root / GOOD).iterdir()}


def test_the_prompt_says_the_scene_and_the_summary_what_it_lacks(root, folders):
    (folders[1] / "london" / "convert_summer.md").write_text("{CAMERA_AND_AIRCRAFT}", "utf-8")
    frame = root / GOOD / "f"
    data = json.loads(flight_scene(("Jet", 0, 10), heights=[120.4, 95.6]))
    data["random"] = {"weather_time": "2020-06-01T12:00Z"}
    (frame / "scene.json").write_text(json.dumps(data), encoding="utf-8")
    make_image(frame / "aircraft-0.png", (400, 200), (0, 0, 0, 0), {(150, 90): (9, 9, 9, 255)})
    summary = run([root / GOOD], folders)
    said = (frame / "prompt.md").read_text(encoding="utf-8")
    assert "Kamera je 120 m nad terénem." in said
    assert "- Jet: vlevo 150, nahoře 90, vpravo 151, dole 91, výška 96 m nad terénem" in said
    assert summary.incomplete_prompts == [] and "does not say" not in describe(summary, [])

    write_review(root / CUT, Review())
    (root / CUT / "f" / "scene.json").write_text(scene(), encoding="utf-8")  # an old render
    summary = run([root / CUT], folders)
    ((name, missing),) = summary.incomplete_prompts
    assert name == CUT and missing.startswith("no heights above the terrain in scene.json; ")
    assert summary.without_prompt == [] and missing in describe(summary, [])


def test_one_decided_or_gone_since_the_measurement_is_left_as_it_is(root, folders):
    models, prompts, queue = folders
    names = (GOOD, CUT, NO_CODE)
    measured = measure_animations([root / name for name in names], models).measured
    write_review(root / GOOD, Review(marked=True))
    shutil.rmtree(root / CUT)
    summary = apply_decisions(decide(measured, LIMITS), models, prompts, queue, random.Random(1))
    assert read_review(root / GOOD) == Review(marked=True) and not queue.exists()
    assert summary.not_changed[0] == (GOOD, "already decided")
    assert summary.not_changed[1][0] == CUT and not (root / CUT).exists()
    assert list(summary.reviews) == [root / NO_CODE]  # it goes on


def test_the_points_moved_by_hand_count(root, folders):
    moved = {("aircraft-0", "A"): ManualPoint(-90.0, 100.0, None)}
    write_manual(root / GOOD / "f", Manual((400, 200), moved))
    assert run([root / GOOD], folders).rejected == 1


def test_cancel_stops_before_the_next_one(root, folders):
    models, prompts, queue = folders
    animations = [root / GOOD, root / CUT]
    done = []
    assert measure_animations(animations, models, done.append, lambda: bool(done)).done == 1
    decisions = decide(measure_animations(animations, models).measured, LIMITS)
    done = []
    summary = apply_decisions(
        decisions, models, prompts, queue, random.Random(1), done.append, lambda: bool(done)
    )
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


def open_dialog(qtbot, window, phase=Phase.PREVIEW):
    window.animations.auto_approve_button.click()
    dialog = window._auto_approve_dialog
    qtbot.waitUntil(lambda: dialog.phase is phase, timeout=10000)
    return dialog


def confirm(qtbot, dialog):
    dialog.apply_button.click()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=10000)


def test_the_button_sits_between_compress_and_delete(window, root):
    panel = window.animations
    assert not panel.auto_approve_button.isEnabled()
    window.open_root(root)
    assert panel.auto_approve_button.isEnabled()
    row = [panel.compress_button, panel.auto_approve_button, panel.delete_button]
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
    assert dialog.isModal() and dialog.limits() == Limits()
    assert dialog.apply_button.text() == "Approve 2, mark 2"
    dialog.boxes["left"].setValue(900)
    confirm(qtbot, dialog)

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
    assert not again.apply_button.isEnabled()  # the one left cannot be judged
    assert "stay gray: 1" in again.summary.toPlainText()
    assert again.limits() == Limits(left=900)
    again.close_button.click()

    window.open_root(root)  # the marks are stored
    qtbot.waitUntil(panel.are_reviews_loaded, timeout=5000)
    assert panel.marked_animations() == [root / CUT, root / EMPTY]

    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_D)  # the user decides otherwise
    assert read_review(root / GOOD) == Review(marked=True)
    assert list((window._queue_dir).iterdir()) == []


def test_the_preview_follows_the_limits_and_cancel_changes_nothing(qtbot, window, root, folders):
    window.open_root(root)
    before = files_in(root)
    dialog = open_dialog(qtbot, window)
    assert dialog.count_label.text() == "Nothing is changed yet."
    text = dialog.summary.toPlainText()
    assert "Will be approved: 2" in text and "Will be marked for deletion: 2" in text
    assert EMPTY in text and f"{NO_SCENE}: no scene.json" in text

    for name, value in (("width", 0), ("height", 0), ("percent", 100)):
        dialog.boxes[name].setValue(value)
    assert dialog.apply_button.text() == "Approve 3, mark 1"
    assert "Will be approved: 3" in dialog.summary.toPlainText()

    dialog.close_button.click()
    assert window._auto_approve_dialog is None
    assert files_in(root) == before and not folders[2].exists()
    assert len(window.animations.undecided_animations()) == 5
    assert open_dialog(qtbot, window).limits() == Limits()  # not remembered either
    window._auto_approve_dialog.close_button.click()


def test_what_the_preview_shows_is_applied(qtbot, window, root):
    window.open_root(root)
    dialog = open_dialog(qtbot, window)
    for name, value in (("width", 0), ("height", 0), ("percent", 100)):
        dialog.boxes[name].setValue(value)
    confirm(qtbot, dialog)
    assert "Approved: 3" in dialog.summary.toPlainText()
    assert read_review(root / CUT) == Review(approved=True)
    assert read_review(root / EMPTY) == Review(marked=True)
    dialog.close_button.click()


def test_enter_after_a_number_does_not_decide(qtbot, window, root):
    window.open_root(root)
    before = files_in(root)
    dialog = open_dialog(qtbot, window)
    box = dialog.boxes["percent"]
    box.setFocus()
    box.selectAll()
    qtbot.keyClicks(box, "7")
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert dialog.limits().percent == 7
    assert dialog.phase is Phase.PREVIEW and dialog.isVisible()
    assert files_in(root) == before
    dialog.close_button.click()


def test_esc_while_measuring_closes_and_changes_nothing(qtbot, window, root, monkeypatch):
    window.open_root(root)
    before = files_in(root)
    measure = auto_approve._measure

    def slowly(animation, library):
        wait_for_stop(window._auto_approve_dialog)
        return measure(animation, library)

    monkeypatch.setattr(auto_approve, "_measure", slowly)
    dialog = open_dialog(qtbot, window, Phase.MEASURING)
    assert not dialog.apply_button.isEnabled() and dialog.form.isEnabled()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window._auto_approve_dialog is None, timeout=10000)
    assert files_in(root) == before


def test_a_failure_while_measuring_is_shown(qtbot, window, root, monkeypatch):
    window.open_root(root)

    def fail(animation, library):
        raise RuntimeError("broken")

    monkeypatch.setattr(auto_approve, "_measure", fail)
    dialog = open_dialog(qtbot, window, Phase.DONE)
    assert "Nothing is changed" in dialog.count_label.text()
    assert "broken" in dialog.summary.toPlainText() and not dialog.apply_button.isVisible()
    dialog.close_button.click()


def test_stop_keeps_what_is_decided(qtbot, window, root, monkeypatch):
    window.open_root(root)
    dialog = open_dialog(qtbot, window)
    store = auto_approve._apply

    def slowly(decision, *more):
        if decision.measured.animation.name != GOOD:
            wait_for_stop(dialog)
        store(decision, *more)

    monkeypatch.setattr(auto_approve, "_apply", slowly)
    dialog.apply_button.click()
    assert not dialog.form.isEnabled() and dialog.close_button.text() == "Stop"
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert dialog.isVisible()
    qtbot.waitUntil(lambda: dialog.phase is Phase.DONE, timeout=10000)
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
    run([root / GOOD], folders)
    window.reload()
    qtbot.waitUntil(window.animations.are_reviews_loaded, timeout=5000)
    assert window.animations.is_approved(root / GOOD)
    written = [root / GOOD / "f" / name for name in ("prompt.md", CUSTOM_WEATHER_NAME)]
    assert all(path.exists() for path in written)
    getattr(window.animations, action)(root / GOOD)
    assert list(folders[2].iterdir()) == [] and prompt_marks(root / GOOD) == {}
    assert not any(path.exists() for path in written)
