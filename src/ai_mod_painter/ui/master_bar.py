"""The bar above the image: panel toggles, Play / Stop, the frame slider, the prompt queue.

The slider shows a short colored vertical line above every frame that has a prompt in
the queue log, in the color of that prompt (see ``core/prompt_colors.py``).

Right under it, with the same position and width, the keypoint slider picks the frame
whose keypoints are drawn (any frame with ``scene.json``, see ``core/keypoints.py``). It is
always visible and enabled only while Show Keypoints or Show rectangle is on and there is
such a frame.

Between the labels and the prompt combo are the controls of the simulated camera focus
(``core/focus.py``): a checkbox and, one above the other, the slider of the distance in
focus and the slider of how much around it is sharp. They are always visible; the
checkbox is enabled when the frame has distances, the sliders when it is also checked.

In the free space after them, F1 to F5 zoom to an aircraft, F1 to the nearest one, and F6 to all
of them together; the buttons stand in two rows.
At most one is pressed; pressing it again releases it. The buttons without an aircraft in the
frame shown are disabled, but the pressed one stays pressed for the next frames.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPaintEvent, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.focus import (
    DEFAULT_FOCUS_STEP,
    DEFAULT_SPREAD_STEP,
    INFINITY_STEP,
    SPREAD_STEPS,
    focus_distance,
    format_metres,
    format_range,
    sharp_range,
    spread_factor,
)
from ai_mod_painter.core.prompt_colors import prompt_colors

SLIDER_MAX_WIDTH = 400
FOCUS_SLIDER_MAX_WIDTH = 310
MARK_WIDTH = 3
MARK_HEIGHT = 8
MARK_GAP = 2  # between the mark and the slider
SWATCH = 12  # color square in the prompt combo
AIRCRAFT_BUTTONS = 6
ALL_AIRCRAFT = AIRCRAFT_BUTTONS
"""The number of the last button, which zooms to all aircraft together."""
AIRCRAFT_COLUMNS = 3


class MarkedSlider(QSlider):
    """A horizontal slider that keeps marks (value -> color) for ``MarkStrip`` to draw."""

    marks_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self._marks: dict[int, QColor] = {}

    def marks(self) -> dict[int, QColor]:
        return dict(self._marks)

    def set_marks(self, marks: dict[int, QColor]) -> None:
        self._marks = {int(value): QColor(color) for value, color in marks.items()}
        self.marks_changed.emit()

    def mark_x(self, value: int) -> int:
        """The x of the handle centre when the slider is at ``value``."""
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        groove = style.subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self
        )
        handle = style.subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self
        )
        span = max(groove.width() - handle.width(), 0)
        offset = QStyle.sliderPositionFromValue(
            self.minimum(), self.maximum(), value, span, option.upsideDown
        )
        return groove.left() + handle.width() // 2 + offset

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.marks_changed.emit()

    def sliderChange(self, change: QSlider.SliderChange) -> None:  # noqa: N802
        super().sliderChange(change)
        if change == QSlider.SliderChange.SliderRangeChange:
            self.marks_changed.emit()


class MarkStrip(QWidget):
    """The thin strip right above the slider: one short vertical line per mark."""

    def __init__(self, slider: MarkedSlider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slider = slider
        self.setFixedHeight(MARK_HEIGHT + MARK_GAP)
        slider.marks_changed.connect(self.update)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        marks = self._slider.marks()
        if not marks:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        offset = self._slider.x() - self.x()  # both share the container's left edge
        for value, color in sorted(marks.items()):
            if not self._slider.minimum() <= value <= self._slider.maximum():
                continue
            pen = QPen(color, MARK_WIDTH)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            x = self._slider.mark_x(value) + offset
            painter.drawLine(QPoint(x, 1), QPoint(x, MARK_HEIGHT - 1))
        painter.end()


def _swatch(color: QColor) -> QIcon:
    pixmap = QPixmap(SWATCH, SWATCH)
    pixmap.fill(color)
    return QIcon(pixmap)


class MasterBar(QWidget):
    frame_changed = Signal(int)
    keypoint_frame_changed = Signal(int)
    play_toggled = Signal(bool)
    prompt_changed = Signal()
    add_clicked = Signal()
    focus_toggled = Signal(bool)
    focus_changed = Signal()
    """A focus slider moved, or was released after dragging (see ``is_focus_dragged``)."""
    aircraft_changed = Signal()
    """Another aircraft to zoom to was chosen, or none (see ``aircraft``)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.left_toggle = QToolButton()
        self.left_toggle.setText("◧")
        self.left_toggle.setToolTip("Show or hide the animations panel")
        self.left_toggle.setCheckable(True)
        self.right_toggle = QToolButton()
        self.right_toggle.setText("◨")
        self.right_toggle.setToolTip("Show or hide the layers panel")
        self.right_toggle.setCheckable(True)

        self.play_button = QToolButton()
        self.play_button.setCheckable(True)
        self.play_button.setToolTip("Play the frames in a loop at 10 fps (Space)")
        self.play_button.toggled.connect(self._on_play_toggled)

        self.slider = MarkedSlider()
        self.slider.setPageStep(1)
        self.slider.setTracking(True)
        self.slider.valueChanged.connect(self.frame_changed)
        self.mark_strip = MarkStrip(self.slider)

        # Strip above, the same height free below: the slider stays centred in the bar.
        self.slider_box = QWidget()
        self.slider_box.setMaximumWidth(SLIDER_MAX_WIDTH)
        self.slider_box.setMinimumWidth(80)
        box = QVBoxLayout(self.slider_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.mark_strip)
        box.addWidget(self.slider)
        box.addSpacing(MARK_HEIGHT + MARK_GAP)

        self.label = QLabel()
        self.label.setMinimumWidth(120)

        self.keypoint_slider = QSlider(Qt.Orientation.Horizontal)
        self.keypoint_slider.setToolTip(
            "The frame whose keypoints are drawn (Show Keypoints, Show rectangle); the image stays."
            "\nKeyboard shortcut: ← and →"
        )
        self.keypoint_slider.setPageStep(1)
        self.keypoint_slider.setTracking(True)
        self.keypoint_slider.setMaximumWidth(SLIDER_MAX_WIDTH)
        self.keypoint_slider.setMinimumWidth(80)
        self.keypoint_slider.valueChanged.connect(self._on_keypoint_value)
        self.keypoint_label = QLabel()
        self._keypoint_names: list[str] = []
        self._keypoints_on = False

        self.focus_check = QCheckBox()
        self.focus_check.setToolTip(
            "Simulate a camera focused at one distance (needs render.z.png in the frame)"
        )
        self.focus_check.setAccessibleName("Focus")
        self.focus_check.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space plays the frames
        self.focus_check.toggled.connect(self._on_focus_toggled)
        self.focus_slider = self._focus_slider(
            INFINITY_STEP, DEFAULT_FOCUS_STEP, "The distance in focus, from 1 m to infinity"
        )
        self.spread_slider = self._focus_slider(
            SPREAD_STEPS, DEFAULT_SPREAD_STEP, "How much around the distance in focus is sharp"
        )
        self.focus_label = QLabel()
        self.spread_label = QLabel()
        width = self.spread_label.fontMetrics().horizontalAdvance("999 m – 9.9 km")
        self.spread_label.setMinimumWidth(width)  # the sliders do not move with the text
        self._focus_available = False

        self._aircraft: int | None = None
        self.aircraft_buttons: list[QPushButton] = []
        self.aircraft_box = QWidget()
        self.aircraft_box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        grid = QGridLayout(self.aircraft_box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        for number in range(1, AIRCRAFT_BUTTONS + 1):
            button = QPushButton(f"F{number}")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space plays the frames
            button.setFixedSize(36, 22)
            target = "all aircraft" if number == ALL_AIRCRAFT else f"aircraft {number}"
            nearest = ", the nearest one" if number == 1 else ""
            button.setToolTip(
                f"Zoom to {target}{nearest} (F{number}), also in the next images.\n"
                "Needs scene.json in the frame and the folder with aircraft models."
            )
            button.clicked.connect(lambda _on, n=number: self.toggle_aircraft(n))
            grid.addWidget(button, *divmod(number - 1, AIRCRAFT_COLUMNS))
            self.aircraft_buttons.append(button)

        self.prompt_combo = QComboBox()
        self.prompt_combo.setToolTip("Prompt template for the open animation")
        self.prompt_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.prompt_combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.prompt_combo.currentIndexChanged.connect(lambda _index: self.prompt_changed.emit())
        self.add_button = QPushButton("Add")
        self.add_button.setToolTip(
            "Add the chosen prompt for render.png of this frame to the prompt queue"
        )
        self.add_button.clicked.connect(self.add_clicked)
        self._prompt_colors: dict[str, QColor] = {}

        # Row 0 as before; row 1 holds the keypoint slider in the frame slider's column.
        layout = QGridLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(0)
        layout.addWidget(self.left_toggle, 0, 0)
        layout.addWidget(self.play_button, 0, 1)
        layout.addWidget(self.slider_box, 0, 2)
        layout.addWidget(self.label, 0, 3)
        layout.addWidget(self.focus_check, 0, 4)
        layout.addWidget(self.focus_slider, 0, 5)
        layout.addWidget(self.focus_label, 0, 6)
        layout.addWidget(self.aircraft_box, 0, 7, 2, 1, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.prompt_combo, 0, 8)
        layout.addWidget(self.add_button, 0, 9)
        layout.addWidget(self.right_toggle, 0, 10)
        layout.addWidget(self.keypoint_slider, 1, 2)
        layout.addWidget(self.keypoint_label, 1, 3)
        layout.addWidget(self.spread_slider, 1, 5)
        layout.addWidget(self.spread_label, 1, 6)
        layout.setColumnStretch(2, 1)
        layout.setColumnStretch(5, 1)
        layout.setColumnStretch(7, 1)  # the free space before the combo
        self._update_play_text(False)
        self.set_frames([])
        self.set_keypoint_frames([])
        self._update_focus()
        self.set_aircraft_count(0)

    # --- aircraft to zoom to -----------------------------------------------------------

    def aircraft(self) -> int | None:
        """The number of the aircraft to zoom to, 1 for the nearest; it may be missing.

        ``ALL_AIRCRAFT``: all of them together.
        """
        return self._aircraft

    def set_aircraft_count(self, count: int) -> None:
        """How many aircraft the frame shown has: enables their buttons."""
        for number, button in enumerate(self.aircraft_buttons, start=1):
            button.setEnabled(count > 0 if number == ALL_AIRCRAFT else number <= count)

    def toggle_aircraft(self, number: int) -> None:
        """A click on a button, or its key; nothing while the button is disabled."""
        if not self.aircraft_buttons[number - 1].isEnabled():
            return
        self._aircraft = None if self._aircraft == number else number
        for n, button in enumerate(self.aircraft_buttons, start=1):
            button.setChecked(n == self._aircraft)
        self.aircraft_changed.emit()

    # --- prompts -----------------------------------------------------------------------

    def set_prompts(self, prompts: list[Path], select: str | None = None) -> None:
        """Fill the prompt combo (file names without ``.md``), keeping or choosing ``select``."""
        keep = select if select is not None else self.prompt_combo.currentText()
        self.prompt_combo.blockSignals(True)
        self.prompt_combo.clear()
        self._prompt_colors = prompt_colors(prompts)
        for path in prompts:
            self.prompt_combo.addItem(_swatch(self._prompt_colors[path.name]), path.stem, path)
        index = self.prompt_combo.findText(keep)
        self.prompt_combo.setCurrentIndex(index if index >= 0 else (0 if prompts else -1))
        self.prompt_combo.blockSignals(False)
        self.prompt_changed.emit()

    def selected_prompt(self) -> Path | None:
        return self.prompt_combo.currentData()

    def prompts(self) -> list[Path]:
        return [self.prompt_combo.itemData(i) for i in range(self.prompt_combo.count())]

    def select_prompt(self, path: Path) -> None:
        index = self.prompt_combo.findData(path)
        if index >= 0:
            self.prompt_combo.setCurrentIndex(index)

    def prompt_colors(self) -> dict[str, QColor]:
        """Template file name -> color, for the templates in the combo."""
        return dict(self._prompt_colors)

    def set_marks(self, marks: dict[int, QColor]) -> None:
        """Frame index -> color of the mark above that frame."""
        self.slider.set_marks(marks)

    def set_frames(self, names: list[str]) -> None:
        self._names = list(names)
        self.slider.set_marks({})
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(len(names) - 1, 0))
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        enabled = bool(names)
        self.slider.setEnabled(enabled)
        self.play_button.setEnabled(enabled)
        if not enabled:
            self.set_playing(False)
        self._update_label(0)
        self._update_keypoint_label()

    def set_frame(self, index: int) -> None:
        """Move the slider without emitting ``frame_changed``."""
        self.slider.blockSignals(True)
        self.slider.setValue(index)
        self.slider.blockSignals(False)
        self._update_label(index)

    def frame(self) -> int:
        return self.slider.value()

    def is_playing(self) -> bool:
        return self.play_button.isChecked()

    def set_playing(self, playing: bool) -> None:
        self.play_button.setChecked(playing)

    def _on_play_toggled(self, playing: bool) -> None:
        self._update_play_text(playing)
        self.play_toggled.emit(playing)

    def _update_play_text(self, playing: bool) -> None:
        self.play_button.setText("■" if playing else "▶")

    def _update_label(self, index: int) -> None:
        if not self._names:
            self.label.setText("")
            return
        self.label.setText(f"{self._names[index]}  ({index + 1} / {len(self._names)})")

    def update_label(self) -> None:
        self._update_label(self.slider.value())

    # --- keypoint slider ---------------------------------------------------------------

    def set_keypoint_frames(self, names: list[str]) -> None:
        """The frames with ``scene.json``; the slider goes to the first one, silently."""
        self._keypoint_names = list(names)
        self.keypoint_slider.blockSignals(True)
        self.keypoint_slider.setRange(0, max(len(names) - 1, 0))
        self.keypoint_slider.setValue(0)
        self.keypoint_slider.blockSignals(False)
        self._update_keypoint_enabled()
        self._update_keypoint_label()

    def set_keypoint_frame(self, index: int) -> None:
        """Move the keypoint slider without emitting ``keypoint_frame_changed``."""
        self.keypoint_slider.blockSignals(True)
        self.keypoint_slider.setValue(index)
        self.keypoint_slider.blockSignals(False)
        self._update_keypoint_label()

    def keypoint_frame(self) -> int:
        return self.keypoint_slider.value()

    def set_keypoints_on(self, on: bool) -> None:
        """Show Keypoints or Show rectangle on: enables the keypoint slider when it has frames."""
        self._keypoints_on = on
        self._update_keypoint_enabled()

    def _update_keypoint_enabled(self) -> None:
        self.keypoint_slider.setEnabled(self._keypoints_on and bool(self._keypoint_names))

    def _on_keypoint_value(self, index: int) -> None:
        self._update_keypoint_label()
        self.keypoint_frame_changed.emit(index)

    def _update_keypoint_label(self) -> None:
        if not self._names:
            text = ""
        elif not self._keypoint_names:
            text = "keypoints: no scene.json"
        else:
            index = self.keypoint_slider.value()
            count = len(self._keypoint_names)
            text = f"keypoints: {self._keypoint_names[index]}  ({index + 1} / {count})"
        self.keypoint_label.setText(text)

    # --- camera focus ------------------------------------------------------------------

    def _focus_slider(self, last: int, value: int, tip: str) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setToolTip(tip)
        slider.setRange(0, last)
        slider.setValue(value)
        slider.setPageStep(10)
        slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        slider.setMaximumWidth(FOCUS_SLIDER_MAX_WIDTH)
        slider.setMinimumWidth(60)
        slider.valueChanged.connect(self._on_focus_value)
        slider.sliderReleased.connect(self.focus_changed)
        return slider

    def set_focus_available(self, available: bool) -> None:
        """Whether the current frame has distances; the checkbox keeps its state."""
        self._focus_available = available
        self._update_focus()

    def is_focus_on(self) -> bool:
        """Checked, and the current frame has distances."""
        return self._focus_available and self.focus_check.isChecked()

    def is_focus_dragged(self) -> bool:
        return self.focus_slider.isSliderDown() or self.spread_slider.isSliderDown()

    def focus_values(self) -> tuple[float, float]:
        """The distance in focus in metres (``inf`` at the end) and the spread around it."""
        return focus_distance(self.focus_slider.value()), spread_factor(self.spread_slider.value())

    def _on_focus_toggled(self, on: bool) -> None:
        self._update_focus()
        self.focus_toggled.emit(on)

    def _on_focus_value(self, _value: int) -> None:
        self._update_focus()
        self.focus_changed.emit()

    def _update_focus(self) -> None:
        focus, spread = self.focus_values()
        self.focus_label.setText(format_metres(focus))
        self.spread_label.setText(format_range(*sharp_range(focus, spread)))
        self.focus_check.setEnabled(self._focus_available)
        on = self.is_focus_on()
        for widget in (self.focus_slider, self.spread_slider, self.focus_label, self.spread_label):
            widget.setEnabled(on)
