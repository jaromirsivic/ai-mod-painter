"""The window of the **+** next to Show Keypoints: keypoints the user adds to a 3D model.

On the left the model (``model_view.py``), on the right its choice, the button that adds points,
whether they are points or spheres, their list, and at the bottom the values of the chosen one. The
button has two ways: **Add point on plane** stays pressed and every click on the aircraft adds one;
**Add point to space** in its menu asks for the coordinates in a small window.

The points are those of ``KeypointLibrary.custom``: every change holds at once and is told with
``changed``, and nothing is saved. The dialog is modal and as large as the user makes it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.custom_keypoints import MAX_CUSTOM, CustomKeypoint
from ai_mod_painter.core.keypoints import HIDDEN_TOLERANCE, KeypointError, KeypointLibrary
from ai_mod_painter.core.surface import Place
from ai_mod_painter.ui.keypoints_dialog import kind_icon
from ai_mod_painter.ui.model_view import ModelView

DECIMALS = 3
FARTHEST = 1000.0
NEW_RADIUS = 1.0
SMALLEST_RADIUS = 0.01
SIDE_WIDTH = 250
AXES = (
    ("x", "X", "From the nose to the tail"),
    ("y", "Y", "To the right wing; the left one is negative"),
    ("z", "Z", "Up"),
)


def _metres(low: float, value: float, tip: str) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setDecimals(DECIMALS)
    box.setRange(low, FARTHEST)
    box.setSingleStep(0.1)
    box.setSuffix(" m")
    box.setToolTip(tip)
    box.setKeyboardTracking(False)  # a number being typed is not a place yet
    box.setValue(value)
    return box


class SpacePointDialog(QDialog):
    """Asks for the coordinates of a new point, and for the radius of a sphere."""

    def __init__(self, is_sphere: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add sphere to space" if is_sphere else "Add point to space")
        self.boxes = {axis: _metres(-FARTHEST, 0.0, tip) for axis, _title, tip in AXES}
        self.radius_box = _metres(SMALLEST_RADIUS, NEW_RADIUS, "Radius of the sphere")
        self.radius_box.setVisible(is_sphere)
        self._is_sphere = is_sphere
        fields = QHBoxLayout()
        for axis, title, _tip in AXES:
            fields.addWidget(QLabel(title))
            fields.addWidget(self.boxes[axis], 1)
        if is_sphere:
            fields.addWidget(QLabel("Radius"))
            fields.addWidget(self.radius_box, 1)
        kinds = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(kinds.Ok | kinds.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(fields)
        layout.addWidget(self.buttons)

    def place(self) -> Place:
        return tuple(self.boxes[axis].value() for axis, _title, _tip in AXES)

    def radius(self) -> float:
        return self.radius_box.value() if self._is_sphere else 0.0


class CustomKeypointsDialog(QDialog):
    changed = Signal()

    def __init__(
        self, library: KeypointLibrary, model_id: str | None = None, parent: QWidget | None = None
    ) -> None:
        """Shows ``model_id`` first, or the first model with a surface."""
        super().__init__(parent)
        self.setWindowTitle("Custom keypoints")
        self.setModal(True)
        self.setSizeGripEnabled(True)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setMinimumSize(640, 480)
        self._library = library
        self._icons = {is_sphere: QIcon(kind_icon(is_sphere)) for is_sphere in (False, True)}
        self.space_dialog: SpacePointDialog | None = None

        self.view = ModelView()
        self.view.placed.connect(lambda place: self._add(place, self._new_radius(), True))
        layout = QHBoxLayout(self)
        layout.addWidget(self.view, 1)
        layout.addWidget(self._make_side())
        self.finished.connect(lambda _result: self.view.release())

        self.model_combo.addItems(library.models_with_surface())
        self.model_combo.setCurrentIndex(max(self.model_combo.findText(model_id or ""), 0))
        self.model_combo.currentIndexChanged.connect(lambda _index: self._show_model())
        self._show_model()

    def _make_side(self) -> QWidget:
        self.model_combo = QComboBox()
        self.model_combo.setToolTip("The aircraft model the points belong to")

        self.add_button = QToolButton()
        self.add_button.setText("Add point on plane")
        self.add_button.setToolTip(
            "While pressed, a click on the aircraft adds a point there; Esc releases it.\n"
            "The arrow offers a point anywhere in space"
        )
        self.add_button.setCheckable(True)
        self.add_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.add_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.add_button.toggled.connect(self.view.set_placing)
        menu = QMenu(self.add_button)
        self.plane_action = menu.addAction(
            "Add point on plane", lambda: self.add_button.setChecked(True)
        )
        self.space_action = menu.addAction("Add point to space", self._ask_for_place)
        self.add_button.setMenu(menu)

        self.point_radio = QRadioButton("Point")
        self.point_radio.setChecked(True)
        self.sphere_radio = QRadioButton("Sphere")
        for radio in (self.point_radio, self.sphere_radio):
            radio.setToolTip("What is added next")
        kinds = QHBoxLayout()
        kinds.addWidget(self.point_radio)
        kinds.addWidget(self.sphere_radio)
        kinds.addStretch(1)

        self.list = QListWidget()
        self.list.currentRowChanged.connect(lambda _row: self._show_chosen())
        self.delete_button = QPushButton("Delete")
        self.delete_button.setToolTip("Delete the chosen keypoint")
        self.delete_button.setAutoDefault(False)
        self.delete_button.clicked.connect(self._delete)
        self.count_label = QLabel()
        under_list = QHBoxLayout()
        under_list.addWidget(self.delete_button)
        under_list.addStretch(1)
        under_list.addWidget(self.count_label)

        self.type_label = QLabel()
        self.boxes = {axis: _metres(-FARTHEST, 0.0, tip) for axis, _title, tip in AXES}
        self.boxes["r"] = _metres(0.0, 0.0, "Radius of the sphere")
        values = QFormLayout()
        values.addRow("Type", self.type_label)
        for axis, title, _tip in AXES:
            values.addRow(title, self.boxes[axis])
        values.addRow("Radius", self.boxes["r"])
        for axis, box in self.boxes.items():
            box.valueChanged.connect(lambda value, axis=axis: self._change(axis, value))

        side = QWidget()
        side.setFixedWidth(SIDE_WIDTH)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.model_combo)
        layout.addWidget(self.add_button)
        layout.addLayout(kinds)
        layout.addWidget(self.list, 1)
        layout.addLayout(under_list)
        layout.addLayout(values)
        return side

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Esc first releases the button that adds points, and only then closes the dialog."""
        if event.key() == Qt.Key.Key_Escape and self.add_button.isChecked():
            self.add_button.setChecked(False)
            return
        super().keyPressEvent(event)

    # --- the model and its points ------------------------------------------------------

    def model_id(self) -> str:
        return self.model_combo.currentText()

    def points(self) -> tuple[CustomKeypoint, ...]:
        return self._library.custom.points(self.model_id())

    def chosen(self) -> CustomKeypoint | None:
        points, row = self.points(), self.list.currentRow()
        return points[row] if 0 <= row < len(points) else None

    def _show_model(self) -> None:
        model_id = self.model_id()
        try:
            surface, problem = self._library.surface(model_id), ""
        except KeypointError as error:
            surface, problem = None, str(error)

        def hides(eye, place) -> bool:
            return self._library.occluder(model_id, 0.0).hides(eye, place, HIDDEN_TOLERANCE)

        self.view.set_model(surface, problem, hides)
        self._show_points(0)

    def _show_points(self, chosen: int) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for point in self.points():
            QListWidgetItem(self._icons[point.is_sphere], point.name, self.list)
        self.list.setCurrentRow(min(chosen, self.list.count() - 1))
        self.list.blockSignals(False)
        self.count_label.setText(f"{self.list.count()} / {MAX_CUSTOM}")
        is_full = self._library.custom.is_full(self.model_id())
        can_click = self.view.surface is not None and self.view.can_draw() and not is_full
        if not can_click:
            self.add_button.setChecked(False)
        self.add_button.setCheckable(can_click)
        self.plane_action.setEnabled(can_click)
        self.space_action.setEnabled(not is_full)
        self.add_button.setEnabled(not is_full)
        self._show_chosen()

    def _show_chosen(self) -> None:
        point = self.chosen()
        self.delete_button.setEnabled(point is not None)
        kind = "" if point is None else "Sphere" if point.is_sphere else "Point"
        self.type_label.setText(kind)
        for axis, box in self.boxes.items():
            box.blockSignals(True)  # another minimum can change the value too
            if axis == "r":
                box.setMinimum(SMALLEST_RADIUS if kind == "Sphere" else 0.0)
            box.setValue(getattr(point, axis) if point is not None else 0.0)
            box.blockSignals(False)
            box.setEnabled(point is not None and (axis != "r" or point.is_sphere))
        self.view.set_points(self.points(), point.name if point is not None else None)

    def _change(self, axis: str, value: float) -> None:
        self._library.custom.change(self.model_id(), self.chosen().name, **{axis: value})
        self._show_chosen()
        self.changed.emit()

    def _delete(self) -> None:
        row = self.list.currentRow()
        self._library.custom.remove(self.model_id(), self.chosen().name)
        self._show_points(row)
        self.changed.emit()

    # --- adding ------------------------------------------------------------------------

    def _new_radius(self) -> float:
        return NEW_RADIUS if self.sphere_radio.isChecked() else 0.0

    def _add(self, place: Place, radius: float, on_plane: bool) -> None:
        x, y, z = (round(value, DECIMALS) for value in place)
        added = self._library.custom.add(self.model_id(), x, y, z, radius, on_plane)
        self._show_points([point.name for point in self.points()].index(added.name))
        self.changed.emit()

    def _ask_for_place(self) -> None:
        dialog = self.space_dialog = SpacePointDialog(self.sphere_radio.isChecked(), self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(lambda: self._add(dialog.place(), dialog.radius(), False))
        dialog.open()
