from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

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
    assert dialog.isModal() and dialog.reports == []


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
