"""The main image area: wheel zoom 1/64x..64x anchored at the cursor, drag to pan.

The gray area around the image can be zoomed into and dragged like the image itself, so there
are no scrollbars. ``fit_rect`` shows a part of the image, or something reaching beside it, with
free space around; it stays fitted when the view changes its size, until the user zooms or pans.

Keypoints (Show Keypoints) are drawn on top like Blender's keypoint overlay: a point is a
dot in a dark ring of the same size on screen at every zoom, green when it is visible, orange
when its aircraft hides it and gray when that is not known, but red whenever it lies beside
the image. One changed by hand blinks: half a second in that color, half a second in
violet. A sphere is its outline in image pixels, so it scales with the zoom, filled at 10 % with
a cyan rim. The points and spheres the user added blink in the same rhythm, half a second in blue,
unless ``set_custom_blinking`` stops them. A box (Show rectangle) is green when all points of its
aircraft are inside the image, otherwise yellow. What lies beside the image shows when it is
zoomed out.

The polygons and tic tacs made of keypoints have their own colors. They and the spheres lie under
the boxes and points and come as one list, which is drawn in its order, each with its area and its
lines before the next one: the owner puts the farthest first. While the mouse is near keypoints, a
tooltip lists the names of all of them, each with the type of its aircraft and whether it is
visible.

While ``set_editable`` is on, the left button moves the dots that have a ``key`` instead of the
image: pressed on one it drags it, or all selected ones together, pressed beside them it draws a
rectangle that selects those inside. Ctrl adds to the selection, and the right button asks for
the menu. The view only tells what the user wants; the owner saves it and sets the new dots.
"""

from __future__ import annotations

import html
import math
from collections.abc import Sequence
from dataclasses import replace
from typing import NamedTuple

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QToolTip,
    QWidget,
)

from ai_mod_painter.core.clipping import clip_line, clip_polygon
from ai_mod_painter.core.keypoints import Area, Box, Dot, Label, Sphere
from ai_mod_painter.core.manual_keypoints import Key

MIN_ZOOM = 1 / 64
MAX_ZOOM = 64.0
ZOOM_STEP = 2 ** (1 / 4)  # one wheel notch
BACKGROUND = QColor(48, 48, 48)
FREE_SIZES = 2
"""How far beside the image ``fit_rect`` goes, in image sizes; the rest of the rect is cut."""
FIT_GAP = 2  # px on screen around the image fitted whole

# Blender's keypoint overlay (draw_keypoint_overlay in the models' controls_ui.py); only the
# sphere fill is 10 % instead of 16 %, and only hidden dots keep the overlay's orange.
DOT_HIDDEN = QColor.fromRgbF(1.0, 0.63, 0.12, 1.0)
DOT_VISIBLE = QColor.fromRgbF(0.16, 0.86, 0.27, 1.0)
DOT_UNKNOWN = QColor.fromRgbF(0.70, 0.70, 0.70, 1.0)
DOT_OUTSIDE = QColor.fromRgbF(0.95, 0.13, 0.13, 1.0)
DOT_CHANGED = QColor(160, 0, 255)
"""A point changed by hand has it by turns with its own color."""
DOT_CUSTOM = QColor(0, 70, 255)
"""The points the user added, and the rims of such spheres, have it by turns with their color."""
DOT_BLINK_MS = 500
DOT_RIM = QColor.fromRgbF(0.075, 0.035, 0.012, 0.94)
DOT_INNER = 3.1  # px on screen
DOT_OUTER = 4.7
SPHERE_FILL = QColor.fromRgbF(0.08, 0.92, 0.98, 0.10)
SPHERE_RIM = QColor.fromRgbF(0.08, 0.86, 0.96, 0.90)
SPHERE_RIM_WIDTH = 1.6  # px on screen
BOX_COMPLETE = DOT_VISIBLE
BOX_PARTIAL = QColor.fromRgbF(1.0, 0.92, 0.0, 1.0)
BOX_WIDTH = 2.0  # px on screen, with a dark edge of 1 px on both sides
POLYGON_WIDTH = 2.0  # px on screen
NAME_REACH = 8.0
"""How far from the mouse (px on screen) the tooltip and a click look for keypoints."""
SAME_PLACE = 0.5
"""Points closer than this on screen lie on each other: a click takes the first of them."""
DRAG_START = 3.0
"""How far the mouse goes (px on screen) before a click becomes a drag."""
SELECTED = QColor(255, 255, 255)
SELECTED_RADIUS = 7.0  # px on screen
SELECTED_WIDTH = 1.6
NAME_ROWS = 20
"""More names than this go into further columns of the tooltip."""


class Polygon(NamedTuple):
    """A polygon or tic tac of one aircraft to draw, with the colors of its lines and its area."""

    area: Area
    line: QColor
    fill: QColor

    @property
    def distance(self) -> float:
        return self.area.distance


def dot_color(dot: Dot) -> QColor:
    if dot.outside:
        return DOT_OUTSIDE
    if dot.hidden is None:
        return DOT_UNKNOWN
    return DOT_HIDDEN if dot.hidden else DOT_VISIBLE


def label_text(label: Label) -> str:
    """The name, the type of the aircraft and, as the color of a dot tells it, the state."""
    text = f"{label.name} ({label.aircraft})" if label.aircraft else label.name
    if label.outside:
        return f"{text} [off-screen]"
    if label.hidden is None:
        return text
    return f"{text} [occluded]" if label.hidden else f"{text} [visible]"


def names_html(names: Sequence[str]) -> str:
    """The names below each other, in columns of ``NAME_ROWS``."""
    columns = [names[i : i + NAME_ROWS] for i in range(0, len(names), NAME_ROWS)]
    cells = [
        f"<td style='white-space: nowrap; padding-left: {0 if i == 0 else 14}px'>"
        + "<br>".join(html.escape(name) for name in column)
        + "</td>"
        for i, column in enumerate(columns)
    ]
    return f"<table cellspacing='0' cellpadding='0'><tr>{''.join(cells)}</tr></table>"


def _edges(rect: QRectF) -> list:
    """The four sides of a rect for ``clipping.py``."""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    return [
        lambda p: p[0] - left,
        lambda p: right - p[0],
        lambda p: p[1] - top,
        lambda p: bottom - p[1],
    ]


def clamp_zoom(zoom: float) -> float:
    return min(max(zoom, MIN_ZOOM), MAX_ZOOM)


def format_zoom(zoom: float) -> str:
    percent = zoom * 100
    return f"{percent:.1f} %" if percent < 10 else f"{percent:.0f} %"


class _Drag(NamedTuple):
    """The left button is down while the dots can be edited."""

    start: QPointF
    """In image pixels, so that zooming meanwhile does not matter."""
    dots: list[Dot]
    """The dots to move, as they were; none while a rectangle is drawn."""
    adds: bool
    """Ctrl was down: the rectangle adds to the selection."""


class ImageView(QGraphicsView):
    zoom_changed = Signal(float)
    dots_moved = Signal(object, bool)
    """The dragged dots at their new places, and whether the button is up again."""
    menu_requested = Signal(object, QPoint)
    """The keys of the dots the menu is for, and the place on the screen."""
    hover_changed = Signal(object)  # QPoint in image pixels, or None outside the image

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self._item = QGraphicsPixmapItem()
        self._scene.addItem(self._item)
        self.setScene(self._scene)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(BACKGROUND)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)  # see _place
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

        self._placed: tuple[tuple[int, int], QPointF] | None = None
        """The scroll position ``_place`` set last, and the exact centre it stands for."""
        self._pan_from: QPoint | None = None
        self._hover: QPoint | None = None
        self._last_pos: QPoint | None = None
        self._fitted: tuple[QRectF, float] | None = None
        """The rect and margin of ``fit_rect``, until the zoom or position changes otherwise."""
        self._dots: list[Dot] = []
        self._blink_timer = QTimer(self)
        """Runs while something blinks."""
        self._blink_timer.setInterval(DOT_BLINK_MS)
        self._blink_timer.timeout.connect(self._on_blink)
        self._blink_on = False
        """The half with ``DOT_CHANGED`` and ``DOT_CUSTOM``."""
        self._custom_blinking = True
        self._shapes: list[Polygon | Sphere] = []
        self._boxes: list[Box] = []
        self._labels: list[Label] = []
        self._names: list[str] = []
        """The keypoints near the mouse, as the tooltip lists them."""
        self._editable = False
        self._selected: frozenset[Key] = frozenset()
        self._drag: _Drag | None = None
        self._dragging = False
        """The mouse went far enough for more than a click."""
        self._menu_for: frozenset[Key] = frozenset()
        """The right button went down on one of these."""

        self._message = QLabel(self.viewport())
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setStyleSheet("color: #c8c8c8; font-size: 14px;")
        self._message.hide()
        self._apply_smoothing()

    # --- content -----------------------------------------------------------------------

    def has_image(self) -> bool:
        return not self._item.pixmap().isNull()

    def set_image(self, image: QImage | None) -> None:
        """Show an image; the zoom and scroll position are kept."""
        centre = self._centre()
        if image is None or image.isNull():
            self._item.setPixmap(QPixmap())
        else:
            self._item.setPixmap(QPixmap.fromImage(image))
        self._place(self.zoom(), centre)
        self._update_hover()

    def set_message(self, text: str) -> None:
        self._message.setText(text)
        self._message.setVisible(bool(text))
        self._place_message()

    def message(self) -> str:
        return self._message.text() if self._message.isVisible() else ""

    # --- keypoints ---------------------------------------------------------------------

    def set_keypoints(
        self,
        dots: Sequence[Dot],
        shapes: Sequence[Polygon | Sphere],
        boxes: Sequence[Box] = (),
        labels: Sequence[Label] = (),
    ) -> None:
        """What is drawn above the image, and the names for the tooltip, in image pixels.

        A later one of the ``shapes`` covers those before it.
        """
        self._dots = list(dots)
        self._boxes = list(boxes)
        self._shapes = list(shapes)
        self._labels = list(labels)
        self._selected &= {dot.key for dot in self._dots}
        self._update_names()
        self._update_blinking()
        self.viewport().update()

    def set_custom_blinking(self, on: bool) -> None:
        """Whether the points and spheres the user added blink, or keep their color."""
        self._custom_blinking = on
        self._update_blinking()
        self.viewport().update()

    def _blinks_blue(self, is_custom: bool) -> bool:
        return is_custom and self._custom_blinking

    def _dot_color(self, dot: Dot) -> QColor:
        if self._blink_on and dot.changed:
            return DOT_CHANGED
        return DOT_CUSTOM if self._blink_on and self._blinks_blue(dot.is_custom) else dot_color(dot)

    def _update_blinking(self) -> None:
        """Go on in the same rhythm (a drag sets new dots all the time), or start with the color."""
        has_custom_sphere = any(sphere.is_custom for sphere in self.spheres())
        if not self._blinks_blue(has_custom_sphere) and not any(
            dot.changed or self._blinks_blue(dot.is_custom) for dot in self._dots
        ):
            self._blink_timer.stop()
            self._blink_on = False
        elif not self._blink_timer.isActive():
            self._blink_timer.start()

    def _on_blink(self) -> None:
        self._blink_on = not self._blink_on
        self.viewport().update()

    def dots(self) -> list[Dot]:
        return list(self._dots)

    def shapes(self) -> list[Polygon | Sphere]:
        return list(self._shapes)

    def spheres(self) -> list[Sphere]:
        return [shape for shape in self._shapes if isinstance(shape, Sphere)]

    def boxes(self) -> list[Box]:
        return list(self._boxes)

    def polygons(self) -> list[Polygon]:
        return [shape for shape in self._shapes if isinstance(shape, Polygon)]

    def names_at_mouse(self) -> list[str]:
        return list(self._names)

    # --- editing -----------------------------------------------------------------------

    def is_editable(self) -> bool:
        return self._editable

    def set_editable(self, on: bool) -> None:
        """Whether the mouse changes the dots. Off, it stops a drag; the selection stays."""
        self._editable = on
        if not on:
            self._drag = None
            self._dragging = False
            self._menu_for = frozenset()
            self.viewport().update()

    def selected(self) -> frozenset[Key]:
        return self._selected

    def select(self, keys: frozenset[Key]) -> None:
        self._selected = keys & {dot.key for dot in self._dots if dot.key is not None}
        self.viewport().update()

    def _dot_at(self, pos: QPointF) -> Dot | None:
        """The nearest dot to edit within reach; of several in one place the first one."""
        to_screen = self.viewportTransform()
        found = []
        for dot in self._dots:
            if dot.key is not None:
                place = to_screen.map(QPointF(dot.x, dot.y))
                distance = math.hypot(place.x() - pos.x(), place.y() - pos.y())
                if distance <= NAME_REACH:
                    found.append((distance, place, dot))
        if not found:
            return None
        nearest = min(found, key=lambda item: item[0])[1]
        same = [
            dot
            for _distance, place, dot in found
            if math.hypot(place.x() - nearest.x(), place.y() - nearest.y()) <= SAME_PLACE
        ]
        return min(same, key=lambda dot: dot.number)

    def _to_image(self, pos: QPointF) -> QPointF:
        """Exact, unlike ``mapToScene``, which takes whole pixels."""
        return self.viewportTransform().inverted()[0].map(pos)

    def _press_to_edit(self, pos: QPointF, ctrl: bool) -> None:
        dot = self._dot_at(pos)
        self._dragging = False
        if dot is not None and ctrl:
            self.select(self._selected ^ {dot.key})
            return
        if dot is not None and dot.key not in self._selected:
            self.select(frozenset({dot.key}))
        dots = [d for d in self._dots if d.key in self._selected] if dot is not None else []
        self._drag = _Drag(self._to_image(pos), dots, ctrl)

    def _drag_to(self, pos: QPointF, finished: bool) -> None:
        drag = self._drag
        assert drag is not None
        if not self._dragging:
            way = pos - self.viewportTransform().map(drag.start)
            self._dragging = math.hypot(way.x(), way.y()) >= DRAG_START
        if finished:
            self._drag = None
        if drag.dots:
            if self._dragging:
                offset = self._to_image(pos) - drag.start
                moved = [replace(d, x=d.x + offset.x(), y=d.y + offset.y()) for d in drag.dots]
                self.dots_moved.emit(moved, finished)
        elif finished:
            area = QRectF(drag.start, self._to_image(pos)).normalized()
            inside = {
                dot.key
                for dot in self._dots
                if self._dragging
                and dot.key is not None
                and area.left() <= dot.x <= area.right()
                and area.top() <= dot.y <= area.bottom()
            }
            self.select(frozenset(inside) | (self._selected if drag.adds else frozenset()))
        self.viewport().update()

    def _update_names(self) -> None:
        """Show, change or hide the tooltip with the keypoints near the mouse."""
        names: list[str] = []
        moving = self._dragging and self._drag is not None  # it would cover the place aimed at
        if self._last_pos is not None and self._labels and not moving:
            to_screen, pos = self.viewportTransform(), QPointF(self._last_pos)
            for label in self._labels:
                offset = to_screen.map(QPointF(label.x, label.y)) - pos
                if math.hypot(offset.x(), offset.y()) <= NAME_REACH:
                    names.append(label_text(label))
            names = list(dict.fromkeys(names))  # two aircraft of one type
        if names:
            where = self.viewport().mapToGlobal(self._last_pos)
            QToolTip.showText(where, names_html(names), self.viewport())
        elif self._names:
            QToolTip.hideText()
        self._names = names

    def _draw_polygon(
        self, painter: QPainter, polygon: Polygon, to_screen: QTransform, edges: list
    ) -> None:
        """In screen pixels. A point close to the camera plane lands far away: cut that off."""
        area, line_color, fill_color = polygon
        corners = [to_screen.map(x, y) for x, y in area.corners]
        lines = [[to_screen.map(x, y) for x, y in line] for line in area.lines]
        for side in edges:
            corners = clip_polygon(corners, side)
            lines = [piece for line in lines for piece in clip_line(line, side)]
        painter.setWorldTransform(QTransform())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_color)
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in corners]), Qt.FillRule.WindingFill)
        # One path, so that a transparent line is not darker where its parts meet.
        path = QPainterPath()
        for line in lines:
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in line]))
            if line[0] == line[-1]:
                path.closeSubpath()
        pen = QPen(line_color, POLYGON_WIDTH)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.strokePath(path, pen)

    def _draw_sphere(self, painter: QPainter, sphere: Sphere, to_screen: QTransform) -> None:
        """In image coordinates: the outline grows with the zoom; the rim stays 1.6 px."""
        painter.setWorldTransform(to_screen)
        is_blue = self._blink_on and self._blinks_blue(sphere.is_custom)
        pen = QPen(DOT_CUSTOM if is_blue else SPHERE_RIM, SPHERE_RIM_WIDTH)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QBrush(SPHERE_FILL))
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in sphere.outline]))

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:  # noqa: N802
        super().drawForeground(painter, rect)
        self._draw_overlay(painter)
        if self._drag is not None and self._dragging and not self._drag.dots:
            self._draw_selection_rect(painter, self._drag.start)

    def _draw_selection_rect(self, painter: QPainter, start: QPointF) -> None:
        if self._last_pos is None:
            return
        painter.save()
        corner = painter.worldTransform().map(start)
        painter.setWorldTransform(QTransform())
        painter.setBrush(QColor(255, 255, 255, 30))
        painter.setPen(QPen(SELECTED, 1, Qt.PenStyle.DashLine))
        painter.drawRect(QRectF(corner, QPointF(self._last_pos)).normalized())
        painter.restore()

    def _draw_overlay(self, painter: QPainter) -> None:
        if not self._dots and not self._shapes and not self._boxes:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        to_screen = painter.worldTransform()
        # A point close to the camera plane lands far away: cut shapes and boxes off the screen.
        limits = QRectF(self.viewport().rect()).adjusted(-10, -10, 10, 10)
        edges = _edges(limits)
        for shape in self._shapes:
            if isinstance(shape, Sphere):
                self._draw_sphere(painter, shape, to_screen)
            else:
                self._draw_polygon(painter, shape, to_screen, edges)
        # Screen pixels: the lines of the boxes and the dots keep their size at every zoom.
        painter.setWorldTransform(QTransform())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for box in self._boxes:
            corners = QRectF(QPointF(box.left, box.top), QPointF(box.right, box.bottom))
            outline = to_screen.mapRect(corners)
            if not outline.intersects(limits):
                continue
            outline = outline.intersected(limits)
            for color, width in (
                (DOT_RIM, BOX_WIDTH + 2),
                (BOX_COMPLETE if box.complete else BOX_PARTIAL, BOX_WIDTH),
            ):
                pen = QPen(color, width)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                painter.setPen(pen)
                painter.drawRect(outline)
        painter.setPen(Qt.PenStyle.NoPen)
        # Hidden dots first, so that they never cover a visible one.
        for dot in sorted(self._dots, key=lambda dot: dot.hidden is not True):
            centre = to_screen.map(QPointF(dot.x, dot.y))
            painter.setBrush(DOT_RIM)
            painter.drawEllipse(centre, DOT_OUTER, DOT_OUTER)
            painter.setBrush(self._dot_color(dot))
            painter.drawEllipse(centre, DOT_INNER, DOT_INNER)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for dot in self._dots:
            if dot.key in self._selected:
                centre = to_screen.map(QPointF(dot.x, dot.y))
                for color, width in ((DOT_RIM, SELECTED_WIDTH + 2), (SELECTED, SELECTED_WIDTH)):
                    painter.setPen(QPen(color, width))
                    painter.drawEllipse(centre, SELECTED_RADIUS, SELECTED_RADIUS)
        painter.restore()

    # --- zoom --------------------------------------------------------------------------

    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, zoom: float, anchor: QPoint | None = None) -> None:
        """Zoom around a viewport position: ``anchor``, else the mouse, else the centre."""
        zoom = clamp_zoom(zoom)
        if math.isclose(zoom, self.zoom(), rel_tol=1e-9):
            return
        self._fitted = None
        if anchor is None:
            anchor = self._last_pos
        centre = self._centre()
        if anchor is not None:
            offset = QPointF(anchor) - self._half_size()
            centre += offset / self.zoom() - offset / zoom
        self._place(zoom, centre)
        self._after_zoom()

    def zoom_by_steps(self, steps: float, anchor: QPoint | None = None) -> None:
        self.set_zoom(self.zoom() * ZOOM_STEP**steps, anchor)

    def fit(self) -> None:
        """Fit the whole image into the window (within the zoom range)."""
        if not self.has_image():
            return
        self._fitted = None
        self._show_rect(self._image_rect(), FIT_GAP, FIT_GAP)

    def fit_rect(self, rect: QRectF, margin: float) -> None:
        """Show ``rect`` (image pixels) in the middle, as large as it goes.

        At least ``margin`` of the width and height stays free on each side. What lies more
        than ``FREE_SIZES`` image sizes beside the image is cut off.
        """
        if not self.has_image():
            return
        image = self._image_rect()
        width, height = FREE_SIZES * image.width(), FREE_SIZES * image.height()
        limits = image.adjusted(-width, -height, width, height)
        rect = QRectF(
            QPointF(max(rect.left(), limits.left()), max(rect.top(), limits.top())),
            QPointF(min(rect.right(), limits.right()), min(rect.bottom(), limits.bottom())),
        )
        size = self.viewport().size()
        self._show_rect(rect, margin * size.width(), margin * size.height())
        self._fitted = (rect, margin)

    def _show_rect(self, rect: QRectF, gap_x: float, gap_y: float) -> None:
        """``rect`` in the middle, with at least this many pixels on screen around it."""
        size = self.viewport().size()
        zoom = min(
            max(size.width() - 2 * gap_x, 1) / max(rect.width(), 1e-9),
            max(size.height() - 2 * gap_y, 1) / max(rect.height(), 1e-9),
        )
        self._place(clamp_zoom(zoom), rect.center())
        self._after_zoom()

    def _image_rect(self) -> QRectF:
        return QRectF(self._item.pixmap().rect())

    def _centre(self) -> QPointF:
        """The image position in the middle of the view.

        The view scrolls by whole pixels. Until it is moved otherwise, this is the position
        ``_place`` was asked for: rounding errors would grow with every step of a zoom.
        """
        if self._placed is not None and self._placed[0] == self._scroll():
            return QPointF(self._placed[1])
        return self.mapToScene(QPoint(0, 0)) + self._half_size() / self.zoom()

    def _half_size(self) -> QPointF:
        size = self.viewport().size()
        return QPointF(size.width() / 2, size.height() / 2)

    def _scroll(self) -> tuple[int, int]:
        return self.horizontalScrollBar().value(), self.verticalScrollBar().value()

    def _place(self, zoom: float, centre: QPointF) -> None:
        """Set the zoom and put ``centre`` (image pixels) in the middle of the view.

        The area to scroll in goes around the image as far as ``fit_rect`` can get and one
        more screen, so it depends on the zoom.
        """
        if zoom != self.zoom():
            self.setTransform(QTransform.fromScale(zoom, zoom))
        image, size = self._image_rect(), self.viewport().size()
        width = FREE_SIZES * image.width() + size.width() / zoom
        height = FREE_SIZES * image.height() + size.height() / zoom
        self.setSceneRect(image.adjusted(-width, -height, width, height))
        corner = centre * zoom - self._half_size()
        self.horizontalScrollBar().setValue(round(corner.x()))
        self.verticalScrollBar().setValue(round(corner.y()))
        self._placed = (self._scroll(), QPointF(centre))

    def actual_size(self) -> None:
        self.set_zoom(1.0)

    def _after_zoom(self) -> None:
        self._apply_smoothing()
        self._update_hover()
        self.zoom_changed.emit(self.zoom())

    def _apply_smoothing(self) -> None:
        # Zoomed in: sharp pixels to inspect them. Zoomed out: smooth downscaling.
        smooth = self.zoom() < 1.0
        self._item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
            if smooth
            else Qt.TransformationMode.FastTransformation
        )
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)

    # --- events ------------------------------------------------------------------------

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return
        self.zoom_by_steps(delta / 120, event.position().toPoint())
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        button = event.button()
        if self._editable and button == Qt.MouseButton.LeftButton:
            if self._drag is not None:  # its release got lost
                self._drag_to(QPointF(self._last_pos or event.position()), finished=True)
            ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self._press_to_edit(event.position(), ctrl)
            event.accept()
            return
        if self._editable and button == Qt.MouseButton.RightButton:
            dot = self._dot_at(event.position()) if self._drag is None else None
            if dot is not None:
                if dot.key not in self._selected:
                    self.select(frozenset({dot.key}))
                self._menu_for = self._selected
            event.accept()
            return
        if button in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._pan_from = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._editable:  # two quick drags: the second press comes as a double click
            self.mousePressEvent(event)
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if self._pan_from is not None:
            delta = pos - self._pan_from
            self._pan_from = pos
            self._fitted = None
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
        self._last_pos = pos
        if self._drag is not None:
            released = not event.buttons() & Qt.MouseButton.LeftButton  # beside the window
            self._drag_to(event.position(), finished=released)
        self._update_hover()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        button = event.button()
        if self._drag is not None and button == Qt.MouseButton.LeftButton:
            self._drag_to(event.position(), finished=True)
            self._update_hover()
            event.accept()
            return
        if self._menu_for and button == Qt.MouseButton.RightButton:
            keys, self._menu_for = self._menu_for, frozenset()
            event.accept()
            # On release: a menu opened by the press would take this release for a choice.
            self.menu_requested.emit(keys, event.globalPosition().toPoint())
            return
        if self._pan_from is not None and button in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.MiddleButton,
        ):
            self._pan_from = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def viewportEvent(self, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Leave:  # off the image area (also onto a scrollbar)
            self._last_pos = None
            self._update_hover()
        return super().viewportEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._fitted is not None:
            self.fit_rect(*self._fitted)
        else:
            self._place(self.zoom(), self._centre())
        self._place_message()

    def _place_message(self) -> None:
        self._message.setGeometry(self.viewport().rect())

    # --- hover -------------------------------------------------------------------------

    def image_point_at(self, view_pos: QPoint) -> QPoint | None:
        """The image pixel under a viewport position, or ``None`` outside the image."""
        if not self.has_image():
            return None
        scene: QPointF = self.mapToScene(view_pos)
        x, y = math.floor(scene.x()), math.floor(scene.y())
        size = self._item.pixmap().size()
        if 0 <= x < size.width() and 0 <= y < size.height():
            return QPoint(x, y)
        return None

    def hover_point(self) -> QPoint | None:
        return self._hover

    def _update_hover(self) -> None:
        # Emitted also when the point did not move: the frame or the image under it may
        # have changed, so the colour shown for it must be read again.
        point = self.image_point_at(self._last_pos) if self._last_pos is not None else None
        self._hover = point
        self._update_names()
        self.hover_changed.emit(point)
