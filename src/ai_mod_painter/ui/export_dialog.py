"""The dialog of Export → Export…: where to, how well and which of the listed animations.

As soon as the animations are known, the aircraft models are checked on a worker thread
(``core/export.py``), so that a missing file shows at once and not in the result. Export stays
disabled until that is done, and while a model with a problem is used by an animation in the
range. Until Export is pressed nothing is written.

The export runs on the worker thread too, which shares it among processes. Stop, Esc and closing
the dialog finish the animations being exported and start no more.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from enum import Enum, auto
from pathlib import Path
from time import monotonic
from typing import Any

from PySide6.QtCore import QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.export import (
    LOG_FILE,
    ModelCheck,
    Options,
    Quality,
    Summary,
    exported_names,
    free_bytes,
    target_problem,
)
from ai_mod_painter.core.export_index import index_problem

REPORT_SECONDS = 0.05
"""The progress is shown at most this often."""
PROBLEM_COLOR = "#e05545"
WARNING_COLOR = "#d99a2b"
LOSSY, LOSSLESS = range(2)
SHOWN_MODELS = 8
"""Of more models with a problem than this only the first are named."""


class _Run(QRunnable):
    def __init__(self, work: Callable[[], None]) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        self._work()


class QualityRow:
    """Lossy or Lossless, and how well when lossy."""

    def __init__(self, quality: Quality, changed: Callable[[], None]) -> None:
        self.kind = QComboBox()
        self.kind.addItems(["Lossy", "Lossless"])
        self.kind.setCurrentIndex(LOSSLESS if quality.lossless else LOSSY)
        self.percent = QSpinBox()
        self.percent.setRange(1, 100)
        self.percent.setSuffix(" %")
        self.percent.setValue(quality.percent)
        self.percent.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.percent.setEnabled(not quality.lossless)
        self.kind.currentIndexChanged.connect(lambda index: self.percent.setEnabled(index == LOSSY))
        self.kind.currentIndexChanged.connect(changed)

    def quality(self) -> Quality:
        return Quality(self.kind.currentIndex() == LOSSLESS, self.percent.value())


class Phase(Enum):
    WAITING = auto()
    """For the list of the animations."""
    CHECKING = auto()
    READY = auto()
    EXPORTING = auto()
    DONE = auto()


def _animations(count: int) -> str:
    return f"{count} animation" if count == 1 else f"{count} animations"


def describe_models(check: ModelCheck, animations: Sequence[Path]) -> tuple[str, bool]:
    """What is wrong with the models, and whether one of these animations uses such a model."""
    uses = check.uses(animations)
    lines = [
        f"{check.problems[model]} (used by {_animations(count)})" for model, count in uses.items()
    ]
    lines += [
        f"{problem} (not used here)" for m, problem in check.problems.items() if m not in uses
    ]
    if len(lines) > SHOWN_MODELS:
        lines[SHOWN_MODELS:] = [f"and {len(lines) - SHOWN_MODELS} more"]
    return "\n".join(lines), bool(uses)


def describe(summary: Summary) -> str:
    lines = [text for text in (summary.problem, summary.viewer_problem) if text]
    lines += [f"Exported: {summary.exported}", f"Not exported: {len(summary.skipped)}"]
    if summary.skipped:
        lines += ["", *(f"{name}: {why}" for name, why in summary.skipped)]
    if summary.filled:
        lines += ["", f"Photos filled up to the whole size: {summary.filled}"]
        lines += [f"{name}: {what}" for name, what in summary.much_filled]
    return "\n".join(lines)


Report = Callable[[Any], None]
IsCancelled = Callable[[], bool]


class ExportDialog(QDialog):
    confirmed = Signal(object)  # Options
    _reported = Signal(int, str)  # done, text
    _ended = Signal(object, str)  # ModelCheck, Summary or None; error

    def __init__(
        self,
        options: Options,
        sources: Sequence[Path],
        check: Callable[[Sequence[Path], Report, IsCancelled], ModelCheck],
        export: Callable[[Sequence[Path], Options, str, Report, IsCancelled], Summary],
        parent: QWidget | None = None,
    ) -> None:
        """``check`` and ``export`` are called on a worker thread.

        Nothing may be exported into the folders in ``sources``.
        """
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.setModal(True)
        self.setMinimumWidth(640)
        self._sources, self._check, self._export = tuple(sources), check, export
        self._phase = Phase.WAITING
        self._animations: list[Path] = []
        self._models: ModelCheck | None = None
        """The result of the check; ``None`` until it is done."""
        self._names: frozenset[str] = frozenset()
        """The animations in the target."""
        self._index_problem = ""
        self._stop = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._reported.connect(self._on_reported)
        self._ended.connect(self._on_ended)

        self.target = QLineEdit(options.target)
        self.target.setPlaceholderText("Folder to export to")
        self.target.textChanged.connect(self._on_target_changed)
        self.browse_button = QPushButton("…")
        self.browse_button.setAutoDefault(False)
        self.browse_button.setFixedWidth(36)
        self.browse_button.clicked.connect(self.browse)

        self.photo = QualityRow(options.photo, self._update)
        self.depth = QualityRow(options.depth, self._update)
        self.mask = QualityRow(options.mask, self._update)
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
        rows: tuple[tuple[str, tuple[QWidget | str, ...]], ...] = (
            ("Folder", (self.target, self.browse_button)),
            ("render-photo.png", (self.photo.kind, self.photo.percent)),
            ("render.z.png", (self.depth.kind, self.depth.percent)),
            ("Mask", (self.mask.kind, self.mask.percent)),
            ("Animations", ("From", self.first, "To", self.last)),
        )
        for row, (title, content) in enumerate(rows):
            grid.addWidget(QLabel(title), row, 0)
            line = QHBoxLayout()
            for part in content:
                line.addWidget(QLabel(part) if isinstance(part, str) else part)
            if row:
                line.addStretch(1)
            grid.addLayout(line, row, 1)

        self.warning_label = self._make_label(WARNING_COLOR)
        self.warning_label.setText(
            "A lossy render.z or mask is no longer exact: distances can be wrong by kilometres "
            "and the colors of the aircraft differ from the palette."
        )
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

        # Not the default button: Enter after a typed number must not replace any folder.
        self.export_button = QPushButton("Export")
        self.export_button.setAutoDefault(False)
        self.export_button.clicked.connect(self.export)
        self.close_button = QPushButton("Cancel")
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(self.form)
        layout.addWidget(self.warning_label)
        layout.addLayout(models)
        layout.addWidget(self.problem_label)
        layout.addWidget(self.info_label)
        layout.addWidget(self.count_label)
        layout.addWidget(self.progress)
        layout.addWidget(self.summary)
        layout.addLayout(buttons)
        self._on_target_changed()

    @staticmethod
    def _make_label(color: str) -> QLabel:
        label = QLabel()
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if color:
            label.setStyleSheet(f"color: {color};")
        label.hide()
        return label

    @property
    def phase(self) -> Phase:
        return self._phase

    def options(self) -> Options:
        qualities = (row.quality() for row in (self.photo, self.depth, self.mask))
        return Options(self.target.text().strip(), *qualities)

    def chosen(self) -> list[Path]:
        """The animations from … to …, both included."""
        if self.first.value() < 1:
            return []
        return self._animations[self.first.value() - 1 : self.last.value()]

    def browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose the folder to export to", self.target.text()
        )
        if chosen:
            self.target.setText(str(Path(chosen)))

    # --- before the export -------------------------------------------------------------

    def set_animations(self, animations: Sequence[Path]) -> None:
        """The animations listed, once they are known: check their models."""
        if self._phase is not Phase.WAITING:
            return
        self._animations = list(animations)
        total = len(self._animations)
        if not total:
            self.count_label.setText("0 animations to export")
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

    def _on_target_changed(self) -> None:
        self._names = exported_names(self.target.text())
        self._index_problem = index_problem(self.target.text())
        self._update()

    def _update(self) -> None:
        """Say what would happen and what is in the way."""
        if self._phase in (Phase.EXPORTING, Phase.DONE):
            return
        options, chosen = self.options(), self.chosen()
        self.warning_label.setVisible(not (options.depth.lossless and options.mask.lossless))

        text, are_used = "", False
        if self._models is not None:
            text, are_used = describe_models(self._models, chosen)
        self.models_label.setText(text)
        self.models_label.setStyleSheet(f"color: {PROBLEM_COLOR if are_used else WARNING_COLOR};")
        self.models_label.setVisible(bool(text))
        self.check_button.setVisible(bool(text))

        problem = target_problem(options.target, self._sources) or self._index_problem
        if not problem and self._animations and not chosen:
            problem = "From is after To"
        self.problem_label.setText(problem)
        self.problem_label.setVisible(bool(problem))

        info = ""
        if not problem and chosen:
            replaced = sum(1 for a in chosen if a.name.casefold() in self._names)
            info = f"{_animations(len(chosen))} to export"
            if replaced:
                info += f", {replaced} of the folders exist and will be deleted and made again"
            free = free_bytes(options.target)
            if free is not None:
                info += f". Free space: {free / 1e9:.1f} GB"
        self.info_label.setText(info)
        self.info_label.setVisible(bool(info))
        self.export_button.setEnabled(
            self._phase is Phase.READY and bool(chosen) and not problem and not are_used
        )

    # --- the export --------------------------------------------------------------------

    def export(self) -> None:
        self._on_target_changed()  # it may have changed on the disk
        if not self.export_button.isEnabled():
            return
        options, chosen, total = self.options(), self.chosen(), len(self.chosen())
        self._phase = Phase.EXPORTING
        self.form.setEnabled(False)
        self.export_button.hide()
        self.check_button.hide()
        self.info_label.hide()
        self.close_button.setText("Stop")
        self.confirmed.emit(options)
        title = f"Animations {self.first.value()} to {self.last.value()} of the {{}} listed"
        title = title.format(len(self._animations))
        self._run(
            total,
            lambda report: self._export(chosen, options, title, report, lambda: self._stop),
            lambda summary: (
                f"{summary.done} / {total}: {summary.exported} exported, "
                f"{len(summary.skipped)} not exported"
            ),
        )

    # --- the worker thread -------------------------------------------------------------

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
                self._ended.emit(None, f"{type(error).__name__}: {error}")
            else:
                self._ended.emit(result, "")

        self._pool.start(_Run(run))

    def reject(self) -> None:
        """Cancel, Close or Esc; while the worker runs only a stop, ``_on_ended`` follows."""
        if self._phase in (Phase.CHECKING, Phase.EXPORTING):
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

    def _on_ended(self, result: ModelCheck | Summary | None, error: str) -> None:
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
        self._phase = Phase.DONE
        self.export_button.hide()
        self.close_button.setText("Close")
        self.close_button.setEnabled(True)
        self.close_button.setDefault(True)
        self.summary.show()
        if result is None:
            self.count_label.setText("Export failed")
            self.summary.setPlainText(error)
            return
        self.progress.setValue(result.done)
        state = "Stopped" if result.stopped else "Done"
        self.count_label.setText(
            f"{state}: {result.done} of {_animations(self.progress.maximum())}. "
            f"The list is also in {LOG_FILE}."
        )
        self.summary.setPlainText(describe(result))
