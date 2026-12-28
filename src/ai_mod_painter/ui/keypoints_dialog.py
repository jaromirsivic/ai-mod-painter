"""Which keypoints Show Keypoints draws, and the polygons and tic tacs made of them.

On the left a checkbox per keypoint name, an icon that tells a point from a sphere, and a **+**
that adds it to the polygon or tic tac chosen on the right. A tic tac takes two spheres, so the
points are disabled while one is chosen; a click on the chosen row chooses none and enables them.
The aircraft above the names disables those it does not have: it is neither saved nor reported.
A polygon or tic tac can be given a name; the list numbers those without one.
There is no OK: every change is reported at once with ``unticked_changed`` or
``polygons_changed``, so the picture behind the dialog follows, also while a color is being
picked. The dialog does not block the main window: the names of the points can be read in the
picture meanwhile. It knows the names, spheres and aircraft only from its caller.

The row on top saves the ticks, polygons and tic tacs under a name (``saved_row.py``). Choosing a
name shows them at once, but asks first when that would lose something not saved under any name.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.keypoint_polygons import (
    Shape,
    TicTac,
    new_polygon,
    new_tic_tac,
)
from ai_mod_painter.core.keypoint_sets import KeypointSet
from ai_mod_painter.ui.saved_row import SavedRow

SWATCH = QSize(28, 16)
KIND_ICON = 16
ALL_AIRCRAFT = "All"


def swatch(fill: str, line: str | None = None) -> QIcon:
    """A color over a checkered ground, which shows how transparent it is, with an edge."""
    pixmap = QPixmap(SWATCH)
    pixmap.fill(QColor("white"))
    painter = QPainter(pixmap)
    for x in range(0, SWATCH.width(), 4):
        for y in range(x % 8, SWATCH.height(), 8):
            painter.fillRect(x, y, 4, 4, QColor(170, 170, 170))
    painter.fillRect(pixmap.rect(), QColor(fill))
    if line is not None:
        pen = QPen(QColor(line), 2)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.drawRect(QRectF(pixmap.rect()).adjusted(1, 1, -1, -1))
    painter.end()
    return QIcon(pixmap)


def kind_icon(is_sphere: bool) -> QPixmap:
    """A shaded ball for a sphere, a small dot for a point, in the colors of the picture."""
    scale = 4  # sharp on every screen
    pixmap = QPixmap(KIND_ICON * scale, KIND_ICON * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    centre = QPointF(KIND_ICON / 2, KIND_ICON / 2)
    if is_sphere:
        shade = QRadialGradient(centre, 7, QPointF(5.5, 5.5))
        shade.setColorAt(0, QColor(225, 252, 255))
        shade.setColorAt(0.5, QColor(40, 200, 225))
        shade.setColorAt(1, QColor(10, 95, 120))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shade)
        painter.drawEllipse(centre, 7, 7)
    else:
        painter.setPen(QPen(QColor(19, 9, 3), 1))
        painter.setBrush(QColor(41, 219, 69))
        painter.drawEllipse(centre, 2.5, 2.5)
    painter.end()
    return pixmap


class ShapeList(QListWidget):
    """A list where a click on the chosen row, or beside the rows, chooses none."""

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        before = self.currentRow()
        super().mousePressEvent(event)
        row = self.indexAt(event.position().toPoint()).row()
        if event.button() == Qt.MouseButton.LeftButton and row in (-1, before):
            self.setCurrentRow(-1)
            self.clearSelection()


class KeypointsDialog(QDialog):
    unticked_changed = Signal(object)  # frozenset[str]
    polygons_changed = Signal(object)  # tuple[Shape, ...]
    saved_changed = Signal(object)  # dict[str, KeypointSet]

    def __init__(
        self,
        names: Sequence[str],
        unticked: Collection[str],
        polygons: Sequence[Shape] = (),
        saved: Mapping[str, KeypointSet] | None = None,
        parent: QWidget | None = None,
        spheres: Collection[str] = (),
        aircraft: Mapping[str, Collection[str]] | None = None,
    ) -> None:
        """``spheres`` are those of the names; ``aircraft`` has the names of every aircraft."""
        super().__init__(parent)
        self.setWindowTitle("Keypoints")
        self.resize(620, 610)
        self._polygons = list(polygons)

        self.saved_row = SavedRow(
            "Keypoints",
            "keypoints",
            "Saved keypoints",
            "Choose saved keypoints",
            saved or {},
            self.chosen_set,
        )
        self.saved_row.chosen.connect(self._load)
        self.saved_row.saved_changed.connect(self.saved_changed)

        self.all_button = self._button(
            "All", "Tick every keypoint that can be ticked here", lambda: self._set_all(True)
        )
        self.none_button = self._button(
            "None", "Untick every keypoint that can be unticked here", lambda: self._set_all(False)
        )
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        self.close_button.setDefault(True)  # Enter closes

        buttons = QHBoxLayout()
        buttons.addWidget(self.all_button)
        buttons.addWidget(self.none_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        halves = QHBoxLayout()
        halves.addLayout(self._make_names(aircraft or {}), 1)
        halves.addLayout(self._make_polygons(), 1)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self.saved_row)
        layout.addLayout(halves, 1)
        layout.addLayout(buttons)

        self._fill_names(names, unticked, spheres, aircraft or {})
        self._show_polygons(0)
        self.saved_row.show_current()

    def set_names(
        self,
        names: Sequence[str],
        spheres: Collection[str],
        aircraft: Mapping[str, Collection[str]],
    ) -> None:
        """Other names of the same models; the ticks stay."""
        self._fill_names(names, self.unticked(), spheres, aircraft)
        self._enable_buttons()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Enter in the name only ends it; anywhere else it closes the dialog."""
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if is_enter and self.title_edit.hasFocus():
            self.polygon_list.setFocus()
            return
        super().keyPressEvent(event)

    def _button(self, text: str, tip: str, clicked) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: clicked())
        return button

    def _make_names(self, aircraft: Collection[str]) -> QVBoxLayout:
        self.aircraft_combo = QComboBox()
        self.aircraft_combo.setToolTip("Disables the keypoints this aircraft does not have")
        self.aircraft_combo.addItems([ALL_AIRCRAFT, *aircraft])
        self.aircraft_combo.setEnabled(bool(aircraft))
        self.aircraft_combo.currentIndexChanged.connect(lambda _index: self._enable_buttons())
        self._names_area = QScrollArea()
        self._names_area.setWidgetResizable(True)
        self._names_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        aircraft_row = QHBoxLayout()
        aircraft_row.addWidget(QLabel("Aircraft"))
        aircraft_row.addWidget(self.aircraft_combo, 1)
        layout = QVBoxLayout()
        layout.addLayout(aircraft_row)
        layout.addWidget(self._names_area, 1)
        return layout

    def _fill_names(
        self,
        names: Sequence[str],
        unticked: Collection[str],
        spheres: Collection[str],
        aircraft: Mapping[str, Collection[str]],
    ) -> None:
        self._spheres = frozenset(spheres)
        self._aircraft = {name: frozenset(has) for name, has in aircraft.items()}
        self._others = frozenset(unticked).difference(names)
        """Unticked names of other models: they have no box and keep their state."""
        self.rows: list[QWidget] = []
        self.boxes: list[QCheckBox] = []
        self.add_buttons: list[QPushButton] = []
        rows = QWidget()
        rows_layout = QVBoxLayout(rows)
        icons = {is_sphere: kind_icon(is_sphere) for is_sphere in (False, True)}
        for name in names:
            box = QCheckBox(name)
            box.setChecked(name not in unticked)
            box.toggled.connect(self._report)
            add = self._button(
                "+", "Add to the one chosen on the right", lambda name=name: self._add(name)
            )
            add.setFixedSize(26, 22)
            icon = QLabel()
            icon.setPixmap(icons[name in self._spheres])
            icon.setToolTip("Sphere" if name in self._spheres else "Point")
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(box, 1)
            row_layout.addWidget(icon)
            row_layout.addWidget(add)
            rows_layout.addWidget(row)
            self.rows.append(row)
            self.boxes.append(box)
            self.add_buttons.append(add)
        rows_layout.addStretch(1)
        self._names_area.setWidget(rows)  # the rows before are deleted

    def _make_polygons(self) -> QVBoxLayout:
        self.polygon_list = ShapeList()
        self.polygon_list.setIconSize(SWATCH)
        self.polygon_list.currentRowChanged.connect(lambda _row: self._show_points(0))
        self.new_button = QPushButton("New")
        self.new_button.setToolTip("Start another polygon or tic tac")
        self.new_button.setAutoDefault(False)
        menu = QMenu(self.new_button)
        self.new_polygon_action = menu.addAction("Polygon", lambda: self._new(new_polygon))
        self.new_tic_tac_action = menu.addAction("Tic tac", lambda: self._new(new_tic_tac))
        self.new_button.setMenu(menu)
        self.delete_button = self._button("Delete", "Delete the chosen one", self._delete)
        self.title_edit = QLineEdit()
        self.title_edit.setToolTip("Name of the chosen one; without it the list numbers it")
        self.title_edit.textEdited.connect(self._rename)

        self.points_title = QLabel()

        self.point_list = QListWidget()
        self.point_list.currentRowChanged.connect(lambda _row: self._enable_buttons())
        self.up_button = self._button("▲", "Move the point up", lambda: self._move(-1))
        self.down_button = self._button("▼", "Move the point down", lambda: self._move(1))
        self.remove_button = self._button(
            "Remove", "Take it out of the one chosen above", self._remove
        )

        self.line_button = self._button(
            "Line…", "Color and transparency of the lines", lambda: self._pick_color("line")
        )
        self.fill_button = self._button(
            "Fill…", "Color and transparency of the area", lambda: self._pick_color("fill")
        )
        for button in (self.line_button, self.fill_button):
            button.setIconSize(SWATCH)

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Polygons and tic tacs"))
        layout.addWidget(self.polygon_list, 2)
        layout.addLayout(_row(self.new_button, self.delete_button))
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("Name"))
        title_row.addWidget(self.title_edit, 1)
        layout.addLayout(title_row)
        layout.addWidget(self.points_title)
        layout.addWidget(self.point_list, 3)
        layout.addLayout(_row(self.up_button, self.down_button, self.remove_button))
        layout.addLayout(_row(self.line_button, self.fill_button))
        return layout

    # --- saved sets --------------------------------------------------------------------

    def chosen_set(self) -> KeypointSet:
        return KeypointSet(self.unticked(), self.polygons())

    def _load(self, chosen: KeypointSet) -> None:
        """Show a saved set, unless the user wants to keep what no set has."""
        current = self.chosen_set()
        if current != KeypointSet() and not self.saved_row.is_saved(current):
            question = (
                "The current ticks, polygons and tic tacs are not saved under a name. Replace them?"
            )
            answer = QMessageBox.question(self, "Keypoints", question)
            if answer != QMessageBox.StandardButton.Yes:
                self.saved_row.show_current()
                return
        self._others = chosen.unticked.difference(box.text() for box in self.boxes)
        self._tick(chosen.unticked)
        self._polygons = list(chosen.polygons)
        self._show_polygons(0)
        self._report()
        self._report_polygons()

    # --- checkboxes --------------------------------------------------------------------

    def unticked(self) -> frozenset[str]:
        return self._others.union(box.text() for box in self.boxes if not box.isChecked())

    def _tick(self, unticked: Collection[str]) -> None:
        """Set all boxes without a report."""
        for box in self.boxes:
            box.blockSignals(True)
            box.setChecked(box.text() not in unticked)
            box.blockSignals(False)

    def _set_all(self, on: bool) -> None:
        """Tick or untick every name that is not disabled, and report it once."""
        names = {box.text() for box in self.boxes if self._can_use(box.text())}
        unticked = {box.text() for box in self.boxes if not box.isChecked()}
        wanted = unticked - names if on else unticked | names
        if wanted != unticked:
            self._tick(wanted)
            self._report()

    def _can_use(self, name: str) -> bool:
        """Whether the aircraft chosen above the names has it and a chosen tic tac can take it."""
        if isinstance(self._chosen(), TicTac) and name not in self._spheres:
            return False
        index = self.aircraft_combo.currentIndex()
        return index <= 0 or name in self._aircraft[self.aircraft_combo.itemText(index)]

    def _report(self) -> None:
        self.saved_row.show_current()
        self.unticked_changed.emit(self.unticked())

    # --- polygons ----------------------------------------------------------------------

    def polygons(self) -> tuple[Shape, ...]:
        """The polygons and tic tacs."""
        return tuple(self._polygons)

    def _report_polygons(self) -> None:
        self.saved_row.show_current()
        self.polygons_changed.emit(self.polygons())

    def _chosen(self) -> Shape | None:
        row = self.polygon_list.currentRow()
        return self._polygons[row] if 0 <= row < len(self._polygons) else None

    def _change(self, polygon: Shape, point: int) -> None:
        """Put ``polygon`` in the place of the chosen one, choose its ``point`` and report."""
        row = self.polygon_list.currentRow()
        self._polygons[row] = polygon
        self._show_polygons(row, point)
        self._report_polygons()

    def _new(self, make: Callable[[Sequence[Shape]], Shape]) -> None:
        self._polygons.append(make(self._polygons))
        self._show_polygons(len(self._polygons) - 1)
        self.title_edit.setFocus()  # its name can be typed at once
        self._report_polygons()

    def _rename(self, text: str) -> None:
        renamed = replace(self._chosen(), title=text.strip())
        if renamed != self._chosen():
            self._change(renamed, self.point_list.currentRow())

    def _delete(self) -> None:
        row = self.polygon_list.currentRow()
        del self._polygons[row]
        self._show_polygons(min(row, len(self._polygons) - 1))
        self._report_polygons()

    def _add(self, name: str) -> None:
        polygon = self._chosen()
        if polygon is None:
            self._polygons.append(new_polygon(self._polygons))
            self._show_polygons(len(self._polygons) - 1)
            polygon = self._polygons[-1]
        self._change(polygon.with_names((*polygon.names, name)), len(polygon.names))

    def _remove(self) -> None:
        polygon, row = self._chosen(), self.point_list.currentRow()
        points = polygon.names[:row] + polygon.names[row + 1 :]
        self._change(polygon.with_names(points), min(row, len(points) - 1))

    def _move(self, by: int) -> None:
        polygon, row = self._chosen(), self.point_list.currentRow()
        points = list(polygon.names)
        points.insert(row + by, points.pop(row))
        self._change(polygon.with_names(tuple(points)), row + by)

    def _pick_color(self, which: str) -> None:
        """Ask for the color of the ``line`` or ``fill``; every color tried shows at once."""
        before = getattr(self._chosen(), which)

        def use(color: str) -> None:
            self._change(replace(self._chosen(), **{which: color}), self.point_list.currentRow())

        picker = QColorDialog(self)
        picker.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        picker.setOption(QColorDialog.ColorDialogOption.ShowAlphaChannel)
        picker.setCurrentColor(QColor(before))  # after the option, else its alpha is lost
        picker.setWindowTitle("Line color" if which == "line" else "Fill color")
        picker.currentColorChanged.connect(
            lambda color: use(color.name(QColor.NameFormat.HexArgb).upper())
        )
        picker.rejected.connect(lambda: use(before))
        picker.open()

    def _show_polygons(self, chosen: int, point: int = 0) -> None:
        self.polygon_list.blockSignals(True)
        self.polygon_list.clear()
        for row, polygon in enumerate(self._polygons):
            what = "sphere" if isinstance(polygon, TicTac) else "point"
            count = len(polygon.names)
            plural = "" if count == 1 else "s"
            text = f"{polygon.title or self._numbered(row)}  ({count} {what}{plural})"
            QListWidgetItem(swatch(polygon.fill, polygon.line), text, self.polygon_list)
        self.polygon_list.setCurrentRow(chosen)
        self.polygon_list.blockSignals(False)
        self._show_points(point)

    def _numbered(self, row: int) -> str:
        """What a polygon or tic tac without a name is called: its kind and number."""
        kind = type(self._polygons[row])
        number = sum(isinstance(polygon, kind) for polygon in self._polygons[: row + 1])
        return f"{'Tic tac' if kind is TicTac else 'Polygon'} {number}"

    def _show_title(self) -> None:
        polygon = self._chosen()
        title = polygon.title if polygon else ""
        if self.title_edit.text().strip() != title:  # else a space just typed would be lost
            self.title_edit.setText(title)
        self.title_edit.setPlaceholderText(
            self._numbered(self.polygon_list.currentRow()) if polygon else ""
        )
        self.title_edit.setEnabled(polygon is not None)

    def _show_points(self, chosen: int) -> None:
        polygon = self._chosen()
        self._show_title()
        self.point_list.blockSignals(True)
        self.point_list.clear()
        if polygon is not None:
            self.point_list.addItems(
                [f"{number}  {name}" for number, name in enumerate(polygon.names, start=1)]
            )
            self.point_list.setCurrentRow(chosen)
        self.point_list.blockSignals(False)
        for button, color in (
            (self.line_button, polygon.line if polygon else None),
            (self.fill_button, polygon.fill if polygon else None),
        ):
            button.setIcon(swatch(color) if color else QIcon())
            button.setEnabled(color is not None)
        self._enable_buttons()

    def _enable_buttons(self) -> None:
        polygon = self._chosen()
        points = polygon.names if polygon is not None else ()
        row = self.point_list.currentRow()
        is_tic_tac = isinstance(polygon, TicTac)
        self.points_title.setText(
            "Spheres, exactly two" if is_tic_tac else "Points, joined in this order"
        )
        self.delete_button.setEnabled(polygon is not None)
        self.up_button.setEnabled(row > 0 and not is_tic_tac)
        self.down_button.setEnabled(0 <= row < len(points) - 1 and not is_tic_tac)
        self.remove_button.setEnabled(row >= 0)
        is_full = is_tic_tac and polygon.is_full
        for row, box, add in zip(self.rows, self.boxes, self.add_buttons, strict=True):
            name = box.text()
            row.setEnabled(self._can_use(name))
            add.setEnabled(name not in points and not is_full)


def _row(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    return row
