from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QToolTip

from ai_mod_painter.core.keypoints import Area, Dot, Label
from ai_mod_painter.ui.image_view import ImageView, Polygon, names_html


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
    return Area(list(corners), [[*corners, corners[0]]])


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
    view.set_keypoints([dot], [], polygons=[Polygon(square, RED, HALF_BLUE)])
    line, area, beside, on_dot = screen_colors(view, (850, 400), (830, 430), (780, 450), (850, 450))
    assert line[0] > 200 and line[2] < 60
    assert area == (0, 0, pytest.approx(128, abs=2))
    assert beside == (0, 0, 0)
    assert on_dot[1] > 200  # the green dot on top


def test_the_whole_enclosed_area_is_filled_where_the_lines_cross(view):
    view.set_zoom(1.0)
    star = ring((850, 380), (900, 520), (770, 430), (930, 430), (800, 520))
    view.set_keypoints([], [], polygons=[Polygon(star, RED, HALF_BLUE)])
    ((_r, _g, blue),) = screen_colors(view, (850, 450))
    assert blue == pytest.approx(128, abs=2)


@pytest.mark.parametrize("zoom", [1.0, 64.0])
def test_a_polygon_reaching_far_beside_the_image_is_drawn(view, zoom):
    far = ring((836, 400), (9e5, -9e5), (9e5, 9e5))
    view.set_keypoints([], [], polygons=[Polygon(far, RED, HALF_BLUE)])
    view.fit_rect(QRectF(840, 395, 4, 10), 0.1)
    view.set_zoom(zoom, view.viewport().rect().center())
    inside, outside = screen_colors(view, (842, 400), (835.5, 400))
    assert inside == (0, 0, pytest.approx(128, abs=2)) and outside[2] < 100


def test_a_polygon_wholly_off_the_screen_draws_nothing(view):
    away = ring((-9000, 0), (-8000, 0), (-8000, 100))
    view.set_keypoints([], [], polygons=[Polygon(away, RED, HALF_BLUE)])
    assert screen_colors(view, (836, 470)) == [(0, 0, 0)]
