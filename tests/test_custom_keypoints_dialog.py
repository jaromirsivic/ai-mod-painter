from __future__ import annotations

import json

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter, QWheelEvent
from PySide6.QtWidgets import QApplication

from ai_mod_painter.core.custom_keypoints import MAX_CUSTOM
from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.view_cube import seen_sides
from ai_mod_painter.ui.custom_keypoints_dialog import CustomKeypointsDialog
from ai_mod_painter.ui.model_view import CUBE_UNDER, NO_OPENGL, PROMPT, ModelView

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def library(tmp_path):
    """A flat plate 8 m wide at z = 1, one whose edge at x = 8 bends, and a broken surface."""
    keypoints = [{"bend_deg": 0, "keypoints": [{"name": "NOSE", "x": 0, "y": 0, "z": 1, "r": 0}]}]
    plate = {
        "triangles": [[0, 1, 2], [0, 2, 3]],
        "vertices": [[0, -4, 1], [8, -4, 1], [8, 4, 1], [0, 4, 1]],
        "moving": [],
        "samples": [],
    }
    bent = {
        **plate,
        "moving": [1, 2],
        "samples": [
            {"bend_deg": bend, "vertices": [[8, -4, 1 + bend / 4], [8, 4, 1 + bend / 4]]}
            for bend in (-8, 0, 16)
        ],
    }
    for name, mesh in (("jet", plate), ("prop", {}), ("no surface", None), ("bending", bent)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "keypoints-simple.json").write_text(json.dumps(keypoints))
        if mesh is not None:
            (tmp_path / name / "mesh-simple.json").write_text(json.dumps(mesh))
    return KeypointLibrary(tmp_path)


@pytest.fixture
def make_dialog(qtbot, library, monkeypatch):
    """The tests have no OpenGL: the view does all but draw the surface."""

    def create(model_id="jet", can_draw=True):
        monkeypatch.setattr(ModelView, "can_draw", lambda _self: can_draw)
        dialog = CustomKeypointsDialog(library, model_id)
        qtbot.addWidget(dialog)
        dialog.resize(900, 600)
        dialog.show()
        dialog.reports = []
        dialog.changed.connect(lambda: dialog.reports.append(1))
        return dialog

    return create


def pixel(dialog, *place):
    x, y = dialog.view.orbit.on_screen(np.array([place], dtype=float), dialog.view._size())[0]
    return QPoint(round(x), round(y))


def click(qtbot, dialog, *place):
    qtbot.mouseClick(dialog.view, LEFT, pos=pixel(dialog, *place))


def names(dialog):
    return [dialog.list.item(i).text() for i in range(dialog.list.count())]


def test_one_press_adds_one_point_on_the_plane(qtbot, make_dialog):
    dialog = make_dialog()
    click(qtbot, dialog, 4, 0, 1)
    assert names(dialog) == [] and dialog.reports == []  # the button is not pressed
    dialog.plane_button.click()
    click(qtbot, dialog, 4, 9, 1)  # beside the aircraft
    assert names(dialog) == [] and dialog.plane_button.isChecked()
    click(qtbot, dialog, 4, 0, 1)
    assert not dialog.plane_button.isChecked() and not dialog.view.is_placing()
    click(qtbot, dialog, 6, -2, 1)
    assert names(dialog) == ["Custom 01"] and dialog.reports == [1]
    dialog.plane_button.click()
    click(qtbot, dialog, 6, -2, 1)
    first, second = dialog.points()
    assert (first.x, first.y, first.z) == pytest.approx((4, 0, 1), abs=0.05)
    assert first.on_plane and not first.is_sphere and dialog.chosen() == second


def test_esc_releases_the_button_and_then_closes(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.plane_button.click()
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert dialog.isVisible() and not dialog.plane_button.isChecked()
    click(qtbot, dialog, 4, 0, 1)
    assert names(dialog) == []
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


def test_the_prompt_asks_for_the_click_for_five_seconds(qtbot, make_dialog):
    def is_yellow():
        image = QImage(dialog.view.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        dialog.view.paint_prompt(painter)
        painter.end()
        colors = [image.pixelColor(x, y) for x in range(image.width()) for y in range(12, 48)]
        return any(c.red() > 240 and c.green() > 220 and c.blue() < 60 for c in colors)

    dialog = make_dialog()
    view = dialog.view
    assert PROMPT == "Please click on the plane" and view._prompt_timer.interval() == 5000
    assert not view.is_prompting() and not is_yellow()
    dialog.plane_button.click()
    assert view.is_prompting() and is_yellow()
    view._prompt_timer.start(10)
    qtbot.waitUntil(lambda: not view.is_prompting(), timeout=2000)
    assert dialog.plane_button.isChecked() and not is_yellow()
    view._prompt_timer.setInterval(5000)
    click(qtbot, dialog, 4, 9, 1)  # beside the aircraft: asked again
    assert view.is_prompting()
    click(qtbot, dialog, 4, 0, 1)
    assert not view.is_prompting()
    dialog.plane_button.click()
    dialog.plane_button.click()
    assert not view.is_prompting()


def test_the_buttons_are_named_after_what_they_add(make_dialog):
    dialog = make_dialog()
    texts = lambda: (dialog.plane_button.text(), dialog.space_button.text())  # noqa: E731
    assert texts() == ("Point on plane", "Point to space")
    dialog.sphere_radio.click()
    assert texts() == ("Sphere on plane", "Sphere to space")
    dialog.point_radio.click()
    assert texts() == ("Point on plane", "Point to space")
    column = [dialog.model_combo, dialog.bend_slider, dialog.point_radio, dialog.plane_button]
    tops = [w.mapTo(dialog, QPoint()).y() for w in [*column, dialog.list]]
    assert tops == sorted(tops) and len(set(tops)) == 5
    assert dialog.space_button.y() == dialog.plane_button.y()


def test_bend_bends_the_model_and_the_points_on_it(qtbot, make_dialog, library):
    library.custom.add("bending", 8, 0, 1, 0, True)
    library.custom.add("bending", 8, 0, 1, 0, False)
    dialog = make_dialog("bending")
    slider, view = dialog.bend_slider, dialog.view
    assert slider.isEnabled() and (slider.minimum(), slider.maximum()) == (-32, 64)
    assert dialog.bend() == 0 and dialog.bend_label.text() == "0.00°"
    orbit = view.orbit
    slider.setValue(64)
    assert dialog.bend_label.text() == "16.00°" and view.orbit is orbit
    assert [(p.x, p.y, p.z) for p in view._points] == [(8, 0, 5), (8, 0, 1)]
    assert dialog.boxes["z"].value() == 1 and dialog.reports == []  # both are those at bend 0

    dialog.plane_button.click()
    click(qtbot, dialog, 6, 1, 4)  # half of it is 3 m higher here
    point = dialog.chosen()
    assert (point.x, point.y, point.z) == pytest.approx((6, 1, 1), abs=0.05)
    added = view._points[-1]
    assert (added.x, added.y, added.z) == pytest.approx((6, 1, 4), abs=0.05)

    dialog.model_combo.setCurrentText("jet")
    assert not slider.isEnabled() and dialog.bend() == 0
    dialog.model_combo.setCurrentText("bending")
    assert slider.isEnabled() and dialog.bend() == 0


def test_the_slider_of_a_helicopter_tilts_its_rotor(make_dialog, library):
    path = library.models_dir / "jet" / "mesh-simple.json"
    ends = [{"bend_deg": tilt, "vertices": [[8, 4, 1 + tilt]]} for tilt in (0, 6)]
    rotor = {"bend_control": "Rotor_tilt_deg", "moving": [2], "samples": ends, "see_through": [0]}
    path.write_text(json.dumps(json.loads(path.read_text()) | rotor))
    dialog = make_dialog("jet")
    slider, title = dialog.bend_slider, dialog.bend_title
    assert title.text() == "Rotor tilt" and (slider.minimum(), slider.maximum()) == (0, 24)
    assert slider.toolTip() == "Tilts the rotor of the model shown here, from 0° to 6°"
    slider.setValue(1)
    assert dialog.bend() == 0.25 and dialog.bend_label.text() == "0.25°"

    dialog.model_combo.setCurrentText("bending")
    assert title.text() == "Bend" and slider.toolTip().startswith("Bends the model shown here")
    dialog.model_combo.setCurrentText("prop")  # its surface cannot be used
    assert title.text() == "Bend" and not slider.isEnabled()


def test_what_the_aircraft_hides_is_found_out_when_the_bend_settles(qtbot, make_dialog, library):
    library.custom.add("bending", 4, 0, -3, 0, False)  # below the plate
    dialog = make_dialog("bending")
    view = dialog.view
    view.orbit.turn(0, 150)  # from above
    color = lambda: view._color("Custom 01", (4, 0, -3)).name()  # noqa: E731
    assert color() == "#ffa11f"
    asked = []
    occluder = library.occluder
    library.occluder = lambda model, bend: asked.append(bend) or occluder(model, bend)
    dialog.bend_slider.setValue(8)
    dialog.bend_slider.setValue(16)
    assert view._hides is None and color() == "#ffa11f" and asked == []  # as it was
    qtbot.waitUntil(lambda: view._hides is not None, timeout=2000)
    assert color() == "#ffa11f" and asked == [4.0]


def test_a_sphere_starts_with_a_radius_of_one_metre(qtbot, make_dialog):
    dialog = make_dialog()
    dialog.sphere_radio.click()
    dialog.plane_button.click()
    click(qtbot, dialog, 4, 0, 1)
    assert dialog.chosen().r == 1.0 == dialog.boxes["r"].value()
    assert dialog.type_label.text() == "Sphere" and dialog.boxes["r"].isEnabled()
    dialog.boxes["r"].setValue(0)  # a sphere has one
    assert dialog.chosen().r == 0.01


def test_dragging_turns_moves_and_zooms_and_adds_nothing(qtbot, make_dialog):
    dialog = make_dialog()
    view, orbit = dialog.view, dialog.view.orbit
    dialog.plane_button.click()
    yaw, target, distance = orbit.yaw, orbit.target.copy(), orbit.distance
    start = pixel(dialog, 4, 0, 1)
    for button in (LEFT, Qt.MouseButton.MiddleButton):
        qtbot.mousePress(view, button, pos=start)
        _move(view, start + QPoint(60, 5), button)
        qtbot.mouseRelease(view, button, pos=start + QPoint(60, 5))
    assert orbit.yaw != yaw and not np.allclose(orbit.target, target) and names(dialog) == []
    centre = QPointF(view.rect().center())
    wheel = QWheelEvent(
        centre,
        view.mapToGlobal(centre),
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(view, wheel)
    assert orbit.distance < distance


def test_a_click_on_the_cube_turns_the_model_and_adds_nothing(qtbot, make_dialog):
    dialog = make_dialog()
    view, orbit = dialog.view, dialog.view.orbit
    dialog.plane_button.click()
    target, distance = orbit.target.copy(), orbit.distance

    def on_cube(name):
        """The middle of a side of the cube."""
        side = next(side for side in seen_sides(orbit) if side.name == name)
        return (view._cube_corner() + QPointF(*side.centre)).toPoint()

    qtbot.mouseClick(view, LEFT, pos=on_cube("TOP"))
    qtbot.waitUntil(lambda: view._turning.state() == view._turning.State.Stopped)
    assert (orbit.yaw, orbit.pitch) == (0, 90)
    assert orbit.target == pytest.approx(target) and orbit.distance == distance
    assert names(dialog) == [] and view.is_placing()
    # An edge of the only side seen leads on.
    qtbot.mouseClick(view, LEFT, pos=on_cube("TOP") - QPoint(0, 25))
    qtbot.waitUntil(lambda: view._turning.state() == view._turning.State.Stopped)
    assert (orbit.yaw, orbit.pitch) == pytest.approx((180, 45))
    # Pressed on the cube and released beside it is no click, and neither turns it.
    qtbot.mousePress(view, LEFT, pos=on_cube("FRONT"))
    _move(view, QPoint(50, 90), LEFT)
    qtbot.mouseRelease(view, LEFT, pos=QPoint(50, 90))
    assert (orbit.yaw, orbit.pitch) == pytest.approx((180, 45)) and names(dialog) == []
    # Taking the model stops it on the way.
    qtbot.mouseClick(view, LEFT, pos=on_cube("FRONT"))
    qtbot.mousePress(view, LEFT, pos=QPoint(50, 90))
    assert view._turning.state() == view._turning.State.Stopped
    qtbot.mouseRelease(view, LEFT, pos=QPoint(300, 90))


def test_the_cell_under_the_mouse_is_lit(qtbot, make_dialog):
    view = make_dialog().view

    def blue():
        image = QImage(view.size(), QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        view.paint_cube(painter)
        painter.end()
        return image.pixelColor(place) == CUBE_UNDER

    top = next(side for side in seen_sides(view.orbit) if side.name == "TOP")
    corner = next(cell for cell in top.cells if cell.direction == (1, 1, 1))
    middle = np.mean(corner.corners, axis=0)
    place = (view._cube_corner() + QPointF(*middle)).toPoint()
    assert not blue()
    _move(view, place, Qt.MouseButton.NoButton)
    assert blue()
    QApplication.sendEvent(view, QEvent(QEvent.Type.Leave))
    assert not blue()


def _move(view, pos, buttons):
    """``qtbot.mouseMove`` does not say which buttons are down."""
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        view.mapToGlobal(QPointF(pos)),
        Qt.MouseButton.NoButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view, event)


@pytest.mark.parametrize("is_sphere", [False, True])
def test_a_point_in_space_is_exactly_where_it_was_typed(make_dialog, is_sphere):
    dialog = make_dialog()
    dialog.sphere_radio.setChecked(is_sphere)
    dialog.plane_button.click()
    dialog.space_button.click()
    assert not dialog.plane_button.isChecked()
    small = dialog.space_dialog
    assert small.isModal() and small.radius_box.isVisible() == is_sphere
    for axis, value in (("x", 12.5), ("y", -3), ("z", 40.125)):
        small.boxes[axis].setValue(value)
    small.radius_box.setValue(2)
    small.buttons.button(small.buttons.StandardButton.Ok).click()
    point = dialog.chosen()
    assert (point.x, point.y, point.z) == (12.5, -3, 40.125) and not point.on_plane
    assert point.r == (2 if is_sphere else 0) and dialog.reports == [1]

    dialog.space_button.click()
    dialog.space_dialog.reject()
    assert len(names(dialog)) == 1


def test_the_values_of_the_chosen_point_can_be_changed(make_dialog, library):
    library.custom.add("jet", 1, 2, 3, 0, True)
    library.custom.add("jet", 4, 5, 6, 2, False)
    dialog = make_dialog()
    assert [box.value() for box in dialog.boxes.values()] == [1, 2, 3, 0]
    assert dialog.type_label.text() == "Point" and not dialog.boxes["r"].isEnabled()
    dialog.list.setCurrentRow(1)
    assert [box.value() for box in dialog.boxes.values()] == [4, 5, 6, 2] and dialog.reports == []
    dialog.boxes["y"].setValue(-5)
    dialog.boxes["r"].setValue(3)
    first, second = library.custom.points("jet")
    assert (second.x, second.y, second.z, second.r) == (4, -5, 6, 3) and first.y == 2
    assert dialog.reports == [1, 1]


def test_delete_removes_the_chosen_one(make_dialog, library):
    for x in range(3):
        library.custom.add("jet", x, 0, 0, 0, True)
    dialog = make_dialog()
    dialog.list.setCurrentRow(1)
    dialog.delete_button.click()
    assert names(dialog) == ["Custom 01", "Custom 03"] and dialog.chosen().name == "Custom 03"
    dialog.delete_button.click()
    dialog.delete_button.click()
    assert names(dialog) == [] and dialog.chosen() is None and len(dialog.reports) == 3
    assert not dialog.delete_button.isEnabled() and not dialog.boxes["x"].isEnabled()


def test_every_model_has_its_own_points(qtbot, make_dialog, library):
    library.custom.add("prop", 1, 2, 3, 0, True)
    dialog = make_dialog("unknown")
    models = [dialog.model_combo.itemText(i) for i in range(dialog.model_combo.count())]
    assert models == ["bending", "jet", "prop"]
    assert dialog.model_id() == "bending" and names(dialog) == []
    dialog.plane_button.click()
    dialog.model_combo.setCurrentIndex(2)  # its surface cannot be used
    assert names(dialog) == ["Custom 01"] and "unexpected shape" in dialog.view.message.text()
    assert not dialog.plane_button.isChecked() and not dialog.plane_button.isEnabled()
    assert not dialog.view.is_placing() and dialog.space_button.isEnabled()
    assert not dialog.bend_slider.isEnabled()
    dialog.model_combo.setCurrentIndex(0)
    dialog.plane_button.click()
    assert dialog.view.is_placing()


def test_the_99th_point_is_the_last(qtbot, make_dialog, library):
    for _ in range(MAX_CUSTOM - 1):
        library.custom.add("jet", 0, 0, 0, 0, True)
    dialog = make_dialog()
    dialog.plane_button.click()
    click(qtbot, dialog, 4, 0, 1)
    assert dialog.count_label.text() == "99 / 99" and len(names(dialog)) == 99
    assert not dialog.plane_button.isEnabled() and not dialog.space_button.isEnabled()
    dialog.delete_button.click()
    assert dialog.plane_button.isEnabled() and dialog.space_button.isEnabled()


def test_without_opengl_only_points_in_space_can_be_added(make_dialog):
    dialog = make_dialog(can_draw=False)
    assert dialog.view.message.text() == NO_OPENGL
    assert not dialog.plane_button.isEnabled() and dialog.space_button.isEnabled()


def test_points_are_painted_over_the_model(make_dialog, library):
    library.custom.add("jet", 4, 0, 1, 0, True)
    library.custom.add("jet", 4, 0, -3, 0, False)  # below the plate
    library.custom.add("jet", 2, 2, 1, 1, True)
    dialog = make_dialog()
    dialog.view.orbit.turn(0, 150)  # from above
    image = QImage(dialog.view.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    dialog.view.paint_points(painter)
    painter.end()
    assert image.pixelColor(pixel(dialog, 4, 0, 1)).name() == "#29db45"
    assert image.pixelColor(pixel(dialog, 4, 0, -3)).name() == "#ffa11f"
    assert image.pixelColor(pixel(dialog, 2, 2, 1)).blue() > 10
