from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QInputDialog, QLabel, QMessageBox

from ai_mod_painter.core.keypoint_polygons import KeypointPolygon, TicTac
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
    dialog.new_polygon_action.trigger()
    dialog.add_buttons[1].click()
    first, second = dialog.polygons()
    assert first == WING and second.points == ("WING",) and second.line != WING.line
    dialog.polygon_list.setCurrentRow(0)
    assert points(dialog) == ["NOSE", "WING", "TAIL"]
    assert not any(button.isEnabled() for button in dialog.add_buttons)


def titles(dialog):
    return [dialog.polygon_list.item(i).text() for i in range(dialog.polygon_list.count())]


def test_a_new_one_can_be_named_at_once(qtbot, make_mixed):
    dialog = make_mixed()
    dialog.activateWindow()
    dialog.new_tic_tac_action.trigger()
    assert dialog.focusWidget() is dialog.title_edit
    assert dialog.title_edit.placeholderText() == "Tic tac 1"
    qtbot.keyClicks(dialog.title_edit, " Left engine ")
    assert dialog.title_edit.text() == " Left engine "  # the spaces are not lost while typing
    assert dialog.polygons()[0].title == "Left engine" == dialog.reports[-1][0].title
    assert titles(dialog) == ["Left engine  (0 spheres)"]
    dialog.add_buttons[1].click()
    assert dialog.polygons()[0].title == "Left engine"


def test_the_name_follows_the_chosen_one_and_an_empty_one_brings_the_number_back(
    qtbot, make_polygons
):
    dialog = make_polygons(WING, replace(OTHER, title="Tail"), WING)
    assert titles(dialog) == ["Polygon 1  (3 points)", "Tail  (1 point)", "Polygon 3  (3 points)"]
    assert dialog.title_edit.text() == ""
    dialog.polygon_list.setCurrentRow(1)
    assert dialog.title_edit.text() == "Tail" and dialog.reports == []
    dialog.title_edit.selectAll()
    qtbot.keyClick(dialog.title_edit, Qt.Key.Key_Delete)
    assert dialog.polygons()[1] == OTHER and titles(dialog)[1] == "Polygon 2  (1 point)"
    dialog.polygon_list.setCurrentRow(-1)
    assert not dialog.title_edit.isEnabled() and dialog.title_edit.placeholderText() == ""


def test_enter_in_the_name_does_not_close_the_dialog(qtbot, make_polygons):
    dialog = make_polygons(WING)
    dialog.show()
    dialog.point_list.setCurrentRow(2)
    dialog.activateWindow()
    dialog.title_edit.setFocus()
    qtbot.waitUntil(dialog.title_edit.hasFocus)
    qtbot.keyClicks(dialog.title_edit, "Wing")
    assert dialog.point_list.currentRow() == 2
    qtbot.keyClick(dialog.title_edit, Qt.Key.Key_Return)
    assert dialog.isVisible() and dialog.polygon_list.hasFocus()
    qtbot.keyClick(dialog, Qt.Key.Key_Return)
    assert not dialog.isVisible() and dialog.polygons()[0].title == "Wing"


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
    dialog.new_polygon_action.trigger()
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


# --- tic tacs, icons and aircraft -------------------------------------------------------------

MIXED = ["NOSE", "FRONT", "WING", "BACK", "THIRD"]
SPHERES = {"FRONT", "BACK", "THIRD"}
FLEET = {"glider": ["NOSE", "WING"], "jet": ["NOSE", "FRONT", "WING", "BACK"]}
ENGINE = TicTac(("FRONT", "BACK"), "#FF102030", "#4D405060")


@pytest.fixture
def make_mixed(qtbot):
    def create(*shapes, unticked=()):
        dialog = KeypointsDialog(MIXED, unticked, shapes, spheres=SPHERES, aircraft=FLEET)
        qtbot.addWidget(dialog)
        dialog.reports, dialog.ticks = [], []
        dialog.polygons_changed.connect(dialog.reports.append)
        dialog.unticked_changed.connect(dialog.ticks.append)
        dialog.show()
        return dialog

    return create


def listed(dialog):
    return [b.text() for b, r in zip(dialog.boxes, dialog.rows, strict=True) if r.isVisible()]


def enabled(widgets):
    return [name for name, widget in zip(MIXED, widgets, strict=True) if widget.isEnabled()]


def press(qtbot, dialog, row):
    shapes = dialog.polygon_list
    at = shapes.visualItemRect(shapes.item(row)).center()
    qtbot.mouseClick(shapes.viewport(), Qt.MouseButton.LeftButton, pos=at)


def test_spheres_and_points_have_their_icons(make_mixed):
    icons = [row.findChild(QLabel) for row in make_mixed().rows]
    kinds = [icon.toolTip() for icon in icons]
    assert kinds == ["Point", "Sphere", "Point", "Sphere", "Sphere"]
    images = [icon.pixmap().toImage() for icon in icons]
    assert images[0] == images[2] != images[1] == images[3]


def test_the_aircraft_disables_what_it_does_not_have(make_mixed):
    dialog = make_mixed(unticked={"WING"})
    combo = dialog.aircraft_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["All", "glider", "jet"]
    assert combo.currentText() == "All" and enabled(dialog.boxes) == MIXED
    combo.setCurrentText("glider")
    assert enabled(dialog.boxes) == enabled(dialog.add_buttons) == ["NOSE", "WING"]
    assert listed(dialog) == MIXED and dialog.unticked() == {"WING"}
    assert dialog.ticks == [] and dialog.reports == []
    dialog.none_button.click()  # only what can be used
    assert dialog.ticks == [{"NOSE", "WING"}]
    combo.setCurrentText("All")
    assert enabled(dialog.boxes) == MIXED


def test_without_aircraft_there_is_only_all(make_dialog):
    combo = make_dialog().aircraft_combo
    assert combo.count() == 1 and not combo.isEnabled()


def test_a_new_tic_tac_takes_exactly_two_spheres(make_mixed):
    dialog = make_mixed()
    dialog.new_tic_tac_action.trigger()
    assert listed(dialog) == MIXED  # the points are only disabled
    assert enabled(dialog.boxes) == enabled(dialog.add_buttons) == ["FRONT", "BACK", "THIRD"]
    assert dialog.points_title.text() == "Spheres, exactly two"
    dialog.add_buttons[1].click()
    assert "BACK" in enabled(dialog.add_buttons) and "FRONT" not in enabled(dialog.add_buttons)
    dialog.add_buttons[3].click()
    assert dialog.polygons()[0].spheres == ("FRONT", "BACK") and len(dialog.reports) == 3
    assert dialog.polygon_list.item(0).text() == "Tic tac 1  (2 spheres)"
    assert not {"FRONT", "BACK", "THIRD"} & set(enabled(dialog.add_buttons))
    assert not dialog.up_button.isEnabled() and not dialog.down_button.isEnabled()
    dialog.remove_button.click()
    assert dialog.polygons()[0].spheres == ("FRONT",)
    assert "THIRD" in enabled(dialog.add_buttons)


def test_a_tic_tac_and_the_aircraft_disable_together(make_mixed):
    dialog = make_mixed(ENGINE)
    dialog.aircraft_combo.setCurrentText("jet")
    assert listed(dialog) == MIXED and enabled(dialog.boxes) == ["FRONT", "BACK"]


def test_all_and_none_leave_the_points_disabled_by_a_tic_tac(make_mixed):
    dialog = make_mixed(ENGINE)
    dialog.none_button.click()
    assert dialog.unticked() == SPHERES
    dialog.all_button.click()
    assert dialog.unticked() == set()


def test_a_click_on_the_chosen_row_enables_all_names_again(qtbot, make_mixed):
    dialog = make_mixed(ENGINE, KeypointPolygon(("NOSE",), "#FF000000", "#FF000000"), ENGINE)
    texts = [dialog.polygon_list.item(i).text().split("  ")[0] for i in range(3)]
    assert texts == ["Tic tac 1", "Polygon 1", "Tic tac 2"]
    assert enabled(dialog.boxes) == ["FRONT", "BACK", "THIRD"]
    press(qtbot, dialog, 0)
    assert dialog.polygon_list.currentRow() == -1 and enabled(dialog.boxes) == MIXED
    assert not dialog.delete_button.isEnabled() and not dialog.line_button.isEnabled()
    press(qtbot, dialog, 1)
    assert dialog.polygon_list.currentRow() == 1 and enabled(dialog.boxes) == MIXED
    assert dialog.points_title.text() == "Points, joined in this order"
    press(qtbot, dialog, 2)
    assert dialog.polygon_list.currentRow() == 2
    assert enabled(dialog.boxes) == ["FRONT", "BACK", "THIRD"]
    assert dialog.reports == []


def test_a_set_keeps_its_tic_tacs(qtbot, answers):
    dialog = KeypointsDialog(MIXED, (), (ENGINE,), spheres=SPHERES)
    qtbot.addWidget(dialog)
    saves = []
    dialog.saved_changed.connect(saves.append)
    answers.name = "engine"
    dialog.saved_row.save_button.click()
    assert saves == [{"engine": KeypointSet(frozenset(), (ENGINE,))}]


def test_other_names_keep_the_ticks_and_the_chosen_aircraft(qtbot):
    aircraft = {"jet": ["NOSE", "WING"], "prop": ["NOSE", "TAIL"]}
    dialog = KeypointsDialog(NAMES, {"WING", "Custom 01"}, aircraft=aircraft)
    qtbot.addWidget(dialog)
    dialog.unticked_changed.connect(lambda _names: pytest.fail("nothing was changed"))
    dialog.aircraft_combo.setCurrentText("prop")
    aircraft["prop"] += ["Custom 01", "Custom 02"]
    dialog.set_names([*NAMES, "Custom 01", "Custom 02"], {"Custom 02"}, aircraft)
    assert [box.text() for box in dialog.boxes][3:] == ["Custom 01", "Custom 02"]
    assert [box.isChecked() for box in dialog.boxes] == [True, False, True, False, True]
    assert [row.isEnabled() for row in dialog.rows] == [True, False, True, True, True]
    assert dialog.unticked() == {"WING", "Custom 01"}
    dialog.set_names(NAMES, (), aircraft)
    assert len(dialog.boxes) == 3 and dialog.unticked() == {"WING", "Custom 01"}
