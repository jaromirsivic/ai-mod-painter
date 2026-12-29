from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QToolTip

from ai_mod_painter.core.keypoints import Area, Dot, Label, Sphere
from ai_mod_painter.ui.image_view import (
    DOT_BLINK_MS,
    DOT_CHANGED,
    DOT_CUSTOM,
    DOT_HIDDEN,
    DOT_OUTSIDE,
    DOT_UNKNOWN,
    DOT_VISIBLE,
    ImageView,
    Polygon,
    names_html,
)


@pytest.fixture
def view(qtbot):
    view = ImageView()
    qtbot.addWidget(view)
    view.resize(791, 520)
    view.show()
    view.set_image(picture())
    view.fit()
    return view


def picture(width=1672, height=941):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(0)
    return image


def wheel(view, pos, notches):
    for _ in range(abs(notches)):
        event = QWheelEvent(
            QPointF(pos),
            QPointF(view.viewport().mapToGlobal(pos)),
            QPoint(),
            QPoint(0, 120 if notches > 0 else -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(view.viewport(), event)


def drag(view, start, end):
    for kind, pos in (
        (QMouseEvent.Type.MouseButtonPress, start),
        (QMouseEvent.Type.MouseMove, end),
        (QMouseEvent.Type.MouseButtonRelease, end),
    ):
        event = QMouseEvent(
            kind,
            QPointF(pos),
            QPointF(view.viewport().mapToGlobal(pos)),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(view.viewport(), event)


def on_screen(view, rect):
    a, b = view.mapFromScene(rect.topLeft()), view.mapFromScene(rect.bottomRight())
    return a.x(), a.y(), b.x(), b.y()


@pytest.mark.parametrize("pos", [QPoint(5, 5), QPoint(780, 30), QPoint(400, 510)])
def test_the_wheel_zooms_into_the_gray_area_under_the_cursor(view, pos):
    view.set_zoom(0.2, QPoint(395, 260))
    point = view.mapToScene(pos)
    assert view.image_point_at(pos) is None  # beside the image
    wheel(view, pos, 12)
    moved = (view.mapToScene(pos) - point) * view.zoom()
    assert view.zoom() == pytest.approx(1.6)
    # The view started up to half a pixel off, which 8 times the zoom makes up to 4.
    assert abs(moved.x()) <= 4 and abs(moved.y()) <= 4
    wheel(view, pos, -12)
    moved = (view.mapToScene(pos) - point) * view.zoom()
    assert abs(moved.x()) <= 1 and abs(moved.y()) <= 1


def test_the_image_can_be_dragged_off_the_middle_and_f_brings_it_back(view):
    home = on_screen(view, QRectF(0, 0, 1672, 941))
    drag(view, QPoint(300, 200), QPoint(500, 350))
    left, top, _right, _bottom = on_screen(view, QRectF(0, 0, 1672, 941))
    assert (left - home[0], top - home[1]) == (200, 150)
    view.fit()
    assert on_screen(view, QRectF(0, 0, 1672, 941)) == home


def test_resizing_keeps_the_middle(view):
    view.set_zoom(3.7, QPoint(100, 100))
    drag(view, QPoint(300, 200), QPoint(257, 211))
    middle = view.mapToScene(QPoint(0, 0)) + QPointF(791, 520) / 2 / 3.7
    for width in (900, 640, 1001):
        view.resize(width, 600)
        moved = view.mapToScene(QPoint(0, 0)) + QPointF(width, 600) / 2 / 3.7 - middle
        assert abs(moved.x()) * 3.7 <= 1 and abs(moved.y()) * 3.7 <= 1


def test_showing_images_again_and_again_does_not_move_them(view):
    view.set_zoom(3.7, QPoint(100, 100))
    before = view.mapToScene(QPoint(0, 0))
    for i in range(50):
        view.set_image(picture(1672 - i % 2))
    assert view.mapToScene(QPoint(0, 0)) == before


@pytest.mark.parametrize(
    "rect",
    [
        QRectF(1106, 399, 110, 32),
        QRectF(300, 100, 20, 300),
        QRectF(639, 524, 1682, 328),  # over the right edge
        QRectF(-1500, -800, 3000, 900),  # over the top left corner
    ],
)
def test_fit_rect_leaves_a_tenth_free_on_every_side(view, rect):
    view.fit_rect(rect, 0.1)
    size = view.viewport().size()
    left, top, right, bottom = on_screen(view, rect)
    gaps_x, gaps_y = (left, size.width() - right), (top, size.height() - bottom)
    assert abs(gaps_x[0] - gaps_x[1]) <= 2 and abs(gaps_y[0] - gaps_y[1]) <= 2
    tight = min(min(gaps_x) / size.width(), min(gaps_y) / size.height())
    assert tight == pytest.approx(0.1, abs=0.004)


def test_fit_rect_cuts_what_is_very_far_away(view):
    view.fit_rect(QRectF(800, 400, 1e9, 100), 0.1)
    assert view.zoom() == pytest.approx(0.8 * 791 / (3 * 1672 - 800))
    view.fit_rect(QRectF(800, 400, 0, 0), 0.1)  # a single point
    assert view.zoom() == 64


def test_a_fitted_rect_follows_the_size_until_the_user_moves(view):
    rect = QRectF(600, 300, 400, 100)
    view.fit_rect(rect, 0.1)
    view.resize(1000, 600)
    assert view.zoom() == pytest.approx(0.8 * 1000 / 400)
    drag(view, QPoint(300, 200), QPoint(310, 200))
    view.resize(700, 600)
    assert view.zoom() == pytest.approx(0.8 * 1000 / 400)


# --- names of keypoints and polygons --------------------------------------------------------


def hover(view, pos):
    event = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(view.viewport().mapToGlobal(pos)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), event)


def label_pos(view, label):
    return view.viewportTransform().map(QPointF(label.x, label.y)).toPoint()


@pytest.mark.parametrize("zoom", [0.3, 1.0, 8.0])
def test_the_tooltip_names_the_points_within_reach_at_every_zoom(view, zoom):
    label = Label(836.0, 470.0, "NOSE")
    view.set_keypoints([], [], labels=[label])
    view.set_zoom(zoom)
    at = label_pos(view, label)
    hover(view, at + QPoint(7, 0))
    assert view.names_at_mouse() == ["NOSE"] and "NOSE" in QToolTip.text()
    hover(view, at + QPoint(10, 0))
    assert view.names_at_mouse() == []


def test_the_tooltip_lists_every_name_once_and_works_beside_the_image(view):
    names = ["M_0", "M_1", "M_0", "<b>"]
    labels = [Label(-30.0, 100.0, name) for name in names]
    view.set_keypoints([], [], labels=labels)
    view.set_zoom(0.4)
    assert view.image_point_at(label_pos(view, labels[0])) is None
    hover(view, label_pos(view, labels[0]))
    assert view.names_at_mouse() == ["M_0", "M_1", "<b>"]
    assert "M_0<br>M_1<br>&lt;b&gt;" in QToolTip.text()


def test_the_tooltip_names_the_type_of_the_aircraft(view):
    places = [("NOSE", "A380"), ("NOSE", "A380"), ("NOSE", "B&W <1>"), ("WING", "A380")]
    labels = [Label(800.0, 400.0, name, aircraft) for name, aircraft in places]
    view.set_keypoints([], [], labels=labels)
    hover(view, label_pos(view, labels[0]))
    assert view.names_at_mouse() == ["NOSE (A380)", "NOSE (B&W <1>)", "WING (A380)"]
    assert "NOSE (A380)<br>NOSE (B&amp;W &lt;1&gt;)<br>" in QToolTip.text()


def test_the_tooltip_ends_with_the_state_of_the_point(view):
    states = [(False, False), (True, False), (None, False), (False, True), (True, True)]
    labels = [Label(800.0, 400.0, f"P{i}", "A380", *state) for i, state in enumerate(states)]
    view.set_keypoints([], [], labels=[*labels, Label(800.0, 400.0, "P0", "A380", True)])
    hover(view, label_pos(view, labels[0]))
    assert view.names_at_mouse() == [
        "P0 (A380) [visible]",
        "P1 (A380) [occluded]",
        "P2 (A380)",
        "P3 (A380) [off-screen]",
        "P4 (A380) [off-screen]",
        "P0 (A380) [occluded]",  # of another aircraft of the same type
    ]


def test_the_tooltip_follows_the_zoom_and_new_keypoints(view):
    labels = [Label(800.0, 400.0, "A"), Label(810.0, 400.0, "B")]
    view.set_keypoints([], [], labels=labels)
    at = label_pos(view, labels[0])
    hover(view, at)
    assert view.names_at_mouse() == ["A", "B"]
    wheel(view, at, 12)
    assert view.names_at_mouse() == ["A"]
    view.set_keypoints([], [])
    assert view.names_at_mouse() == []


def test_leaving_the_view_hides_the_names(view):
    label = Label(800.0, 400.0, "A")
    view.set_keypoints([], [], labels=[label])
    hover(view, label_pos(view, label))
    QApplication.sendEvent(view.viewport(), QEvent(QEvent.Type.Leave))
    assert view.names_at_mouse() == []


def test_many_names_go_into_columns():
    text = names_html([f"N{i}" for i in range(45)])
    assert text.count("<td") == 3 and all(f"N{i}<" in text for i in range(45))


RED, HALF_BLUE = QColor(255, 0, 0), QColor(0, 0, 255, 128)


def ring(*corners):
    return Area(list(corners), [[*corners, corners[0]]], 0.0)


def screen_colors(view, *image_points):
    grabbed = view.viewport().grab().toImage()
    transform = view.viewportTransform()
    found = []
    for x, y in image_points:
        point = transform.map(QPointF(x, y)).toPoint()
        found.append(grabbed.pixelColor(point).getRgb()[:3])
    return found


def test_a_polygon_has_its_line_and_a_transparent_area_under_the_dots(view):
    view.set_zoom(1.0)
    square = ring((800, 400), (900, 400), (900, 500), (800, 500))
    dot = Dot(850.0, 450.0, False)
    view.set_keypoints([dot], [Polygon(square, RED, HALF_BLUE)])
    line, area, beside, on_dot = screen_colors(view, (850, 400), (830, 430), (780, 450), (850, 450))
    assert line[0] > 200 and line[2] < 60
    assert area == (0, 0, pytest.approx(128, abs=2))
    assert beside == (0, 0, 0)
    assert on_dot[1] > 200  # the green dot on top


def test_the_whole_enclosed_area_is_filled_where_the_lines_cross(view):
    view.set_zoom(1.0)
    star = ring((850, 380), (900, 520), (770, 430), (930, 430), (800, 520))
    view.set_keypoints([], [Polygon(star, RED, HALF_BLUE)])
    ((_r, _g, blue),) = screen_colors(view, (850, 450))
    assert blue == pytest.approx(128, abs=2)


@pytest.mark.parametrize("zoom", [1.0, 64.0])
def test_a_polygon_reaching_far_beside_the_image_is_drawn(view, zoom):
    far = ring((836, 400), (9e5, -9e5), (9e5, 9e5))
    view.set_keypoints([], [Polygon(far, RED, HALF_BLUE)])
    view.fit_rect(QRectF(840, 395, 4, 10), 0.1)
    view.set_zoom(zoom, view.viewport().rect().center())
    inside, outside = screen_colors(view, (842, 400), (835.5, 400))
    assert inside == (0, 0, pytest.approx(128, abs=2)) and outside[2] < 100


def test_a_polygon_wholly_off_the_screen_draws_nothing(view):
    away = ring((-9000, 0), (-8000, 0), (-8000, 100))
    view.set_keypoints([], [Polygon(away, RED, HALF_BLUE)])
    assert screen_colors(view, (836, 470)) == [(0, 0, 0)]


def test_a_later_shape_covers_the_area_and_lines_of_those_before_it(view):
    view.set_zoom(1.0)
    green = QColor(0, 255, 0)
    square = ring((800, 400), (900, 400), (900, 500), (800, 500))
    polygon = Polygon(square, RED, RED)
    other = Polygon(ring((850, 380), (950, 380), (950, 520), (850, 520)), green, green)
    ball = Sphere([(850, 380), (950, 380), (950, 520), (850, 520)], 0.0)
    # In the overlap: inside both, on the edge of the first one and on that of the second.
    places = (875, 450), (900, 450), (850, 450)

    view.set_keypoints([], [polygon, other])
    assert screen_colors(view, *places) == [(0, 255, 0)] * 3
    view.set_keypoints([], [other, polygon])
    assert screen_colors(view, *places) == [(255, 0, 0)] * 3
    view.set_keypoints([], [ball, polygon])
    assert screen_colors(view, *places) == [(255, 0, 0)] * 3
    view.set_keypoints([], [polygon, ball])
    inside, _edge, rim = screen_colors(view, *places)
    assert 200 < inside[0] < 250 and 10 < inside[1] < 40  # its 10 % over the red
    assert rim[1] > 100
    assert view.shapes() == [polygon, ball]
    assert view.polygons() == [polygon] and view.spheres() == [ball]


def test_blinking_keeps_the_order_of_the_shapes(view):
    view.set_zoom(1.0)
    added = Sphere([(850, 380), (950, 380), (950, 520), (850, 520)], 0.0, True)
    polygon = Polygon(ring((800, 400), (900, 400), (900, 500), (800, 500)), RED, RED)
    view.set_keypoints([], [added, polygon])
    view._blink_timer.stop()  # by hand from here
    for _half in range(2):
        assert screen_colors(view, (850, 450)) == [(255, 0, 0)]
        view._on_blink()


# --- editing keypoints ----------------------------------------------------------------------

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
MIDDLE = Qt.MouseButton.MiddleButton
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.mark.parametrize(
    ("hidden", "outside", "color"),
    [
        (False, False, DOT_VISIBLE),
        (True, False, DOT_HIDDEN),
        (None, False, DOT_UNKNOWN),
        (False, True, DOT_OUTSIDE),
    ],
)
def test_a_changed_dot_blinks_between_its_color_and_sharp_violet(view, hidden, outside, color):
    def colors():
        image = view.viewport().grab().toImage()
        return [image.pixelColor(view.mapFromScene(x, 470)).name() for x in (836, 936)]

    assert DOT_CHANGED.hslSaturation() == 255 and 265 <= DOT_CHANGED.hue() <= 285
    still, changed = Dot(836, 470, hidden, outside), Dot(936, 470, hidden, outside, changed=True)
    view.set_keypoints([still, changed], [])
    assert view._blink_timer.isActive() and view._blink_timer.interval() == DOT_BLINK_MS == 500
    view._blink_timer.stop()  # by hand from here
    assert colors() == [color.name()] * 2
    view._on_blink()
    assert colors() == [color.name(), DOT_CHANGED.name()]
    view._on_blink()
    assert colors() == [color.name()] * 2


def test_blinking_keeps_its_rhythm_during_a_drag_and_ends_with_the_last_changed_dot(qtbot, view):
    changed = Dot(836, 470, False, changed=True)
    view._blink_timer.setInterval(20)
    view.set_keypoints([changed], [])
    with qtbot.waitSignal(view._blink_timer.timeout, timeout=2000):
        pass
    view._blink_timer.setInterval(DOT_BLINK_MS)
    on, left = view._blink_on, view._blink_timer.remainingTime()
    view.set_keypoints([changed], [])
    assert view._blink_on == on and view._blink_timer.remainingTime() <= left
    view.set_keypoints([Dot(836, 470, False)], [])
    assert not view._blink_timer.isActive() and not view._blink_on


def key(name):
    return ("aircraft-1", name)


def dot(name, x, y, number=0):
    return Dot(x, y, False, key=key(name), number=number)


def mouse(view, kind, pos, button=LEFT, modifiers=Qt.KeyboardModifier.NoModifier):
    kinds = QMouseEvent.Type
    kind = {
        "press": kinds.MouseButtonPress,
        "move": kinds.MouseMove,
        "release": kinds.MouseButtonRelease,
        "double": kinds.MouseButtonDblClick,
    }[kind]
    where = QPointF(view.viewport().mapToGlobal(QPointF(pos)))
    event = QMouseEvent(kind, QPointF(pos), where, button, button, modifiers)
    QApplication.sendEvent(view.viewport(), event)


def click(view, pos, button=LEFT, modifiers=Qt.KeyboardModifier.NoModifier):
    mouse(view, "press", pos, button, modifiers)
    mouse(view, "release", pos, button, modifiers)


def place(view, x, y):
    return view.viewportTransform().map(QPointF(x, y))


@pytest.fixture
def editor(view):
    """The view with two dots; ``moves`` and ``menus`` collect what it asks for."""
    view.set_zoom(2.0)
    view.set_keypoints([dot("A", 836.0, 470.0), dot("B", 876.0, 470.0, 1)], [])
    view.set_editable(True)
    view.moves, view.menus = [], []
    view.dots_moved.connect(lambda dots, done: view.moves.append((dots, done)))
    view.menu_requested.connect(lambda keys, _pos: view.menus.append(keys))
    return view


@pytest.mark.parametrize("zoom", [0.5, 2.0, 21.0])
def test_a_dot_is_dragged_by_the_way_of_the_mouse(editor, zoom):
    editor.set_zoom(zoom, editor.viewport().rect().center())
    centre = editor.mapFromScene(836, 470)
    before = place(editor, 0, 0)
    grab = place(editor, 836, 470) + QPointF(4, -3)  # beside its middle: it must not jump
    assert editor.viewport().rect().contains(centre)
    mouse(editor, "press", grab)
    mouse(editor, "move", grab + QPointF(30.5, 10))
    mouse(editor, "release", grab + QPointF(41, 10))
    assert [done for _dots, done in editor.moves] == [False, True]
    ((moved,), _done) = editor.moves[-1]
    assert moved.key == key("A") and moved.hidden is False
    assert (moved.x, moved.y) == (
        pytest.approx(836 + 41 / zoom),
        pytest.approx(470 + 10 / zoom),
    )
    assert editor.selected() == {key("A")}
    assert place(editor, 0, 0) == before  # the image stays


def test_a_click_selects_without_moving(editor):
    at = place(editor, 836, 470)
    mouse(editor, "press", at)
    mouse(editor, "move", at + QPointF(2, 0))
    mouse(editor, "release", at + QPointF(2, 0))
    assert editor.moves == [] and editor.selected() == {key("A")}
    click(editor, at + QPointF(-60, 0))
    assert editor.selected() == set()


def test_of_dots_on_each_other_the_first_of_the_file_is_taken(editor):
    editor.set_keypoints(
        [dot("C", 836.0, 470.0, 7), dot("A", 836.0, 470.0, 3), dot("near", 838.0, 470.0, 1)], []
    )
    click(editor, place(editor, 836, 470))
    assert editor.selected() == {key("A")}
    click(editor, place(editor, 838, 470))
    assert editor.selected() == {key("near")}


def test_a_rectangle_selects_and_the_selected_dots_move_together(editor):
    start, end = place(editor, 890, 480), place(editor, 820, 460)
    mouse(editor, "press", start)
    mouse(editor, "move", end)
    assert screen_colors(editor, (850, 465))[0][0] > 15  # the rectangle is drawn
    mouse(editor, "release", end)
    assert editor.selected() == {key("A"), key("B")} and editor.moves == []

    drag(editor, place(editor, 876, 470).toPoint(), place(editor, 866, 490).toPoint())
    dots, done = editor.moves[-1]
    assert done and [(d.key[1], d.x, d.y) for d in dots] == [
        ("A", pytest.approx(826), pytest.approx(490)),
        ("B", pytest.approx(866), pytest.approx(490)),
    ]


def test_ctrl_adds_dots_and_takes_them_away(editor):
    a, b = place(editor, 836, 470), place(editor, 876, 470)
    click(editor, a)
    click(editor, b, modifiers=CTRL)
    assert editor.selected() == {key("A"), key("B")}
    click(editor, a, modifiers=CTRL)
    assert editor.selected() == {key("B")}
    click(editor, a + QPointF(-60, 0), modifiers=CTRL)  # beside the dots nothing is lost
    assert editor.selected() == {key("B")}
    mouse(editor, "press", a - QPointF(20, 20), modifiers=CTRL)
    mouse(editor, "release", a + QPointF(20, 20), modifiers=CTRL)
    assert editor.selected() == {key("A"), key("B")}


def test_the_right_button_asks_for_a_menu_for_the_selected_dots(editor):
    a, b = place(editor, 836, 470), place(editor, 876, 470)
    mouse(editor, "press", a, RIGHT)
    assert editor.menus == []  # only when it is up again
    mouse(editor, "release", a + QPointF(6, 1), RIGHT)
    assert editor.menus == [{key("A")}]
    click(editor, b, modifiers=CTRL)
    click(editor, a, RIGHT)
    assert editor.menus[-1] == {key("A"), key("B")}
    click(editor, a + QPointF(-60, 0), RIGHT)
    assert len(editor.menus) == 2 and editor.moves == []


def test_the_middle_button_pans_also_while_editing(editor):
    a, before = place(editor, 836, 470), place(editor, 0, 0)
    mouse(editor, "press", a, MIDDLE)
    mouse(editor, "move", a + QPointF(20, 10), MIDDLE)
    mouse(editor, "release", a + QPointF(20, 10), MIDDLE)
    assert place(editor, 0, 0) - before == QPointF(20, 10)
    assert editor.moves == [] and editor.selected() == set()


def test_zooming_during_a_drag_keeps_the_dot_at_the_mouse(editor):
    a = place(editor, 836, 470)
    mouse(editor, "press", a)
    mouse(editor, "move", a + QPointF(40, 0))
    wheel(editor, (a + QPointF(40, 0)).toPoint(), 4)
    mouse(editor, "release", a + QPointF(40, 0))
    ((moved,), _done) = editor.moves[-1]
    assert (moved.x, moved.y) == (pytest.approx(856, abs=0.5), pytest.approx(470, abs=0.5))


def test_a_second_quick_press_drags_too(editor):
    a = place(editor, 836, 470)
    mouse(editor, "double", a)
    mouse(editor, "release", a + QPointF(20, 0))
    assert editor.moves[-1][1] is True


def test_a_drag_whose_release_got_lost_ends_with_the_next_move_or_press(editor):
    a = place(editor, 836, 470)
    mouse(editor, "press", a)
    mouse(editor, "move", a + QPointF(20, 0))
    hover(editor, (a + QPointF(30, 0)).toPoint())
    hover(editor, (a + QPointF(40, 0)).toPoint())
    assert [done for _dots, done in editor.moves] == [False, True]
    mouse(editor, "press", a)
    mouse(editor, "move", a + QPointF(20, 0))
    click(editor, a + QPointF(-60, 0))
    assert [done for _dots, done in editor.moves] == [False, True, False, True]


def test_without_editing_the_left_button_pans_and_dots_without_a_key_stay(editor):
    a, before = place(editor, 836, 470), place(editor, 0, 0)
    editor.set_editable(False)
    drag(editor, a.toPoint(), a.toPoint() + QPoint(20, 10))
    click(editor, place(editor, 836, 470), RIGHT)
    assert place(editor, 0, 0) - before == QPointF(20, 10)
    editor.set_editable(True)
    editor.set_keypoints([Dot(836.0, 470.0, False)], [])
    click(editor, place(editor, 836, 470))
    assert editor.moves == editor.menus == [] and editor.selected() == set()


def test_switching_editing_off_stops_a_drag(editor):
    a = place(editor, 836, 470)
    mouse(editor, "press", a)
    mouse(editor, "move", a + QPointF(20, 0))
    editor.set_editable(False)
    mouse(editor, "release", a + QPointF(20, 0))
    assert [done for _dots, done in editor.moves] == [False]


def test_a_selected_dot_has_a_white_ring_and_leaves_with_its_dot(editor):
    ring_at = (836 + 7 / 2, 470)
    before = screen_colors(editor, ring_at)[0]
    editor.select(frozenset({key("A"), key("gone")}))
    assert editor.selected() == {key("A")}
    assert min(screen_colors(editor, ring_at)[0]) > 180 > max(before)
    editor.set_keypoints([dot("B", 876.0, 470.0)], [])
    assert editor.selected() == set()


@pytest.mark.parametrize(
    ("hidden", "outside", "color"),
    [
        (False, False, DOT_VISIBLE),
        (True, False, DOT_HIDDEN),
        (True, True, DOT_OUTSIDE),
    ],
)
def test_a_custom_dot_blinks_between_its_color_and_blue(view, hidden, outside, color):
    own = Dot(836, 470, hidden, outside)
    added = replace(own, x=876, is_custom=True)
    view.set_keypoints([own, added], [])
    assert view._blink_timer.isActive()
    view._blink_timer.stop()  # by hand from here
    colors = lambda: [view._dot_color(dot).name() for dot in (own, added)]  # noqa: E731
    assert colors() == [color.name()] * 2
    view._on_blink()
    assert colors() == [color.name(), DOT_CUSTOM.name()]
    view._on_blink()
    assert colors() == [color.name()] * 2


def test_the_rim_of_a_custom_sphere_blinks_and_that_of_another_does_not(view):
    def square(x):
        return Sphere([(x, 400), (x + 100, 400), (x + 100, 500), (x, 500)], 0.0, x == 800)

    def rims():
        image = view.viewport().grab().toImage()
        return [image.pixelColor(view.mapFromScene(x + 50, 400)) for x in (600, 800)]

    view.set_keypoints([], [square(600)])
    assert not view._blink_timer.isActive()
    view.set_keypoints([], [square(600), square(800)])
    assert view._blink_timer.isActive()
    view._blink_timer.stop()
    own, added = rims()
    assert own.green() > 150 and added.green() > 150
    view._on_blink()
    own, added = rims()
    assert own.green() > 150 and added.green() < 120 and added.blue() > 180


def test_custom_keypoints_can_be_told_not_to_blink(view):
    added = Dot(836, 470, False, is_custom=True)
    view.set_custom_blinking(False)
    view.set_keypoints([added], [Sphere([(0, 0), (9, 0), (9, 9)], 0.0, True)])
    assert not view._blink_timer.isActive()
    view.set_keypoints([added, Dot(876, 470, False, changed=True)], [])
    assert view._blink_timer.isActive()  # one changed by hand goes on
    view._on_blink()
    assert view._dot_color(added) == DOT_VISIBLE
    view.set_keypoints([added], [])
    assert not view._blink_timer.isActive()
    view.set_custom_blinking(True)
    assert view._blink_timer.isActive() and not view._blink_on
