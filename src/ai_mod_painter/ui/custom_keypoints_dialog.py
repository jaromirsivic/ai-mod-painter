"""The window of the **+** next to Show Keypoints: keypoints the user adds to a 3D model.

On the left the model (``model_view.py``), on the right its choice and its bend, whether points or
spheres are added, the two buttons that add one, their list, and at the bottom the values of the
chosen one. **Point on plane** stays pressed until a click on the aircraft adds one; **Point to
space** asks for the coordinates in a small window.

The bend is only that of the model shown here; of a helicopter it is the tilt of its rotor, and the
slider is called so. The coordinates are always those at bend 0.

The points are those of ``KeypointLibrary.custom``: every change holds at once and is told with
``changed``, and nothing is saved. The dialog is modal and as large as the user makes it.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt, QTimer, Signal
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
    QPushButton,
    QRadioButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.custom_keypoints import MAX_CUSTOM, CustomKeypoint
from ai_mod_painter.core.keypoints import (
    BEND_STEP,
    HIDDEN_TOLERANCE,
    KeypointError,
    KeypointLibrary,
)
from ai_mod_painter.core.surface import Anchor, Place
from ai_mod_painter.ui.keypoints_dialog import kind_icon
from ai_mod_painter.ui.model_view import ModelView

DECIMALS = 3
FARTHEST = 1000.0
NEW_RADIUS = 1.0
SMALLEST_RADIUS = 0.01
SIDE_WIDTH = 250
BEND_SETTLED_MS = 200
"""How long the bend stays the same before it is found out which points the aircraft hides, which
takes a third of a second for a large one."""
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
        self.view.placed.connect(self._add_on_plane)
        self._bend_timer = QTimer(self)
        self._bend_timer.setSingleShot(True)
        self._bend_timer.setInterval(BEND_SETTLED_MS)
        self._bend_timer.timeout.connect(lambda: self.view.set_hides(self._hides))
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

        self.bend_slider = QSlider(Qt.Orientation.Horizontal)
        self.bend_slider.setPageStep(round(1 / BEND_STEP))
        self.bend_slider.valueChanged.connect(lambda _value: self._on_bent())
        self.bend_label = QLabel()
        self.bend_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.bend_label.setMinimumWidth(self.bend_label.fontMetrics().horizontalAdvance("-00.00°"))
        bend = QHBoxLayout()
        self.bend_title = QLabel()
        bend.addWidget(self.bend_title)
        bend.addWidget(self.bend_slider, 1)
        bend.addWidget(self.bend_label)

        self.point_radio = QRadioButton("Point")
        self.point_radio.setChecked(True)
        self.sphere_radio = QRadioButton("Sphere")
        for radio in (self.point_radio, self.sphere_radio):
            radio.setToolTip("What is added next")
        self.sphere_radio.toggled.connect(lambda _on: self._name_buttons())
        kinds = QHBoxLayout()
        kinds.addWidget(self.point_radio)
        kinds.addWidget(self.sphere_radio)
        kinds.addStretch(1)

        self.plane_button = QPushButton()
        self.plane_button.setCheckable(True)
        self.plane_button.toggled.connect(self.view.set_placing)
        self.space_button = QPushButton()
        self.space_button.clicked.connect(self._ask_for_place)
        adding = QHBoxLayout()
        for button in (self.plane_button, self.space_button):
            button.setAutoDefault(False)
            adding.addWidget(button, 1)
        self._name_buttons()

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
        layout.addLayout(bend)
        layout.addLayout(kinds)
        layout.addLayout(adding)
        layout.addWidget(self.list, 1)
        layout.addLayout(under_list)
        layout.addLayout(values)
        return side

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        """Esc first releases the button that waits for a click, and only then closes the dialog."""
        if event.key() == Qt.Key.Key_Escape and self.plane_button.isChecked():
            self.plane_button.setChecked(False)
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
        """Show the chosen model as a whole and not bent, with its points."""
        surface, problem, low, high, tilts_rotor = None, "", 0.0, 0.0, False
        try:
            surface = self._library.surface(self.model_id())
            low, high = self._library.bends(self.model_id())
            tilts_rotor = self._library.tilts_rotor(self.model_id())
        except KeypointError as error:
            problem = str(error)
        self._bend_timer.stop()
        self.bend_slider.blockSignals(True)
        self.bend_slider.setRange(math.ceil(low / BEND_STEP), math.floor(high / BEND_STEP))
        self.bend_slider.setValue(0)
        self.bend_slider.blockSignals(False)
        self.bend_slider.setEnabled(low < high)
        self.bend_title.setText("Rotor tilt" if tilts_rotor else "Bend")
        does = "Tilts the rotor of" if tilts_rotor else "Bends"
        self.bend_slider.setToolTip(
            f"{does} the model shown here, from {low:g}° to {high:g}°"
            if low < high
            else "This model does not bend"
        )
        self.view.set_model(surface, problem, self._hides)
        self._show_points(0)

    def bend(self) -> float:
        return self.bend_slider.value() * BEND_STEP

    def _hides(self, eye: Place, place: Place) -> bool:
        occluder = self._library.occluder(self.model_id(), self.bend())
        return occluder.hides(eye, place, HIDDEN_TOLERANCE)

    def _on_bent(self) -> None:
        self.view.set_bent(self._library.surface(self.model_id(), self.bend()))
        self._draw_points()
        self._bend_timer.start()

    def _draw_points(self) -> None:
        self.bend_label.setText(f"{self.bend():.2f}°")
        point = self.chosen()
        points = self._library.custom_points(self.model_id(), self.bend())
        self.view.set_points(points, point.name if point is not None else None)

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
            self.plane_button.setChecked(False)
        self.plane_button.setEnabled(can_click)
        self.space_button.setEnabled(not is_full)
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
        self._draw_points()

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

    def _name_buttons(self) -> None:
        kind = "Sphere" if self.sphere_radio.isChecked() else "Point"
        self.plane_button.setText(f"{kind} on plane")
        self.plane_button.setToolTip(
            f"Then click on the aircraft to add a {kind.lower()} there; Esc releases the button"
        )
        self.space_button.setText(f"{kind} to space")
        self.space_button.setToolTip(f"Add a {kind.lower()} anywhere, by its coordinates")

    def _add_on_plane(self, anchor: Anchor) -> None:
        """One click adds one; the place is kept as it is at bend 0."""
        self.plane_button.setChecked(False)
        place = self._library.surface(self.model_id()).at(anchor)
        self._add(place, NEW_RADIUS if self.sphere_radio.isChecked() else 0.0, True)

    def _add(self, place: Place, radius: float, on_plane: bool) -> None:
        x, y, z = (round(value, DECIMALS) for value in place)
        added = self._library.custom.add(self.model_id(), x, y, z, radius, on_plane)
        self._show_points([point.name for point in self.points()].index(added.name))
        self.changed.emit()

    def _ask_for_place(self) -> None:
        self.plane_button.setChecked(False)
        dialog = self.space_dialog = SpacePointDialog(self.sphere_radio.isChecked(), self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(lambda: self._add(dialog.place(), dialog.radius(), False))
        dialog.open()
