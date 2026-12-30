"""The low-poly 3D model of an aircraft with the custom keypoints on it.

Dragging with the left button turns it, with the middle one moves it, and the wheel zooms
(``core/orbit.py``). A click on the cube in the corner looks from there (``core/view_cube.py``).
While ``set_placing`` is on, a click that is not a drag tells with ``placed`` where on the surface
it was (``core/surface.py``). A yellow line at the top asks for that click for a while, and again
after one beside the aircraft.

OpenGL draws the surface, as painting up to 60 000 triangles without it takes a fifth of a second.
The points and spheres are painted over it in the colors of the image view: a point behind the
surface is orange. Where OpenGL does not start (``can_draw``) the view only says so.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QMatrix4x4,
    QMouseEvent,
    QOffscreenSurface,
    QOpenGLContext,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QSurfaceFormat,
    QTransform,
    QVector3D,
    QWheelEvent,
)
from PySide6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ai_mod_painter.core.keypoints import Keypoint
from ai_mod_painter.core.orbit import Orbit, View
from ai_mod_painter.core.surface import Place, Surface
from ai_mod_painter.core.view_cube import (
    SIZE,
    TURN_MS,
    Direction,
    Pixel,
    eased,
    seen_sides,
    view_from,
)
from ai_mod_painter.ui.image_view import (
    BACKGROUND,
    BOX_PARTIAL,
    DOT_HIDDEN,
    DOT_INNER,
    DOT_OUTER,
    DOT_RIM,
    DOT_UNKNOWN,
    DOT_VISIBLE,
    DRAG_START,
    SELECTED,
    SELECTED_RADIUS,
    SELECTED_WIDTH,
    SPHERE_FILL,
    SPHERE_RIM,
    SPHERE_RIM_WIDTH,
)

NO_OPENGL = "The 3D model cannot be drawn: OpenGL 3.3 does not start on this computer."
PROMPT = "Please click on the plane"
PROMPT_MS = 5000
PROMPT_SIZE = 24  # px, the letters
PROMPT_TOP = 16
MODEL_COLOR = QColor(184, 194, 209)
CUBE_MARGIN = 8
CUBE, CUBE_UNDER = QColor(214, 220, 228), QColor(77, 171, 247)
CUBE_EDGE, CUBE_TEXT = QColor(84, 94, 108), QColor(30, 36, 44)
CUBE_LETTERS = 0.36
"""Their height, when the side of the cube goes from -1 to 1."""
_FLOAT, _TRIANGLES, _DEPTH_TEST, _COLOR_AND_DEPTH = 0x1406, 0x0004, 0x0B71, 0x4100
_STRIDE = 24
"""Bytes of a corner: its place and the normal of its triangle, three floats each."""

_VERTEX = """#version 330 core
in vec3 place; in vec3 normal; uniform mat4 matrix; out vec3 towards;
void main() { gl_Position = matrix * vec4(place, 1.0); towards = normal; }"""
_FRAGMENT = """#version 330 core
in vec3 towards; uniform vec3 forward; uniform vec3 color; out vec4 pixel;
void main() { pixel = vec4(color * (0.25 + 0.75 * abs(dot(towards, forward))), 1.0); }"""

Hides = Callable[[Sequence[float], Sequence[float]], bool | None]
"""Whether the surface hides a place from the eye, ``None`` when that is not known."""


def _format() -> QSurfaceFormat:
    wanted = QSurfaceFormat()
    wanted.setVersion(3, 3)
    wanted.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    wanted.setDepthBufferSize(24)
    wanted.setSamples(4)
    return wanted


@lru_cache(maxsize=1)
def opengl_works() -> bool:
    context = QOpenGLContext()
    context.setFormat(_format())
    if not context.create() or context.format().version() < (3, 3):
        return False
    surface = QOffscreenSurface()
    surface.setFormat(context.format())
    surface.create()
    works = context.makeCurrent(surface)
    context.doneCurrent()
    return works


class _Canvas(QOpenGLWidget):
    """Draws what its ``ModelView`` holds; the mouse goes to the view."""

    def __init__(self, view: ModelView) -> None:
        super().__init__(view)
        self.setFormat(_format())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._view = view
        self._program: QOpenGLShaderProgram | None = None
        self._buffer = QOpenGLBuffer()
        self._array = QOpenGLVertexArrayObject()
        self._loaded: Surface | None = None
        self._corners = 0

    def initializeGL(self) -> None:  # noqa: N802
        self._program = QOpenGLShaderProgram(self)
        kinds = QOpenGLShader.ShaderTypeBit
        self._program.addShaderFromSourceCode(kinds.Vertex, _VERTEX)
        self._program.addShaderFromSourceCode(kinds.Fragment, _FRAGMENT)
        self._program.link()
        self._array.create()
        self._buffer.create()
        self._loaded = None

    def release(self) -> None:
        """Free what the graphics card holds, before the widget goes away."""
        if self._program is not None:
            self.makeCurrent()
            self._buffer.destroy()
            self._array.destroy()
            self.doneCurrent()

    def _load(self, surface: Surface) -> None:
        normals = np.repeat(surface.normals()[:, None], 3, axis=1)
        data = np.concatenate([surface.corners, normals], axis=2).astype(np.float32).tobytes()
        self._corners = len(data) // _STRIDE
        self._buffer.bind()
        self._buffer.allocate(data, len(data))
        for name, offset in (("place", 0), ("normal", _STRIDE // 2)):
            where = self._program.attributeLocation(name)
            self._program.enableAttributeArray(where)
            self._program.setAttributeBuffer(where, _FLOAT, offset, 3, _STRIDE)
        self._buffer.release()
        self._loaded = surface

    def paintGL(self) -> None:  # noqa: N802
        gl = self.context().functions()
        gl.glClearColor(BACKGROUND.redF(), BACKGROUND.greenF(), BACKGROUND.blueF(), 1.0)
        gl.glClear(_COLOR_AND_DEPTH)
        surface, orbit = self._view.surface, self._view.orbit
        if surface is None or orbit is None:
            return
        self._program.bind()
        self._array.bind()
        if self._loaded is not surface:
            self._load(surface)
        matrix = orbit.matrix((self.width(), self.height()))
        self._program.setUniformValue("matrix", QMatrix4x4(*matrix.flatten().tolist()))
        self._program.setUniformValue("forward", QVector3D(*orbit.forward.tolist()))
        red, green, blue, _alpha = MODEL_COLOR.getRgbF()
        self._program.setUniformValue("color", QVector3D(red, green, blue))
        gl.glEnable(_DEPTH_TEST)
        gl.glDrawArrays(_TRIANGLES, 0, self._corners)
        gl.glDisable(_DEPTH_TEST)
        self._array.release()
        self._program.release()
        painter = QPainter(self)
        self._view.paint_points(painter)
        self._view.paint_prompt(painter)
        self._view.paint_cube(painter)
        painter.end()


class ModelView(QWidget):
    placed = Signal(object)
    """The ``Anchor`` on the surface that was clicked."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.surface: Surface | None = None
        self.orbit: Orbit | None = None
        self._hides: Hides | None = None
        """``None`` while that is not known yet: the points keep the color they had."""
        self._colors: dict[str, QColor] = {}
        self._points: Sequence[Keypoint] = ()
        self._chosen: str | None = None
        self._placing = False
        self._prompt_timer = QTimer(self)
        """Runs while the prompt is shown."""
        self._prompt_timer.setSingleShot(True)
        self._prompt_timer.setInterval(PROMPT_MS)
        self._prompt_timer.timeout.connect(self._redraw)
        self._pressed: QPointF | None = None
        """Where the left button went down, until that becomes a drag."""
        self._last: QPointF | None = None
        self._mouse: QPointF | None = None
        self._pressed_cell: Direction | None = None
        """The cell of the cube where the left button went down."""
        self._turn: tuple[View, View] = ((0, 0), (0, 0))
        self._turning = QVariantAnimation(self)
        self._turning.setDuration(TURN_MS)
        self._turning.setStartValue(0.0)
        self._turning.setEndValue(1.0)
        self._turning.valueChanged.connect(self._on_turning)
        self.setMouseTracking(True)
        self._canvas = _Canvas(self) if opengl_works() else None
        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if self._canvas is not None:
            layout.addWidget(self._canvas, 1)
        layout.addWidget(self.message, 1)
        self.set_model(None, "")

    def can_draw(self) -> bool:
        return self._canvas is not None

    def release(self) -> None:
        if self._canvas is not None:
            self._canvas.release()

    def set_model(self, surface: Surface | None, message: str, hides: Hides | None = None) -> None:
        """Show a surface as a whole, or without one the message."""
        self.surface = surface
        self.orbit = Orbit(surface.low, surface.high) if surface is not None else None
        self._hides = hides
        self._colors = {}
        self._turning.stop()
        self._pressed = self._last = self._pressed_cell = None
        if self._canvas is not None:
            self._canvas.setVisible(surface is not None)
            self.message.setVisible(surface is None)
        self.message.setText(message if self.can_draw() or surface is None else NO_OPENGL)
        self._redraw()

    def set_bent(self, surface: Surface) -> None:
        """Show the same model at another bend, from where it is seen now.

        What the surface hides is not known until ``set_hides`` tells.
        """
        self.surface, self._hides = surface, None
        self._redraw()

    def set_hides(self, hides: Hides) -> None:
        self._hides = hides
        self._redraw()

    def set_points(self, points: Sequence[Keypoint], chosen: str | None) -> None:
        self._points, self._chosen = points, chosen
        self._redraw()

    def is_placing(self) -> bool:
        return self._placing

    def set_placing(self, on: bool) -> None:
        self._placing = on
        self.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        if on:
            self._prompt_timer.start()
        else:
            self._prompt_timer.stop()
        self._redraw()

    def is_prompting(self) -> bool:
        return self._prompt_timer.isActive()

    def _redraw(self) -> None:
        if self._canvas is not None:
            self._canvas.update()

    def _size(self) -> tuple[int, int]:
        return max(self.width(), 1), max(self.height(), 1)

    # --- mouse -------------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._pressed_cell = None
        cell = self._cell_at(event.position())
        if cell is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._pressed_cell = cell
            return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._turning.stop()
            self._last = event.position()
            is_left = event.button() == Qt.MouseButton.LeftButton
            self._pressed = event.position() if is_left else None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        before, self._mouse = self._mouse, event.position()
        if self._last is None and (self._is_by_cube(before) or self._is_by_cube(self._mouse)):
            self._redraw()  # what is under the mouse
        if self.orbit is None or self._last is None:
            return
        if self._pressed is not None:
            if (event.position() - self._pressed).manhattanLength() <= DRAG_START:
                return
            self._pressed = None  # a drag, not a click
        moved = event.position() - self._last
        self._last = event.position()
        if event.buttons() & Qt.MouseButton.MiddleButton:
            self.orbit.move(moved.x(), moved.y(), self._size())
        elif event.buttons() & Qt.MouseButton.LeftButton:
            self.orbit.turn(moved.x(), moved.y())
        self._redraw()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        cell, self._pressed_cell = self._pressed_cell, None
        if cell is not None:
            if (
                event.button() == Qt.MouseButton.LeftButton
                and self._cell_at(event.position()) == cell
            ):
                self._look_from(cell)
            return
        clicked, self._pressed = self._pressed, None
        self._last = None
        if clicked is None or not self._placing or self.surface is None:
            return
        anchor = self.surface.hit(*self.orbit.ray(clicked.x(), clicked.y(), self._size()))
        if anchor is not None:
            self.placed.emit(anchor)
        else:
            self._prompt_timer.start()
            self._redraw()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if self.orbit is not None:
            self.orbit.zoom(event.angleDelta().y() / 120)
            self._redraw()

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._mouse = None
        self._redraw()
        super().leaveEvent(event)

    # --- cube --------------------------------------------------------------------------

    def _cube_corner(self) -> QPointF:
        return QPointF(self.width() - CUBE_MARGIN - SIZE, CUBE_MARGIN)

    def _is_by_cube(self, position: QPointF | None) -> bool:
        if position is None:
            return False
        place = position - self._cube_corner()
        return 0 <= place.x() <= SIZE and 0 <= place.y() <= SIZE

    def _cell_at(self, position: QPointF | None) -> Direction | None:
        """Where a click there would look from; ``None`` beside the cube."""
        if self.orbit is None or not self.can_draw() or not self._is_by_cube(position):
            return None
        place = position - self._cube_corner()
        for side in seen_sides(self.orbit):
            for cell in side.cells:
                if _polygon(cell.corners).containsPoint(place, Qt.FillRule.OddEvenFill):
                    return cell.direction
        return None

    def _look_from(self, direction: Direction) -> None:
        self._turning.stop()
        self._turn = (self.orbit.yaw, self.orbit.pitch), view_from(direction)
        self._turning.start()

    def _on_turning(self, share: float) -> None:
        if self.orbit is not None:
            self.orbit.look(*self._turn, eased(share))
            self._redraw()

    def paint_cube(self, painter: QPainter) -> None:
        is_dragging = self._last is not None
        under = None if is_dragging else self._cell_at(self._mouse)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.save()
        painter.translate(self._cube_corner())
        edge = QPen(CUBE_EDGE, 1.5)
        edge.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        for side in seen_sides(self.orbit):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(CUBE)
            painter.drawPolygon(_polygon(side.corners))
            painter.setBrush(CUBE_UNDER)
            for cell in side.cells:
                if cell.direction == under:
                    painter.drawPolygon(_polygon(cell.corners))
            painter.setPen(edge)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(_polygon(side.corners))
            painter.fillPath(_written(side.name, side.centre, side.right, side.up), CUBE_TEXT)
        painter.restore()

    # --- points ------------------------------------------------------------------------

    def _color(self, name: str, place: Place) -> QColor:
        if self._hides is not None:
            hidden = self._hides(self.orbit.eye, place)
            known = DOT_HIDDEN if hidden else DOT_VISIBLE
            self._colors[name] = DOT_UNKNOWN if hidden is None else known
        return self._colors.get(name, DOT_UNKNOWN)

    def paint_prompt(self, painter: QPainter) -> None:
        if not self.is_prompting():
            return
        font = self.font()
        font.setBold(True)
        font.setPixelSize(PROMPT_SIZE)
        text = QPainterPath()
        text.addText(0, 0, font, PROMPT)
        bounds = text.boundingRect()
        text.translate(self.width() / 2 - bounds.center().x(), PROMPT_TOP - bounds.top())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        edge = QPen(DOT_RIM, 5)
        edge.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.strokePath(text, edge)
        painter.fillPath(text, BOX_PARTIAL)

    def paint_points(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        size = self._size()
        for point in self._points:
            place, is_chosen = (point.x, point.y, point.z), point.name == self._chosen
            if point.r > 0:
                outline = self.orbit.outline(place, point.r, size)
                if outline is not None:
                    pen = QPen(SPHERE_RIM, SPHERE_RIM_WIDTH)
                    if is_chosen:
                        pen = QPen(SELECTED, SELECTED_WIDTH + 1)
                    painter.setPen(pen)
                    painter.setBrush(SPHERE_FILL)
                    painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in outline.tolist()]))
                continue
            pixels = self.orbit.on_screen(np.array([place]), size)
            if pixels is None:
                continue
            centre = QPointF(*pixels[0].tolist())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(DOT_RIM)
            painter.drawEllipse(centre, DOT_OUTER, DOT_OUTER)
            painter.setBrush(self._color(point.name, place))
            painter.drawEllipse(centre, DOT_INNER, DOT_INNER)
            if is_chosen:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for color, width in ((DOT_RIM, SELECTED_WIDTH + 2), (SELECTED, SELECTED_WIDTH)):
                    painter.setPen(QPen(color, width))
                    painter.drawEllipse(centre, SELECTED_RADIUS, SELECTED_RADIUS)


def _polygon(corners: Sequence[Pixel]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in corners])


def _written(text: str, centre: Pixel, right: Pixel, up: Pixel) -> QPainterPath:
    """A text on a side of the cube."""
    font = QFont()
    font.setBold(True)
    font.setPixelSize(100)
    path = QPainterPath()
    path.addText(0, 0, font, text)
    middle = path.boundingRect().center()
    scale = CUBE_LETTERS / 100
    onto = QTransform(right[0], right[1], -up[0], -up[1], *centre)
    return onto.map(path.translated(-middle) * QTransform.fromScale(scale, scale))
