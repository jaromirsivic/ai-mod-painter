from __future__ import annotations

import pytest
from PySide6.QtCore import QDate, Qt, QTime
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ai_mod_painter.core.animation_filter import AnimationFacts, AnimationFilter
from ai_mod_painter.core.tag_expression import TagExpression
from ai_mod_painter.ui.filter_dialog import NO_SIZES, FilterDialog
from ai_mod_painter.ui.tag_examples import TagExamples

FACTS = [
    AnimationFacts(
        airport="LKPR", flight="takeoff", aircraft=("B",), main="B", tags=frozenset({1})
    ),
    AnimationFacts(airport="EGLL", flight="approach", aircraft=("A", "B"), main="A"),
    AnimationFacts(airport="EGLL", flight="flyby", aircraft=("C",), main="C", size=(90, 20)),
]
FULL = AnimationFilter(
    airports=frozenset({"EGLL"}),
    flights=frozenset({"flyby"}),
    main=frozenset({"C", "D"}),
    aircraft=frozenset({"C"}),
    counts=frozenset({1, 3}),
    min_width=50,
    min_height=10,
    tags=TagExpression("[2,none] and not 9"),
    days=((11, 1), (2, 28)),
    hours=((8, 0), (10, 30)),
)


@pytest.fixture
def make_dialog(qtbot):
    def make(chosen=None, saved=None, can_measure=True, facts=FACTS):
        dialog = FilterDialog(chosen or AnimationFilter(), saved or {}, can_measure)
        qtbot.addWidget(dialog)
        if facts is not None:
            dialog.set_facts(facts)
        return dialog

    return make


def texts(choices):
    return [box.text() for box in choices.boxes.values()]


def test_the_values_are_those_of_the_animations(make_dialog):
    dialog = make_dialog()
    assert texts(dialog.airports) == ["EGLL", "LKPR"]
    assert texts(dialog.flights) == ["approach", "flyby", "takeoff"]
    assert texts(dialog.main) == texts(dialog.aircraft) == ["A", "B", "C"]
    assert texts(dialog.counts) == ["1", "2", "3 or more"]
    assert dialog.chosen_filter() == AnimationFilter()
    assert dialog.count_label.text() == "Matches 3 of 3"


def test_the_types_are_sorted_without_regard_to_case(make_dialog):
    names = ("Boeing 747-400", "ATR 72-600", "Airbus A380-861")
    dialog = make_dialog(facts=[AnimationFacts(aircraft=names, main=names[0])])
    assert texts(dialog.main) == ["Airbus A380-861", "ATR 72-600", "Boeing 747-400"]


def test_all_is_ticked_while_nothing_else_is(make_dialog):
    dialog = make_dialog()
    airports = dialog.airports
    airports.boxes["EGLL"].click()
    assert not airports.all_box.isChecked() and airports.chosen() == {"EGLL"}
    assert dialog.count_label.text() == "Matches 2 of 3"
    airports.boxes["LKPR"].click()
    airports.boxes["EGLL"].click()
    assert airports.chosen() == {"LKPR"} and dialog.count_label.text() == "Matches 1 of 3"
    airports.boxes["LKPR"].click()
    assert airports.all_box.isChecked()
    airports.all_box.click()  # it cannot be taken away alone
    assert airports.all_box.isChecked()
    airports.boxes["EGLL"].click()
    airports.all_box.click()
    assert airports.all_box.isChecked() and airports.chosen() == frozenset()
    assert dialog.count_label.text() == "Matches 3 of 3"


def test_a_filter_fills_every_field_and_comes_back(make_dialog):
    dialog = make_dialog(FULL, facts=None)
    assert dialog.chosen_filter() == FULL
    dialog.set_facts(FACTS)  # a value no animation has stays
    assert dialog.chosen_filter() == FULL and "D" in texts(dialog.main)
    assert not dialog.main.all_box.isChecked()


def test_the_date_and_the_time_count_only_when_switched_on(make_dialog):
    dialog = make_dialog()
    assert not dialog.days.first.isEnabled()
    dialog.days.box.click()
    dialog.days.first.setDate(QDate(2020, 2, 29))
    assert dialog.chosen_filter().days == ((2, 29), (12, 31))
    dialog.hours.box.click()
    dialog.hours.last.setTime(QTime(10, 0))
    assert dialog.chosen_filter().hours == ((0, 0), (10, 0))
    dialog.days.box.click()
    assert dialog.chosen_filter().days is None and not dialog.days.last.isEnabled()


def choose_mode(dialog, mode):
    """As the user does: the program alone sends no ``activated``."""
    dialog.tags.combo.setCurrentIndex(mode)
    dialog.tags.combo.activated.emit(mode)


def test_the_tags_are_all_or_an_expression(qtbot, make_dialog):
    dialog = make_dialog()
    tags = dialog.tags
    dialog.show()
    assert tags.combo.currentText() == "All" and not tags.edit.isVisible()
    choose_mode(dialog, tags.CUSTOM)
    assert tags.edit.isVisible() and dialog.focusWidget() is tags.edit
    assert dialog.chosen_filter() == AnimationFilter()  # nothing written: as All
    qtbot.keyClicks(tags.edit, " not 1")
    assert dialog.chosen_filter() == AnimationFilter(tags=TagExpression("not 1"))
    assert dialog.count_label.text() == "Matches 2 of 3"
    choose_mode(dialog, tags.ALL)
    assert dialog.chosen_filter() == AnimationFilter() and not tags.edit.isVisible()
    assert dialog.count_label.text() == "Matches 3 of 3"
    choose_mode(dialog, tags.CUSTOM)
    assert tags.edit.text() == " not 1"  # still there
    dialog.clear_button.click()
    assert tags.combo.currentText() == "All" and tags.edit.text() == ""


def test_a_wrong_expression_is_neither_applied_nor_saved(qtbot, make_dialog):
    saved = {"sized": AnimationFilter(min_width=5)}
    dialog = make_dialog(saved["sized"], saved)
    dialog.show()  # Enter presses only a button that is seen
    row = dialog.saved_row
    assert row.combo.currentText() == "sized" and row.save_button.isEnabled()
    choose_mode(dialog, dialog.tags.CUSTOM)
    dialog.tags.edit.setText("1 and")
    assert dialog.count_label.text() == "Tags: a tag is missing (at the end)"
    assert not dialog.apply_button.isEnabled() and not row.save_button.isEnabled()
    assert row.combo.currentIndex() == -1 and not row.delete_button.isEnabled()
    dialog.set_progress(1, 3)
    assert "missing" in dialog.count_label.text()
    with qtbot.assertNotEmitted(dialog.applied):
        qtbot.keyClick(dialog.tags.edit, Qt.Key.Key_Return)

    dialog.tags.edit.setText("1")
    assert dialog.count_label.text() == "Reading the animations… 1 / 3"
    dialog.set_facts(FACTS)
    assert dialog.count_label.text() == "Matches 0 of 3" and row.save_button.isEnabled()
    with qtbot.waitSignal(dialog.applied) as applied:
        qtbot.keyClick(dialog.tags.edit, Qt.Key.Key_Return)
    assert applied.args == [AnimationFilter(min_width=5, tags=TagExpression("1"))]


def test_a_saved_filter_mends_a_wrong_expression(make_dialog):
    dialog = make_dialog(None, {"full": FULL})
    choose_mode(dialog, dialog.tags.CUSTOM)
    dialog.tags.edit.setText("(")
    dialog.saved_row.combo.activated.emit(0)
    assert dialog.chosen_filter() == FULL and dialog.apply_button.isEnabled()
    assert dialog.saved_row.combo.currentText() == "full"


def test_info_opens_the_examples_beside_the_dialog(make_dialog):
    dialog = make_dialog()
    dialog.show()
    dialog.tags.info_button.click()
    examples = dialog.tags.findChild(TagExamples)
    assert examples.isVisible() and not examples.isModal()
    dialog.tags.info_button.click()
    assert len(dialog.tags.findChildren(TagExamples)) == 1


def test_apply_gives_the_filter_and_cancel_nothing(qtbot, make_dialog):
    dialog = make_dialog(FULL)
    dialog.clear_button.click()
    assert dialog.chosen_filter() == AnimationFilter()
    with qtbot.assertNotEmitted(dialog.applied):
        dialog.cancel_button.click()

    dialog = make_dialog()
    dialog.width_box.lineEdit().setText("120 px")  # typed, the field not left
    with qtbot.waitSignal(dialog.applied) as applied:
        dialog.apply_button.click()
    assert applied.args == [AnimationFilter(min_width=120)]


def test_sizes_are_asked_for_and_the_progress_shown(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.sizes_needed.connect(lambda: dialog.set_progress(0, 3))
    dialog.width_box.setValue(50)
    assert dialog.count_label.text() == "Reading the animations… 0 / 3"
    dialog.airports.boxes["EGLL"].click()
    assert "Reading" in dialog.count_label.text()
    dialog.set_facts(FACTS)
    assert dialog.count_label.text() == "Matches 1 of 3"


def test_without_models_there_are_no_sizes(make_dialog):
    dialog = make_dialog(AnimationFilter(min_width=5), can_measure=False)
    assert not dialog.width_box.isEnabled() and not dialog.height_box.isEnabled()
    labels = [w.text() for w in dialog.findChildren(type(dialog.count_label))]
    assert NO_SIZES in labels
    dialog.clear_button.click()
    assert dialog.chosen_filter() == AnimationFilter()


def answer(monkeypatch, name="", yes=True):
    button = QMessageBox.StandardButton.Yes if yes else QMessageBox.StandardButton.No
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: (name, bool(name)))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: button)


def test_filters_are_saved_chosen_replaced_and_deleted(qtbot, make_dialog, monkeypatch):
    dialog = make_dialog()
    saved = []
    dialog.saved_changed.connect(saved.append)
    combo = dialog.saved_row.combo
    assert not combo.isEnabled() and not dialog.saved_row.delete_button.isEnabled()

    answer(monkeypatch, "")  # cancelled
    dialog.saved_row.save_button.click()
    assert saved == []
    egll = AnimationFilter(airports=frozenset({"EGLL"}))
    dialog.show_filter(egll)
    answer(monkeypatch, " London ")
    dialog.saved_row.save_button.click()
    dialog.show_filter(FULL)
    assert combo.currentIndex() == -1  # no saved one has these fields
    answer(monkeypatch, "all of it")
    dialog.saved_row.save_button.click()
    assert saved[-1] == {"London": egll, "all of it": FULL}
    assert combo.currentText() == "all of it"

    combo.setCurrentIndex(1)
    combo.activated.emit(1)
    assert combo.currentText() == "London" and dialog.chosen_filter() == egll
    dialog.airports.boxes["LKPR"].click()
    assert combo.currentIndex() == -1 and not dialog.saved_row.delete_button.isEnabled()

    both = AnimationFilter(airports=frozenset({"EGLL", "LKPR"}))
    answer(monkeypatch, "London", yes=False)
    dialog.saved_row.save_button.click()
    assert saved[-1]["London"] == egll
    answer(monkeypatch, "London")
    dialog.saved_row.save_button.click()
    assert saved[-1]["London"] == both

    answer(monkeypatch, yes=False)
    dialog.saved_row.delete_button.click()
    assert "London" in saved[-1]
    answer(monkeypatch)
    dialog.saved_row.delete_button.click()
    assert saved[-1] == {"all of it": FULL} and dialog.chosen_filter() == both
