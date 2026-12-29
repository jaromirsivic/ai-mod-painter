"""The dialog of the Filter button: which animations the list on the left shows.

Every row of boxes begins with All, which is ticked while nothing in the row is. The tags have
All, or Custom with an expression (``core/tag_expression.py``); Info shows examples of it
(``tag_examples.py``). The list changes only with Apply (``applied``). Below the fields stands
how many animations fit, counted again at every change, or what is wrong with the expression;
then the filter can be neither applied nor saved. The values to choose from are those of the
animations of the open folder.

A filter can be saved under a name (``saved_row.py``); choosing it fills the fields. Saving and
deleting hold at once (``saved_changed``), also when the dialog is cancelled.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from PySide6.QtCore import QDate, Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.animation_filter import (
    MANY_AIRCRAFT,
    AnimationFacts,
    AnimationFilter,
)
from ai_mod_painter.core.tag_expression import TagExpression, TagExpressionError
from ai_mod_painter.ui.saved_row import SavedRow
from ai_mod_painter.ui.tag_examples import TagExamples

YEAR = 2020
"""Of the date fields, which show none: a year with 29 February."""
MAX_PIXELS = 20_000
TYPES_HEIGHT = 130
TYPE_COLUMNS = 3
NO_SIZES = "The size needs the folder with aircraft models (left panel)."
ERROR_STYLE = "color: #d9534f;"


class Choices(QWidget):
    """All, and a box for every value: next to each other, or in a list with columns."""

    changed = Signal()

    def __init__(self, columns: int = 0) -> None:
        super().__init__()
        self._columns = columns
        self.all_box = QCheckBox("All")
        self.all_box.setChecked(True)
        self.all_box.clicked.connect(self._on_all_clicked)
        self.boxes: dict[object, QCheckBox] = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self.all_box, 0, Qt.AlignmentFlag.AlignTop)
        self._holder = QWidget()
        self._grid = QGridLayout(self._holder)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(12)
        if columns:
            self._grid.setVerticalSpacing(2)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFixedHeight(TYPES_HEIGHT)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(self._holder)
            layout.addWidget(scroll, 1)
        else:
            layout.addWidget(self._holder)
            layout.addStretch(1)

    def offer(self, options: Iterable[tuple[object, str]]) -> None:
        """Add the values that are not there yet; the ticks stay."""
        texts = {value: box.text() for value, box in self.boxes.items()} | dict(options)
        if texts.keys() == self.boxes.keys():
            return
        ticked = self.chosen()
        for box in self.boxes.values():
            self._grid.removeWidget(box)
            box.deleteLater()
        self.boxes = {}
        values = (
            texts if all(isinstance(v, int) for v in texts) else sorted(texts, key=str.casefold)
        )
        for number, value in enumerate(values):
            box = QCheckBox(texts[value])
            box.setChecked(value in ticked)
            box.clicked.connect(self._on_clicked)
            self.boxes[value] = box
            row, column = divmod(number, self._columns) if self._columns else (0, number)
            self._grid.addWidget(box, row, column)

    def chosen(self) -> frozenset:
        return frozenset(value for value, box in self.boxes.items() if box.isChecked())

    def choose(self, values: frozenset) -> None:
        self.offer((value, str(value)) for value in values)
        for value, box in self.boxes.items():
            box.setChecked(value in values)
        self.all_box.setChecked(not values)

    def _on_clicked(self) -> None:
        self.all_box.setChecked(not self.chosen())
        self.changed.emit()

    def _on_all_clicked(self) -> None:
        """Ticking All clears the rest; it goes off only by ticking something else."""
        self.choose(frozenset())
        self.changed.emit()


class Range(QWidget):
    """A box that switches a from – to pair of date or time fields on."""

    changed = Signal()

    def __init__(self, make_field, first, last) -> None:
        super().__init__()
        self.box = QCheckBox("from")
        self.first, self.last = make_field(), make_field()
        self._defaults = first, last
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.box, self.first, QLabel("to"), self.last):
            layout.addWidget(widget)
        layout.addStretch(1)
        self.set_values(None)
        self.box.toggled.connect(self._on_toggled)

    def set_values(self, values: tuple | None) -> None:
        self.box.setChecked(values is not None)
        first, last = values if values is not None else self._defaults
        for field, value in ((self.first, first), (self.last, last)):
            if isinstance(field, QDateEdit):
                field.setDate(QDate(YEAR, *value))
            else:
                field.setTime(QTime(*value))
            field.setEnabled(self.box.isChecked())

    def values(self) -> tuple | None:
        if not self.box.isChecked():
            return None
        if isinstance(self.first, QDateEdit):
            dates = self.first.date(), self.last.date()
            return tuple((date.month(), date.day()) for date in dates)
        times = self.first.time(), self.last.time()
        return tuple((time.hour(), time.minute()) for time in times)

    def _on_toggled(self, on: bool) -> None:
        self.first.setEnabled(on)
        self.last.setEnabled(on)
        self.changed.emit()


class TagsField(QWidget):
    """All, or Custom with a field for an expression; Info opens the examples."""

    changed = Signal()
    ALL, CUSTOM = range(2)

    def __init__(self) -> None:
        super().__init__()
        self.combo = QComboBox()
        self.combo.addItems(["All", "Custom"])
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("for example (1 or 2) and not 4")
        self.edit.setClearButtonEnabled(True)
        kept = self.edit.sizePolicy()
        kept.setRetainSizeWhenHidden(True)  # Info stays in its place
        self.edit.setSizePolicy(kept)
        self.edit.hide()
        self.info_button = QPushButton("Info")
        self.info_button.setToolTip("How to write an expression, with examples")
        self.info_button.setAutoDefault(False)
        self.info_button.clicked.connect(self._show_examples)
        self._examples: TagExamples | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.combo)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.info_button)
        self.combo.currentIndexChanged.connect(self._on_mode_changed)
        self.combo.activated.connect(lambda: self.edit.setFocus())  # nothing while it is hidden
        self.edit.textChanged.connect(self.changed)

    def set_expression(self, expression: TagExpression | None) -> None:
        self.edit.setText(expression.text if expression is not None else "")
        self.combo.setCurrentIndex(self.ALL if expression is None else self.CUSTOM)

    def expression(self) -> TagExpression | None:
        """``None`` for All and for an empty field. Raises ``TagExpressionError``."""
        text = self.edit.text().strip()
        if self.combo.currentIndex() == self.ALL or not text:
            return None
        return TagExpression(text)

    def error(self) -> str:
        """What is wrong with the expression; empty when nothing is."""
        try:
            self.expression()
        except TagExpressionError as error:
            return str(error)
        return ""

    def _on_mode_changed(self, mode: int) -> None:
        self.edit.setVisible(mode == self.CUSTOM)
        self.changed.emit()

    def _show_examples(self) -> None:
        """Beside the dialog, which can be used meanwhile."""
        if self._examples is None:
            self._examples = TagExamples(self)
        self._examples.show()
        self._examples.raise_()
        self._examples.activateWindow()


class FilterDialog(QDialog):
    applied = Signal(object)  # AnimationFilter
    saved_changed = Signal(object)  # dict[str, AnimationFilter]
    sizes_needed = Signal()

    def __init__(
        self,
        chosen: AnimationFilter,
        saved: Mapping[str, AnimationFilter],
        can_measure: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Filter")
        self.setModal(True)
        self._facts: list[AnimationFacts] = []
        self._can_measure = can_measure
        self._loading = False
        self._progress = ""
        self._filling = True  # until the fields are there and filled

        self.airports = Choices()
        self.flights = Choices()
        self.main = Choices(TYPE_COLUMNS)
        self.aircraft = Choices(TYPE_COLUMNS)
        self.aircraft.setToolTip("All of the ticked ones must be in the image, others may be")
        self.counts = Choices()
        many = f"{MANY_AIRCRAFT} or more"
        self.counts.offer([*((n, str(n)) for n in range(1, MANY_AIRCRAFT)), (MANY_AIRCRAFT, many)])
        self.width_box, self.height_box = self._make_pixels(), self._make_pixels()
        self.tags = TagsField()
        self.days = Range(self._make_date, (1, 1), (12, 31))
        self.hours = Range(self._make_time, (0, 0), (23, 59))
        self.days.setToolTip("The date in the scene, not that of the render")
        self.hours.setToolTip("The local time in the scene, not that of the render")

        size_row = QHBoxLayout()
        for text, box in (("width", self.width_box), ("height", self.height_box)):
            size_row.addWidget(QLabel(text))
            size_row.addWidget(box)
        size_row.addWidget(QLabel("0 = any" if can_measure else NO_SIZES))
        size_row.addStretch(1)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        rows = (
            ("Airport", self.airports),
            ("Type", self.flights),
            ("Main aircraft", self.main),
            ("Aircraft in image", self.aircraft),
            ("Aircraft count", self.counts),
            ("Main aircraft min.", size_row),
            ("Tags", self.tags),
            ("Date", self.days),
            ("Time", self.hours),
        )
        for row, (text, content) in enumerate(rows):
            grid.addWidget(QLabel(text), row, 0, Qt.AlignmentFlag.AlignTop)
            if isinstance(content, QWidget):
                grid.addWidget(content, row, 1)
                content.changed.connect(self._on_changed)
            else:
                grid.addLayout(content, row, 1)

        self.saved_row = SavedRow(
            "Filter",
            "filter",
            "Saved filters",
            "Choose a saved filter",
            saved,
            lambda: None if self.tags.error() else self.chosen_filter(),
        )
        self.saved_row.chosen.connect(self.show_filter)
        self.saved_row.saved_changed.connect(self.saved_changed)

        self.count_label = QLabel()
        self.clear_button = self._button("Clear", lambda: self.show_filter(AnimationFilter()))
        self.cancel_button = self._button("Cancel", self.reject)
        self.apply_button = self._button("Apply", self._apply)
        self.apply_button.setDefault(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.count_label, 1)
        for button in (self.clear_button, self.cancel_button, self.apply_button):
            buttons.addWidget(button)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(self.saved_row)
        layout.addLayout(grid)
        layout.addStretch(1)
        layout.addLayout(buttons)
        self.resize(720, 0)
        self.show_filter(chosen)

    def _button(self, text: str, clicked) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: clicked())
        return button

    def _make_pixels(self) -> QSpinBox:
        box = QSpinBox()
        box.setRange(0, MAX_PIXELS)
        box.setSuffix(" px")
        box.setEnabled(self._can_measure)
        box.setKeyboardTracking(False)
        box.valueChanged.connect(self._on_changed)
        return box

    def _make_date(self) -> QDateEdit:
        field = QDateEdit()
        field.setDisplayFormat("d. M.")
        field.setDateRange(QDate(YEAR, 1, 1), QDate(YEAR, 12, 31))
        field.setMinimumWidth(90)
        field.dateChanged.connect(self._on_changed)
        return field

    def _make_time(self) -> QTimeEdit:
        field = QTimeEdit()
        field.setDisplayFormat("HH:mm")
        field.setMinimumWidth(90)
        field.timeChanged.connect(self._on_changed)
        return field

    # --- the filter --------------------------------------------------------------------

    def chosen_filter(self) -> AnimationFilter:
        """Raises ``TagExpressionError`` while the tags have an error."""
        return AnimationFilter(
            airports=self.airports.chosen(),
            flights=self.flights.chosen(),
            main=self.main.chosen(),
            aircraft=self.aircraft.chosen(),
            counts=self.counts.chosen(),
            min_width=self.width_box.value(),
            min_height=self.height_box.value(),
            tags=self.tags.expression(),
            days=self.days.values(),
            hours=self.hours.values(),
        )

    def show_filter(self, chosen: AnimationFilter) -> None:
        self._filling = True
        self.airports.choose(chosen.airports)
        self.flights.choose(chosen.flights)
        self.main.choose(chosen.main)
        self.aircraft.choose(chosen.aircraft)
        self.counts.choose(chosen.counts)
        self.width_box.setValue(chosen.min_width)
        self.height_box.setValue(chosen.min_height)
        self.tags.set_expression(chosen.tags)
        self.days.set_values(chosen.days)
        self.hours.set_values(chosen.hours)
        self._filling = False
        self._on_changed()

    def _on_changed(self) -> None:
        if self._filling:
            return
        self.saved_row.show_current()
        error = self.tags.error()
        self.apply_button.setEnabled(not error)
        if not error and self.chosen_filter().needs_sizes() and self._can_measure:
            self.sizes_needed.emit()
        self._show_count()

    def _apply(self) -> None:
        for field in (self.width_box, self.height_box):
            field.interpretText()  # a number typed, but not left yet
        self.applied.emit(self.chosen_filter())
        self.accept()

    # --- the animations ----------------------------------------------------------------

    def set_facts(self, facts: Sequence[AnimationFacts]) -> None:
        """What is known of every animation; it brings the values to choose from."""
        self._facts = list(facts)
        self._loading = False
        types = {name for known in facts for name in known.aircraft or ()}
        self.airports.offer((v, v) for v in {f.airport for f in facts} if v)
        self.flights.offer((v, v) for v in {f.flight for f in facts} if v)
        self.main.offer((name, name) for name in types)
        self.aircraft.offer((name, name) for name in types)
        self._show_count()

    def set_progress(self, done: int, total: int) -> None:
        self._loading = True
        self._progress = f"Reading the animations… {done} / {total}"
        self._show_count()

    def _show_count(self) -> None:
        """How many fit; before that how far the reading is, and first of all an error."""
        error = self.tags.error()
        self.count_label.setStyleSheet(ERROR_STYLE if error else "")
        if error:
            text = f"Tags: {error}"
        elif self._loading:
            text = self._progress
        else:
            chosen = self.chosen_filter()
            count = sum(chosen.matches(facts) for facts in self._facts)
            text = f"Matches {count} of {len(self._facts)}"
        self.count_label.setText(text)
