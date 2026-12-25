from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QInputDialog, QMessageBox

from ai_mod_painter.core.keypoint_polygons import KeypointPolygon
from ai_mod_painter.core.keypoint_sets import KeypointSet
from ai_mod_painter.ui.keypoints_dialog import KeypointsDialog

NAMES = ["NOSE", "WING", "TAIL"]


@pytest.fixture
def make_dialog(qtbot):
    def create(unticked=()):
        dialog = KeypointsDialog(NAMES, unticked)
        qtbot.addWidget(dialog)
        dialog.reports = []
        dialog.unticked_changed.connect(dialog.reports.append)
        return dialog

    return create


def test_every_name_has_a_checkbox_and_starts_as_given(make_dialog):
    dialog = make_dialog({"WING", "UNKNOWN"})
    assert [box.text() for box in dialog.boxes] == NAMES
    assert [box.isChecked() for box in dialog.boxes] == [True, False, True]
    assert not dialog.isModal() and dialog.reports == []


def test_every_click_is_reported_at_once(make_dialog):
    dialog = make_dialog()
    dialog.boxes[0].click()
    dialog.boxes[2].click()
    dialog.boxes[0].click()
    assert dialog.reports == [{"NOSE"}, {"NOSE", "TAIL"}, {"TAIL"}]


def test_all_and_none_report_once_and_only_a_change(make_dialog):
    dialog = make_dialog()
    dialog.all_button.click()
    assert dialog.reports == []
    dialog.none_button.click()
    dialog.none_button.click()
    assert dialog.reports == [set(NAMES)]
    dialog.all_button.click()
    assert dialog.reports == [set(NAMES), set()]
    assert all(box.isChecked() for box in dialog.boxes)


@pytest.mark.parametrize("key", [Qt.Key.Key_Escape, Qt.Key.Key_Return])
def test_escape_and_enter_close_it_and_keep_the_choice(qtbot, make_dialog, key):
    dialog = make_dialog()
    dialog.show()
    dialog.boxes[1].click()
    qtbot.keyClick(dialog, key)
    assert not dialog.isVisible()
    assert dialog.reports == [{"WING"}]


# --- polygons -------------------------------------------------------------------------------

WING = KeypointPolygon(("NOSE", "WING", "TAIL"), "#FF102030", "#4D405060")
OTHER = KeypointPolygon(("ELSEWHERE",), "#FFFFFFFF", "#80FFFFFF")


@pytest.fixture
def make_polygons(qtbot):
    def create(*polygons):
        dialog = KeypointsDialog(NAMES, (), polygons)
        qtbot.addWidget(dialog)
        dialog.reports = []
        dialog.polygons_changed.connect(dialog.reports.append)
        return dialog

    return create


def points(dialog):
    return [dialog.point_list.item(i).text().split()[1] for i in range(dialog.point_list.count())]


def test_without_polygons_only_new_and_plus_can_be_used(make_polygons):
    dialog = make_polygons()
    for button in (
        dialog.delete_button,
        dialog.up_button,
        dialog.down_button,
        dialog.remove_button,
        dialog.line_button,
        dialog.fill_button,
    ):
        assert not button.isEnabled()
    assert dialog.new_button.isEnabled() and all(b.isEnabled() for b in dialog.add_buttons)


def test_plus_starts_a_polygon_and_adds_in_the_order_of_the_clicks(make_polygons):
    dialog = make_polygons()
    for i in (2, 0):
        dialog.add_buttons[i].click()
    (polygon,) = dialog.polygons()
    assert polygon.points == ("TAIL", "NOSE") and points(dialog) == ["TAIL", "NOSE"]
    assert [button.isEnabled() for button in dialog.add_buttons] == [False, True, False]
    assert [len(report[0].points) for report in dialog.reports] == [1, 2]
    assert dialog.unticked() == frozenset()


def test_new_starts_another_polygon_which_gets_the_points(make_polygons):
    dialog = make_polygons(WING)
    dialog.new_button.click()
    dialog.add_buttons[1].click()
    first, second = dialog.polygons()
    assert first == WING and second.points == ("WING",) and second.line != WING.line
    dialog.polygon_list.setCurrentRow(0)
    assert points(dialog) == ["NOSE", "WING", "TAIL"]
    assert not any(button.isEnabled() for button in dialog.add_buttons)


def test_points_are_moved_and_removed(make_polygons):
    dialog = make_polygons(WING)
    assert not dialog.up_button.isEnabled() and dialog.down_button.isEnabled()
    dialog.down_button.click()
    assert points(dialog) == ["WING", "NOSE", "TAIL"] and dialog.point_list.currentRow() == 1
    dialog.down_button.click()
    assert points(dialog) == ["WING", "TAIL", "NOSE"] and not dialog.down_button.isEnabled()
    dialog.up_button.click()
    assert points(dialog) == ["WING", "NOSE", "TAIL"]
    dialog.remove_button.click()
    assert points(dialog) == ["WING", "TAIL"] and dialog.add_buttons[0].isEnabled()
    dialog.remove_button.click()
    dialog.remove_button.click()
    assert points(dialog) == [] and not dialog.remove_button.isEnabled()
    assert dialog.reports[-1] == dialog.polygons() and len(dialog.reports) == 6


def test_delete_takes_the_chosen_polygon_and_chooses_its_neighbour(make_polygons):
    dialog = make_polygons(WING, OTHER)
    dialog.polygon_list.setCurrentRow(1)
    assert points(dialog) == ["ELSEWHERE"]  # a name of other models is kept
    dialog.delete_button.click()
    assert dialog.polygons() == (WING,) and dialog.polygon_list.currentRow() == 0
    dialog.delete_button.click()
    assert dialog.polygons() == () and points(dialog) == []
    assert not dialog.delete_button.isEnabled() and dialog.reports == [(WING,), ()]


@pytest.mark.parametrize("which", ["line", "fill"])
@pytest.mark.parametrize("keep", [True, False])
def test_a_color_shows_while_it_is_picked_and_cancel_takes_it_back(make_polygons, which, keep):
    dialog = make_polygons(OTHER, WING)
    dialog.show()
    dialog.polygon_list.setCurrentRow(1)
    dialog.point_list.setCurrentRow(2)
    getattr(dialog, f"{which}_button").click()
    picker = dialog.findChild(QColorDialog)
    assert picker.testOption(QColorDialog.ColorDialogOption.ShowAlphaChannel)
    assert picker.currentColor() == QColor(getattr(WING, which))
    picker.setCurrentColor(QColor(1, 2, 3, 64))
    changed = replace(WING, **{which: "#40010203"})
    assert dialog.polygons() == (OTHER, changed) and dialog.reports[-1] == (OTHER, changed)
    assert dialog.point_list.currentRow() == 2
    picker.accept() if keep else picker.reject()
    assert dialog.polygons() == (OTHER, changed if keep else WING)
    assert dialog.reports[-1] == dialog.polygons()


# --- saved sets -----------------------------------------------------------------------------

WINGS = KeypointSet(frozenset({"NOSE", "ELSEWHERE"}), (WING, OTHER))
TAILS = KeypointSet(frozenset({"NOSE", "WING"}))


@pytest.fixture
def answers(monkeypatch):
    """The name typed and the answer to the questions, and the questions asked."""

    class Answers:
        name, yes, asked = "", True, []

    given = Answers()
    given.asked = []

    def question(_parent, _title, text):
        given.asked.append(text)
        return QMessageBox.StandardButton.Yes if given.yes else QMessageBox.StandardButton.No

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (given.name, bool(given.name)))
    monkeypatch.setattr(QMessageBox, "question", question)
    return given


@pytest.fixture
def make_saved(qtbot, answers):
    def create(shown=KeypointSet(), **saved):  # noqa: B008
        dialog = KeypointsDialog(NAMES, shown.unticked, shown.polygons, saved)
        qtbot.addWidget(dialog)
        dialog.reports, dialog.saves = [], []
        dialog.unticked_changed.connect(dialog.reports.append)
        dialog.polygons_changed.connect(dialog.reports.append)
        dialog.saved_changed.connect(dialog.saves.append)
        return dialog

    return create


def pick(dialog, name):
    combo = dialog.saved_row.combo
    combo.setCurrentIndex(combo.findText(name))
    combo.activated.emit(combo.currentIndex())


def test_the_row_of_saved_keypoints_stands_on_top(make_saved):
    dialog = make_saved()
    dialog.show()
    row = dialog.saved_row
    assert row.geometry().bottom() < dialog.polygon_list.mapTo(dialog, QPoint(0, 0)).y()
    assert not row.combo.isEnabled() and not row.delete_button.isEnabled()
    assert row.save_button.isEnabled() and not row.save_button.autoDefault()


def test_a_chosen_set_is_shown_and_reported(make_saved, answers):
    dialog = make_saved(wings=WINGS, tails=TAILS)
    assert dialog.saved_row.combo.currentIndex() == -1
    pick(dialog, "wings")
    assert dialog.chosen_set() == WINGS and points(dialog) == ["NOSE", "WING", "TAIL"]
    assert [box.isChecked() for box in dialog.boxes] == [False, True, True]
    assert dialog.reports == [WINGS.unticked, WINGS.polygons]
    pick(dialog, "tails")  # from a saved one to another: nothing to lose
    assert dialog.chosen_set() == TAILS and points(dialog) == []
    assert dialog.saved_row.combo.currentText() == "tails"
    assert answers.asked == [] and dialog.saves == []


def test_the_name_goes_with_a_change_and_comes_back_with_it(make_saved):
    dialog = make_saved(WINGS, wings=WINGS)
    row = dialog.saved_row
    assert row.combo.currentText() == "wings"
    dialog.boxes[2].click()
    assert row.combo.currentIndex() == -1 and not row.delete_button.isEnabled()
    dialog.boxes[2].click()
    assert row.combo.currentText() == "wings" and row.delete_button.isEnabled()
    dialog.new_button.click()
    assert row.combo.currentIndex() == -1
    dialog.delete_button.click()
    assert row.combo.currentText() == "wings"
    dialog.polygon_list.setCurrentRow(0)
    dialog.down_button.click()
    assert row.combo.currentIndex() == -1


def test_unsaved_keypoints_are_replaced_only_after_a_question(make_saved, answers):
    dialog = make_saved(wings=WINGS, tails=TAILS)
    dialog.add_buttons[0].click()
    before, reports = dialog.chosen_set(), len(dialog.reports)
    answers.yes = False
    pick(dialog, "wings")
    assert dialog.chosen_set() == before and len(dialog.reports) == reports
    assert dialog.saved_row.combo.currentIndex() == -1
    answers.yes = True
    pick(dialog, "wings")
    assert dialog.chosen_set() == WINGS and len(answers.asked) == 2


def test_keypoints_are_saved_replaced_and_deleted(make_saved, answers):
    dialog = make_saved(WINGS)
    row = dialog.saved_row
    row.save_button.click()  # cancelled
    assert dialog.saves == []
    answers.name = " wings "
    row.save_button.click()
    assert dialog.saves == [{"wings": WINGS}] and row.combo.currentText() == "wings"
    dialog.all_button.click()
    changed, answers.yes = dialog.chosen_set(), False
    assert changed.unticked == {"ELSEWHERE"}
    row.save_button.click()
    assert len(dialog.saves) == 1
    answers.yes = True
    row.save_button.click()
    assert dialog.saves[-1] == {"wings": changed}
    answers.yes = False
    row.delete_button.click()
    assert len(dialog.saves) == 2
    answers.yes = True
    row.delete_button.click()
    assert dialog.saves[-1] == {} and dialog.chosen_set() == changed
    assert all("“wings”" in text for text in answers.asked) and len(answers.asked) == 4
