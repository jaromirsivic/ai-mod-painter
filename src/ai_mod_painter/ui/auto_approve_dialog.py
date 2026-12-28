"""The dialog of the Auto Approve button: the limits, then the progress, then the summary.

The animations are decided on a worker thread (``core/auto_approve.py``) and not shown meanwhile,
which is much faster. Stop, Esc and closing the dialog end it after the animation it is on; what
is decided by then stays. ``done_with`` brings the summary, also of a stopped run.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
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

from ai_mod_painter.core.auto_approve import MAX_PIXELS, AutoApprover, Limits, Summary

REPORT_SECONDS = 0.05
"""The progress is shown at most this often."""


class _Run(QRunnable):
    def __init__(self, work: Callable[[], None]) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        self._work()


def describe(summary: Summary) -> str:
    """The summary as text, with the names of the animations to look at."""
    lines = [
        f"Approved: {summary.approved}",
        f"Marked for deletion: {summary.rejected}",
    ]
    if summary.not_judged:
        lines.append(f"Not judged, still gray: {len(summary.not_judged)}")
    if summary.without_aircraft:
        lines += ["", "Marked because no aircraft is in the image:", *summary.without_aircraft]
    for title, entries in (
        ("Approved without a prompt:", summary.without_prompt),
        ("Not judged:", summary.not_judged),
        ("Marked, but the prompt is still in the queue:", summary.still_queued),
    ):
        if entries:
            lines += ["", title, *(f"{name}: {why}" for name, why in entries)]
    return "\n".join(lines)


class AutoApproveDialog(QDialog):
    done_with = Signal(object)  # Summary
    _reported = Signal(int, int, int)  # done, approved, marked
    _ended = Signal(object, str)  # Summary or None, error

    def __init__(
        self,
        limits: Limits,
        make_approver: Callable[[Limits], AutoApprover],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Auto Approve")
        self.setModal(True)
        self._make_approver = make_approver
        self._animations: list[Path] | None = None
        self._running = False
        self._stop = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._reported.connect(self._on_reported)
        self._ended.connect(self._on_ended)

        self.boxes: dict[str, QSpinBox] = {}
        for name in ("width", "height", "top", "right", "bottom", "left"):
            self.boxes[name] = self._make_box(MAX_PIXELS, " px", getattr(limits, name))
        self.boxes["percent"] = self._make_box(100, " %", limits.percent)

        self.form = QWidget()
        grid = QGridLayout(self.form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        rows = (
            (
                "Small aircraft up to",
                (self.boxes["width"], "x", self.boxes["height"], "must be entirely inside"),
            ),
            ("Overflow at most", (self.boxes["percent"], "of the rectangle of a larger one")),
            (
                "Max overflow",
                [
                    w
                    for side in ("top", "right", "bottom", "left")
                    for w in (side, self.boxes[side])
                ],
            ),
        )
        for row, (title, content) in enumerate(rows):
            grid.addWidget(QLabel(title), row, 0)
            line = QHBoxLayout()
            for part in content:
                line.addWidget(QLabel(part) if isinstance(part, str) else part)
            line.addStretch(1)
            grid.addLayout(line, row, 1)

        self.count_label = QLabel()
        self.progress = QProgressBar()
        self.progress.hide()
        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMinimumHeight(200)
        self.summary.hide()

        self.start_button = QPushButton("Auto Approve")
        self.start_button.setDefault(True)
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
        layout.addWidget(self.count_label)
        layout.addWidget(self.progress)
        layout.addWidget(self.summary)
        layout.addLayout(buttons)
        self.set_animations(None)

    @staticmethod
    def _make_box(highest: int, suffix: str, value: int) -> QSpinBox:
        box = QSpinBox()
        box.setRange(0, highest)
        box.setSuffix(suffix)
        box.setValue(value)
        box.setAlignment(Qt.AlignmentFlag.AlignRight)
        return box

    def limits(self) -> Limits:
        for box in self.boxes.values():
            box.interpretText()  # a number typed, but not left yet
        return Limits(**{name: box.value() for name, box in self.boxes.items()})

    def set_animations(self, animations: Sequence[Path] | None) -> None:
        """The animations to decide about; ``None`` while that is not known yet."""
        if self._running or not self.start_button.isVisibleTo(self):
            return
        self._animations = None if animations is None else list(animations)
        count = len(self._animations or ())
        self.start_button.setEnabled(count > 0)
        if animations is None:
            self.count_label.setText("Counting the animations…")
        else:
            self.count_label.setText(f"{count} animation{'s' if count != 1 else ''} to decide")

    # --- the run -----------------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running or not self._animations:
            return
        animations = self._animations
        approver = self._make_approver(self.limits())
        self._running, self._stop = True, False
        self.form.setEnabled(False)
        self.start_button.hide()
        self.close_button.setText("Stop")
        self.progress.setRange(0, len(animations))
        self.progress.setValue(0)
        self.progress.show()
        self._on_reported(0, 0, 0)
        shown = 0.0

        def report(summary: Summary) -> None:
            nonlocal shown
            if monotonic() - shown >= REPORT_SECONDS:
                shown = monotonic()
                self._reported.emit(summary.done, summary.approved, summary.rejected)

        def work() -> None:
            try:
                summary = approver.run(animations, report, lambda: self._stop)
            except Exception as error:  # shown in the dialog
                self._ended.emit(None, f"{type(error).__name__}: {error}")
            else:
                self._ended.emit(summary, "")

        self._pool.start(_Run(work))

    def reject(self) -> None:
        """Cancel, Close or Esc; while it runs only a stop, and the summary follows."""
        if self._running:
            self._stop = True
            self.close_button.setEnabled(False)
            return
        super().reject()

    def shutdown(self) -> None:
        """The application ends: stop and wait for the animation it is on."""
        self._stop = True
        self._pool.waitForDone()

    def _on_reported(self, done: int, approved: int, marked: int) -> None:
        self.progress.setValue(done)
        total = self.progress.maximum()
        self.count_label.setText(
            f"{done} / {total}: {approved} approved, {marked} marked for deletion"
        )

    def _on_ended(self, summary: Summary | None, error: str) -> None:
        self._running = False
        self.close_button.setText("Close")
        self.close_button.setEnabled(True)
        self.close_button.setDefault(True)
        self.summary.show()
        if summary is None:
            self.count_label.setText("Auto Approve failed. Press Reload to see what is decided.")
            self.summary.setPlainText(error)
            return
        self._on_reported(summary.done, summary.approved, summary.rejected)
        state = "Stopped" if summary.stopped else "Done"
        self.count_label.setText(f"{state}: {summary.done} of {self.progress.maximum()} animations")
        self.summary.setPlainText(describe(summary))
        self.done_with.emit(summary)
