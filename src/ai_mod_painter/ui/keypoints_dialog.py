"""Which keypoints Show Keypoints draws, and the polygons made of them.

On the left a checkbox per keypoint name with a **+** that adds it to the polygon chosen on the
right. There is no OK: every change is reported at once with ``unticked_changed`` or
``polygons_changed``, so the picture behind the dialog follows, also while a color is being
picked. The dialog does not block the main window: the names of the points can be read in the
picture meanwhile. It knows the names and polygons only from its caller.

The row on top saves the ticks and polygons under a name (``saved_row.py``). Choosing a name shows
them at once, but asks first when that would lose something not saved under any name.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.keypoint_polygons import KeypointPolygon, new_polygon
from ai_mod_painter.core.keypoint_sets import KeypointSet
from ai_mod_painter.ui.saved_row import SavedRow

SWATCH = QSize(28, 16)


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


class KeypointsDialog(QDialog):
    unticked_changed = Signal(object)  # frozenset[str]
    polygons_changed = Signal(object)  # tuple[KeypointPolygon, ...]
    saved_changed = Signal(object)  # dict[str, KeypointSet]

    def __init__(
        self,
        names: Sequence[str],
        unticked: Collection[str],
        polygons: Sequence[KeypointPolygon] = (),
        saved: Mapping[str, KeypointSet] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keypoints")
        self.resize(620, 610)
        self._polygons = list(polygons)
        self._others = frozenset(unticked).difference(names)
        """Unticked names of other models: they have no box and keep their state."""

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

        self.all_button = self._button("All", "Tick every keypoint", lambda: self._set_all(True))
        self.none_button = self._button(
            "None", "Untick every keypoint", lambda: self._set_all(False)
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
        halves.addWidget(self._make_names(names, unticked), 1)
        halves.addLayout(self._make_polygons(), 1)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self.saved_row)
        layout.addLayout(halves, 1)
        layout.addLayout(buttons)

        self._show_polygons(0)
        self.saved_row.show_current()

    def _button(self, text: str, tip: str, clicked) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: clicked())
        return button

    def _make_names(self, names: Sequence[str], unticked: Collection[str]) -> QWidget:
        self.boxes: list[QCheckBox] = []
        self.add_buttons: list[QPushButton] = []
        rows = QWidget()
        rows_layout = QVBoxLayout(rows)
        for name in names:
            box = QCheckBox(name)
            box.setChecked(name not in unticked)
            box.toggled.connect(self._report)
            add = self._button(
                "+", "Add to the polygon chosen on the right", lambda name=name: self._add(name)
            )
            add.setFixedSize(26, 22)
            row = QHBoxLayout()
            row.addWidget(box, 1)
            row.addWidget(add)
            rows_layout.addLayout(row)
            self.boxes.append(box)
            self.add_buttons.append(add)
        rows_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(rows)
        return scroll

    def _make_polygons(self) -> QVBoxLayout:
        self.polygon_list = QListWidget()
        self.polygon_list.setIconSize(SWATCH)
        self.polygon_list.currentRowChanged.connect(lambda _row: self._show_points(0))
        self.new_button = self._button("New", "Start another polygon", self._new)
        self.delete_button = self._button("Delete", "Delete the chosen polygon", self._delete)

        self.point_list = QListWidget()
        self.point_list.currentRowChanged.connect(lambda _row: self._enable_buttons())
        self.up_button = self._button("▲", "Move the point up", lambda: self._move(-1))
        self.down_button = self._button("▼", "Move the point down", lambda: self._move(1))
        self.remove_button = self._button(
            "Remove", "Take the point out of the polygon", self._remove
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
        layout.addWidget(QLabel("Polygons"))
        layout.addWidget(self.polygon_list, 2)
        layout.addLayout(_row(self.new_button, self.delete_button))
        layout.addWidget(QLabel("Points, joined in this order"))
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
            question = "The current ticks and polygons are not saved under a name. Replace them?"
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
        """Tick or untick everything and report it once."""
        if all(box.isChecked() == on for box in self.boxes):
            return
        self._tick(() if on else [box.text() for box in self.boxes])
        self._report()

    def _report(self) -> None:
        self.saved_row.show_current()
        self.unticked_changed.emit(self.unticked())

    # --- polygons ----------------------------------------------------------------------

    def polygons(self) -> tuple[KeypointPolygon, ...]:
        return tuple(self._polygons)

    def _report_polygons(self) -> None:
        self.saved_row.show_current()
        self.polygons_changed.emit(self.polygons())

    def _chosen(self) -> KeypointPolygon | None:
        row = self.polygon_list.currentRow()
        return self._polygons[row] if 0 <= row < len(self._polygons) else None

    def _change(self, polygon: KeypointPolygon, point: int) -> None:
        """Put ``polygon`` in the place of the chosen one, choose its ``point`` and report."""
        row = self.polygon_list.currentRow()
        self._polygons[row] = polygon
        self._show_polygons(row, point)
        self._report_polygons()

    def _new(self) -> None:
        self._polygons.append(new_polygon(self._polygons))
        self._show_polygons(len(self._polygons) - 1)
        self._report_polygons()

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
        self._change(replace(polygon, points=(*polygon.points, name)), len(polygon.points))

    def _remove(self) -> None:
        polygon, row = self._chosen(), self.point_list.currentRow()
        points = polygon.points[:row] + polygon.points[row + 1 :]
        self._change(replace(polygon, points=points), min(row, len(points) - 1))

    def _move(self, by: int) -> None:
        polygon, row = self._chosen(), self.point_list.currentRow()
        points = list(polygon.points)
        points.insert(row + by, points.pop(row))
        self._change(replace(polygon, points=tuple(points)), row + by)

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
        for number, polygon in enumerate(self._polygons, start=1):
            count = len(polygon.points)
            text = f"Polygon {number}  ({count} point{'' if count == 1 else 's'})"
            QListWidgetItem(swatch(polygon.fill, polygon.line), text, self.polygon_list)
        self.polygon_list.setCurrentRow(chosen)
        self.polygon_list.blockSignals(False)
        self._show_points(point)

    def _show_points(self, chosen: int) -> None:
        polygon = self._chosen()
        self.point_list.blockSignals(True)
        self.point_list.clear()
        if polygon is not None:
            self.point_list.addItems(
                [f"{number}  {name}" for number, name in enumerate(polygon.points, start=1)]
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
        points = polygon.points if polygon is not None else ()
        row = self.point_list.currentRow()
        self.delete_button.setEnabled(polygon is not None)
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(0 <= row < len(points) - 1)
        self.remove_button.setEnabled(row >= 0)
        for box, add in zip(self.boxes, self.add_buttons, strict=True):
            add.setEnabled(box.text() not in points)


def _row(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    return row
