from __future__ import annotations

import json
import os
import random
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QAction, QColor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox

from ai_mod_painter.core import frame_mask, jxl
from ai_mod_painter.core.aircraft_mask import PALETTE
from ai_mod_painter.core.custom_weather import CUSTOM_WEATHER_NAME
from ai_mod_painter.core.depth import distances_m
from ai_mod_painter.core.focus import INFINITY_STEP
from ai_mod_painter.core.image_cache import decode
from ai_mod_painter.core.keypoint_polygons import KeypointPolygon, TicTac
from ai_mod_painter.core.keypoint_sets import KeypointSet
from ai_mod_painter.core.keypoints import Box, Dot
from ai_mod_painter.core.layer_presets import default_preset
from ai_mod_painter.core.manual_keypoints import (
    MANUAL_FILE,
    Manual,
    ManualPoint,
    read_manual,
    write_manual,
)
from ai_mod_painter.core.prompt_queue import queue_file_name
from ai_mod_painter.core.review import CONFIG_NAME, Review, read_approved, write_review
from ai_mod_painter.core.tags import TAGS_NAME, read_tags, toggle_tag
from ai_mod_painter.ui import animation_panel, image_view, main_window
from ai_mod_painter.ui.animation_panel import (
    KEYPOINTS_ROLE,
    TAGS_ROLE,
    keypoints_rect,
    tags_rect,
    thumb_rect,
    trash_rect,
)
from ai_mod_painter.ui.image_view import MAX_ZOOM, MIN_ZOOM
from ai_mod_painter.ui.keypoints_dialog import KeypointsDialog
from ai_mod_painter.ui.layers_panel import (
    CUSTOM_MODE,
    CYCLE_MODE,
    DEFAULT_MODE,
    MASK_BLINKING,
    MASK_STEADY,
    WARNING_BACKGROUND,
)
from ai_mod_painter.ui.main_window import MainWindow
from ai_mod_painter.ui.master_bar import MARK_HEIGHT, SLIDER_MAX_WIDTH
from tests.conftest import make_image
from tests.scenes import flight_scene

BLUE = (0, 0, 255, 255)
GREEN = (0, 255, 0, 255)


@pytest.fixture
def window(qtbot, settings, tmp_path):
    win = MainWindow(
        settings=settings,
        prompts_dir=tmp_path / "prompts",
        queue_dir=tmp_path / "queue",
    )
    qtbot.addWidget(win)
    win.resize(1200, 800)
    win.show()
    qtbot.waitExposed(win)
    yield win
    win.close()


def frame_tree(make_tree, frames=3, name="anim", extra=None):
    """Frames with a blue base layer and a frame-specific green dot in a top layer."""
    spec: dict[str, object] = {}
    for i in range(frames):
        spec[f"{name}/frame{i}/base.png"] = {"size": (8, 4), "color": BLUE}
        spec[f"{name}/frame{i}/top.png"] = {
            "size": (8, 4),
            "color": (0, 0, 0, 0),
            "pixels": {(i, 0): GREEN},
        }
    spec.update(extra or {})
    return make_tree(spec)


def open_first(qtbot, window, root):
    assert window.open_root(root)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(0)
    qtbot.waitUntil(lambda: window.shown_index == window.frame_index, timeout=5000)


def pixel(window, x, y):
    color = window.image.pixelColor(x, y)
    return color.red(), color.green(), color.blue(), color.alpha()


def test_panels_toggle_from_menu_and_bar(window):
    assert window.panel_visible(window.animations)
    window.show_animations_action.setChecked(False)
    assert not window.panel_visible(window.animations)
    assert not window.master.left_toggle.isChecked()
    window.master.left_toggle.setChecked(True)
    assert window.panel_visible(window.animations)

    window.master.right_toggle.setChecked(False)
    assert not window.panel_visible(window.layers)
    assert not window.show_layers_action.isChecked()
    window.show_layers_action.setChecked(True)
    assert window.panel_visible(window.layers)


def test_pagination_of_many_animations(qtbot, window, make_tree):
    root = make_tree({f"anim{i}/": None for i in range(250)})
    assert window.open_root(root)
    panel = window.animations
    assert panel.page_total() == 3
    assert len(panel.visible_animations()) == 100
    assert panel.visible_animations()[0].name == "anim0"
    assert panel.visible_animations()[1].name == "anim1"
    panel.set_page(2)
    assert [p.name for p in panel.visible_animations()][:2] == ["anim200", "anim201"]
    assert len(panel.visible_animations()) == 50
    panel.set_page(5)
    assert panel.current_page == 2


def test_the_first_animation_of_a_folder_and_of_a_page_opens(qtbot, window, make_tree, monkeypatch):
    monkeypatch.setattr(animation_panel, "PAGE_SIZE", 3)
    root = make_tree({f"a{i}/f0/base.png": {"size": (8, 4), "color": BLUE} for i in range(8)})
    panel, opened = window.animations, []
    panel.animation_selected.connect(lambda path: opened.append(path.name))

    def shows(name):
        qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)
        qtbot.waitUntil(lambda: window.animation.path.name == name, timeout=5000)
        assert selected_name(window) == name

    window.open_root(root)
    shows("a0")
    panel._next.click()
    shows("a3")
    panel.select_next(-1)  # over the edge of the page: nothing between is opened
    shows("a2")
    panel.select_next(1)
    shows("a3")
    field = panel.page_edit
    field.selectAll()
    qtbot.keyClicks(field, "3")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    shows("a6")
    window.reload()  # Ctrl+R keeps it
    qtbot.waitUntil(lambda: not window._loading, timeout=5000)
    shows("a6")
    panel.set_page(0)
    shows("a0")
    panel.select_row(1)
    shows("a1")
    window.reload()
    qtbot.waitUntil(lambda: not window._loading, timeout=5000)
    shows("a1")
    assert opened == ["a0", "a3", "a2", "a3", "a6", "a0", "a1"]


def test_the_page_field_jumps_to_a_typed_page(qtbot, window, make_tree):
    root = make_tree({f"anim{i}/": None for i in range(250)})
    assert window.open_root(root)
    panel = window.animations
    field = panel.page_edit
    assert field.isEnabled() and field.text() == "1"

    field.setFocus()
    field.selectAll()
    qtbot.keyClicks(field, "3")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert panel.current_page == 2
    assert panel.visible_animations()[0].name == "anim200"
    assert field.text() == "3"
    assert not field.hasFocus()

    panel.set_page(0)  # ‹ › updates the field too
    assert field.text() == "1"


def test_the_page_field_takes_no_page_outside_the_list(qtbot, window, make_tree):
    root = make_tree({f"anim{i}/": None for i in range(250)})
    assert window.open_root(root)
    panel = window.animations
    field = panel.page_edit
    field.setFocus()
    field.selectAll()
    qtbot.keyClicks(field, "x")  # letters cannot be typed
    assert field.text() == "1"
    for typed in ("4", "0"):  # 3 pages: Enter does not jump, the field shows page 1 again
        field.setFocus()
        field.selectAll()
        qtbot.keyClicks(field, typed)
        qtbot.keyClick(field, Qt.Key.Key_Return)
        assert panel.current_page == 0 and field.text() == "1"

    field.setFocus()
    field.selectAll()
    qtbot.keyClicks(field, "2")
    qtbot.keyClick(field, Qt.Key.Key_Escape)
    assert panel.current_page == 0 and field.text() == "1"


def test_window_keys_do_nothing_in_the_page_field(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    field = window.animations.page_edit
    field.setFocus()
    for key in (Qt.Key.Key_Right, Qt.Key.Key_A, Qt.Key.Key_D, Qt.Key.Key_S):
        qtbot.keyClick(field, key)
    assert window.frame_index == 0
    assert not window.animations.marked_animations()
    assert read_approved(window.animation.path) is False


def test_open_root_error_is_shown(window, tmp_path):
    assert not window.open_root(tmp_path / "missing")
    assert "Cannot open" in window.message_label.text()


def test_open_animation_shows_first_frame_and_layers(qtbot, window, make_tree):
    root = frame_tree(make_tree, extra={"anim/frame0/scene.json": "{}", "anim/frame9/x.json": "{}"})
    open_first(qtbot, window, root)

    assert len(window.animation.frames) == 3  # frame9 has no images: skipped
    assert window.master.label.text() == "frame0  (1 / 3)"
    assert [s.key for s in window.layers.states()] == ["base.png", "top.png"]
    assert pixel(window, 0, 0) == GREEN
    assert pixel(window, 1, 0) == BLUE
    assert (window.image.width(), window.image.height()) == (8, 4)


def test_slider_changes_the_frame(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    window.master.slider.setValue(2)
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)
    assert pixel(window, 2, 0) == GREEN
    assert pixel(window, 0, 0) == BLUE
    assert window.master.label.text() == "frame2  (3 / 3)"


def test_layer_changes_recompose(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))

    window.layers.set_red("top.png", True)
    qtbot.waitUntil(lambda: window.shown_index == 0 and pixel(window, 0, 0)[:3] == (255, 0, 0))

    window.layers.set_visible("top.png", False)
    qtbot.waitUntil(lambda: window.shown_index == 0 and pixel(window, 0, 0) == BLUE)

    window.layers.set_visible("top.png", True)
    window.layers.set_red("top.png", False)
    window.layers.move_to_row("base.png", 0)  # base on top now covers the green dot
    qtbot.waitUntil(lambda: [s.key for s in window.layers.states()] == ["top.png", "base.png"])
    qtbot.waitUntil(lambda: window.shown_index == 0 and pixel(window, 0, 0) == BLUE)


def test_layer_toggle_by_clicking_the_icons(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    view = window.layers.list_widget
    rect = view.visualItemRect(view.item(0))  # top row: top.png
    eye = QPoint(rect.left() + 4 + 9, rect.center().y())
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=eye)
    assert not window.layers.states()[1].visible
    qtbot.waitUntil(lambda: window.shown_index == 0 and pixel(window, 0, 0) == BLUE)


def test_animation_without_images(qtbot, window, make_tree):
    root = make_tree({"empty/frame0/scene.json": "{}"})
    assert window.open_root(root)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(0)
    assert window.view.message() == "No images in this animation"
    assert not window.master.play_button.isEnabled()
    window.toggle_play()
    assert not window.is_playing()


def test_playback_loops_until_stop(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    window.play()
    assert window.is_playing()
    seen = []
    for _ in range(4):
        window._on_tick()
        qtbot.waitUntil(lambda: window.shown_index == window.frame_index, timeout=5000)
        seen.append(window.frame_index)
    assert seen == [1, 2, 0, 1]  # wraps from the last frame to the first
    window.toggle_play()
    assert not window.is_playing()
    assert window.master.play_button.text() == "▶"


def test_playback_holds_a_frame_that_is_not_decoded(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    window.play()
    window._shown_index = None  # pretend the current frame is still decoding
    window._on_tick()
    assert window.frame_index == 0


def test_reload_picks_up_new_frames(qtbot, window, make_tree, tmp_path):
    root = frame_tree(make_tree, frames=2)
    open_first(qtbot, window, root)
    window.master.slider.setValue(1)
    qtbot.waitUntil(lambda: window.shown_index == 1)
    make_image(root / "anim" / "frame2" / "base.png", size=(8, 4), color=BLUE)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.reload()
    assert len(window.animation.frames) == 3
    assert window.frame_index == 1  # stays on the same frame folder


def test_status_shows_pixel_under_cursor_and_zoom(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    view = window.view
    for zoom in (1.0, 4.0):
        view.set_zoom(zoom)
        view.centerOn(0, 0)
        target = view.mapFromScene(0.5, 0.5)
        move = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            target.toPointF(),
            view.viewport().mapToGlobal(target).toPointF(),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(view.viewport(), move)
        # At 1x the integer view position can land on a neighbouring pixel; at 4x it
        # is inside pixel 0,0 for sure. Either way the label names the pixel and its colour.
        point = view.image_point_at(target)
        assert point is not None
        if zoom >= 4:
            assert (point.x(), point.y()) == (0, 0)
        expected = "#00FF00FF" if (point.x(), point.y()) == (0, 0) else "#0000FFFF"
        assert window.pixel_label.text() == f" | X: {point.x()}, Y: {point.y()} | {expected}"
        assert window.zoom_label.text() == f"zoom {zoom * 100:.0f} %"
    QApplication.sendEvent(view.viewport(), QEvent(QEvent.Type.Leave))
    assert window.pixel_label.text() == ""


def test_the_status_has_the_field_of_view_and_neither_size_nor_file(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, keypoint_tree(make_tree))
    assert window.fov_label.text() == " | FOV 96°"
    status = window.fov_label.parentWidget()
    window.animations.set_models_folder(models_dir)
    window.animations.rectangle_button.click()
    hover(window, 0, 0)
    texts = [w.text() for w in sorted(status.findChildren(QLabel), key=lambda w: w.x()) if w.text()]
    assert "".join(texts).split(" | ") == [
        "zoom 800 %",
        "FOV 96°",
        "X: 0, Y: 0",
        "#00FF00FF",
        window.box_label.toolTip(),
    ]
    QApplication.processEvents()  # the zoom has another width now
    place = window.box_label.x()
    QApplication.sendEvent(window.view.viewport(), QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert window.pixel_label.text() == "" and window.box_label.x() == place
    window.master.slider.setValue(2)  # no scene.json there
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)
    assert window.fov_label.text() == ""


def move_mouse(view, target):
    move = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        target.toPointF(),
        view.viewport().mapToGlobal(target).toPointF(),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), move)


def hover(window, x, y):
    """Move the mouse over pixel x, y of the image (at 8x, safely inside it)."""
    view = window.view
    view.set_zoom(8.0)
    view.centerOn(x, y)
    target = view.mapFromScene(x + 0.5, y + 0.5)
    move_mouse(view, target)
    point = view.image_point_at(target)
    assert (point.x(), point.y()) == (x, y)


DEPTH = (0x03, 0x52, 0x81, 0xFF)  # 217 729 cm
SKY = (0xFF, 0xFF, 0xFF, 0x00)


def test_the_status_shows_the_distance_from_render_z_png(qtbot, window, make_tree):
    root = make_tree(
        {
            "anim/frame0/base.png": {"size": (8, 4), "color": BLUE},
            "anim/frame0/render.z.png": {"size": (8, 4), "color": DEPTH, "pixels": {(1, 0): SKY}},
        }
    )
    open_first(qtbot, window, root)
    qtbot.waitUntil(lambda: window.animation.frames[0].files["render.z.png"] in window.cache)
    hover(window, 0, 0)
    assert window.pixel_label.text() == " | X: 0, Y: 0 | #0000FFFF | distance 2177.29 m from camera"
    hover(window, 1, 0)
    assert window.pixel_label.text() == " | X: 1, Y: 0 | #0000FFFF | distance ∞ from camera"
    # The layer stays hidden: the image is the blue base.
    assert pixel(window, 0, 0) == BLUE
    assert not next(s for s in window.layers.states() if s.key == "render.z.png").visible


def test_a_smaller_render_z_png_is_scaled_to_the_image(qtbot, window, make_tree):
    # The canvas is the bottom layer: a.z.png (8 x 4) sorts below render.z.png (4 x 2).
    root = make_tree(
        {
            "anim/frame0/base.png": {"size": (8, 4), "color": BLUE},
            "anim/frame0/a.z.png": {"size": (8, 4), "color": DEPTH},
            "anim/frame0/render.z.png": {"size": (4, 2), "color": DEPTH, "pixels": {(3, 1): SKY}},
        }
    )
    open_first(qtbot, window, root)
    qtbot.waitUntil(lambda: window.animation.frames[0].files["render.z.png"] in window.cache)
    hover(window, 4, 2)
    assert window.pixel_label.text().endswith(" | distance 2177.29 m from camera")
    hover(window, 7, 3)
    assert window.pixel_label.text().endswith(" | distance ∞ from camera")


@pytest.mark.parametrize("picture", ["render-photo.png", "render.png"])
def test_a_reduced_depth_image_counts_as_one_of_the_whole_size(
    qtbot, window, make_tree, monkeypatch, picture
):
    """It is the lowest layer, which gives the size of the canvas."""
    frame = f"anim/frame0/{picture}"
    root = make_tree({frame: {"size": (16, 8), "color": BLUE}})
    folder = (root / frame).parent
    cm = np.array([[10000, 10000, 11000, 12000]] * 2)
    small = np.dstack([cm >> 16, cm >> 8 & 255, cm & 255]).astype(np.uint8)
    (folder / "z.jxl").write_bytes(jxl.encode(small, None))
    whole = distances_m(decode(folder / "z.jxl"), (16, 8))
    used = []

    def refocus(image, distances, *_args):
        used.append(distances)
        return image

    monkeypatch.setattr(main_window, "refocus", refocus)
    open_first(qtbot, window, root)
    qtbot.waitUntil(lambda: folder / "z.jxl" in window.cache)
    assert window.image.size().toTuple() == (16, 8) and pixel(window, 15, 7) == BLUE
    assert window.layers.size_warning() is None
    for x, distance in ((4, "100.00"), (6, "104.38"), (7, "107.27"), (15, "120.00")):
        hover(window, x, 5)
        assert window.pixel_label.text().endswith(f" | distance {distance} m from camera")

    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert used and np.array_equal(used[-1], whole)
    window.master.focus_check.click()

    window.layers.show_states(
        [replace(s, visible=s.key == "z.jxl") for s in window.layers.states()]
    )
    window.layers.changed.emit()
    qtbot.waitUntil(lambda: pixel(window, 6, 5) != BLUE, timeout=5000)
    assert np.array_equal(distances_m(window.image), whole)


def test_without_render_z_png_the_status_shows_no_distance(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    hover(window, 0, 0)
    assert window.pixel_label.text() == " | X: 0, Y: 0 | #00FF00FF"


def test_zoom_is_clamped(window):
    view = window.view
    view.set_zoom(1000)
    assert view.zoom() == MAX_ZOOM
    assert window.zoom_label.text() == "zoom 6400 %"
    view.set_zoom(0.0001)
    assert view.zoom() == pytest.approx(MIN_ZOOM)
    assert window.zoom_label.text() == "zoom 1.6 %"
    view.set_zoom(1)
    view.zoom_by_steps(4)
    assert view.zoom() == pytest.approx(2.0)


# --- frame position and playback across animations --------------------------------------


def switch_to(qtbot, window, row):
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(row)
    qtbot.waitUntil(lambda: window.shown_index == window.frame_index, timeout=5000)


def test_frame_position_is_kept_when_the_next_animation_has_enough_frames(qtbot, window, make_tree):
    root = frame_tree(make_tree, frames=3, name="a1")
    frame_tree(make_tree, frames=5, name="a2")
    frame_tree(make_tree, frames=2, name="a3")
    open_first(qtbot, window, root)
    window.master.slider.setValue(2)
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)

    switch_to(qtbot, window, 1)  # 5 frames: stays on the third frame
    assert window.frame_index == 2
    assert window.master.label.text() == "frame2  (3 / 5)"

    switch_to(qtbot, window, 2)  # 2 frames: back to the first frame
    assert window.frame_index == 0


def test_playback_keeps_running_on_animation_switch(qtbot, window, make_tree):
    root = frame_tree(make_tree, name="a1")
    frame_tree(make_tree, name="a2")
    open_first(qtbot, window, root)
    window.play()
    switch_to(qtbot, window, 1)
    assert window.is_playing()
    assert window.animation.name == "a2"


# --- layer modes ------------------------------------------------------------------------


def preset_tree(make_tree, names=("a1", "a2")):
    spec: dict[str, object] = {}
    for name in names:
        for file_name in ("render.png", "render_scene.png", "Render_Aircraft.png", "extra.png"):
            spec[f"{name}/frame0/{file_name}"] = {"size": (8, 4)}
    return make_tree(spec)


def test_default_preset_on_open_and_custom_after_a_change(qtbot, window, make_tree):
    open_first(qtbot, window, preset_tree(make_tree))
    states = window.layers.states()
    assert [s.key for s in states][:2] == ["render_scene.png", "render.png"]
    assert {s.key: (s.visible, s.red) for s in states} == {
        "render_scene.png": (False, False),
        "render.png": (True, False),
        "render_aircraft.png": (False, True),
        "extra.png": (True, False),
    }
    assert window.layers.mode() == DEFAULT_MODE

    window.layers.set_visible("extra.png", False)
    assert window.layers.mode() == CUSTOM_MODE

    switch_to(qtbot, window, 1)  # another animation: Default again
    assert window.layers.mode() == DEFAULT_MODE
    assert {s.key: s.visible for s in window.layers.states()}["extra.png"] is True


def test_clicking_an_eye_switches_to_custom(qtbot, window, make_tree):
    open_first(qtbot, window, preset_tree(make_tree))
    view = window.layers.list_widget
    rect = view.visualItemRect(view.item(0))
    eye = QPoint(rect.left() + 13, rect.center().y())
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=eye)
    assert window.layers.mode() == CUSTOM_MODE


def test_reorder_switches_to_custom_and_default_applies_the_preset_again(qtbot, window, make_tree):
    open_first(qtbot, window, preset_tree(make_tree))
    window.layers.move_to_row("render_scene.png", 0)
    qtbot.waitUntil(lambda: window.layers.mode() == CUSTOM_MODE, timeout=5000)
    assert window.layers.states()[-1].key == "render_scene.png"

    window.layers.mode_combo.activated.emit(0)  # the user picks Default
    assert window.layers.mode() == DEFAULT_MODE
    assert window.layers.states()[0].key == "render_scene.png"


def test_reload_keeps_the_custom_layer_setup(qtbot, window, make_tree):
    open_first(qtbot, window, preset_tree(make_tree))
    window.layers.set_visible("extra.png", False)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.reload()
    assert {s.key: s.visible for s in window.layers.states()}["extra.png"] is False
    assert window.layers.mode() == CUSTOM_MODE


# --- prompt queue -----------------------------------------------------------------------


A1 = "a1-EGLL-approach"
A2 = "a2-EGLL-approach"
"""Animations at London Heathrow: their prompts are in ``prompts/london``."""
SUMMER_NOON = "2020-06-01T12:00Z"


def scene_with(weather_time):
    return json.dumps({"random": {"weather_time": weather_time}})


def write_prompt(
    tmp_path,
    name="convert_summer",
    text="in {SOURCE_IMAGE} out {DESTINATION_IMAGE} at {UTC_TIME}",
    city="london",
):
    folder = tmp_path / "prompts" / city
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.md").write_text(text, encoding="utf-8")


def test_add_queues_the_filled_prompt_for_render_png(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    write_prompt(tmp_path, name="convert_winter")
    window.load_prompts()
    combo = window.master.prompt_combo
    assert combo.count() == 0  # no animation yet
    assert not window.master.add_button.isEnabled()
    root = make_tree(
        {
            f"{A1}/frame0/render.png": {"size": (8, 4)},
            f"{A1}/frame0/scene.json": scene_with("2020-02-01T14:37Z"),
            f"{A1}/frame1/other.png": {"size": (8, 4)},
        }
    )
    open_first(qtbot, window, root)
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "convert_summer",
        "convert_winter",
    ]
    assert window.master.add_button.isEnabled()

    window.master.add_button.click()
    window.master.add_button.click()  # same frame and prompt: the same queue file
    queued = list((tmp_path / "queue").iterdir())
    source = root / A1 / "frame0" / "render.png"
    template = tmp_path / "prompts" / "london" / "convert_summer.md"
    assert [p.name for p in queued] == [queue_file_name(source, template)]
    destination = source.with_name("render-photo.png")
    assert queued[0].read_text(encoding="utf-8") == (
        f"in {source} out {destination} at 2020-02-01 14:37"
    )
    assert f"Queued convert_summer for {A1}/frame0 at 2020-02-01 14:37 UTC" in (
        window.message_label.text()
    )
    assert source.with_name("prompt.md").read_bytes() == queued[0].read_bytes()
    weather = json.loads(source.with_name(CUSTOM_WEATHER_NAME).read_text(encoding="utf-8"))
    assert (weather["prompt"], weather["season"]) == ("convert_summer", "summer")
    assert {p.name for p in (root / A1).iterdir()} == {CONFIG_NAME, "frame0", "frame1"}

    config = json.loads((root / A1 / CONFIG_NAME).read_text(encoding="utf-8"))
    assert [(r["prompt"], r["frame"], r["queue_file"]) for r in config["prompts"]] == [
        ("convert_summer.md", "frame0", queued[0].name),
        ("convert_summer.md", "frame0", queued[0].name),
    ]
    assert all(r["queued_at"] for r in config["prompts"])

    window.master.slider.setValue(1)  # frame1 has no render.png
    assert not window.master.add_button.isEnabled()


@pytest.mark.parametrize("how", ["add_prompt", "approve_and_add_random"])
def test_add_and_s_say_the_scene_and_what_it_lacks(qtbot, window, make_tree, tmp_path, how):
    write_prompt(tmp_path, text="{CAMERA_AND_AIRCRAFT}")
    scene = json.loads(flight_scene(("Jet", 0, 10), heights=[120.4, 95.6]))
    scene["random"] = {"weather_time": SUMMER_NOON}
    old = json.loads(json.dumps(scene))
    for entry in (old["camera"], *old["aircraft"]):
        del entry["height_above_terrain_m"]
    jet = {"size": (400, 200), "color": (0, 0, 0, 0), "pixels": {(150, 90): (9, 9, 9, 255)}}
    spec = {}
    for name, data in ((A1, scene), (A2, old)):
        spec[f"{name}/frame0/render.png"] = {"size": (400, 200)}
        spec[f"{name}/frame0/aircraft-0.png"] = jet
        spec[f"{name}/frame0/scene.json"] = json.dumps(data)
    root = make_tree(spec)
    open_first(qtbot, window, root)
    getattr(window, how)()
    said = (root / A1 / "frame0" / "prompt.md").read_text(encoding="utf-8")
    assert said.startswith("Kamera je 120 m nad terénem. V obraze o velikosti 400 × 200 px")
    assert "- Jet: vlevo 150, nahoře 90, vpravo 151, dole 91, výška 96 m nad terénem" in said
    assert "lacks" not in window.message_label.text()

    switch_to(qtbot, window, 1)
    getattr(window, how)()
    said = (root / A2 / "frame0" / "prompt.md").read_text(encoding="utf-8")
    assert "- Jet: vlevo 150, nahoře 90, vpravo 151, dole 91\n" in said and "Kamera" not in said
    lacks = "; the prompt lacks: no heights above the terrain in scene.json"
    assert window.message_label.text().endswith(lacks)


def test_add_without_weather_time_queues_nothing(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = make_tree({f"{A1}/frame0/render.png": {"size": (8, 4)}})  # no scene.json
    open_first(qtbot, window, root)
    assert window.master.add_button.isEnabled()
    window.master.add_button.click()
    assert queued(tmp_path) == []
    assert not (root / A1 / CONFIG_NAME).exists()
    assert "no weather_time" in window.message_label.text()
    assert "{UTC_TIME}" in window.message_label.text()


def test_add_is_disabled_without_prompts(qtbot, window, make_tree):
    window.load_prompts()
    open_first(qtbot, window, make_tree({f"{A1}/frame0/render.png": {"size": (8, 4)}}))
    assert window.master.prompt_combo.count() == 0
    assert not window.master.add_button.isEnabled()


# --- review: approve, mark, delete, reload ----------------------------------------------


def wait_reviews(qtbot, window):
    qtbot.waitUntil(window.animations.are_reviews_loaded, timeout=5000)


def click_icon(qtbot, panel, row, rect_of):
    view = panel.list_widget
    rect = rect_of(view.visualItemRect(view.item(row)))
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())


def test_approve_writes_the_config_and_is_read_back(qtbot, window, make_tree):
    root = make_tree({"a1/": None, "a2/": None})
    assert window.open_root(root)
    panel = window.animations

    click_icon(qtbot, panel, 0, thumb_rect)
    assert read_approved(root / "a1")
    assert panel.is_approved(root / "a1")
    assert not panel.is_approved(root / "a2")
    click_icon(qtbot, panel, 1, thumb_rect)
    assert selected_name(window) == "a1"  # an icon click does not open the animation

    assert window.open_root(root)  # read back from the file
    assert panel.is_approved(root / "a1")

    click_icon(qtbot, panel, 0, thumb_rect)
    assert not panel.is_approved(root / "a1")
    config = json.loads((root / "a1" / CONFIG_NAME).read_text(encoding="utf-8"))
    assert config["approved"] is False
    assert config["approved_changed_at"]


def test_trash_marks_and_approve_clears_the_mark(qtbot, window, make_tree):
    root = make_tree({"a1/": None, "a2/": None})
    assert window.open_root(root)
    panel = window.animations
    wait_reviews(qtbot, window)
    assert not panel.delete_button.isEnabled()

    click_icon(qtbot, panel, 1, trash_rect)
    assert panel.is_marked(root / "a2")
    assert panel.delete_button.isEnabled()
    assert panel.delete_button.text() == "Delete Selected (1)"
    assert config(root / "a2")["marked_for_deletion"] is True
    assert config(root / "a2")["marked_changed_at"]

    click_icon(qtbot, panel, 1, thumb_rect)
    assert not panel.is_marked(root / "a2")
    assert panel.is_approved(root / "a2")
    assert not panel.delete_button.isEnabled()


def test_delete_selected_asks_and_deletes_only_the_marked_folders(
    qtbot, window, make_tree, monkeypatch
):
    root = frame_tree(make_tree, name="a1")
    frame_tree(make_tree, name="a2")
    make_tree({"a3/frame0/scene.json": "{}"})
    open_first(qtbot, window, root)  # a1 is open
    wait_reviews(qtbot, window)
    panel = window.animations
    click_icon(qtbot, panel, 0, trash_rect)
    click_icon(qtbot, panel, 2, trash_rect)

    asked = []
    monkeypatch.setattr(
        window, "_confirm_delete", lambda count, hidden: asked.append(count) or False
    )
    panel.delete_button.click()
    assert asked == [2]
    assert (root / "a1").exists() and (root / "a3").exists()

    monkeypatch.setattr(window, "_confirm_delete", lambda count, hidden: True)
    panel.delete_button.click()
    assert not (root / "a1").exists()
    assert not (root / "a3").exists()
    assert (root / "a2").exists()
    assert window.animation is None  # the open animation was closed first
    assert [p.name for p in panel.animations] == ["a2"]
    assert not panel.delete_button.isEnabled()
    assert window.message_label.text() == "Deleted 2 animation folders"


def test_reload_keeps_the_page_and_the_marks(qtbot, window, make_tree):
    root = make_tree({f"anim{i}/": None for i in range(150)})
    assert window.open_root(root)
    panel = window.animations
    panel.set_page(1)
    panel.toggle_marked(root / "anim120")
    make_tree({"anim150/": None})

    window.reload()  # Ctrl+R
    assert panel.current_page == 1
    assert panel.is_marked(root / "anim120")
    assert len(panel.animations) == 151

    wait_reviews(qtbot, window)
    assert panel.marked_animations() == [root / "anim120"]


def test_trash_is_the_last_icon_of_the_row(window, make_tree):
    assert window.open_root(make_tree({"a1/": None}))
    view = window.animations.list_widget
    row = view.visualItemRect(view.item(0))
    assert trash_rect(row).left() > thumb_rect(row).left()
    assert trash_rect(row).right() <= row.right()


def row_state(panel, path):
    return panel.is_approved(path), panel.is_marked(path)


def test_the_last_of_approve_and_mark_wins(qtbot, window, make_tree):
    root = make_tree({"a1/": None})
    a1 = root / "a1"
    assert window.open_root(root)
    panel = window.animations

    click_icon(qtbot, panel, 0, thumb_rect)
    assert row_state(panel, a1) == (True, False)
    click_icon(qtbot, panel, 0, trash_rect)  # marking takes the approval back
    assert row_state(panel, a1) == (False, True)
    assert not read_approved(a1)
    click_icon(qtbot, panel, 0, thumb_rect)  # approving removes the mark
    assert row_state(panel, a1) == (True, False)
    click_icon(qtbot, panel, 0, thumb_rect)
    assert row_state(panel, a1) == (False, False)
    click_icon(qtbot, panel, 0, trash_rect)
    click_icon(qtbot, panel, 0, trash_rect)
    assert row_state(panel, a1) == (False, False)


# --- window-wide keys -------------------------------------------------------------------


def press(qtbot, widget, key, modifier=Qt.KeyboardModifier.NoModifier):
    widget.setFocus()
    qtbot.keyClick(widget, key, modifier)


def test_up_and_down_move_through_the_list_across_pages_and_stop_at_the_ends(
    qtbot, window, make_tree
):
    root = make_tree({f"anim{i}/": None for i in range(101)})
    assert window.open_root(root)
    panel = window.animations
    target = window.layers.list_widget  # keys work wherever the focus is

    panel.select_row(-1)
    press(qtbot, target, Qt.Key.Key_Up)  # nothing selected: ↑ takes the last row
    assert panel.selected_animation().name == "anim99"
    press(qtbot, target, Qt.Key.Key_Down)  # last row of page 1 -> first row of page 2
    assert panel.current_page == 1
    assert panel.selected_animation().name == "anim100"
    press(qtbot, target, Qt.Key.Key_Down)  # the very last animation: stays
    assert panel.selected_animation().name == "anim100"
    press(qtbot, target, Qt.Key.Key_Up)  # back to the last row of page 1
    assert panel.current_page == 0
    assert panel.selected_animation().name == "anim99"

    panel.select_row(0)
    press(qtbot, panel.list_widget, Qt.Key.Key_Up)  # the very first animation: stays
    assert panel.current_page == 0
    assert panel.selected_animation().name == "anim0"


def test_ctrl_up_and_down_move_between_the_marked_animations_across_pages(
    qtbot, window, make_tree, monkeypatch
):
    monkeypatch.setattr(animation_panel, "PAGE_SIZE", 3)
    root = make_tree({f"a{i}/": None for i in range(9)})
    for i in (1, 2, 7):
        write_review(root / f"a{i}", Review(marked=True))
    assert window.open_root(root)
    wait_reviews(qtbot, window)
    panel = window.animations
    target = window.layers.list_widget  # keys work wherever the focus is
    ctrl = Qt.KeyboardModifier.ControlModifier

    seen = []
    for _ in range(4):  # nothing selected: from the top of the page; stays on the last one
        press(qtbot, target, Qt.Key.Key_Down, ctrl)
        seen.append((selected_name(window), panel.current_page))
    assert seen == [("a1", 0), ("a2", 0), ("a7", 2), ("a7", 2)]  # page 2 has none
    seen = []
    for _ in range(3):
        press(qtbot, panel.list_widget, Qt.Key.Key_Up, ctrl)
        seen.append((selected_name(window), panel.current_page))
    assert seen == [("a2", 0), ("a1", 0), ("a1", 0)]

    panel.set_page(1)
    panel.select_row(-1)  # nothing selected there: up looks from its last row
    press(qtbot, target, Qt.Key.Key_Up, ctrl)
    assert (selected_name(window), panel.current_page) == ("a2", 0)
    assert [p.name for p in panel.marked_animations()] == ["a1", "a2", "a7"]


def test_ctrl_up_and_down_do_nothing_without_a_marked_animation(qtbot, window, make_tree):
    assert window.open_root(make_tree({f"a{i}/": None for i in range(3)}))
    wait_reviews(qtbot, window)
    panel = window.animations
    # Nothing selected, then a row; the list itself selects its first row when it gets the focus.
    for row, widget in ((-1, window.layers.list_widget), (1, panel.list_widget)):
        panel.select_row(row)
        before = panel.selected_animation()
        for key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            press(qtbot, widget, key, Qt.KeyboardModifier.ControlModifier)
            assert panel.selected_animation() == before


def test_ctrl_down_waits_until_the_marks_of_all_pages_are_read(
    qtbot, window, make_tree, monkeypatch
):
    root = make_tree({"a1/": None, "a2/": None})
    write_review(root / "a2", Review(marked=True))
    assert window.open_root(root)
    wait_reviews(qtbot, window)
    monkeypatch.setattr(window.animations, "are_reviews_loaded", lambda: False)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
    assert selected_name(window) == "a1"
    assert "Still reading" in window.message_label.text()


def test_down_opens_the_next_animation(qtbot, window, make_tree):
    root = frame_tree(make_tree, name="a1")
    frame_tree(make_tree, name="a2")
    open_first(qtbot, window, root)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        press(qtbot, window.master.prompt_combo, Qt.Key.Key_Down)
    assert window.animation.name == "a2"


def test_the_frames_are_stepped_through_and_wrap(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree, frames=3))
    actions = {a.shortcut().toString(): a for a in window.findChildren(QAction)}
    seen = []
    for key in (",", ".", "."):
        actions[key].trigger()
        seen.append(window.frame_index)
    assert seen == [2, 0, 1]


def selected_name(window):
    return window.animations.selected_animation().name


def test_d_acts_on_the_selected_row_then_moves_down(qtbot, window, make_tree):
    root = make_tree({f"a{i}/": None for i in range(3)})
    assert window.open_root(root)
    panel = window.animations
    target = window.layers.list_widget  # keys work wherever the focus is
    a = [root / f"a{i}" for i in range(3)]

    panel.toggle_approved(a[0])
    panel.select_row(0)
    press(qtbot, target, Qt.Key.Key_D)  # green -> red
    assert row_state(panel, a[0]) == (False, True)
    assert not read_approved(a[0])
    assert selected_name(window) == "a1"
    press(qtbot, target, Qt.Key.Key_D)  # grey -> red
    assert row_state(panel, a[1]) == (False, True)
    assert selected_name(window) == "a2"

    panel.select_row(0)
    press(qtbot, target, Qt.Key.Key_D)  # red -> grey
    assert row_state(panel, a[0]) == (False, False)
    assert selected_name(window) == "a1"

    panel.select_row(2)  # the very last animation: acts and stays
    press(qtbot, target, Qt.Key.Key_D)
    assert row_state(panel, a[2]) == (False, True)
    assert selected_name(window) == "a2"


def test_a_does_nothing_wherever_the_focus_is(qtbot, window, make_tree, tmp_path):
    folder = tmp_path / "prompts" / "london"
    folder.mkdir(parents=True)
    for name in ("convert_winter", "a_first"):
        (folder / f"{name}.md").write_text("x", encoding="utf-8")
    root = frame_tree(make_tree, name="x-EGLL-approach")
    open_first(qtbot, window, frame_tree(make_tree, name="y-EGLL-approach"))
    combo = window.master.prompt_combo
    combo.setCurrentIndex(next(i for i in range(combo.count()) if "winter" in combo.itemText(i)))
    prompt = combo.currentText()
    for widget in (combo, window.layers.list_widget, window.animations.list_widget):
        for modifier in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
            press(qtbot, widget, Qt.Key.Key_A, modifier)
    assert combo.currentText() == prompt  # it would jump to a_first
    assert selected_name(window) == "x-EGLL-approach"
    assert not read_approved(root / "x-EGLL-approach")


def test_d_moves_on_to_the_next_page(qtbot, window, make_tree):
    root = make_tree({f"anim{i}/": None for i in range(102)})
    assert window.open_root(root)
    panel = window.animations
    panel.select_row(99)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_D)
    assert panel.is_marked(root / "anim99")  # the row is on page 1, no longer shown
    assert panel.current_page == 1
    assert selected_name(window) == "anim100"


def test_d_without_a_selection_does_nothing(qtbot, window, make_tree):
    root = make_tree({"a1/": None, "a2/": None})
    assert window.open_root(root)
    window.animations.select_row(-1)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_D)
    assert window.animations.selected_animation() is None
    assert row_state(window.animations, root / "a1") == (False, False)


def test_thumb_and_trash_buttons_do_not_move_the_selection(qtbot, window, make_tree):
    root = make_tree({"a1/": None, "a2/": None})
    assert window.open_root(root)
    panel = window.animations
    panel.select_row(0)
    click_icon(qtbot, panel, 0, thumb_rect)
    assert selected_name(window) == "a1"
    click_icon(qtbot, panel, 0, trash_rect)
    assert selected_name(window) == "a1"


def visible(window):
    return {s.key: s.visible for s in window.layers.states()}


def aircraft_tree(make_tree):
    spec = {f"a1/frame{i}/render.png": {"size": (8, 4), "color": BLUE} for i in range(2)}
    spec["a1/frame0/Render_Aircraft.png"] = {"size": (8, 4), "color": GREEN}
    spec.update({f"a2/frame{i}/render.png": {"size": (8, 4), "color": BLUE} for i in range(2)})
    return make_tree(spec)


def test_ctrl_space_shows_and_hides_render_aircraft(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    window.load_prompts()
    open_first(qtbot, window, aircraft_tree(make_tree))
    assert visible(window)["render_aircraft.png"] is False  # Default: hidden
    before = visible(window)

    press(qtbot, window.layers.list_widget, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
    assert visible(window) == {**before, "render_aircraft.png": True}
    assert window.layers.mode() == CUSTOM_MODE
    press(
        qtbot, window.animations.list_widget, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier
    )
    assert visible(window) == before

    assert queued(tmp_path) == []  # Ctrl+Space no longer adds a prompt
    assert window.is_playing() is False  # Ctrl+Space is not Play


def test_ctrl_space_does_nothing_without_render_aircraft_in_the_frame(qtbot, window, make_tree):
    open_first(qtbot, window, aircraft_tree(make_tree))
    window.master.slider.setValue(1)  # a1 frame1 has no render_aircraft.png
    qtbot.waitUntil(lambda: window.shown_index == 1, timeout=5000)
    before = visible(window)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
    assert visible(window) == before
    assert window.layers.mode() == DEFAULT_MODE

    switch_to(qtbot, window, 1)  # a2 has no render_aircraft.png at all
    before = visible(window)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
    assert visible(window) == before
    assert window.layers.mode() == DEFAULT_MODE


def test_ctrl_space_works_in_a_text_field(qtbot, window, make_tree):
    open_first(qtbot, window, aircraft_tree(make_tree))
    field = window.animations.findChild(QLineEdit)
    text = field.text()
    press(qtbot, field, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
    assert visible(window)["render_aircraft.png"] is True
    assert field.text() == text
    assert window.is_playing() is False


def test_text_field_keeps_arrows_and_letters(qtbot, window, make_tree):
    root = make_tree({"a1/": None, "a2/": None})
    assert window.open_root(root)
    panel = window.animations
    panel.select_row(0)
    field = panel.findChild(QLineEdit)
    field.setText("ab")
    field.setCursorPosition(2)
    press(qtbot, field, Qt.Key.Key_Left)
    press(qtbot, field, Qt.Key.Key_A)
    press(qtbot, field, Qt.Key.Key_Down)
    assert field.text() == "aab"
    assert panel.selected_animation().name == "a1"
    assert not panel.is_approved(root / "a1")


# --- tags ---------------------------------------------------------------------------------


@pytest.fixture
def tagged(qtbot, window, make_tree):
    """Three animations with one image each; the first one is open."""
    root = make_tree({f"a{i}/frame{i}/base.png": {"size": (8, 4)} for i in range(3)})
    window.tagged = [root / f"a{i}" / f"frame{i}" for i in range(3)]
    open_first(qtbot, window, root)
    return window


def settle(qtbot, window):
    """Wait until the selected animation is loaded and its image shown."""
    path = window.animations.selected_animation()
    qtbot.waitUntil(
        lambda: (
            window.animation is not None
            and window.animation.path == path
            and not window._loading
            and window.shown_index == window.frame_index
        ),
        timeout=5000,
    )


def row_tags(window):
    view = window.animations.list_widget
    return [view.item(i).data(TAGS_ROLE) for i in range(view.count())]


def send_key(window, key, modifiers=Qt.KeyboardModifier.NoModifier, vk=0, repeat=False):
    """A key with its Windows virtual key code, as a keyboard sends it."""
    event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers, 0, vk, 0, "", repeat)
    window.layers.list_widget.setFocus()
    QApplication.sendEvent(window.layers.list_widget, event)


def test_an_image_gets_several_tags_and_the_animation_stays(qtbot, tagged):
    target = tagged.layers.list_widget  # keys work wherever the focus is
    for key, tags in ((Qt.Key.Key_9, {9}), (Qt.Key.Key_2, {2, 9}), (Qt.Key.Key_4, {2, 4, 9})):
        press(qtbot, target, key)
        assert read_tags(tagged.tagged[0]) == row_tags(tagged)[0] == tags
        assert selected_name(tagged) == "a0"
    assert tagged.message_label.text() == "Tags 2, 4, 9: frame0"
    assert row_tags(tagged)[1:] == [set(), set()]
    assert not any(tagged.animations.is_approved(f.parent) for f in tagged.tagged)


def test_the_same_key_takes_the_tag_away_and_0_all_of_them(qtbot, tagged):
    target = tagged.layers.list_widget
    for key in (Qt.Key.Key_1, Qt.Key.Key_3, Qt.Key.Key_1):
        press(qtbot, target, key)
    assert read_tags(tagged.tagged[0]) == row_tags(tagged)[0] == {3}
    press(qtbot, target, Qt.Key.Key_3)
    assert tagged.message_label.text() == "No tags: frame0"
    assert [p.name for p in tagged.tagged[0].iterdir()] == ["base.png"]
    for key in (Qt.Key.Key_5, Qt.Key.Key_6, Qt.Key.Key_0, Qt.Key.Key_0):
        press(qtbot, target, key)
    assert row_tags(tagged)[0] == set() and selected_name(tagged) == "a0"
    assert [p.name for p in tagged.tagged[0].iterdir()] == ["base.png"]


@pytest.mark.parametrize(
    ("key", "modifiers", "vk"),
    [
        (Qt.Key.Key_2, Qt.KeyboardModifier.KeypadModifier, 0x62),
        pytest.param(
            0x11A,  # ě has no name in Qt
            Qt.KeyboardModifier.NoModifier,
            0x32,
            marks=pytest.mark.skipif(sys.platform != "win32", reason="Windows key codes"),
        ),
        (Qt.Key.Key_2, Qt.KeyboardModifier.ShiftModifier, 0x32),
    ],
    ids=["keypad", "czech", "czech with shift"],
)
def test_the_digit_keys_of_other_keyboards_tag_too(tagged, key, modifiers, vk):
    send_key(tagged, key, modifiers, vk)
    assert read_tags(tagged.tagged[0]) == {2}


def test_modifiers_and_a_held_key_do_not_tag(tagged):
    send_key(tagged, Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier, 0x32)
    send_key(tagged, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier, 0x32)
    send_key(tagged, Qt.Key.Key_2, vk=0x32, repeat=True)
    assert row_tags(tagged) == [set()] * 3 and selected_name(tagged) == "a0"


def test_digits_are_typed_into_the_page_field(qtbot, tagged):
    field = tagged.animations.page_edit
    field.clear()
    press(qtbot, field, Qt.Key.Key_1)
    assert field.text() == "1"
    assert row_tags(tagged) == [set()] * 3 and selected_name(tagged) == "a0"


def test_1_leaves_the_zoom_and_ctrl_1_shows_100_percent(tagged):
    view = tagged.view
    view.set_zoom(4.0)
    send_key(tagged, Qt.Key.Key_1, vk=0x31)
    assert view.zoom() == 4.0
    send_key(tagged, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier, 0x31)
    assert view.zoom() == 1.0
    shortcuts = [a.shortcut().toString() for a in tagged.findChildren(QAction)]
    assert "Ctrl+1" in shortcuts and "1" not in shortcuts


def test_nothing_is_tagged_while_the_animation_is_loading(qtbot, tagged):
    tagged.animations.select_row(1)
    tagged.toggle_tag(2)  # the picture is still the one before
    assert row_tags(tagged) == [set()] * 3 and selected_name(tagged) == "a1"
    assert "still loading" in tagged.message_label.text()
    settle(qtbot, tagged)
    tagged.toggle_tag(2)
    assert row_tags(tagged) == [set(), {2}, set()]


def test_an_animation_without_images_has_nothing_to_tag(qtbot, window, make_tree):
    assert window.open_root(make_tree({"a1/": None, "a2/": None}))
    window.toggle_tag(1)  # nothing selected
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(0)
    window.toggle_tag(1)
    assert "No image to tag in a1" in window.message_label.text()
    assert selected_name(window) == "a1"


def test_a_tag_that_cannot_be_stored_stays_on_the_row_and_says_why(qtbot, tagged, monkeypatch):
    path = tagged.tagged[0] / TAGS_NAME
    path.write_text("mine", encoding="utf-8")
    press(qtbot, tagged.layers.list_widget, Qt.Key.Key_2)
    assert path.read_text(encoding="utf-8") == "mine"
    assert "not valid JSON" in tagged.message_label.text()
    path.unlink()

    def fail(folder, tag):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(animation_panel, "toggle_tag", fail)
    press(qtbot, tagged.layers.list_widget, Qt.Key.Key_2)
    assert "Cannot write the tags of a0: Permission denied" in tagged.message_label.text()
    assert row_tags(tagged) == [set()] * 3 and selected_name(tagged) == "a0"


def test_tags_are_read_again_by_reload(tagged):
    toggle_tag(tagged.tagged[1], 3)
    assert row_tags(tagged) == [set()] * 3
    tagged.reload()
    assert row_tags(tagged) == [set(), {3}, set()]
    toggle_tag(tagged.tagged[1], 3)
    tagged.reload()
    assert row_tags(tagged) == [set()] * 3


def test_the_tags_are_drawn_left_of_the_thumb_and_leave_the_icons(qtbot, tagged):
    tagged.show()
    view = tagged.animations.list_widget
    row = view.visualItemRect(view.item(1))
    one, nine = tags_rect(row), tags_rect(row, 9)
    assert one == tags_rect(row, 0) and one.right() == nine.right() < thumb_rect(row).left()
    assert one.size() == thumb_rect(row).size() and one.width() < nine.width() < row.width() / 2

    def parts(rect):
        image = view.viewport().grab().toImage()
        name = QRect(row.left(), row.top(), rect.left() - row.left(), row.height())
        icons = QRect(rect.right() + 1, row.top(), row.right() - rect.right(), row.height())
        return [image.copy(part) for part in (name, rect, icons)]

    before, before_nine = parts(one), parts(nine)
    for tag in range(1, 10):
        assert tagged.animations.toggle_tag(tagged.tagged[1], tag) == set(range(1, tag + 1))
        if tag == 1:  # the name does not move
            name, picture, icons = parts(one)
            assert name == before[0] and picture != before[1] and icons == before[2]
    _, picture, icons = parts(nine)
    assert picture != before_nine[1] and icons == before_nine[2]
    click_icon(qtbot, tagged.animations, 1, thumb_rect)
    assert tagged.animations.is_approved(tagged.tagged[1].parent)


def test_a_digit_only_stops_alt_s(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    open_first(qtbot, window, render_tree(make_tree, names=(egll(1), egll(2), egll(3))))
    press_alt_s(qtbot, window)
    assert window.is_batch_running
    press(qtbot, window.layers.list_widget, Qt.Key.Key_2)
    assert not window.is_batch_running and row_tags(window) == [set()] * 3


def test_a_narrow_panel_shortens_the_names_and_keeps_the_icons(window, make_tree):
    assert window.open_root(make_tree({f"{'long-' * 30}{i}/": None for i in range(3)}))
    window.show()
    view = window.animations.list_widget
    assert view.horizontalScrollBar().maximum() == 0
    assert trash_rect(view.visualItemRect(view.item(0))).right() < view.viewport().width()


# --- prompt marks above the slider ------------------------------------------------------


def render_tree(make_tree, names=(A1, A2), frames=3, weather_time=SUMMER_NOON):
    """``render.png`` and ``scene.json`` in every frame; ``weather_time=None``: no scene."""
    spec: dict[str, object] = {
        f"{name}/frame{i}/render.png": {"size": (8, 4)} for name in names for i in range(frames)
    }
    if weather_time is not None:
        scene = scene_with(weather_time)
        spec.update({f"{name}/frame{i}/scene.json": scene for name in names for i in range(frames)})
    return make_tree(spec)


def choose_prompt(window, name):
    combo = window.master.prompt_combo
    combo.setCurrentIndex(combo.findText(name))


def test_add_marks_the_frame_with_the_color_of_the_last_prompt(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path, name="convert")
    write_prompt(tmp_path, name="convert_winter")
    root = render_tree(make_tree)
    open_first(qtbot, window, root)
    colors = window.master.prompt_colors()
    assert window.master.slider.marks() == {}

    choose_prompt(window, "convert")
    window.add_prompt()
    assert window.master.slider.marks() == {0: colors["convert.md"]}

    choose_prompt(window, "convert_winter")
    window.add_prompt()  # the last prompt of the frame wins
    window.master.slider.setValue(2)
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)
    choose_prompt(window, "convert")
    window.add_prompt()
    assert window.master.slider.marks() == {
        0: colors["convert_winter.md"],
        2: colors["convert.md"],
    }

    switch_to(qtbot, window, 1)  # another animation: no prompts there
    assert window.master.slider.marks() == {}
    switch_to(qtbot, window, 0)  # back: the marks come from the log
    assert window.master.slider.marks() == {
        0: colors["convert_winter.md"],
        2: colors["convert.md"],
    }


def test_marks_are_drawn_above_their_frame(qtbot, window, make_tree):
    open_first(qtbot, window, render_tree(make_tree, names=(A1,), frames=5))
    slider = window.master.slider
    strip = window.master.mark_strip
    slider.set_marks({1: QColor("#FF0000")})
    slider.setValue(4)
    image = strip.grab().toImage()
    y = MARK_HEIGHT // 2
    assert image.pixelColor(slider.mark_x(1), y) == QColor("#FF0000")
    assert image.pixelColor(slider.mark_x(3), y) != QColor("#FF0000")
    assert strip.geometry().bottom() < slider.geometry().top()  # the strip is above


def test_slider_may_grow_to_400_px():
    assert SLIDER_MAX_WIDTH == 400


# --- S: approve and add a random prompt -------------------------------------------------


def queued(tmp_path):
    folder = tmp_path / "queue"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def config(path):
    return json.loads((path / CONFIG_NAME).read_text(encoding="utf-8"))


WINTER = ("convert_winter_deep_snow.md", "convert_winter_light_snow.md")


def test_s_approves_and_adds_a_random_prompt_of_the_season_and_never_unapproves(
    qtbot, window, make_tree, tmp_path
):
    for name in ("convert", "convert_autumn", *(Path(n).stem for n in WINTER)):
        write_prompt(tmp_path, name=name)
    window.load_prompts()
    window._rng = random.Random(7)
    root = render_tree(make_tree, names=(A1,), weather_time="2020-02-01T14:37Z")
    a1 = root / A1
    open_first(qtbot, window, root)

    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert row_state(window.animations, a1) == (True, False)
    first = config(a1)
    assert len(first["prompts"]) == 1
    assert first["prompts"][0]["prompt"] == window.master.selected_prompt().name
    assert "(winter) for" in window.message_label.text()
    assert "at 2020-02-01 14:37 UTC" in window.message_label.text()
    assert len(queued(tmp_path)) == 1
    queue_file = tmp_path / "queue" / queued(tmp_path)[0]
    written = [a1 / "frame0" / name for name in ("prompt.md", CUSTOM_WEATHER_NAME)]
    assert written[0].read_bytes() == queue_file.read_bytes() and written[1].exists()
    assert not (a1 / "prompt.md").exists()
    assert 0 in window.master.slider.marks()

    for _ in range(5):
        press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert row_state(window.animations, a1) == (True, False)  # still approved
    second = config(a1)
    assert second == first  # it has a prompt already
    assert "has a prompt already" in window.message_label.text()

    prompts = set()
    for _ in range(8):
        press(qtbot, window.layers.list_widget, Qt.Key.Key_D)
        assert queued(tmp_path) == [] and not any(path.exists() for path in written)
        assert window.master.slider.marks() == {}
        press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
        assert len(queued(tmp_path)) == 1 and 0 in window.master.slider.marks()
        prompts.add(config(a1)["prompts"][-1]["prompt"])
    assert prompts == set(WINTER)  # random winter ones
    assert [bool(p.get("removed_at")) for p in config(a1)["prompts"]] == [True] * 8 + [False]
    assert selected_name(window) == A1  # the very last animation: stays


def test_s_takes_a_deletion_mark_away(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    window.load_prompts()
    root = render_tree(make_tree, names=(A1,))
    open_first(qtbot, window, root)
    window.animations.toggle_marked(root / A1)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert row_state(window.animations, root / A1) == (True, False)


def test_s_without_render_png_only_approves(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    window.load_prompts()
    root = make_tree({f"{A1}/frame0/other.png": {"size": (8, 4)}})
    open_first(qtbot, window, root)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert window.animations.is_approved(root / A1)
    assert queued(tmp_path) == []
    assert "no render.png" in window.message_label.text()


def test_s_queues_for_the_shown_frame_then_moves_down(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    window.load_prompts()
    root = render_tree(make_tree)
    open_first(qtbot, window, root)
    window.master.slider.setValue(2)
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert window.animations.is_approved(root / A1)
    assert not window.animations.is_approved(root / A2)
    assert selected_name(window) == A2
    assert window.animation.name == A2
    source = root / A1 / "frame2" / "render.png"
    template = tmp_path / "prompts" / "london" / "convert_summer.md"
    assert queued(tmp_path) == [queue_file_name(source, template)]
    assert [p["frame"] for p in config(root / A1)["prompts"]] == ["frame2"]


@pytest.mark.parametrize(
    ("weather_time", "prompt"),
    [
        ("2020-03-01T00:00Z", "convert_spring.md"),
        ("2020-08-31T23:59Z", "convert_summer.md"),
        ("2020-11-15T12:00Z", "convert_autumn.md"),
        ("2020-12-01T08:00Z", "convert_winter.md"),
    ],
)
def test_s_picks_the_prompt_by_the_season_of_weather_time(
    qtbot, window, make_tree, tmp_path, weather_time, prompt
):
    for name in ("convert", "convert_spring", "convert_summer", "convert_autumn", "convert_winter"):
        write_prompt(tmp_path, name=name)
    root = render_tree(make_tree, names=(A1,), weather_time=weather_time)
    open_first(qtbot, window, root)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert [p["prompt"] for p in config(root / A1)["prompts"]] == [prompt]


@pytest.mark.parametrize(
    ("weather_time", "picked"),
    [
        ("2020-04-01T12:00Z", {"convert_spring.md"}),
        (SUMMER_NOON, {"convert_summer.md"}),
        ("2020-10-01T12:00Z", {"convert_autumn.md"}),
        ("2020-01-01T12:00Z", {"convert_winter_no_snow.md", "convert_winter_light_rain.md"}),
    ],
)
def test_s_picks_rain_only_in_winter(qtbot, window, make_tree, tmp_path, weather_time, picked):
    for season in ("spring", "summer", "autumn"):
        write_prompt(tmp_path, name=f"convert_{season}")
        write_prompt(tmp_path, name=f"convert_{season}_light_rain")
    write_prompt(tmp_path, name="convert_winter_no_snow")
    write_prompt(tmp_path, name="convert_winter_light_rain")
    window._rng = random.Random(3)
    root = render_tree(make_tree, names=(A1,), weather_time=weather_time)
    open_first(qtbot, window, root)
    for _ in range(8):
        press(qtbot, window.layers.list_widget, Qt.Key.Key_D)
        press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert {p["prompt"] for p in config(root / A1)["prompts"]} == picked


@pytest.mark.parametrize(
    ("weather_time", "picked"),
    [
        ("2020-01-15T12:00Z", {"convert_summer.md"}),
        ("2020-07-15T12:00Z", {"convert_winter_no_snow.md", "convert_winter_light_rain.md"}),
    ],
)
def test_s_picks_the_season_of_the_southern_hemisphere_in_cape_town(
    qtbot, window, make_tree, tmp_path, weather_time, picked
):
    for name in ("summer", "summer_light_rain", "winter_no_snow", "winter_light_rain"):
        write_prompt(tmp_path, name=f"convert_{name}", city="cape_town")
    window._rng = random.Random(3)
    name = "a1-FACT-approach"
    root = render_tree(make_tree, names=(name,), weather_time=weather_time)
    open_first(qtbot, window, root)
    for _ in range(8):
        press(qtbot, window.layers.list_widget, Qt.Key.Key_D)
        press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert {p["prompt"] for p in config(root / name)["prompts"]} == picked


def test_s_without_weather_time_only_approves(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(A1,), weather_time="")  # sun not drawn at random
    open_first(qtbot, window, root)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert window.animations.is_approved(root / A1)
    assert queued(tmp_path) == []
    assert "no weather_time" in window.message_label.text()


def test_s_without_a_prompt_for_the_season_only_approves(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path, name="convert_winter")
    root = render_tree(make_tree, names=(A1,), weather_time="2020-07-01T12:00Z")
    open_first(qtbot, window, root)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert window.animations.is_approved(root / A1)
    assert queued(tmp_path) == []
    assert "no prompt for summer" in window.message_label.text()


def test_s_with_a_bad_weather_time_only_approves(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(A1,), weather_time="soon")
    open_first(qtbot, window, root)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert window.animations.is_approved(root / A1)
    assert queued(tmp_path) == []
    assert "'soon'" in window.message_label.text()


def test_the_prompts_come_from_the_city_of_the_airport_code(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path, name="convert_london")
    write_prompt(tmp_path, name="convert_prague", city="prague")
    root = render_tree(
        make_tree, names=(A1, "b-2026-12-11-14-14-36-2-LKPR-takeoff", "c-XXXX-flyby")
    )
    combo = window.master.prompt_combo
    open_first(qtbot, window, root)
    assert [combo.itemText(i) for i in range(combo.count())] == ["convert_london"]
    switch_to(qtbot, window, 1)
    assert [combo.itemText(i) for i in range(combo.count())] == ["convert_prague"]
    switch_to(qtbot, window, 2)  # no known airport code: no prompts
    assert combo.count() == 0
    assert not window.master.add_button.isEnabled()
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)
    assert "without a known airport code" in window.message_label.text()
    assert queued(tmp_path) == []


def test_s_moves_down_when_it_only_approves(qtbot, window, make_tree, tmp_path):
    root = make_tree({f"{A1}/frame0/other.png": {"size": (8, 4)}, f"{A2}/": None, "a3/": None})
    open_first(qtbot, window, root)
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S)  # no prompts, no render.png
    assert window.animations.is_approved(root / A1)
    assert selected_name(window) == A2
    assert queued(tmp_path) == []


def test_s_waits_until_the_selected_animation_is_loaded(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    window.load_prompts()
    root = render_tree(make_tree)
    open_first(qtbot, window, root)
    window.animations.select_row(1)  # a2 is selected, its scan has not come back yet
    assert not window.approve_and_add_random().approved
    window.approve_add_and_next()  # S: nothing done, so no move either
    assert selected_name(window) == A2
    assert not window.animations.is_approved(root / A2)
    assert not window.animations.is_approved(root / A1)
    assert queued(tmp_path) == []


# --- Alt+S: S over every gray row of the page ---------------------------------------------


def egll(i):
    return f"a{i}-EGLL-approach"


def press_alt_s(qtbot, window):
    press(qtbot, window.layers.list_widget, Qt.Key.Key_S, Qt.KeyboardModifier.AltModifier)


def run_alt_s(qtbot, window):
    press_alt_s(qtbot, window)
    qtbot.waitUntil(lambda: not window.is_batch_running, timeout=10000)


def test_alt_s_does_s_on_the_gray_rows_then_selects_the_next_page(
    qtbot, window, make_tree, tmp_path, monkeypatch
):
    monkeypatch.setattr(animation_panel, "PAGE_SIZE", 4)
    write_prompt(tmp_path)
    names = [egll(i) for i in range(1, 7)]
    root = render_tree(make_tree, names=names)
    open_first(qtbot, window, root)
    panel = window.animations
    panel.toggle_approved(root / names[1])  # green
    approved_at = config(root / names[1])["approved_changed_at"]
    panel.toggle_marked(root / names[2])  # red
    panel.select_row(3)  # Alt+S starts at the top of the page, not at the selection

    run_alt_s(qtbot, window)

    assert read_approved(root / names[0])  # page 1 is not shown any more
    assert read_approved(root / names[3])
    assert config(root / names[1]) == {"approved": True, "approved_changed_at": approved_at}
    assert panel.is_marked(root / names[2])
    assert not read_approved(root / names[2])
    assert not (root / names[5] / CONFIG_NAME).exists()
    assert len(queued(tmp_path)) == 2
    assert [r["prompt"] for r in config(root / names[0])["prompts"]] == ["convert_summer.md"]
    assert panel.current_page == 1  # the first row of the next page, not handled
    assert selected_name(window) == names[4]
    assert not (root / names[4] / CONFIG_NAME).exists()
    assert window.message_label.text() == "Alt+S: next page (approved 2, queued 2)"


def test_alt_s_stops_at_a_gray_row_without_render_png(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(egll(1), egll(3)))
    make_tree({f"{egll(2)}/frame0/other.png": {"size": (8, 4)}})
    open_first(qtbot, window, root)
    panel = window.animations

    run_alt_s(qtbot, window)
    assert panel.is_approved(root / egll(1))
    assert selected_name(window) == egll(2)
    assert window.animation.name == egll(2)
    assert not panel.is_approved(root / egll(2))
    assert not panel.is_approved(root / egll(3))
    assert window.message_label.text() == (
        f"Alt+S: stopped at {egll(2)}: no render.png (approved 1, queued 1)"
    )

    press(qtbot, panel.list_widget, Qt.Key.Key_D)  # the user decides, then goes on
    run_alt_s(qtbot, window)
    assert panel.is_approved(root / egll(3))
    assert panel.is_marked(root / egll(2))
    assert len(queued(tmp_path)) == 2
    assert window.message_label.text() == "Alt+S: last page done (approved 1, queued 1)"


def test_alt_s_names_the_rows_approved_without_a_prompt(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(egll(1), egll(3)))
    render_tree(make_tree, names=(egll(2),), weather_time="")
    open_first(qtbot, window, root)

    run_alt_s(qtbot, window)
    assert all(window.animations.is_approved(root / egll(i)) for i in (1, 2, 3))
    assert len(queued(tmp_path)) == 2
    assert window.message_label.text() == (
        f"Alt+S: last page done (approved 3, queued 2); without a prompt: {egll(2)}"
    )


def test_alt_s_takes_the_first_frame_with_render_png(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = make_tree(
        {
            f"{egll(1)}/frame0/other.png": {"size": (8, 4)},
            f"{egll(1)}/frame1/other.png": {"size": (8, 4)},
            f"{egll(1)}/frame2/render.png": {"size": (8, 4)},
            f"{egll(1)}/frame2/scene.json": scene_with(SUMMER_NOON),
        }
    )
    open_first(qtbot, window, root)
    assert window.frame_index == 0

    run_alt_s(qtbot, window)
    assert window.frame_index == 2
    assert [r["frame"] for r in config(root / egll(1))["prompts"]] == ["frame2"]


def test_esc_cancels_alt_s_and_a_second_alt_s_does_nothing(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(egll(1), egll(2)))
    assert window.open_root(root)
    press_alt_s(qtbot, window)  # selects a1; its scan is on its way
    assert window.is_batch_running
    batch = window._batch
    press_alt_s(qtbot, window)
    assert window._batch is batch

    press(qtbot, window.layers.list_widget, Qt.Key.Key_Escape)
    assert not window.is_batch_running
    assert window.message_label.text() == "Alt+S: cancelled (approved 0, queued 0)"
    qtbot.waitUntil(lambda: window.animation is not None, timeout=5000)
    qtbot.wait(50)
    assert selected_name(window) == egll(1)  # Esc did nothing else
    assert not window.animations.is_approved(root / egll(1))
    assert queued(tmp_path) == []


def test_a_click_on_another_row_cancels_alt_s(qtbot, window, make_tree, tmp_path):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(egll(1), egll(2)))
    assert window.open_root(root)
    press_alt_s(qtbot, window)
    window.animations.select_row(1)
    assert not window.is_batch_running
    qtbot.wait(100)
    assert not window.animations.is_approved(root / egll(1))


def test_alt_s_stops_when_an_animation_cannot_be_read(
    qtbot, window, make_tree, tmp_path, monkeypatch
):
    write_prompt(tmp_path)
    root = render_tree(make_tree, names=(egll(1), egll(2)))
    scan = main_window._scan

    def failing_scan(path):
        if path.name == egll(2):
            raise OSError("broken")
        return scan(path)

    monkeypatch.setattr(main_window, "_scan", failing_scan)
    assert window.open_root(root)
    run_alt_s(qtbot, window)
    assert window.animations.is_approved(root / egll(1))
    assert not window.animations.is_approved(root / egll(2))
    assert window.message_label.text() == (
        f"Alt+S: stopped at {egll(2)}: cannot read the animation: broken (approved 1, queued 1)"
    )


def test_gray_animations_are_neither_approved_nor_marked(window, make_tree):
    root = make_tree({f"{name}/": None for name in ("a", "b", "c", "d")})
    assert window.open_root(root)
    panel = window.animations
    panel.toggle_approved(root / "b")
    panel.toggle_marked(root / "c")
    assert [p.name for p in panel.gray_animations()] == ["a", "d"]
    assert panel.is_gray(root / "a")
    assert not panel.is_gray(root / "b")
    assert not panel.is_gray(root / "missing")


# --- resolution check ---------------------------------------------------------------------


def panel_background(window):
    return window.layers.grab().toImage().pixelColor(2, 2)


def test_layers_panel_turns_dark_red_when_image_sizes_differ(qtbot, window, make_tree):
    root = make_tree(
        {
            "a1/frame0/render.png": {"size": (8, 4)},
            "a1/frame1/render.png": {"size": (8, 4)},
            "a2/frame0/render.png": {"size": (8, 4)},
            "a2/frame1/render.png": {"size": (8, 4)},
            "a2/frame1/mask.png": {"size": (16, 8)},
        }
    )
    open_first(qtbot, window, root)
    normal = panel_background(window)
    assert window.layers.size_warning() is None

    switch_to(qtbot, window, 1)
    assert window.layers.size_warning() == "8 x 4 (2), 16 x 8 (1)"
    assert panel_background(window) == QColor(WARNING_BACKGROUND)

    switch_to(qtbot, window, 0)
    assert window.layers.size_warning() is None
    assert panel_background(window) == normal


# --- keypoints ----------------------------------------------------------------------------

IDENTITY = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
# The renderer's projection: w = z in camera space, negative in front of the camera.
PROJECTION = [[1.0, 0, 0, 0], [0, 2.0, 0, 0], [0, 0, 0, 50.0], [0, 0, 1, 0]]


def scene_json(x=0.0, bend=0.0):
    """One aircraft 10 m in front of a camera at the origin looking down -Z."""
    return json.dumps(
        {
            "camera": {"position": IDENTITY, "projection_matrix": PROJECTION},
            "aircraft": [
                {
                    "id": "aircraft-01",
                    "model_id": "jet",
                    "position": [[1, 0, 0, x], [0, 1, 0, 0], [0, 0, 1, -10], [0, 0, 0, 1]],
                    "rig_controls": {"Bend_both_deg": bend},
                }
            ],
        }
    )


@pytest.fixture
def models_dir(tmp_path):
    folder = tmp_path / "models"
    (folder / "jet").mkdir(parents=True)
    samples = [
        {
            "bend_deg": bend,
            "keypoints": [
                {"name": "NOSE", "x": 0, "y": 0, "z": 0, "r": 0},
                {"name": "WING", "x": bend, "y": 0, "z": 0, "r": 0},
                {"name": "SPHERE", "x": 0, "y": 0, "z": 0, "r": 1.0},
            ],
        }
        for bend in (0.0, 0.25, 0.5)
    ]
    (folder / "jet" / "keypoints-simple.json").write_text(json.dumps(samples), encoding="utf-8")
    write_wall(folder, -1.0)
    return folder


def write_wall(models_folder, z):
    """The surface of the jet: a wall across the view, ``z`` metres towards the camera."""
    mesh = {
        "triangles": [[0, 1, 2], [0, 2, 3]],
        "vertices": [[-9, -9, z], [9, -9, z], [9, 9, z], [-9, 9, z]],
        "moving": [],
        "samples": [],
    }
    path = models_folder / "jet" / "mesh-simple.json"
    path.write_text(json.dumps(mesh), encoding="utf-8")


def keypoint_tree(make_tree):
    return frame_tree(
        make_tree,
        extra={
            "anim/frame0/scene.json": scene_json(),
            "anim/frame1/scene.json": scene_json(x=2.0, bend=0.3),
        },
    )


def dots(window):
    return [(dot.x, dot.y) for dot in window.view.dots()]


def is_empty(window):
    return window.view.dots() == [] and window.view.shapes() == []


def dot_color(window):
    """The colour drawn in the middle of the nose's dot (the image centre)."""
    window.view.set_zoom(16.0)
    centre = window.view.mapFromScene(4.0, 2.0)
    return window.view.viewport().grab().toImage().pixelColor(centre).name()


def test_models_folder_and_show_keypoints_sit_under_the_compress_row(window):
    panel = window.animations
    below = panel.compress_button.mapTo(panel, QPoint(0, 0)).y()
    models = panel._models_path.mapTo(panel, QPoint(0, 0)).y()
    button = panel.keypoints_button.mapTo(panel, QPoint(0, 0)).y()
    assert below < models < button
    assert panel.keypoints_button.isCheckable() and not panel.keypoints_button.isChecked()


def test_show_keypoints_without_a_models_folder_asks_for_one(window, monkeypatch):
    shown = []
    monkeypatch.setattr(
        "ai_mod_painter.ui.main_window.QMessageBox.information",
        lambda parent, title, text: shown.append(text),
    )
    window.animations.keypoints_button.click()
    assert len(shown) == 1 and "aircraft models first" in shown[0]
    assert not window.animations.is_keypoints_on()


def test_the_keypoint_choice_button_sits_right_of_the_wider_show_keypoints(window):
    panel = window.animations
    window.show()
    show, choose = panel.keypoints_button, panel.select_keypoints_button
    left, right = show.mapTo(panel, QPoint(0, 0)), choose.mapTo(panel, QPoint(0, 0))
    assert abs(left.y() - right.y()) <= 1
    assert right.x() >= left.x() + show.width() and show.width() > 2 * choose.width()
    rectangle, funnel = panel.rectangle_button, panel.filter_button  # the row above
    start, end = rectangle.mapTo(panel, QPoint(0, 0)), funnel.mapTo(panel, QPoint(0, 0))
    assert start.x() == left.x() and end.x() > start.x() + rectangle.width() - 1
    assert right.x() + choose.width() == end.x() + funnel.width()
    assert rectangle.width() > funnel.width()


def test_choosing_keypoints_without_any_says_why(window, monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(
        "ai_mod_painter.ui.main_window.QMessageBox.information",
        lambda parent, title, text: shown.append(text),
    )
    window.animations.select_keypoints_button.click()
    (tmp_path / "empty").mkdir()
    window.animations.set_models_folder(tmp_path / "empty")
    window.animations.select_keypoints_button.click()
    assert "aircraft models first" in shown[0] and "No aircraft model" in shown[1]
    assert window.findChild(KeypointsDialog) is None


def test_unticked_keypoints_are_not_drawn_and_the_rectangle_stays(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    window.animations.rectangle_button.click()
    window.master.keypoint_slider.setValue(1)  # the nose at 4.8, the wing at 4.9
    boxes = window.view.boxes()

    window.animations.select_keypoints_button.click()
    dialog = window.findChild(KeypointsDialog)
    nose, wing, sphere = dialog.boxes
    assert [box.text() for box in dialog.boxes] == ["NOSE", "WING", "SPHERE"]
    assert all(box.isChecked() for box in dialog.boxes)
    nose.click()  # drawn at once, with the dialog still open
    assert dots(window) == [pytest.approx((4.9, 2.0))] and len(window.view.spheres()) == 1
    sphere.click()
    assert window.view.spheres() == []
    wing.click()
    assert is_empty(window) and window.view.boxes() == boxes
    assert "none is ticked" in window.message_label.text()
    dialog.all_button.click()
    assert len(dots(window)) == 2 and window.message_label.text() == ""


@pytest.mark.parametrize("unticked", [[], ["WING"], ["NOSE", "SPHERE", "WING"]])
def test_the_keypoint_choice_is_saved_at_once_and_restored(
    qtbot, window, settings, models_dir, unticked
):
    window.animations.set_models_folder(models_dir)
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    dialog.none_button.click()
    for box in dialog.boxes:
        box.setChecked(box.text() not in unticked)
    settings.sync()  # the first window is still open: nothing waits for its end
    again = MainWindow(settings=QSettings(settings.fileName(), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    again.select_keypoints()
    boxes = again.findChild(KeypointsDialog).boxes
    assert [box.text() for box in boxes if not box.isChecked()] == sorted(
        unticked, key=["NOSE", "WING", "SPHERE"].index
    )
    again.close()


@pytest.mark.parametrize(
    ("saved", "left"), [("no json", []), ("5", []), ('["OTHER", 3]', ["OTHER"])]
)
def test_an_odd_saved_choice_and_names_of_other_models(qtbot, settings, models_dir, saved, left):
    settings.setValue("unticked_keypoints", saved)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.animations.set_models_folder(models_dir)
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    assert all(box.isChecked() for box in dialog.boxes)
    dialog.boxes[0].click()
    assert json.loads(settings.value("unticked_keypoints")) == sorted(["NOSE", *left])
    window.close()


def test_the_keypoints_dialog_stays_open_once_and_goes_with_its_folder(window, models_dir):
    window.animations.set_models_folder(models_dir)
    window.show()
    window.select_keypoints()
    window.select_keypoints()
    (dialog,) = window.findChildren(KeypointsDialog)
    assert dialog.isVisible() and not dialog.isModal()
    window.animations.set_models_folder(models_dir.parent)
    assert not dialog.isVisible()
    window.animations.set_models_folder(models_dir)
    window.select_keypoints()
    again = window.findChildren(KeypointsDialog)[-1]
    assert again is not dialog and again.isVisible()
    window.close()
    assert not again.isVisible()


def test_polygons_and_their_points_are_drawn_with_show_keypoints(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    window.master.keypoint_slider.setValue(1)  # the nose at 4.8, the wing at 4.9
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    dialog.none_button.click()
    assert "none is ticked" in window.message_label.text()
    dialog.add_buttons[0].click()
    assert dots(window) == [pytest.approx((4.8, 2.0))]  # one point is no polygon yet
    assert window.view.polygons() == [] and window.message_label.text() == ""
    dialog.add_buttons[1].click()
    (polygon,) = window.view.polygons()
    assert len(polygon.area.lines[0]) == 2 and len(dots(window)) == 2
    assert polygon.line == QColor(dialog.polygons()[0].line)

    # The name of an unticked point, with the dialog still open.
    window.view.set_zoom(64.0)
    move_mouse(window.view, window.view.viewportTransform().map(QPointF(4.8, 2.0)).toPoint())
    assert window.view.names_at_mouse() == ["NOSE (jet) [visible]", "WING (jet) [visible]"]

    window.master.keypoint_slider.setValue(0)
    assert window.view.polygons()[0].area.lines[0][0] == pytest.approx((4.0, 2.0))
    window.animations.rectangle_button.click()
    window.animations.keypoints_button.click()
    assert window.view.polygons() == [] and dots(window) == [] and window.view.boxes()


def test_the_shapes_of_all_aircraft_are_drawn_from_the_farthest_to_the_nearest(
    qtbot, window, make_tree, models_dir
):
    # Metres towards the camera, which is 10 m before the first aircraft and 30 m before the second.
    points = {"A": (0, 0), "B": (4, 0), "BALL": (1, 0.5), "END": (5, 0.5), "FAR": (-1, 0.5)}
    keypoints = [{"name": n, "x": 0, "y": 0, "z": z, "r": r} for n, (z, r) in points.items()]
    path = models_dir / "jet" / "keypoints-simple.json"
    path.write_text(json.dumps([{"bend_deg": 0.0, "keypoints": keypoints}]), encoding="utf-8")
    scene = json.loads(scene_json())
    second = json.loads(json.dumps(scene["aircraft"][0]))
    second["id"], second["position"][2][3] = "aircraft-02", -30
    scene["aircraft"].append(second)
    tree = frame_tree(make_tree, extra={"anim/frame0/scene.json": json.dumps(scene)})
    open_first(qtbot, window, tree)
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()

    line = KeypointPolygon(("A", "B"), "#FFFF0000", "#00000000")  # in the middle at 2
    tic_tac = TicTac(("BALL", "END"), "#FF00FF00", "#00000000")  # at 3
    for order in ((line, tic_tac), (tic_tac, line)):
        window._set_polygons(order)
        shapes = window.view.shapes()
        assert [shape.distance for shape in shapes] == [31, 28, 27, 11, 8, 7]
        assert [shape.line.name() if hasattr(shape, "line") else "" for shape in shapes] == [
            "", "#ff0000", "#00ff00", "", "#ff0000", "#00ff00",
        ]  # fmt: skip

    # At the same distance the order of the list decides, and a sphere is on top.
    ball = TicTac(("END", "FAR"), "#FF0000FF", "#00000000")  # at 2, like the line
    for order in ((line, ball), (ball, line)):
        window._set_polygons(order)
        nearest = window.view.shapes()[-3:]
        assert [shape.distance for shape in nearest] == [9, 8, 8]
        assert [shape.line for shape in nearest[1:]] == [QColor(shape.line) for shape in order]
    window._set_polygons((replace(line, points=("BALL", "A", "B", "FAR")),))  # at 1, like BALL
    assert [type(s).__name__ for s in window.view.shapes()[-3:]] == ["Polygon", "Sphere", "Sphere"]


def test_a_tic_tac_is_drawn_instead_of_its_spheres_and_restored(
    qtbot, window, settings, make_tree, models_dir
):
    path = models_dir / "jet" / "keypoints-simple.json"
    samples = json.loads(path.read_text(encoding="utf-8"))
    for entry in samples:
        entry["keypoints"].append({"name": "BACK", "x": 3, "y": 0, "z": 0, "r": 0.5})
    path.write_text(json.dumps(samples), encoding="utf-8")
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    assert dialog.aircraft_combo.findText("jet") == 1
    dialog.new_tic_tac_action.trigger()
    boxes = {box.text(): i for i, box in enumerate(dialog.boxes)}
    dialog.add_buttons[boxes["SPHERE"]].click()
    assert len(window.view.spheres()) == 2 and window.view.polygons() == []
    dialog.add_buttons[boxes["BACK"]].click()
    (shape,) = window.view.polygons()
    assert window.view.spheres() == [] and shape.line == QColor(dialog.polygons()[0].line)
    assert len(dots(window)) == 2  # its spheres get no dots

    # Drawn although nothing is ticked, so nothing has to be explained.
    window._set_unticked_keypoints(frozenset(boxes))
    assert len(window.view.polygons()) == 1 and "none is ticked" not in window.message_label.text()

    settings.sync()
    again = MainWindow(settings=QSettings(settings.fileName(), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    assert again._polygons == dialog.polygons() and again._polygons[0].is_full
    again.close()


def test_polygons_are_saved_at_once_and_restored(qtbot, window, settings, models_dir):
    window.animations.set_models_folder(models_dir)
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    for add in dialog.add_buttons:
        add.click()
    settings.sync()
    again = MainWindow(settings=QSettings(settings.fileName(), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    again.select_keypoints()
    restored = again.findChild(KeypointsDialog).polygons()
    assert restored == dialog.polygons() and restored[0].points == ("NOSE", "WING", "SPHERE")
    again.close()


def test_saved_keypoints_hold_after_a_start_and_for_other_models(
    qtbot, window, settings, models_dir, monkeypatch
):
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("wing", True))
    window._unticked_keypoints = frozenset({"OTHER"})  # a name of other models
    window.animations.set_models_folder(models_dir)
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    dialog.boxes[0].click()
    dialog.add_buttons[1].click()
    dialog.saved_row.save_button.click()
    chosen = KeypointSet(frozenset({"NOSE", "OTHER"}), dialog.polygons())
    dialog.all_button.click()
    dialog.delete_button.click()
    settings.sync()

    again = MainWindow(settings=QSettings(settings.fileName(), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    again.select_keypoints()
    dialog = again.findChild(KeypointsDialog)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    dialog.saved_row.combo.activated.emit(0)
    assert again._unticked_keypoints == chosen.unticked and again._polygons == chosen.polygons
    assert json.loads(again._settings.value("unticked_keypoints")) == ["NOSE", "OTHER"]
    again.close()


def test_keys_in_the_keypoints_dialog_do_nothing_in_the_window(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.show()
    window.select_keypoints()
    dialog = window.findChild(KeypointsDialog)
    dialog.new_button.click()
    for key in (Qt.Key.Key_Right, Qt.Key.Key_M, Qt.Key.Key_D, Qt.Key.Key_F1):
        qtbot.keyClick(dialog.polygon_list, key)
    assert window.frame_index == 0 and not window.layers.mask_button.isChecked()
    assert window.master.aircraft() is None


def test_the_models_folder_is_checked_saved_and_restored(qtbot, window, settings, models_dir):
    panel = window.animations
    assert not panel.set_models_folder(models_dir / "missing")
    assert panel.models_folder is None and "models folder" in window.message_label.text()
    assert panel.set_models_folder(models_dir)
    window.close()
    again = MainWindow(settings=settings)
    qtbot.addWidget(again)
    assert again.animations.models_folder == models_dir
    again.close()


def test_show_keypoints_draws_and_follows_the_frame(qtbot, window, make_tree, models_dir):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    assert dots(window) == []  # off at start

    window.animations.keypoints_button.click()
    # 8 x 4 image: the nose straight ahead lands in the centre (4, 2).
    assert dots(window) == [pytest.approx((4.0, 2.0)), pytest.approx((4.0, 2.0))]
    assert len(window.view.spheres()) == 1  # the sphere

    window.master.slider.setValue(1)
    qtbot.waitUntil(lambda: window.shown_index == 1, timeout=5000)
    # x = 2 m at 10 m with P00 = 1: ndc 0.2 -> 4 * 1.2; the 0.3 bend takes the 0.25 sample.
    assert dots(window) == [pytest.approx((4.8, 2.0)), pytest.approx((4.9, 2.0))]

    window.animations.keypoints_button.click()
    assert is_empty(window)


def test_dots_are_green_visible_orange_hidden_and_gray_unknown(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    button = window.animations.keypoints_button
    button.click()
    assert [dot.hidden for dot in window.view.dots()] == [False, False]
    assert dot_color(window) == image_view.DOT_VISIBLE.name()
    assert window.message_label.text() == ""

    button.click()
    write_wall(models_dir, 5.25)
    os.utime(models_dir / "jet" / "mesh-simple.json", ns=(1, 1))
    button.click()
    assert [dot.hidden for dot in window.view.dots()] == [True, True]
    assert dot_color(window) == image_view.DOT_HIDDEN.name()

    button.click()
    (models_dir / "jet" / "mesh-simple.json").unlink()
    button.click()
    assert [dot.hidden for dot in window.view.dots()] == [None, None]
    assert dot_color(window) == image_view.DOT_UNKNOWN.name()
    assert "no mesh-simple.json for jet" in window.message_label.text()


@pytest.mark.parametrize("order", [(True, False), (False, True)])
def test_a_visible_dot_is_drawn_over_a_hidden_one(qtbot, window, make_tree, order):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.view.set_keypoints([Dot(4.0, 2.0, hidden) for hidden in order], [])
    assert dot_color(window) == image_view.DOT_VISIBLE.name()


def drawn(window, x, y):
    """The colour on screen at a point of the image or beside it."""
    return window.view.viewport().grab().toImage().pixelColor(window.view.mapFromScene(x, y)).name()


def test_a_dot_beside_the_image_is_red_even_when_hidden(qtbot, window, make_tree):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.view.set_zoom(16.0)
    dots = [Dot(-3.0, 2.0, True, True), Dot(10.0, 2.0, False, True), Dot(4.0, 2.0, False)]
    window.view.set_keypoints(dots, [])
    assert drawn(window, -3, 2) == drawn(window, 10, 2) == image_view.DOT_OUTSIDE.name()
    assert drawn(window, 4, 2) == image_view.DOT_VISIBLE.name()


def test_the_box_is_green_when_complete_and_yellow_otherwise(qtbot, window, make_tree):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.view.set_zoom(16.0)
    window.view.set_keypoints([], [], [Box(1, 1, 7, 3, True)])
    assert drawn(window, 4, 1) == drawn(window, 1, 2) == image_view.BOX_COMPLETE.name()
    window.view.set_keypoints([], [], [Box(-2, 1, 1e9, 3, False)])  # cut off the screen
    assert drawn(window, 4, 1) == drawn(window, -2, 2) == image_view.BOX_PARTIAL.name()
    window.view.set_keypoints([], [])
    assert window.view.boxes() == []


def test_show_rectangle_works_without_show_keypoints(qtbot, window, make_tree, models_dir):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    (models_dir / "jet" / "mesh-simple.json").unlink()  # the rectangle does not need it
    panel, slider = window.animations, window.master.keypoint_slider
    rectangle, keypoints = panel.rectangle_button, panel.keypoints_button
    assert rectangle.mapTo(panel, QPoint(0, 0)).y() < keypoints.mapTo(panel, QPoint(0, 0)).y()
    assert rectangle.isCheckable() and not rectangle.isChecked()

    rectangle.click()
    assert window.view.boxes() == [Box(4.0, 2.0, 4.0, 2.0, True, "jet", "aircraft-01")]
    assert is_empty(window) and not keypoints.isChecked()
    assert window.message_label.text() == ""
    assert slider.isEnabled()
    slider.setValue(1)
    (box,) = window.view.boxes()
    assert (box.left, box.right) == pytest.approx((4.8, 4.9)) and box.complete

    rectangle.click()
    assert window.view.boxes() == [] and not slider.isEnabled()


def test_show_rectangle_and_show_keypoints_switch_separately(qtbot, window, make_tree, models_dir):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    slider = window.master.keypoint_slider
    rectangle, keypoints = window.animations.rectangle_button, window.animations.keypoints_button
    keypoints.click()
    assert window.view.boxes() == [] and len(dots(window)) == 2
    slider.setValue(1)
    rectangle.click()  # the second one keeps the frame of the slider
    assert slider.value() == 1
    assert len(window.view.boxes()) == 1 and len(dots(window)) == 2
    keypoints.click()
    assert slider.isEnabled() and slider.value() == 1
    assert len(window.view.boxes()) == 1 and dots(window) == []
    rectangle.click()
    assert window.view.boxes() == [] and not slider.isEnabled()


def test_the_status_line_has_the_size_of_the_rectangle(qtbot, window, make_tree, models_dir):
    wide = json.loads((models_dir / "jet" / "keypoints-simple.json").read_text(encoding="utf-8"))
    for bent in wide:
        bent["keypoints"][1].update(x=5.0, y=2.5)  # 2 x 1 of the 8 x 4 px, inside
    (models_dir / "jet" / "keypoints-simple.json").write_text(json.dumps(wide), encoding="utf-8")
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    assert window.box_label.text() == ""
    window.animations.rectangle_button.click()
    assert window.box_label.toolTip() == "rectangle 2 x 1 px"
    window.view.set_zoom(16.0)
    window._update_keypoints()
    assert window.box_label.text() == " | rectangle 2 x 1 px"
    drag_point(window, (4.0, 2.0), (-2.0, 0.0), release=False)
    assert window.box_label.text() == " | rectangle 4 x 1 px"  # while it is dragged too
    drag_point(window, (2.0, 2.0), (0.0, 0.0))
    window.master.slider.setValue(2)  # no scene.json there
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)
    assert window.box_label.text() == ""
    window.master.slider.setValue(0)
    qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)
    assert window.box_label.text().startswith(" | rectangle ")
    window.animations.rectangle_button.click()
    assert window.box_label.text() == ""


def test_long_rectangle_sizes_do_not_widen_the_window(window):
    window.show()
    before = window.minimumSizeHint().width()
    window.box_label.setText("rectangles: " + "Boeing 747-400 310 x 95, " * 30)
    QApplication.processEvents()
    assert window.minimumSizeHint().width() <= before + 1
    assert not window.box_label.grab().isNull()  # drawn shortened


def test_show_rectangle_without_a_models_folder_asks_for_one(window, monkeypatch):
    shown = []
    monkeypatch.setattr(
        "ai_mod_painter.ui.main_window.QMessageBox.information",
        lambda parent, title, text: shown.append(title),
    )
    window.animations.rectangle_button.click()
    assert shown == ["Show rectangle"]
    assert not window.animations.is_rectangle_on()


def scene_only_tree(make_tree):
    """Like render_new: frame0 has an image and a scene, frame1 and frame2 only a scene."""
    return make_tree(
        {
            "anim/frame0/base.png": {"size": (8, 4), "color": BLUE},
            "anim/frame0/scene.json": scene_json(),
            "anim/frame1/scene.json": scene_json(x=2.0, bend=0.3),
            "anim/frame2/scene.json": scene_json(x=-2.0),
        }
    )


def test_the_keypoint_slider_sits_under_the_frame_slider(qtbot, window, make_tree):
    open_first(qtbot, window, keypoint_tree(make_tree))
    master = window.master
    frame = master.slider.mapTo(master, QPoint(0, 0))
    keypoint = master.keypoint_slider.mapTo(master, QPoint(0, 0))
    assert master.keypoint_slider.isVisible()
    assert keypoint.x() == frame.x()
    assert master.keypoint_slider.width() == master.slider.width()
    assert keypoint.y() > frame.y() + master.slider.height() // 2


def test_the_keypoint_slider_is_enabled_only_with_show_keypoints(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, scene_only_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    slider = window.master.keypoint_slider
    assert slider.isVisible() and not slider.isEnabled()
    assert window.master.keypoint_label.text() == "keypoints: frame0  (1 / 3)"

    window.animations.keypoints_button.click()
    assert slider.isEnabled()
    assert slider.maximum() == 2 and slider.value() == 0

    window.animations.keypoints_button.click()
    assert not slider.isEnabled()
    assert is_empty(window)


def test_the_keypoint_slider_draws_another_frame_and_keeps_the_image(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, scene_only_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    assert dots(window) == [pytest.approx((4.0, 2.0)), pytest.approx((4.0, 2.0))]
    image = window.image

    window.master.keypoint_slider.setValue(1)  # frame1: only scene.json
    assert window.shown_index == 0 and window.image is image
    assert window.master.label.text() == "frame0  (1 / 1)"
    assert window.master.keypoint_label.text() == "keypoints: frame1  (2 / 3)"
    assert dots(window) == [pytest.approx((4.8, 2.0)), pytest.approx((4.9, 2.0))]

    # A layer change redraws the same frame: the keypoint frame stays.
    window.layers.changed.emit()
    qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)
    assert window.master.keypoint_slider.value() == 1
    assert dots(window) == [pytest.approx((4.8, 2.0)), pytest.approx((4.9, 2.0))]

    # Off and on again: back on the frame shown.
    window.animations.keypoints_button.click()
    window.animations.keypoints_button.click()
    assert window.master.keypoint_slider.value() == 0


def test_the_keypoint_slider_follows_the_frame_slider(qtbot, window, make_tree, models_dir):
    open_first(qtbot, window, keypoint_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    window.master.keypoint_slider.setValue(1)
    assert dots(window) == [pytest.approx((4.8, 2.0)), pytest.approx((4.9, 2.0))]

    window.master.slider.setValue(1)
    qtbot.waitUntil(lambda: window.shown_index == 1, timeout=5000)
    window.master.slider.setValue(0)
    qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)
    assert window.master.keypoint_slider.value() == 0
    assert dots(window) == [pytest.approx((4.0, 2.0)), pytest.approx((4.0, 2.0))]

    # frame2 has an image but no scene.json: the slider stays, nothing is drawn.
    window.master.slider.setValue(2)
    qtbot.waitUntil(lambda: window.shown_index == 2, timeout=5000)
    assert window.master.keypoint_slider.value() == 0
    assert is_empty(window)
    assert "no scene.json in frame2" in window.message_label.text()

    # Dragging it again draws that frame over frame2's image.
    window.master.keypoint_slider.setValue(1)
    assert window.shown_index == 2
    assert dots(window) == [pytest.approx((4.8, 2.0)), pytest.approx((4.9, 2.0))]
    assert window.message_label.text() == ""


def test_left_and_right_show_the_keypoints_and_then_move_them(qtbot, window, make_tree, models_dir):
    open_first(qtbot, window, scene_only_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    slider, target = window.master.keypoint_slider, window.animations.list_widget

    def keys(*keys):
        for key in keys:
            press(qtbot, target, key)
        return window.animations.is_keypoints_on(), slider.value()

    left, right = Qt.Key.Key_Left, Qt.Key.Key_Right
    assert keys(right) == (True, 0) and slider.isEnabled()
    image = window.image
    assert keys(right) == (True, 1)
    assert dots(window) == [pytest.approx((4.8, 2.0)), pytest.approx((4.9, 2.0))]
    assert keys(right, right, right) == (True, 2)  # it stops at the end
    assert keys(left) == (True, 1)
    assert keys(left, left) == (True, 0)
    assert window.image is image and window.frame_index == 0
    keys(right)
    window.animations.keypoints_button.click()
    assert keys(left) == (True, 0)  # again those of the image


def test_left_and_right_without_a_models_folder_ask_for_one(qtbot, window, make_tree, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: asked.append(args[1]))
    open_first(qtbot, window, scene_only_tree(make_tree))
    press(qtbot, window.animations.list_widget, Qt.Key.Key_Right)
    assert asked == ["Show Keypoints"] and not window.animations.is_keypoints_on()


def test_without_scene_json_the_keypoint_slider_stays_disabled(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, frame_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    assert window.animations.is_keypoints_on()
    assert not window.master.keypoint_slider.isEnabled()
    assert window.master.keypoint_label.text() == "keypoints: no scene.json"


def test_a_frame_without_scene_json_draws_nothing_and_says_why(
    qtbot, window, make_tree, models_dir
):
    open_first(qtbot, window, frame_tree(make_tree))
    window.animations.set_models_folder(models_dir)
    window.animations.keypoints_button.click()
    assert is_empty(window)
    assert "no scene.json in frame0" in window.message_label.text()
    window.animations.keypoints_button.click()
    assert window.message_label.text() == ""


# --- camera focus ------------------------------------------------------------------------

AT_100_M = (0x00, 0x27, 0x10, 0xFF)  # 10 000 cm


def focus_tree(make_tree, frames=1, extra=None):
    """A white dot on blue; the left half at 100 m, the right half in the sky."""
    sky = {(x, y): SKY for x in range(20, 40) for y in range(10)}
    spec: dict[str, object] = {}
    for i in range(frames):
        spec[f"anim/frame{i}/base.png"] = {
            "size": (40, 10),
            "color": BLUE,
            "pixels": {(5, 5): (255, 255, 255, 255), (30, 5): (255, 255, 255, 255)},
        }
        spec[f"anim/frame{i}/render.z.png"] = {
            "size": (40, 10),
            "color": AT_100_M,
            "pixels": sky,
        }
    spec.update(extra or {})
    return make_tree(spec)


def focus_done(qtbot, window):
    qtbot.waitUntil(
        lambda: not window._focus_running and window.shown_index == window.frame_index,
        timeout=5000,
    )


def is_sharp(window, x):
    return pixel(window, x, 5) == (255, 255, 255, 255)


def test_the_focus_controls_sit_between_the_labels_and_the_prompts(qtbot, window, make_tree):
    window.resize(1900, 900)
    open_first(qtbot, window, focus_tree(make_tree))
    master = window.master
    left = [
        w.mapTo(master, QPoint(0, 0)).x()
        for w in (master.label, master.focus_check, master.focus_slider, master.prompt_combo)
    ]
    assert left == sorted(left)
    focus = master.focus_slider.mapTo(master, QPoint(0, 0))
    spread = master.spread_slider.mapTo(master, QPoint(0, 0))
    assert spread.x() == focus.x() and spread.y() > focus.y()
    assert master.spread_slider.width() == master.focus_slider.width()


def test_the_focus_controls_need_render_z_png(qtbot, window, make_tree):
    master = window.master
    assert not master.focus_check.isEnabled()
    extra = {"anim/frame1/base.png": {"size": (40, 10), "color": BLUE}}
    open_first(qtbot, window, focus_tree(make_tree, extra=extra))
    assert master.focus_check.isEnabled() and not master.focus_check.isChecked()
    assert master.focus_slider.isVisible() and not master.focus_slider.isEnabled()

    master.focus_check.click()
    assert master.focus_slider.isEnabled() and master.spread_slider.isEnabled()
    focus_done(qtbot, window)
    assert not is_sharp(window, 30)

    window.set_frame(1)  # no distances: the plain image, the checkbox stays checked
    qtbot.waitUntil(lambda: window.shown_index == 1, timeout=5000)
    assert not master.focus_check.isEnabled() and master.focus_check.isChecked()
    assert not master.focus_slider.isEnabled()
    assert pixel(window, 30, 5) == BLUE

    window.set_frame(0)
    focus_done(qtbot, window)
    assert not is_sharp(window, 30)


def test_the_focus_blurs_the_image_and_switching_it_off_restores_it(qtbot, window, make_tree):
    open_first(qtbot, window, focus_tree(make_tree))
    before = window.image.copy()
    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert is_sharp(window, 5) and not is_sharp(window, 30)
    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert window.image == before


def test_the_focus_sliders_change_the_image_and_the_labels(qtbot, window, make_tree):
    open_first(qtbot, window, focus_tree(make_tree))
    master = window.master
    assert master.focus_label.text() == "100 m"
    assert master.spread_label.text() == "80 – 125 m"
    master.focus_check.click()
    focus_done(qtbot, window)
    master.focus_slider.setValue(INFINITY_STEP)
    assert master.focus_label.text() == "∞"
    assert master.spread_label.text() == "8.0 km – ∞"
    focus_done(qtbot, window)
    assert not is_sharp(window, 5) and is_sharp(window, 30)


def test_dragging_a_focus_slider_shows_previews_and_the_release_the_full_quality(
    qtbot, window, make_tree, monkeypatch
):
    made = []
    real = main_window.refocus

    def refocus(image, distances, focus, spread, preview):
        made.append((round(focus), preview))
        return real(image, distances, focus, spread, preview)

    monkeypatch.setattr(main_window, "refocus", refocus)
    open_first(qtbot, window, focus_tree(make_tree))
    slider = window.master.focus_slider
    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert made == [(100, True), (100, False)]

    made.clear()
    slider.setSliderDown(True)
    for value in (0, 50, 200):  # the first one starts at once, only the last one waits
        slider.setValue(value)
    focus_done(qtbot, window)
    assert made == [(1, True), (10_000, True)]
    slider.setSliderDown(False)
    focus_done(qtbot, window)
    assert made[2:] == [(10_000, True), (10_000, False)]


def test_a_focus_result_of_an_earlier_frame_is_dropped(qtbot, window, make_tree):
    extra = {"anim/frame1/base.png": {"size": (40, 10), "color": GREEN}}
    open_first(qtbot, window, focus_tree(make_tree, extra=extra))
    window.master.focus_check.click()
    assert window._focus_running
    window.set_frame(1)
    qtbot.waitUntil(lambda: window.shown_index == 1 and not window._focus_running, timeout=5000)
    qtbot.wait(50)
    assert pixel(window, 30, 5) == GREEN


def test_closing_the_animation_drops_the_focus_result(qtbot, window, make_tree, tmp_path):
    open_first(qtbot, window, focus_tree(make_tree))
    window.master.focus_check.click()
    assert window._focus_running
    (tmp_path / "empty").mkdir()
    window.open_root(tmp_path / "empty")
    qtbot.waitUntil(lambda: not window._focus_running, timeout=5000)
    assert window.image is None and not window.view.has_image()
    assert not window.master.focus_check.isEnabled()


def test_an_unreadable_render_z_png_shows_the_plain_image_and_says_why(qtbot, window, make_tree):
    # a.z.png is the bottom layer, which gives the size of the canvas.
    canvas = {"anim/frame0/a.z.png": {"size": (40, 10), "color": AT_100_M}}
    root = focus_tree(make_tree, extra=canvas)
    (root / "anim/frame0/render.z.png").write_bytes(b"not an image")
    open_first(qtbot, window, root)
    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert is_sharp(window, 30)
    assert window.message_label.text() == "Focus: cannot read render.z.png"
    window.master.focus_check.click()
    assert window.message_label.text() == ""


def test_a_failed_focus_shows_the_plain_image_and_says_why(qtbot, window, make_tree, monkeypatch):
    def refocus(*_args):
        raise ValueError("broken")

    monkeypatch.setattr(main_window, "refocus", refocus)
    open_first(qtbot, window, focus_tree(make_tree))
    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert is_sharp(window, 30)
    assert window.message_label.text() == "Focus: broken"


def test_distances_dropped_from_the_cache_are_loaded_again(qtbot, window, make_tree):
    open_first(qtbot, window, focus_tree(make_tree))
    window.master.focus_check.click()
    focus_done(qtbot, window)
    window.cache.clear()
    window.master.focus_slider.setValue(INFINITY_STEP)
    qtbot.waitUntil(lambda: is_sharp(window, 30), timeout=5000)
    focus_done(qtbot, window)
    assert not is_sharp(window, 5)


def test_playback_with_the_focus_shows_every_frame(qtbot, window, make_tree):
    open_first(qtbot, window, focus_tree(make_tree, frames=3))
    window.master.focus_check.click()
    focus_done(qtbot, window)
    shown = []
    window.frame_shown.connect(lambda index: shown.append((index, is_sharp(window, 30))))
    window.play()
    qtbot.waitUntil(lambda: len(shown) >= 4, timeout=5000)
    window.stop()
    assert shown[:4] == [(1, False), (2, False), (0, False), (1, False)]


def test_space_plays_after_a_click_on_the_focus_checkbox(qtbot, window, make_tree):
    open_first(qtbot, window, focus_tree(make_tree, frames=2))
    check = window.master.focus_check
    qtbot.mouseClick(check, Qt.MouseButton.LeftButton, pos=QPoint(8, check.height() // 2))
    assert check.isChecked() and not check.hasFocus()
    focus_done(qtbot, window)
    window.activateWindow()
    qtbot.keyClick(window, Qt.Key.Key_Space)
    assert window.is_playing() and check.isChecked()
    window.stop()


# --- aircraft mask -----------------------------------------------------------------------

ONE, TWO = "aircraft_aircraft-01_sun", "aircraft_aircraft-02_sun"


def at_m(metres):
    cm = metres * 100
    return (cm >> 16, cm >> 8 & 255, cm & 255, 255)


def area(columns, color, background=(0, 0, 0, 0)):
    """An image of 40 x 10 with a colored box in rows 2 to 7."""
    pixels = {(x, y): color for x in columns for y in range(2, 8)}
    return {"size": (40, 10), "color": background, "pixels": pixels}


def mask_scene(**metres):
    """Aircraft ``one`` and ``two`` straight ahead at these distances."""
    aircraft = [
        {
            "id": f"aircraft-0{1 if name == 'one' else 2}",
            "model_id": "jet",
            "position": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, -z], [0, 0, 0, 1]],
        }
        for name, z in metres.items()
    ]
    camera = {"position": IDENTITY, "projection_matrix": PROJECTION}
    return json.dumps({"camera": camera, "aircraft": aircraft})


def mask_tree(make_tree, frames=1, extra=None, without=()):
    """Aircraft 1 at 300 m in columns 2 to 11 and aircraft 2 at 50 m in columns 8 to 19."""
    spec: dict[str, object] = {}
    for i in range(frames):
        folder = f"anim/frame{i}"
        spec[f"{folder}/base.png"] = {"size": (40, 10), "color": BLUE}
        spec[f"{folder}/{ONE}.png"] = area(range(2, 12), (90, 90, 90, 255))
        spec[f"{folder}/{ONE}.z.png"] = area(range(2, 12), at_m(300))
        spec[f"{folder}/{TWO}.png"] = area(range(8, 20), (90, 90, 90, 255))
        spec[f"{folder}/{TWO}.z.png"] = area(range(8, 20), at_m(50))
        spec[f"{folder}/render.z.png"] = area(range(8, 20), at_m(50), at_m(400))
        spec[f"{folder}/scene.json"] = mask_scene(one=300, two=50)
    spec.update(extra or {})
    return make_tree({k: v for k, v in spec.items() if k.split("/")[-1] not in without})


def mask_color(number):
    return QColor(PALETTE[number]).getRgb()


def shown(qtbot, window):
    qtbot.waitUntil(lambda: window.shown_index == window.frame_index, timeout=5000)


def press_mask(qtbot, window):
    window.layers.mask_button.click()
    shown(qtbot, window)


def test_mask_colors_every_aircraft_the_nearest_first(qtbot, window, make_tree):
    root = mask_tree(make_tree)
    files = sorted(root.rglob("*"))
    open_first(qtbot, window, root)
    before, states = window.image.copy(), window.layers.states()
    assert not any(s.visible for s in states if "aircraft" in s.key)
    press_mask(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(1)
    assert pixel(window, 10, 5) == pixel(window, 15, 5) == mask_color(0)
    assert pixel(window, 30, 5) == pixel(window, 4, 0) == BLUE
    assert window.layers.states() == states and window.layers.mode() == DEFAULT_MODE
    assert window.message_label.text() == ""
    press_mask(qtbot, window)
    assert window.image == before
    assert sorted(root.rglob("*")) == files


def test_m_switches_the_mask_wherever_the_focus_is(qtbot, window, make_tree):
    open_first(qtbot, window, mask_tree(make_tree))
    press(qtbot, window.layers.list_widget, Qt.Key.Key_M)
    shown(qtbot, window)
    assert window.layers.mask_button.isChecked()
    assert pixel(window, 15, 5) == mask_color(0)
    press(qtbot, window.view, Qt.Key.Key_M)
    shown(qtbot, window)
    assert not window.layers.mask_button.isChecked()
    assert pixel(window, 15, 5) == BLUE

    field = window.animations.findChild(QLineEdit)
    field.setText("")
    press(qtbot, field, Qt.Key.Key_M)
    assert field.text() == "m"
    assert not window.layers.mask_button.isChecked()


def pick_mask(qtbot, window, mode):
    window.layers.mask_actions[mode].trigger()
    shown(qtbot, window)


def test_mask_2_blinks_every_half_second(qtbot, window, make_tree):
    open_first(qtbot, window, mask_tree(make_tree))
    plain = window.image.copy()
    times = [time.perf_counter()]
    pick_mask(qtbot, window, MASK_BLINKING)
    masked = window.image.copy()
    assert pixel(window, 15, 5) == mask_color(0)  # it starts with the mask
    for expected in (plain, masked, plain):
        qtbot.waitUntil(lambda image=expected: window.image == image, timeout=2000)
        times.append(time.perf_counter())
    assert all(0.35 < b - a < 0.8 for a, b in zip(times, times[1:], strict=False))

    pick_mask(qtbot, window, MASK_STEADY)  # in the half without the mask
    assert window.image == masked and not window._blink_timer.isActive()
    pick_mask(qtbot, window, MASK_BLINKING)
    window._on_blink()
    press(qtbot, window.view, Qt.Key.Key_M)
    shown(qtbot, window)
    assert window.image == plain and not window._blink_timer.isActive()
    press(qtbot, window.view, Qt.Key.Key_M)  # on again, still blinking
    shown(qtbot, window)
    assert window.image == masked and window._blink_timer.isActive()


def test_blinking_goes_on_through_frames_and_keeps_the_view(qtbot, window, make_tree):
    extra = {"anim/frame1/scene.json": mask_scene(one=20, two=50)}
    open_first(qtbot, window, mask_tree(make_tree, frames=2, extra=extra))
    pick_mask(qtbot, window, MASK_BLINKING)
    window._blink_timer.stop()  # by hand from here
    window.view.set_zoom(3.0)
    window._on_blink()
    assert pixel(window, 4, 5) == BLUE and window.view.zoom() == 3.0
    window.set_frame(1)
    shown(qtbot, window)
    assert pixel(window, 4, 5) == BLUE  # a new frame keeps the rhythm
    window._on_blink()
    assert pixel(window, 4, 5) == mask_color(0) and window.view.zoom() == 3.0
    window._close_animation()
    window._on_blink()  # nothing to draw
    assert window.image is None and not window.view.has_image()


def test_blinking_draws_only_the_mask_of_the_frame_on_screen(qtbot, window, make_tree):
    """The next frame waits for its focus while its mask is already made."""
    extra = {"anim/frame1/scene.json": mask_scene(one=20, two=50)}
    open_first(qtbot, window, mask_tree(make_tree, frames=2, extra=extra))
    pick_mask(qtbot, window, MASK_BLINKING)
    window._blink_timer.stop()
    before = window.image.copy()
    window._mask = None
    window._on_blink()
    window._on_blink()
    assert window.image == before


def test_space_plays_after_a_click_on_mask(qtbot, window, make_tree):
    open_first(qtbot, window, mask_tree(make_tree, frames=2))
    qtbot.mouseClick(window.layers.mask_button, Qt.MouseButton.LeftButton)
    shown(qtbot, window)
    assert not window.layers.mask_button.hasFocus()
    window.activateWindow()
    qtbot.keyClick(window, Qt.Key.Key_Space)
    assert window.is_playing() and window.layers.mask_button.isChecked()
    window.stop()


def test_the_mask_order_follows_the_scene_of_each_frame(qtbot, window, make_tree):
    extra = {"anim/frame1/scene.json": mask_scene(one=20, two=50)}
    open_first(qtbot, window, mask_tree(make_tree, frames=2, extra=extra))
    press_mask(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(1)
    window.set_frame(1)
    shown(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(0)
    assert pixel(window, 15, 5) == mask_color(1)


def test_the_mask_measures_to_the_middle_of_the_model(qtbot, window, make_tree, models_dir):
    """The root of aircraft 1 is nearer, but the middle of its long model is farther."""
    keypoints = [{"name": n, "x": 0, "y": 0, "z": z, "r": 0} for n, z in (("A", 0), ("B", -80))]
    (models_dir / "long").mkdir()
    (models_dir / "long" / "keypoints-simple.json").write_text(
        json.dumps([{"bend_deg": 0.0, "keypoints": keypoints}]), encoding="utf-8"
    )
    scene = json.loads(mask_scene(one=40, two=50))
    scene["aircraft"][0]["model_id"] = "long"
    extra = {"anim/frame0/scene.json": json.dumps(scene)}
    open_first(qtbot, window, mask_tree(make_tree, extra=extra))
    press_mask(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(0)
    window.animations.set_models_folder(models_dir)  # a new folder draws the mask again
    shown(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(1)


def test_an_aircraft_in_haze_is_whole_in_the_mask(qtbot, window, make_tree):
    """The renderer writes clouds and haze into the depth image as if they were solid."""
    haze = {"anim/frame0/render.z.png": {"size": (40, 10), "color": at_m(2)}}
    open_first(qtbot, window, mask_tree(make_tree, extra=haze))
    press_mask(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(1) and pixel(window, 15, 5) == mask_color(0)
    assert window.message_label.text() == ""


@pytest.mark.parametrize(
    ("without", "extra", "far", "near", "note"),
    [
        (("scene.json",), {}, 0, 1, "no scene.json in frame0, colors by aircraft number"),
        ((), {"scene.json": "{"}, 0, 1, "scene.json is not valid JSON, colors by"),
        ((), {"scene.json": mask_scene(two=50)}, 1, 0, "aircraft-01 not in scene.json"),
        ((f"{ONE}.png", f"{TWO}.png"), {}, None, None, "no images of single aircraft in frame0"),
    ],
)
def test_mask_with_something_missing_says_what(
    qtbot, window, make_tree, without, extra, far, near, note
):
    extra = {f"anim/frame0/{name}": content for name, content in extra.items()}
    open_first(qtbot, window, mask_tree(make_tree, extra=extra, without=without))
    press_mask(qtbot, window)
    assert pixel(window, 4, 5) == (BLUE if far is None else mask_color(far))
    assert pixel(window, 15, 5) == (BLUE if near is None else mask_color(near))
    assert window.message_label.text().startswith(f"Mask: {note}")


def test_mask_leaves_out_an_aircraft_image_it_cannot_read(qtbot, window, make_tree):
    root = mask_tree(make_tree)
    (root / "anim" / "frame0" / f"{TWO}.png").write_bytes(b"not a png")
    open_first(qtbot, window, root)
    press_mask(qtbot, window)
    assert pixel(window, 15, 5) == BLUE and pixel(window, 4, 5) == mask_color(1)
    assert f"cannot read {TWO}.png" in window.message_label.text()


def test_the_mask_stays_sharp_over_the_focused_image(qtbot, window, make_tree):
    open_first(qtbot, window, mask_tree(make_tree))
    press_mask(qtbot, window)
    window.master.focus_check.click()
    focus_done(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(1) and pixel(window, 1, 5) == BLUE
    window.master.focus_slider.setValue(INFINITY_STEP)
    focus_done(qtbot, window)
    assert pixel(window, 4, 5) == mask_color(1) and pixel(window, 20, 5)[3] == 255


def test_the_mask_is_not_made_again_when_a_layer_changes(qtbot, window, make_tree, monkeypatch):
    made = []
    real = frame_mask.draw_mask
    monkeypatch.setattr(frame_mask, "draw_mask", lambda *a: made.append(1) or real(*a))
    open_first(qtbot, window, mask_tree(make_tree))
    press_mask(qtbot, window)
    window.layers.set_visible("base.png", False)
    shown(qtbot, window)
    assert pixel(window, 30, 5) == (0, 0, 0, 0) and pixel(window, 15, 5) == mask_color(0)
    assert len(made) == 1


def test_playback_with_the_mask_shows_every_frame(qtbot, window, make_tree):
    open_first(qtbot, window, mask_tree(make_tree, frames=3))
    press_mask(qtbot, window)
    frames = []
    window.frame_shown.connect(lambda index: frames.append((index, pixel(window, 15, 5))))
    window.play()
    qtbot.waitUntil(lambda: len(frames) >= 4, timeout=5000)
    window.stop()
    assert frames[:4] == [(i, mask_color(0)) for i in (1, 2, 0, 1)]


def test_the_mask_stays_on_for_the_next_animation_and_starts_off(qtbot, window, make_tree):
    assert not window.layers.mask_button.isChecked()
    mask_tree(make_tree)
    root = frame_tree(make_tree, name="other")
    open_first(qtbot, window, root)
    press_mask(qtbot, window)
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(1)
    shown(qtbot, window)
    assert window.layers.mask_button.isChecked()
    assert pixel(window, 0, 3) == BLUE
    assert "no images of single aircraft" in window.message_label.text()


# --- zoom to an aircraft ------------------------------------------------------------------


def aircraft_scene(*places):
    """Jets at (x, metres ahead)."""
    data = json.loads(scene_json())
    (jet,) = data["aircraft"]
    data["aircraft"] = [
        jet
        | {"id": f"a-{i}", "position": [[1, 0, 0, x], [0, 1, 0, 0], [0, 0, 1, -z], [0, 0, 0, 1]]}
        for i, (x, z) in enumerate(places)
    ]
    return json.dumps(data)


@pytest.fixture
def wide_jets(models_dir):
    """The jet is 2 m wide and 1 m high."""
    points = [
        {"name": "A", "x": -1, "y": -0.5, "z": 0, "r": 0},
        {"name": "B", "x": 1, "y": 0.5, "z": 0, "r": 0},
    ]
    path = models_dir / "jet" / "keypoints-simple.json"
    path.write_text(json.dumps([{"bend_deg": 0.0, "keypoints": points}]), encoding="utf-8")
    return models_dir


def jets_tree(make_tree, name="anim", scenes=None):
    """frame0: two jets, the second one nearer; frame1: one, partly beside; frame2: no scene."""
    if scenes is None:
        scenes = [aircraft_scene((-5, 20), (4, 10)), aircraft_scene((10, 10)), None]
    spec = {}
    for i, scene in enumerate(scenes):
        for layer in ("base.png", "top.png"):
            spec[f"{name}/frame{i}/{layer}"] = {"size": (400, 200), "color": BLUE}
        if scene is not None:
            spec[f"{name}/frame{i}/scene.json"] = scene
    return make_tree(spec)


def gaps(window, *numbers):
    """The free part of the view on each side of the aircraft: left, right, top, bottom."""
    view, boxes = window.view, [window._aircraft_boxes[number - 1] for number in numbers]
    size = view.viewport().size()
    a = view.mapFromScene(min(box.left for box in boxes), min(box.top for box in boxes))
    b = view.mapFromScene(max(box.right for box in boxes), max(box.bottom for box in boxes))
    return (
        a.x() / size.width(),
        1 - b.x() / size.width(),
        a.y() / size.height(),
        1 - b.y() / size.height(),
    )


def is_fitted(window, *numbers):
    left, right, top, bottom = gaps(window, *numbers)
    assert left == pytest.approx(right, abs=0.005) and top == pytest.approx(bottom, abs=0.005)
    return min(left, top) == pytest.approx(0.1, abs=0.005)


def show(qtbot, window, index):
    window.set_frame(index)
    qtbot.waitUntil(lambda: window.shown_index == index, timeout=5000)


def whole_zoom(window):
    size = window.view.viewport().size()
    return pytest.approx(min((size.width() - 4) / 400, (size.height() - 4) / 200))


def test_f1_zooms_to_the_nearest_aircraft_and_again_shows_everything(
    qtbot, window, make_tree, wide_jets
):
    window.animations.set_models_folder(wide_jets)
    open_first(qtbot, window, jets_tree(make_tree))
    buttons = window.master.aircraft_buttons
    assert [button.isEnabled() for button in buttons] == [True, True, False, False, False, True]
    assert [box.left > 200 for box in window._aircraft_boxes] == [True, False]  # 10 m, then 20 m

    qtbot.keyClick(window.view, Qt.Key.Key_F1)
    assert buttons[0].isChecked() and is_fitted(window, 1)
    buttons[1].click()
    assert [button.isChecked() for button in buttons[:2]] == [False, True] and is_fitted(window, 2)
    before = window.view.zoom()
    qtbot.keyClick(window.view, Qt.Key.Key_F3)  # no such aircraft
    assert window.view.zoom() == before and window.master.aircraft() == 2

    qtbot.keyClick(window.animations._path, Qt.Key.Key_F2)  # also from a text field
    assert not any(button.isChecked() for button in buttons)
    assert window.view.zoom() == whole_zoom(window)


def test_a_pressed_aircraft_is_followed_through_the_frames(qtbot, window, make_tree, wide_jets):
    window.animations.set_models_folder(wide_jets)
    open_first(qtbot, window, jets_tree(make_tree))
    buttons = window.master.aircraft_buttons
    buttons[0].click()
    show(qtbot, window, 1)
    assert not window._aircraft_boxes[0].complete and is_fitted(window, 1)  # beside the image

    buttons[0].click()
    show(qtbot, window, 0)
    buttons[1].click()
    show(qtbot, window, 1)  # only one aircraft: everything is shown, the choice stays
    assert not buttons[1].isEnabled() and buttons[1].isChecked()
    assert window.view.zoom() == whole_zoom(window)
    show(qtbot, window, 2)
    assert not any(button.isEnabled() for button in buttons)
    show(qtbot, window, 0)
    assert buttons[1].isEnabled() and is_fitted(window, 2)


def test_f6_zooms_to_all_aircraft_of_every_frame(qtbot, window, make_tree, wide_jets):
    window.animations.set_models_folder(wide_jets)
    open_first(qtbot, window, jets_tree(make_tree))
    button = window.master.aircraft_buttons[5]
    assert button.toolTip().startswith("Zoom to all aircraft (F6)")
    qtbot.keyClick(window.view, Qt.Key.Key_F6)
    assert button.isChecked() and is_fitted(window, 1, 2)
    show(qtbot, window, 1)  # one aircraft is enough
    assert button.isEnabled() and is_fitted(window, 1)
    show(qtbot, window, 2)  # none: everything is shown, the choice stays
    assert not button.isEnabled() and button.isChecked()
    assert window.view.zoom() == whole_zoom(window)
    show(qtbot, window, 0)
    assert is_fitted(window, 1, 2)
    window.master.aircraft_buttons[0].click()
    assert not button.isChecked() and is_fitted(window, 1)
    button.click()
    button.click()
    assert not button.isChecked() and window.view.zoom() == whole_zoom(window)


def test_f6_counts_the_aircraft_without_a_button_too(qtbot, window, make_tree, wide_jets):
    window.animations.set_models_folder(wide_jets)
    places = [(0, 20 + i) for i in range(5)] + [(-20, 40), (22, 42)]  # the last two widest
    open_first(qtbot, window, jets_tree(make_tree, scenes=[aircraft_scene(*places)]))
    assert len(window._aircraft_boxes) == 7
    window.master.aircraft_buttons[5].click()
    assert is_fitted(window, *range(1, 8))
    assert min(gaps(window, *range(1, 6))[:2]) > 0.2  # the first five alone are narrower


def test_the_mouse_changes_the_zoom_until_the_next_frame(qtbot, window, make_tree, wide_jets):
    window.animations.set_models_folder(wide_jets)
    open_first(qtbot, window, jets_tree(make_tree))
    window.master.aircraft_buttons[0].click()
    window.resize(1300, 700)
    assert is_fitted(window, 1)  # the size of the view changed

    window.view.zoom_by_steps(-3)
    zoom = window.view.zoom()
    window.resize(1200, 800)
    window.layers.toggle_visible("top.png")  # the same frame drawn again
    qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)
    assert window.view.zoom() == zoom and window.master.aircraft() == 1
    show(qtbot, window, 1)
    assert is_fitted(window, 1)


def test_another_animation_zooms_to_the_same_aircraft(qtbot, window, make_tree, wide_jets):
    window.animations.set_models_folder(wide_jets)
    jets_tree(make_tree)
    root = jets_tree(make_tree, "bnim", [aircraft_scene((0, 16), (1, 14))])
    open_first(qtbot, window, root)
    window.master.aircraft_buttons[0].click()
    zoom = window.view.zoom()
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(1)
    qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)
    assert window.view.zoom() > zoom and is_fitted(window, 1)


def test_the_aircraft_buttons_need_the_models_folder(qtbot, window, make_tree, wide_jets):
    open_first(qtbot, window, jets_tree(make_tree))
    buttons = window.master.aircraft_buttons
    assert not any(button.isEnabled() for button in buttons)
    qtbot.keyClick(window.view, Qt.Key.Key_F1)
    assert window.master.aircraft() is None
    window.animations.set_models_folder(wide_jets)
    assert buttons[1].isEnabled()
    window._close_animation()
    assert not any(button.isEnabled() for button in buttons)


def test_the_aircraft_buttons_stand_in_two_rows_before_the_prompts(window):
    master = window.master
    places = [b.mapTo(master, QPoint(0, 0)) for b in master.aircraft_buttons]
    assert len({p.y() for p in places[:3]}) == 1 and len({p.y() for p in places[3:]}) == 1
    assert places[3].y() > places[0].y() and places[0].x() == places[3].x()
    assert places[0].x() < places[1].x() < places[2].x()
    assert master.spread_label.geometry().right() < places[0].x()
    assert places[2].x() + master.aircraft_buttons[2].width() < master.prompt_combo.x()


def test_a_held_key_presses_once(window):
    window.master.set_aircraft_count(1)
    for repeated in (False, True, True):
        event = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_F1,
            Qt.KeyboardModifier.NoModifier,
            "",
            repeated,
        )
        QApplication.sendEvent(window.view, event)
    assert window.master.aircraft() == 1


def test_ctrl_r_reloads_and_f5_does_not(qtbot, window, monkeypatch):
    calls = []
    monkeypatch.setattr(window.animations, "reload_root", lambda: calls.append(1))
    window.activateWindow()
    qtbot.keyClick(window.view, Qt.Key.Key_F5)
    assert calls == []
    qtbot.keyClick(window.view, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
    assert calls == [1]


# --- keypoints changed by hand --------------------------------------------------------------

NOSE, WING = ("aircraft-01", "NOSE"), ("aircraft-01", "WING")
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def editing(qtbot, window, make_tree, models_dir):
    """frame1 (nose at 4.8,2 and wing at 4.9,2 of 8 x 4 px) with Show Keypoints on, at 6400 %."""
    root = keypoint_tree(make_tree)
    window.folders = [root / "anim" / f"frame{i}" for i in range(3)]
    open_first(qtbot, window, root)
    window.animations.set_models_folder(models_dir)
    window.master.slider.setValue(1)
    qtbot.waitUntil(lambda: window.shown_index == 1, timeout=5000)
    window.animations.keypoints_button.click()
    window.view.set_zoom(MAX_ZOOM, window.view.mapFromScene(4.8, 2.0))
    return window


def drag_point(window, start, way, release=True):
    """Drag the point at ``start`` by ``way``, both in image pixels."""
    viewport, kinds = window.view.viewport(), QEvent.Type
    to_screen = window.view.viewportTransform()
    places = [to_screen.map(QPointF(start[0] + way[0] * k, start[1] + way[1] * k)) for k in (0, 1)]
    steps = [(kinds.MouseButtonPress, places[0]), (kinds.MouseMove, places[1])]
    for kind, pos in [*steps, (kinds.MouseButtonRelease, places[1])][: 3 if release else 2]:
        left = Qt.MouseButton.LeftButton
        where = QPointF(viewport.mapToGlobal(pos))
        event = QMouseEvent(kind, pos, where, left, left, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(viewport, event)


def saved_points(window, frame=1):
    return dict(read_manual(window.folders[frame], (8, 4)).points)


def choose(window, keys, action):
    menu = window._keypoint_menu(frozenset(keys))
    (found,) = [a for a in menu.actions() if a.text() == action]
    assert found.isEnabled()
    found.trigger()


def undo(window):
    send_key(window, Qt.Key.Key_Z, CTRL)


def test_a_dragged_point_is_saved_next_to_its_scene_and_read_again(qtbot, editing):
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5), release=False)
    assert dots(editing)[0] == pytest.approx((3.3, 2.5), abs=1e-3)
    assert saved_points(editing) == {}  # only when the button is up
    drag_point(editing, (3.3, 2.5), (0, 0))
    undo(editing)
    assert dots(editing)[0] == pytest.approx((4.8, 2.0))

    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    assert saved_points(editing) == {NOSE: ManualPoint(3.3, 2.5, True)}  # nothing hides it
    assert dots(editing) == [pytest.approx((3.3, 2.5)), pytest.approx((4.9, 2.0))]
    assert not (editing.folders[0] / MANUAL_FILE).exists()

    editing.master.slider.setValue(0)
    qtbot.waitUntil(lambda: editing.shown_index == 0, timeout=5000)
    assert dots(editing)[0] == pytest.approx((4.0, 2.0))
    assert editing.view.selected() == set()
    editing.master.slider.setValue(1)
    qtbot.waitUntil(lambda: editing.shown_index == 1, timeout=5000)
    assert dots(editing)[0] == pytest.approx((3.3, 2.5))


def test_positions_are_saved_in_pixels_of_the_render(editing):
    path = editing.folders[1] / "scene.json"
    scene = {**json.loads(path.read_text(encoding="utf-8")), "output_size_px": [80, 40]}
    path.write_text(json.dumps(scene), encoding="utf-8")
    os.utime(path, ns=(1, 1))  # another time than the one in the cache
    editing._update_keypoints()
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    manual = read_manual(editing.folders[1], (1, 1))
    assert manual.image_size == (80, 40)
    assert manual.points == {NOSE: ManualPoint(33.0, 25.0, True)}
    assert dots(editing)[0] == pytest.approx((3.3, 2.5))


def test_the_rectangle_and_the_polygon_follow_a_moved_point(editing):
    editing.animations.rectangle_button.click()
    editing._set_polygons((KeypointPolygon(("NOSE", "WING"), "#FFFF0000", "#00000000"),))
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    (box,), (polygon,) = editing.view.boxes(), editing.view.polygons()
    assert (box.left, box.bottom) == pytest.approx((3.3, 2.5))
    assert polygon.area.lines[0][0] == pytest.approx((3.3, 2.5))


def test_the_menu_sets_the_visibility_of_all_and_resets_only_its_points(editing):
    choose(editing, {NOSE, WING}, "Visible")
    assert [dot.hidden for dot in editing.view.dots()] == [False, False]
    assert {key: p.visible for key, p in saved_points(editing).items()} == {NOSE: True, WING: True}
    choose(editing, {WING}, "Hidden")
    assert [dot.hidden for dot in editing.view.dots()] == [False, True]
    choose(editing, {NOSE}, "Reset")
    assert set(saved_points(editing)) == {WING}
    reset = editing._keypoint_menu(frozenset({NOSE})).actions()[-1]
    assert reset.text() == "Reset" and not reset.isEnabled()


def test_a_changed_point_blinks_until_it_is_reset(editing):
    def changed():
        return [dot.changed for dot in editing.view.dots()]

    timer = editing.view._blink_timer
    assert changed() == [False, False] and not timer.isActive()
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5), release=False)
    assert changed() == [True, False] and timer.isActive()  # while it is dragged too
    drag_point(editing, (3.3, 2.5), (0, 0))
    assert changed() == [True, False] and timer.isActive()
    choose(editing, {WING}, "Hidden")
    assert changed() == [True, True]
    choose(editing, {NOSE, WING}, "Reset")
    assert changed() == [False, False] and not timer.isActive()


def has_badge(window):
    return window.animations.list_widget.item(0).data(KEYPOINTS_ROLE)


def test_an_animation_with_a_changed_point_has_a_k_in_its_row(qtbot, editing, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    assert not has_badge(editing)
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5), release=False)
    assert not has_badge(editing)  # not saved yet
    drag_point(editing, (3.3, 2.5), (0, 0))
    assert has_badge(editing)
    undo(editing)
    assert not has_badge(editing)

    choose(editing, {NOSE}, "Hidden")
    editing.master.slider.setValue(0)
    qtbot.waitUntil(lambda: editing.shown_index == 0, timeout=5000)
    choose(editing, {NOSE}, "Hidden")
    editing.animations.reset_keypoints_button.click()
    assert saved_points(editing, 0) == {} and has_badge(editing)  # frame1 still has one
    (editing.folders[1] / MANUAL_FILE).unlink()
    editing.reload()
    assert not has_badge(editing)


def test_the_k_is_drawn_left_of_the_tags(editing):
    view = editing.animations.list_widget
    row = view.visualItemRect(view.item(0))
    one, nine = keypoints_rect(row), keypoints_rect(row, 9)
    assert one.right() < tags_rect(row).left() and nine.right() < tags_rect(row, 9).left()

    def parts():
        image = view.viewport().grab().toImage()
        rest = QRect(one.right() + 1, row.top(), row.right() - one.right(), row.height())
        return image.copy(one), image.copy(rest)

    before = parts()
    choose(editing, {NOSE}, "Hidden")
    after = parts()
    assert after[0] != before[0] and after[1] == before[1]


def test_the_right_button_opens_the_menu(editing, monkeypatch):
    opened = []

    class Menu(QMenu):
        def exec(self, where):
            opened.append(where)

    monkeypatch.setattr(main_window, "QMenu", Menu)
    at = editing.view.viewportTransform().map(QPointF(4.8, 2.0))
    where = QPointF(editing.view.viewport().mapToGlobal(at))
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        right = Qt.MouseButton.RightButton
        event = QMouseEvent(kind, at, where, right, right, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(editing.view.viewport(), event)
    assert opened == [where.toPoint()] and editing.view.selected() == {NOSE}


def test_ctrl_z_takes_back_one_change_after_another(editing, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    states = [saved_points(editing)]
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    states.append(saved_points(editing))
    choose(editing, {NOSE, WING}, "Visible")
    states.append(saved_points(editing))
    choose(editing, {NOSE}, "Reset")
    states.append(saved_points(editing))
    editing.animations.reset_keypoints_button.click()
    assert saved_points(editing) == {} and len({len(state) for state in states}) == 3
    for state in reversed(states):
        undo(editing)
        assert saved_points(editing) == state
    assert not (editing.folders[1] / MANUAL_FILE).exists()
    assert dots(editing)[0] == pytest.approx((4.8, 2.0))
    undo(editing)  # nothing left
    assert saved_points(editing) == {}


def test_ctrl_z_does_not_reach_another_frame_or_a_text_field(qtbot, editing):
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    field = editing.animations.page_edit
    field.setEnabled(True)
    field.setFocus()
    qtbot.keyClick(field, Qt.Key.Key_Z, CTRL)
    assert NOSE in saved_points(editing)
    for index in (0, 1):
        editing.master.slider.setValue(index)
        qtbot.waitUntil(lambda index=index: editing.shown_index == index, timeout=5000)
        undo(editing)
    assert NOSE in saved_points(editing)


def test_r_asks_and_takes_back_every_change_of_the_frame(qtbot, editing, monkeypatch):
    button, asked = editing.animations.reset_keypoints_button, []
    answer = QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or answer)
    assert not button.isEnabled()
    choose(editing, {NOSE, WING}, "Visible")
    assert button.isEnabled()
    button.click()
    assert "frame1? (2 keypoints)" in asked[0] and len(saved_points(editing)) == 2

    editing._set_unticked_keypoints(frozenset({"WING"}))  # not drawn, but changed
    answer = QMessageBox.StandardButton.Yes
    button.click()
    assert not (editing.folders[1] / MANUAL_FILE).exists() and not button.isEnabled()


def test_reset_and_plus_sit_between_show_keypoints_and_the_choice(window):
    panel = window.animations
    row = (
        panel.keypoints_button,
        panel.reset_keypoints_button,
        panel.add_keypoints_button,
        panel.select_keypoints_button,
    )
    lefts = [button.mapTo(panel, QPoint(0, 0)).x() for button in row]
    assert lefts == sorted(lefts) and not row[1].isEnabled() and row[2].isEnabled()
    assert [button.text() for button in row] == ["Show Keypoints (K)", "↺", "+", "…"]
    assert panel.rectangle_button.text() == "Show rectangle (R)"


def test_points_change_only_while_those_of_the_frame_shown_are_drawn(qtbot, editing):
    choose(editing, {NOSE}, "Visible")
    view, button = editing.view, editing.animations.reset_keypoints_button
    assert view.is_editable() and button.isEnabled()

    editing.play()
    assert not view.is_editable() and not button.isEnabled()
    editing.stop()
    editing.master.slider.setValue(1)
    qtbot.waitUntil(lambda: editing.shown_index == 1, timeout=5000)
    assert view.is_editable() and button.isEnabled()

    editing.master.keypoint_slider.setValue(0)  # the points of another frame
    assert not view.is_editable() and not button.isEnabled()
    editing.master.keypoint_slider.setValue(1)
    assert view.is_editable()

    editing._set_unticked_keypoints(frozenset({"NOSE", "WING", "SPHERE"}))
    assert not view.is_editable() and not button.isEnabled()
    editing._set_unticked_keypoints(frozenset())
    editing.animations.rectangle_button.click()
    editing.animations.keypoints_button.click()  # the rectangle alone
    assert not view.is_editable() and not button.isEnabled()


def test_playing_puts_a_point_being_dragged_back(editing):
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5), release=False)
    editing.play()
    editing.stop()
    assert dots(editing)[0] == pytest.approx((4.8, 2.0)) and saved_points(editing) == {}


def test_a_file_with_other_content_is_named_and_never_changed(editing):
    path = editing.folders[1] / MANUAL_FILE
    path.write_text("[]", encoding="utf-8")
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    assert path.read_text(encoding="utf-8") == "[]"
    assert f"{MANUAL_FILE} has an unexpected shape" in editing.message_label.text()
    assert not editing.view.is_editable()
    assert dots(editing)[0] == pytest.approx((4.8, 2.0))


def test_a_failed_write_puts_the_point_back_and_says_so(editing, monkeypatch):
    drag_point(editing, (4.8, 2.0), (-1.5, 0.5))
    before = saved_points(editing)

    def fail(*_args):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(main_window, "write_manual", fail)
    drag_point(editing, (3.3, 2.5), (0.5, 0.5))
    assert "Cannot save the keypoints" in editing.message_label.text()
    assert dots(editing)[0] == pytest.approx((3.3, 2.5)) and saved_points(editing) == before
    undo(editing)  # fails too, and can be tried again
    assert saved_points(editing) == before
    monkeypatch.undo()
    undo(editing)
    assert saved_points(editing) == {}


def select_all(window):
    send_key(window, Qt.Key.Key_A, CTRL)


def test_ctrl_a_selects_every_point_drawn(qtbot, editing):
    select_all(editing)
    assert editing.view.selected() == {NOSE, WING}
    drag_point(editing, (4.8, 2.0), (-1.0, 0.5))  # all of them move
    assert dots(editing) == [pytest.approx((3.8, 2.5)), pytest.approx((3.9, 2.5))]

    editing.view.select(frozenset())
    editing._set_unticked_keypoints(frozenset({"WING"}))
    select_all(editing)
    assert editing.view.selected() == {NOSE}

    editing.view.select(frozenset())
    editing.play()
    select_all(editing)
    editing.stop()
    editing.animations.keypoints_button.click()
    select_all(editing)
    assert editing.view.selected() == set()


def test_ctrl_a_takes_only_aircraft_with_a_part_in_the_image(qtbot, window, make_tree, wide_jets):
    """The second aircraft reaches over the edge, the third one lies beside the image."""
    root = jets_tree(make_tree, scenes=[aircraft_scene((-5, 20), (10, 10), (30, 10))])
    window.animations.set_models_folder(wide_jets)
    open_first(qtbot, window, root)
    window.animations.keypoints_button.click()
    assert [dot.outside for dot in window.view.dots()] == [False] * 2 + [
        False,
        True,
        True,
        True,
    ]
    select_all(window)
    assert window.view.selected() == {(f"a-{i}", name) for i in (0, 1) for name in "AB"}


def test_ctrl_a_marks_the_text_of_a_field(qtbot, editing):
    field = editing.animations.page_edit
    press(qtbot, field, Qt.Key.Key_A, CTRL)
    assert field.selectedText() == field.text() and editing.view.selected() == set()


def test_shift_r_asks_like_the_button_and_only_with_something_to_reset(qtbot, editing, monkeypatch):
    asked, answers = [], [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]

    def question(_parent, title, text, *_args):
        asked.append((title, text))
        return answers.pop(0)

    monkeypatch.setattr(QMessageBox, "question", question)
    send_key(editing, Qt.Key.Key_R, SHIFT)
    assert asked == []
    choose(editing, {NOSE}, "Hidden")
    press(qtbot, editing.animations.page_edit, Qt.Key.Key_R, SHIFT)
    assert asked == []
    send_key(editing, Qt.Key.Key_R, SHIFT)
    text = "Reset all manual changes of keypoints in frame1? (1 keypoint)"
    assert asked == [("Reset Keypoints", text)] and set(saved_points(editing)) == {NOSE}
    send_key(editing, Qt.Key.Key_R, SHIFT)
    assert len(asked) == 2 and saved_points(editing) == {}


# --- cycle ----------------------------------------------------------------------------------

PHOTO, RENDER = GREEN, BLUE
PHASES = [(RENDER, False), (PHOTO, False), (PHOTO, True), (RENDER, True)]


def cycle_tree(make_tree, *names, frames=1, without=(), extra=None):
    """A blue render, a green photo and a hidden layer at the bottom, with the jet."""
    spec = {}
    for name in names or ("anim",):
        for i in range(frames):
            folder = f"{name}/frame{i}"
            spec[f"{folder}/render.png"] = {"size": (8, 4), "color": BLUE}
            spec[f"{folder}/render-photo.png"] = {"size": (8, 4), "color": GREEN}
            spec[f"{folder}/render.z.png"] = {"size": (8, 4), "color": at_m(100)}
            spec[f"{folder}/scene.json"] = scene_json()
    spec.update(extra or {})
    return make_tree({k: v for k, v in spec.items() if k not in without})


def pick_mode(qtbot, window, mode):
    """The user picks it in the combo box; the time of Cycle goes by hand from there."""
    combo = window.layers.mode_combo
    index = combo.findData(mode)
    window._start_phase_timer = lambda: window._cycle_timer.start(10**6)
    combo.setCurrentIndex(index)
    combo.activated.emit(index)
    shown(qtbot, window)


@pytest.fixture
def cycling(qtbot, window, make_tree, models_dir):
    """Cycle in its first phase, in the first of two animations with two frames each."""
    window.animations.set_models_folder(models_dir)
    open_first(qtbot, window, cycle_tree(make_tree, "anim0", "anim1", frames=2))
    pick_mode(qtbot, window, CYCLE_MODE)
    return window


def phase(window):
    """What is on screen; everything that shows it agrees."""
    color, drawn = pixel(window, 0, 0), bool(window.view.dots())
    visible = [s.key for s in window.layers.states() if s.visible]
    assert visible == [{PHOTO: "render-photo.png", RENDER: "render.png"}[color]]
    assert window.animations.is_keypoints_on() == drawn
    assert not window.animations.is_rectangle_on() and not window.view.boxes()
    return color, drawn


def tick(window, times=1):
    for _ in range(times):
        window._on_cycle_tick()


def takes_clicks(button):
    """Whether the mouse finds it."""
    return button.parentWidget().childAt(button.geometry().center()) is button


def key_c(window, repeat=False):
    send_key(window, Qt.Key.Key_C, repeat=repeat)


def test_cycle_shows_its_four_phases_again_and_again(cycling):
    with_frames = []
    cycling.frame_shown.connect(with_frames.append)
    zoom = cycling.zoom_label.text()
    seen = []
    for _ in range(9):
        seen.append(phase(cycling))
        tick(cycling)
        assert cycling.shown_index == 0  # S and the tags go on working
    assert seen == [*PHASES, *PHASES, PHASES[0]]
    assert with_frames == [] and cycling.zoom_label.text() == zoom
    assert cycling.layers.mode() == CYCLE_MODE


def test_a_phase_of_cycle_lasts_a_second_and_with_keypoints_half_of_it(
    qtbot, window, make_tree, models_dir
):
    window.animations.set_models_folder(models_dir)
    open_first(qtbot, window, cycle_tree(make_tree))
    index = window.layers.mode_combo.findData(CYCLE_MODE)
    window.layers.mode_combo.setCurrentIndex(index)
    window.layers.mode_combo.activated.emit(index)
    times = [time.perf_counter()]
    for expected in (*PHASES[1:], PHASES[0]):
        qtbot.waitUntil(lambda want=expected: phase(window) == want, timeout=3000)
        times.append(time.perf_counter())
    lasted = [b - a for a, b in zip(times, times[1:], strict=False)]
    assert all(0.85 < seconds < 1.3 for seconds in lasted[:2])
    assert all(0.35 < seconds < 0.8 for seconds in lasted[2:])


def test_leaving_cycle_gives_the_layers_and_the_buttons_back(qtbot, window, make_tree, models_dir):
    window.animations.set_models_folder(models_dir)
    open_first(qtbot, window, cycle_tree(make_tree))
    panel = window.animations
    panel.keypoints_button.click()
    panel.rectangle_button.click()
    window.layers.set_red("render.png", True)
    window.layers.move_to_row("render.png", 0)
    qtbot.wait(10)
    shown(qtbot, window)
    custom = window.layers.states()

    pick_mode(qtbot, window, CYCLE_MODE)
    assert phase(window) == PHASES[0]  # in its own colors, not red
    assert not takes_clicks(panel.keypoints_button) and not panel.rectangle_button.isEnabled()
    tick(window)
    assert phase(window) == PHASES[1]
    pick_mode(qtbot, window, CYCLE_MODE)  # again: from the start, and nothing is forgotten
    assert phase(window) == PHASES[0]
    pick_mode(qtbot, window, CUSTOM_MODE)
    assert window.layers.states() == custom and window.layers.mode() == CUSTOM_MODE
    assert panel.is_keypoints_on() and panel.is_rectangle_on()
    assert takes_clicks(panel.keypoints_button) and panel.rectangle_button.isEnabled()
    assert window.view.boxes() and window.view.dots()
    assert not window._cycle_timer.isActive()

    pick_mode(qtbot, window, CYCLE_MODE)
    tick(window, 2)
    panel_states = default_preset(window.animation.layers)
    pick_mode(qtbot, window, DEFAULT_MODE)
    assert window.layers.states() == panel_states and window.layers.mode() == DEFAULT_MODE
    tick(window)  # a late one
    assert window.layers.states() == panel_states


def test_cycle_leaves_show_keypoints_off_when_it_was(qtbot, cycling):
    tick(cycling, 2)
    pick_mode(qtbot, cycling, DEFAULT_MODE)
    assert not cycling.animations.is_keypoints_on() and not cycling.view.dots()
    assert not cycling.master.keypoint_slider.isEnabled()


def test_a_click_on_an_eye_ends_cycle_with_what_was_on_screen(qtbot, cycling):
    tick(cycling, 4)
    cycling.layers.toggle_visible("render.z.png")
    shown(qtbot, cycling)
    assert cycling.layers.mode() == CUSTOM_MODE and not cycling._cycle_timer.isActive()
    visible = {s.key for s in cycling.layers.states() if s.visible}
    assert visible == {"render.png", "render.z.png"} and pixel(cycling, 0, 0) == BLUE
    assert takes_clicks(cycling.animations.keypoints_button)


def test_moving_a_layer_ends_cycle(qtbot, cycling):
    cycling.layers.move_to_row("render.png", 0)
    qtbot.waitUntil(lambda: cycling.layers.mode() == CUSTOM_MODE, timeout=5000)
    shown(qtbot, cycling)
    assert cycling.layers.states()[-1].key == "render.png" and pixel(cycling, 0, 0) == RENDER
    assert cycling._cycle is None


def next_animation(qtbot, window, row=1):
    with qtbot.waitSignal(window.animation_loaded, timeout=5000):
        window.animations.select_row(row)
    shown(qtbot, window)


def test_cycle_goes_on_in_the_next_animation_from_its_first_phase(qtbot, cycling):
    tick(cycling, 2)
    next_animation(qtbot, cycling)
    assert cycling.layers.mode() == CYCLE_MODE and phase(cycling) == PHASES[0]
    assert cycling._cycle_timer.isActive()
    tick(cycling)
    assert phase(cycling) == PHASES[1]
    cycling.set_frame(1)  # another frame keeps the phase
    shown(qtbot, cycling)
    assert phase(cycling) == PHASES[1]
    with qtbot.waitSignal(cycling.animation_loaded, timeout=5000):
        cycling.reload()
    shown(qtbot, cycling)
    assert phase(cycling) == PHASES[1]
    pick_mode(qtbot, cycling, CUSTOM_MODE)
    assert cycling.layers.states() == default_preset(cycling.animation.layers)


def test_cycle_without_the_photo_shows_the_render_alone(qtbot, window, make_tree, models_dir):
    window.animations.set_models_folder(models_dir)
    root = cycle_tree(make_tree, without=("anim/frame0/render-photo.png",))
    open_first(qtbot, window, root)
    pick_mode(qtbot, window, CYCLE_MODE)
    seen = []
    for _ in range(3):
        seen.append(phase(window))
        tick(window)
    assert seen == [(RENDER, False), (RENDER, True), (RENDER, False)]


def test_cycle_without_any_of_its_images_keeps_the_default_and_says_so(
    qtbot, window, make_tree, models_dir
):
    window.animations.set_models_folder(models_dir)
    extra = {"anim/frame0/scene.json": scene_json()}
    open_first(qtbot, window, frame_tree(make_tree, extra=extra))
    states = window.layers.states()
    window.layers.toggle_visible("top.png")
    pick_mode(qtbot, window, CYCLE_MODE)
    tick(window)
    assert window.layers.states() == states and pixel(window, 0, 0) == GREEN
    assert not window.view.dots() and not window.animations.is_keypoints_on()
    message = "Cycle: neither render-photo.png nor render.png in frame0"
    assert window.message_label.text() == message
    key_c(window)
    assert not window.view.is_editable()
    pick_mode(qtbot, window, DEFAULT_MODE)
    assert window.message_label.text() == ""


def test_cycle_without_keypoints_changes_the_images_and_says_why(qtbot, window, make_tree):
    root = cycle_tree(make_tree, without=("anim/frame0/scene.json",))
    open_first(qtbot, window, root)
    pick_mode(qtbot, window, CYCLE_MODE)
    assert window.message_label.text() == "Keypoints: no folder with aircraft models"
    colors = []
    for _ in range(4):
        colors.append(pixel(window, 0, 0))
        tick(window)
    assert colors == [RENDER, PHOTO, PHOTO, RENDER]
    assert window.message_label.text() == "Keypoints: no folder with aircraft models"


def test_cycle_chosen_without_an_animation_starts_with_the_first_one(
    qtbot, window, make_tree, models_dir
):
    window.animations.set_models_folder(models_dir)
    pick_mode_index = window.layers.mode_combo.findData(CYCLE_MODE)
    window.layers.mode_combo.setCurrentIndex(pick_mode_index)
    window.layers.mode_combo.activated.emit(pick_mode_index)
    tick(window)
    open_first(qtbot, window, cycle_tree(make_tree))
    assert phase(window) == PHASES[0]
    window._close_animation()
    tick(window)
    assert window.image is None


def test_tags_s_and_playback_work_in_cycle(qtbot, cycling):
    tick(cycling, 2)
    send_key(cycling, Qt.Key.Key_5)
    frame = cycling.animation.frames[0].path
    assert read_tags(frame) == {5} and phase(cycling) == PHASES[2]
    cycling.play()
    qtbot.waitUntil(lambda: cycling.shown_index == 1, timeout=5000)
    cycling.stop()
    shown(qtbot, cycling)
    assert phase(cycling) == PHASES[2]
    path = cycling.animation.path
    with qtbot.waitSignal(cycling.animation_loaded, timeout=5000):
        send_key(cycling, Qt.Key.Key_S)
    assert read_approved(path) and cycling.layers.mode() == CYCLE_MODE


def test_points_cannot_be_changed_while_cycle_runs(cycling, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: pytest.fail("asked"))
    write_manual(cycling.animation.frames[0].path, Manual((8, 4), {NOSE: ManualPoint(1, 1, True)}))
    cycling._update_keypoints()
    for _ in range(4):
        assert not cycling.view.is_editable()
        assert not cycling.animations.reset_keypoints_button.isEnabled()
        send_key(cycling, Qt.Key.Key_R, SHIFT)
        select_all(cycling)
        assert cycling.view.selected() == set()
        tick(cycling)


@pytest.mark.parametrize("number", range(4))
def test_c_pauses_cycle_and_lets_it_go_on(cycling, number):
    combo = cycling.layers.mode_combo
    tick(cycling, number)
    assert cycling._cycle_timer.isActive()
    key_c(cycling)
    key_c(cycling, repeat=True)  # held down: one press
    assert not cycling._cycle_timer.isActive() and combo.currentText() == "Paused"
    assert phase(cycling) == PHASES[number]
    assert cycling.view.is_editable() == PHASES[number][1]
    select_all(cycling)
    assert cycling.view.selected() == ({NOSE, WING} if PHASES[number][1] else set())
    key_c(cycling)
    assert cycling._cycle_timer.isActive() and combo.currentText() == "Cycle"
    assert phase(cycling) == PHASES[number] and not cycling.view.is_editable()
    assert cycling.view.selected() == set()
    tick(cycling)
    assert phase(cycling) == PHASES[(number + 1) % 4]


def test_points_changed_in_a_pause_stay_changed_in_cycle(qtbot, cycling, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    folder = cycling.animation.frames[0].path

    def saved():
        return set(read_manual(folder, (8, 4)).points)

    tick(cycling, 2)
    key_c(cycling)
    cycling.view.set_zoom(MAX_ZOOM, cycling.view.mapFromScene(4.0, 2.0))
    choose(cycling, {WING}, "Hidden")
    undo(cycling)
    assert saved() == set()
    choose(cycling, {WING}, "Hidden")
    drag_point(cycling, (4.0, 2.0), (-1.5, 0.5))
    moved = dots(cycling)
    assert pytest.approx((2.5, 2.5)) in moved
    key_c(cycling)
    tick(cycling)
    assert phase(cycling) == PHASES[3] and dots(cycling) == moved
    tick(cycling, 4)
    undo(cycling)  # not while it runs
    assert dots(cycling) == moved
    key_c(cycling)
    undo(cycling)  # but still known in the next pause
    assert dots(cycling) != moved and saved() == {WING}
    assert cycling.animations.reset_keypoints_button.isEnabled()
    send_key(cycling, Qt.Key.Key_R, SHIFT)
    assert saved() == set() and phase(cycling) == PHASES[3]


def test_undo_survives_cycle_while_show_keypoints_is_on(qtbot, window, make_tree, models_dir):
    window.animations.set_models_folder(models_dir)
    open_first(qtbot, window, cycle_tree(make_tree))
    window.animations.keypoints_button.click()
    choose(window, {NOSE}, "Hidden")
    pick_mode(qtbot, window, CYCLE_MODE)
    tick(window, 5)
    pick_mode(qtbot, window, DEFAULT_MODE)
    undo(window)
    assert not read_manual(window.animation.frames[0].path, (8, 4)).points


def test_going_on_puts_a_point_being_dragged_back(cycling):
    tick(cycling, 2)
    key_c(cycling)
    cycling.view.set_zoom(MAX_ZOOM, cycling.view.mapFromScene(4.0, 2.0))
    before = dots(cycling)
    drag_point(cycling, (4.0, 2.0), (-1.5, 0.5), release=False)
    assert dots(cycling) != before
    key_c(cycling)
    assert dots(cycling) == before


def test_a_pause_holds_in_the_next_animation(qtbot, window, make_tree, models_dir):
    window.animations.set_models_folder(models_dir)
    names = ("anim0", "anim1", "anim2")
    root = cycle_tree(make_tree, *names, without=("anim1/frame0/render-photo.png",))
    open_first(qtbot, window, root)
    pick_mode(qtbot, window, CYCLE_MODE)
    tick(window, 2)
    key_c(window)
    next_animation(qtbot, window, 1)  # without the photo: the render, still with keypoints
    assert phase(window) == (RENDER, True) and window.view.is_editable()
    next_animation(qtbot, window, 2)
    assert phase(window) == PHASES[2] and window.view.is_editable()
    assert not window._cycle_timer.isActive()
    key_c(window)
    assert window._cycle_timer.isActive()
    key_c(window)
    pick_mode(qtbot, window, CYCLE_MODE)
    assert phase(window) == PHASES[0] and window._cycle_timer.isActive()
    assert window.layers.mode_combo.currentText() == "Cycle"


def test_c_without_cycle_does_nothing(qtbot, window, make_tree):
    open_first(qtbot, window, frame_tree(make_tree))
    states = window.layers.states()
    key_c(window)
    assert window.layers.mode() == DEFAULT_MODE and window.layers.states() == states
    assert window.layers.mode_combo.itemText(2) == "Cycle"


def test_cycle_refocuses_each_image_once(qtbot, window, make_tree, monkeypatch, models_dir):
    calls = []

    def refocus(image, _distances, _focus, _spread, preview):
        calls.append(preview)
        return image.copy()

    monkeypatch.setattr(main_window, "refocus", refocus)
    window.animations.set_models_folder(models_dir)
    open_first(qtbot, window, cycle_tree(make_tree))
    window.master.focus_check.setChecked(True)
    focus_done(qtbot, window)
    pick_mode(qtbot, window, CYCLE_MODE)
    focus_done(qtbot, window)
    calls.clear()
    window._on_layers_changed()
    focus_done(qtbot, window)
    assert sorted(calls) == [False, False, True, True]  # a preview and the full quality
    seen = []
    for _ in range(8):
        seen.append(phase(window))
        tick(window)
    assert seen == PHASES * 2 and len(calls) == 4


@pytest.mark.parametrize("mode", [MASK_STEADY, MASK_BLINKING])
def test_the_mask_lies_over_every_phase_of_cycle(qtbot, window, make_tree, mode):
    extra = {
        f"anim/frame0/{name}": {"size": (40, 10), "color": color}
        for name, color in (("render.png", BLUE), ("render-photo.png", GREEN))
    }
    open_first(qtbot, window, mask_tree(make_tree, extra=extra))
    pick_mode(qtbot, window, CYCLE_MODE)
    pick_mask(qtbot, window, mode)
    window._blink_timer.stop()
    for color in (RENDER, PHOTO, PHOTO, RENDER):
        assert pixel(window, 30, 5) == color and pixel(window, 15, 5) == mask_color(0)
        tick(window)
    if mode == MASK_BLINKING:
        window._on_blink()
        assert pixel(window, 15, 5) == RENDER
        tick(window)
        assert pixel(window, 15, 5) == PHOTO


# --- K, R and the custom keypoints ----------------------------------------------------------


def test_k_and_r_press_and_release_the_two_buttons(qtbot, window, make_tree, models_dir):
    window.animations.set_models_folder(models_dir)
    open_first(qtbot, window, keypoint_tree(make_tree))
    panel = window.animations
    for key, is_on in (
        (Qt.Key.Key_K, panel.is_keypoints_on),
        (Qt.Key.Key_R, panel.is_rectangle_on),
    ):
        send_key(window, key)
        assert is_on()
        send_key(window, key, repeat=True)  # held down
        assert is_on()
        press(qtbot, panel.page_edit, key)  # a text field keeps its letters
        assert is_on()
        send_key(window, key)
        assert not is_on()


def test_k_and_r_without_a_models_folder_ask_for_one(window, monkeypatch):
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: shown.append(args[1]))
    send_key(window, Qt.Key.Key_K)
    send_key(window, Qt.Key.Key_R)
    window.animations.add_keypoints_button.click()
    assert shown == ["Show Keypoints", "Show rectangle", "Custom keypoints"]
    assert not window.animations.is_keypoints_on() and not window.animations.is_rectangle_on()


def test_k_and_r_do_nothing_in_cycle(cycling):
    before = phase(cycling)
    was = (cycling._cycle.keypoints, cycling._cycle.rectangle)
    send_key(cycling, Qt.Key.Key_K)
    send_key(cycling, Qt.Key.Key_R)
    assert phase(cycling) == before and not cycling.animations.is_rectangle_on()
    cycling._end_cycle()
    assert (cycling.animations.is_keypoints_on(), cycling.animations.is_rectangle_on()) == was


def test_left_and_right_in_cycle_move_only_the_keypoints_it_shows(cycling):
    slider = cycling.master.keypoint_slider
    hidden = shown = 0
    for _ in range(4):
        at, is_on = slider.value(), cycling.animations.is_keypoints_on()
        send_key(cycling, Qt.Key.Key_Left if at else Qt.Key.Key_Right)
        assert (slider.value() != at) == is_on == cycling.animations.is_keypoints_on()
        hidden, shown = hidden + (not is_on), shown + is_on
        tick(cycling)
    assert hidden and shown and cycling._cycle is not None


def test_plus_without_a_model_with_a_surface_says_so(window, monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: shown.append(args[2]))
    (tmp_path / "empty").mkdir()
    window.animations.set_models_folder(tmp_path / "empty")
    window.animations.add_keypoints_button.click()
    assert "No aircraft model" in shown[0] and window._custom_dialog is None


def test_a_custom_point_is_drawn_at_once_and_nothing_is_saved(editing, settings, models_dir):
    files = {path: path.read_bytes() for path in models_dir.rglob("*") if path.is_file()}
    editing.select_keypoints()
    names = editing._keypoints_dialog
    editing.animations.rectangle_button.click()
    before, boxes = dots(editing), editing.view.boxes()
    editing.animations.add_keypoints_button.click()
    dialog = editing._custom_dialog
    assert dialog.isModal() and dialog.model_id() == "jet"
    assert dialog.width() > 0.8 * editing.width()
    dialog._add((0.5, 0.5, 0.0), 0.0, False)
    dialog._add((0.5, 0.5, 0.0), 1.0, False)
    assert len(dots(editing)) == len(before) + 1 and editing.view.boxes() == boxes
    assert len([s for s in editing.view.spheres() if s.is_custom]) == 1
    assert not editing.view._blink_timer.isActive()  # only once the window is closed
    dialog.close()
    assert editing._custom_dialog is None and editing.view._blink_timer.isActive()
    editing._keypoint_library.custom.remove("jet", "Custom 02")
    editing._update_keypoints()
    names.set_names(["Custom 01"], (), {})

    assert [box.text() for box in names.boxes][-1] == "Custom 01"
    names.boxes[-1].click()
    assert dots(editing) == before and editing._unticked_keypoints == {"Custom 01"}
    assert json.loads(settings.value("unticked_keypoints")) == []
    names.boxes[-1].click()
    select_all(editing)  # it cannot be moved by hand
    assert editing.view.selected() == {NOSE, WING}
    assert {p: p.read_bytes() for p in models_dir.rglob("*") if p.is_file()} == files

    editing.animations.set_models_folder(None)
    editing.animations.set_models_folder(models_dir)
    assert editing._keypoint_library.custom.names() == []
