"""What the dialogs of Export and Compress share: which of the animations listed to work on.

As soon as the animations are known, the aircraft models are checked on a worker thread
(``check_models`` in ``core/export.py``), so that a missing file shows at once and not in the
result. The start button stays disabled until that is done, and while a model with a problem is used
by an animation in the range. Until it is pressed nothing is written.

The work runs on the worker thread too, which shares it among processes. Stop, Esc and closing the
dialog finish the animations being worked on and start no more. How the images are packed is shown,
but cannot be changed; only the stride of ``z.jxl`` can.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from enum import Enum, auto
from pathlib import Path
from time import monotonic
from typing import Any

from PySide6.QtCore import QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.depth import MAX_STRIDE
from ai_mod_painter.core.export import ModelCheck
from ai_mod_painter.core.frame_pictures import Quality

REPORT_SECONDS = 0.05
"""The progress is shown at most this often."""
PROBLEM_COLOR = "#e05545"
WARNING_COLOR = "#d99a2b"
SHOWN_MODELS = 8
"""Of more models with a problem than this only the first are named."""

Report = Callable[[Any], None]
IsCancelled = Callable[[], bool]
Check = Callable[[Sequence[Path], Report, IsCancelled], ModelCheck]
Row = tuple[str, tuple[QWidget | str, ...]]
"""The title of a row of the form and what stands in it."""


class _Run(QRunnable):
    def __init__(self, work: Callable[[], None]) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        self._work()


class Phase(Enum):
    WAITING = auto()
    """For the list of the animations."""
    CHECKING = auto()
    READY = auto()
    RUNNING = auto()
    DONE = auto()


def quality_row(title: str, quality: Quality) -> Row:
    """Lossy or Lossless and the percent of an image, to be read only."""
    kind = QComboBox()
    kind.addItem("Lossless" if quality.lossless else "Lossy")
    percent = QSpinBox()
    percent.setRange(1, 100)
    percent.setSuffix(" %")
    percent.setValue(quality.percent)
    percent.setAlignment(Qt.AlignmentFlag.AlignRight)
    for widget in (kind, percent):
        widget.setMinimumWidth(90)
        widget.setEnabled(False)
    return title, (kind, percent)


class StrideBox(QSpinBox):
    """Every how many pixels ``z.jxl`` has one of the depth image."""

    def __init__(self, stride: int) -> None:
        super().__init__()
        self.setRange(1, MAX_STRIDE)
        self.setValue(stride)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(90)
        self.setToolTip(
            "Every n-th pixel of every n-th row is stored, 1 stores all of them. "
            "The distances between them are computed when the image is read."
        )


def stride_row(box: StrideBox) -> Row:
    """To be changed, unlike how the images are packed."""
    return "z.jxl, every n-th pixel", (box,)


def condition_row(text: str, tip: str) -> Row:
    """A condition an animation must meet, to be read only."""
    box = QCheckBox(text)
    box.setToolTip(tip)
    box.setChecked(True)
    box.setEnabled(False)
    return "", (box,)


def count_text(count: int) -> str:
    return f"{count} animation" if count == 1 else f"{count} animations"


def describe_models(check: ModelCheck, animations: Sequence[Path]) -> tuple[str, bool]:
    """What is wrong with the models, and whether one of these animations uses such a model."""
    uses = check.uses(animations)
    lines = [
        f"{check.problems[model]} (used by {count_text(count)})" for model, count in uses.items()
    ]
    lines += [
        f"{problem} (not used here)" for m, problem in check.problems.items() if m not in uses
    ]
    if len(lines) > SHOWN_MODELS:
        lines[SHOWN_MODELS:] = [f"and {len(lines) - SHOWN_MODELS} more"]
    return "\n".join(lines), bool(uses)


class AnimationsDialog(QDialog):
    ended = Signal()
    """The work is over, also when it was stopped or failed."""
    _reported = Signal(int, str)  # done, text
    _finished = Signal(object, str)  # ModelCheck, the summary or None; error

    def __init__(
        self, name: str, rows: Sequence[Row], check: Check, parent: QWidget | None = None
    ) -> None:
        """``name`` is that of the work: the title and the start button. ``check`` is called on a
        worker thread. ``rows`` stand above the range."""
        super().__init__(parent)
        self.setWindowTitle(name)
        self.setModal(True)
        self.setMinimumWidth(640)
        self._name, self._check = name, check
        self._phase = Phase.WAITING
        self._animations: list[Path] = []
        self._models: ModelCheck | None = None
        """The result of the check; ``None`` until it is done."""
        self._stop = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._reported.connect(self._on_reported)
        self._finished.connect(self._on_finished)

        self.first, self.last = QSpinBox(), QSpinBox()
        for box in (self.first, self.last):
            box.setRange(0, 0)
            box.setAlignment(Qt.AlignmentFlag.AlignRight)
            box.setMinimumWidth(90)
            box.valueChanged.connect(self._update)

        self.form = QWidget()
        grid = QGridLayout(self.form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        range_row: Row = ("Animations", ("From", self.first, "To", self.last))
        for number, (title, content) in enumerate((*rows, range_row)):
            line = QHBoxLayout()
            for part in content:
                line.addWidget(QLabel(part) if isinstance(part, str) else part)
            if not any(part.sizePolicy().expandingDirections() for part in _widgets(content)):
                line.addStretch(1)
            if title:
                grid.addWidget(QLabel(title), number, 0)
                grid.addLayout(line, number, 1)
            else:
                grid.addLayout(line, number, 0, 1, 2)

        self.models_label = self._make_label(PROBLEM_COLOR)
        self.check_button = QPushButton("Check again")
        self.check_button.setAutoDefault(False)
        self.check_button.clicked.connect(self.check_models)
        self.check_button.hide()
        models = QHBoxLayout()
        models.addWidget(self.models_label, 1)
        models.addWidget(self.check_button, 0, Qt.AlignmentFlag.AlignTop)
        self.problem_label = self._make_label(PROBLEM_COLOR)
        self.info_label = self._make_label("")
        self.count_label = QLabel("Counting the animations…")
        self.count_label.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.hide()
        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMinimumHeight(200)
        self.summary.hide()

        # Not the default button: Enter after a typed number must not start anything.
        self.start_button = QPushButton(name)
        self.start_button.setAutoDefault(False)
        self.start_button.clicked.connect(self.start)
        self.close_button = QPushButton("Cancel")
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(self.form)
        layout.addLayout(models)
        layout.addWidget(self.problem_label)
        layout.addWidget(self.info_label)
        layout.addWidget(self.count_label)
        layout.addWidget(self.progress)
        layout.addWidget(self.summary)
        layout.addLayout(buttons)

    @staticmethod
    def _make_label(color: str) -> QLabel:
        label = QLabel()
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if color:
            label.setStyleSheet(f"color: {color};")
        label.hide()
        return label

    # --- what each dialog says for itself ----------------------------------------------

    def _look_again(self) -> None:
        """Before the start: what is on the disk may have changed."""

    def _problem(self) -> str:
        """What else is in the way, or nothing."""
        return ""

    def _info(self, chosen: Sequence[Path]) -> str:
        """What would happen to the animations in the range."""
        raise NotImplementedError

    def _is_confirmed(self, chosen: Sequence[Path]) -> bool:
        return True

    def _work(self, chosen: Sequence[Path], report: Report, is_cancelled: IsCancelled) -> Any:
        """Do it, on the worker thread. The summary has ``done`` and ``stopped``."""
        raise NotImplementedError

    def _describe_progress(self, summary: Any, total: int) -> str:
        """Called on the worker thread."""
        raise NotImplementedError

    def _describe(self, summary: Any) -> str:
        raise NotImplementedError

    def _end_note(self) -> str:
        """Behind the line that says how many are done."""
        return ""

    # --- before the start --------------------------------------------------------------

    @property
    def phase(self) -> Phase:
        return self._phase

    def chosen(self) -> list[Path]:
        """The animations from … to …, both included."""
        if self.first.value() < 1:
            return []
        return self._animations[self.first.value() - 1 : self.last.value()]

    def set_animations(self, animations: Sequence[Path]) -> None:
        """The animations listed, once they are known: check their models."""
        if self._phase is not Phase.WAITING:
            return
        self._animations = list(animations)
        total = len(self._animations)
        if not total:
            self.count_label.setText(f"0 animations to {self._name.lower()}")
            return
        for box, value in ((self.first, 1), (self.last, total)):
            box.blockSignals(True)
            box.setRange(1, total)
            box.setValue(value)
            box.blockSignals(False)
        self.check_models()

    def check_models(self) -> None:
        if self._phase not in (Phase.WAITING, Phase.READY) or not self._animations:
            return
        self._phase = Phase.CHECKING
        self._models = None
        animations, total = self._animations, len(self._animations)
        self._run(
            total,
            lambda report: self._check(animations, report, lambda: self._stop),
            lambda check: f"Checking the aircraft models: {check.done} / {total}",
        )
        self._update()

    def _update(self) -> None:
        """Say what would happen and what is in the way."""
        if self._phase in (Phase.RUNNING, Phase.DONE):
            return
        chosen = self.chosen()
        text, are_used = "", False
        if self._models is not None:
            text, are_used = describe_models(self._models, chosen)
        self.models_label.setText(text)
        self.models_label.setStyleSheet(f"color: {PROBLEM_COLOR if are_used else WARNING_COLOR};")
        self.models_label.setVisible(bool(text))
        self.check_button.setVisible(bool(text))

        problem = self._problem()
        if not problem and self._animations and not chosen:
            problem = "From is after To"
        self.problem_label.setText(problem)
        self.problem_label.setVisible(bool(problem))

        info = self._info(chosen) if chosen and not problem else ""
        self.info_label.setText(info)
        self.info_label.setVisible(bool(info))
        self.start_button.setEnabled(
            self._phase is Phase.READY and bool(chosen) and not problem and not are_used
        )

    # --- the work ----------------------------------------------------------------------

    def start(self) -> None:
        self._look_again()
        if not self.start_button.isEnabled():
            return
        chosen = self.chosen()
        if not self._is_confirmed(chosen):
            return
        self._phase = Phase.RUNNING
        self.form.setEnabled(False)
        self.start_button.hide()
        self.check_button.hide()
        self.info_label.hide()
        self.close_button.setText("Stop")
        self._run(
            len(chosen),
            lambda report: self._work(chosen, report, lambda: self._stop),
            lambda summary: self._describe_progress(summary, len(chosen)),
        )

    def _run(
        self, total: int, work: Callable[[Report], object], describe_progress: Callable[[Any], str]
    ) -> None:
        self.count_label.setText(f"0 / {total}")
        self.count_label.show()
        self.progress.setRange(0, total)
        self.progress.setValue(0)
        self.progress.show()
        shown = 0.0

        def report(result: Any) -> None:
            nonlocal shown
            if monotonic() - shown >= REPORT_SECONDS:
                shown = monotonic()
                self._reported.emit(result.done, describe_progress(result))

        def run() -> None:
            try:
                result = work(report)
            except Exception as error:  # shown in the dialog
                self._finished.emit(None, f"{type(error).__name__}: {error}")
            else:
                self._finished.emit(result, "")

        self._pool.start(_Run(run))

    def reject(self) -> None:
        """Cancel, Close or Esc; while the worker runs only a stop, ``_on_finished`` follows."""
        if self._phase in (Phase.CHECKING, Phase.RUNNING):
            self._stop = True
            self.close_button.setEnabled(False)
            return
        super().reject()

    def shutdown(self) -> None:
        """The application ends: stop and wait for the animations it is on."""
        self._stop = True
        self._pool.waitForDone()

    def _on_reported(self, done: int, text: str) -> None:
        self.progress.setValue(done)
        self.count_label.setText(text)

    def _on_finished(self, result: Any, error: str) -> None:
        if self._phase is Phase.CHECKING and self._stop:
            self._phase = Phase.DONE
            super().reject()
            return
        if isinstance(result, ModelCheck):
            self._phase = Phase.READY
            self._models = result
            self.progress.hide()
            text = "The aircraft models are complete."
            if result.problems:
                text = "Some aircraft models are not complete."
            self.count_label.setText(text)
            self._update()
            return
        was_running = self._phase is Phase.RUNNING
        self._phase = Phase.DONE
        self.start_button.hide()
        self.close_button.setText("Close")
        self.close_button.setEnabled(True)
        self.close_button.setDefault(True)
        self.summary.show()
        if result is None:
            self.count_label.setText(f"{self._name} failed")
            self.summary.setPlainText(error)
        else:
            self.progress.setValue(result.done)
            state = "Stopped" if result.stopped else "Done"
            total = count_text(self.progress.maximum())
            self.count_label.setText(f"{state}: {result.done} of {total}.{self._end_note()}")
            self.summary.setPlainText(self._describe(result))
        if was_running:
            self.ended.emit()


def _widgets(content: Sequence[QWidget | str]) -> list[QWidget]:
    return [part for part in content if isinstance(part, QWidget)]
