from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from ai_mod_painter.ui.image_view import ImageView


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
