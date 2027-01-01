"""The dialog of the Auto Approve button: first what would be decided, then the decision.

As soon as the animations are known, they are measured on a worker thread
(``core/auto_approve.py``). Then the dialog says how many would be approved and how many marked for
deletion, and counts again whenever a limit changes; the rectangles are kept, so that takes no
time. Until the button with the numbers is pressed nothing is written, and Cancel, Esc and closing
the dialog leave everything as it was.

The decisions are stored on the worker thread too. Stop, Esc and closing the dialog end that after
the animation it is on; what is decided by then stays. ``done_with`` brings the summary, also of a
stopped run. The animations are not shown meanwhile, which is much faster.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from enum import Enum, auto
from pathlib import Path
from time import monotonic
from typing import Any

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

from ai_mod_painter.core.auto_approve import (
    MAX_PIXELS,
    NO_AIRCRAFT,
    Decision,
    Limits,
    Measurement,
    Summary,
    decide,
)

REPORT_SECONDS = 0.05
"""The progress is shown at most this often."""


class _Run(QRunnable):
    def __init__(self, work: Callable[[], None]) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        self._work()


def _sections(*sections: tuple[str, list[str]]) -> list[str]:
    """Titles with their lines; nothing for a title without any."""
    return [line for title, lines in sections if lines for line in ("", title, *lines)]


def _named(entries: Sequence[tuple[str, str]]) -> list[str]:
    return [f"{name}: {why}" for name, why in entries]


NO_AIRCRAFT_TITLE = "Marked because no aircraft is in the image:"


def describe_preview(decisions: Sequence[Decision], not_judged: Sequence[tuple[str, str]]) -> str:
    """What would be decided, with the names of the animations to look at."""
    marked = sum(1 for d in decisions if d.why)
    lines = [
        f"Will be approved: {len(decisions) - marked}",
        f"Will be marked for deletion: {marked}",
    ]
    if not_judged:
        lines.append(f"Cannot be judged, stay gray: {len(not_judged)}")
    empty = [d.measured.animation.name for d in decisions if d.why == NO_AIRCRAFT]
    lines += _sections((NO_AIRCRAFT_TITLE, empty), ("Not judged:", _named(not_judged)))
    return "\n".join(lines)


def describe(summary: Summary, not_judged: Sequence[tuple[str, str]]) -> str:
    """The summary as text, with the names of the animations to look at."""
    lines = [
        f"Approved: {summary.approved}",
        f"Marked for deletion: {summary.rejected}",
    ]
    if not_judged:
        lines.append(f"Not judged, still gray: {len(not_judged)}")
    lines += _sections(
        (NO_AIRCRAFT_TITLE, summary.without_aircraft),
        ("Approved without a prompt:", _named(summary.without_prompt)),
        (
            "Queued, but the prompt does not say all of the scene:",
            _named(summary.incomplete_prompts),
        ),
        ("Not judged:", _named(not_judged)),
        ("Left as they were:", _named(summary.not_changed)),
        ("Marked, but the prompt is still in the queue:", _named(summary.still_queued)),
    )
    return "\n".join(lines)


class Phase(Enum):
    WAITING = auto()
    """For the list of the animations."""
    MEASURING = auto()
    PREVIEW = auto()
    APPLYING = auto()
    DONE = auto()


Report = Callable[[Any], None]
IsCancelled = Callable[[], bool]


class AutoApproveDialog(QDialog):
    confirmed = Signal(object)  # Limits
    done_with = Signal(object)  # Summary
    _reported = Signal(int, str)  # done, text
    _ended = Signal(object, str)  # Measurement, Summary or None; error

    def __init__(
        self,
        limits: Limits,
        measure: Callable[[Sequence[Path], Report, IsCancelled], Measurement],
        apply: Callable[[Sequence[Decision], Report, IsCancelled], Summary],
        parent: QWidget | None = None,
    ) -> None:
        """``measure`` and ``apply`` are called on a worker thread."""
        super().__init__(parent)
        self.setWindowTitle("Auto Approve")
        self.setModal(True)
        self._measure, self._apply = measure, apply
        self._phase = Phase.WAITING
        self._measurement = Measurement()
        self._decisions: list[Decision] = []
        self._stop = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._reported.connect(self._on_reported)
        self._ended.connect(self._on_ended)

        self.boxes: dict[str, QSpinBox] = {}
        for name in ("width", "height", "top", "right", "bottom", "left"):
            self.boxes[name] = self._make_box(MAX_PIXELS, " px", getattr(limits, name))
        self.boxes["percent"] = self._make_box(100, " %", limits.percent)
        for box in self.boxes.values():
            box.valueChanged.connect(self._show_preview)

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

        self.count_label = QLabel("Counting the animations…")
        self.progress = QProgressBar()
        self.progress.hide()
        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMinimumHeight(200)
        self.summary.hide()

        # Not the default button: Enter after a typed number must not decide about anything.
        self.apply_button = QPushButton("Approve and mark")
        self.apply_button.setAutoDefault(False)
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply)
        self.close_button = QPushButton("Cancel")
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(self.form)
        layout.addWidget(self.count_label)
        layout.addWidget(self.progress)
        layout.addWidget(self.summary)
        layout.addLayout(buttons)

    @staticmethod
    def _make_box(highest: int, suffix: str, value: int) -> QSpinBox:
        box = QSpinBox()
        box.setRange(0, highest)
        box.setSuffix(suffix)
        box.setValue(value)
        box.setAlignment(Qt.AlignmentFlag.AlignRight)
        return box

    def limits(self) -> Limits:
        return Limits(**{name: box.value() for name, box in self.boxes.items()})

    @property
    def phase(self) -> Phase:
        return self._phase

    # --- what would be decided ---------------------------------------------------------

    def set_animations(self, animations: Sequence[Path]) -> None:
        """The animations to decide about, once they are known: measure them."""
        if self._phase is not Phase.WAITING:
            return
        animations = list(animations)
        if not animations:
            self.count_label.setText("0 animations to decide")
            return
        self._phase = Phase.MEASURING
        total = len(animations)
        self._run(
            total,
            lambda report: self._measure(animations, report, lambda: self._stop),
            lambda measurement: f"Checking {measurement.done} / {total}",
        )

    def _show_preview(self) -> None:
        """Compare what was measured with the limits as they are now."""
        if self._phase is not Phase.PREVIEW:
            return
        self._decisions = decide(self._measurement.measured, self.limits())
        marked = sum(1 for d in self._decisions if d.why)
        self.apply_button.setText(f"Approve {len(self._decisions) - marked}, mark {marked}")
        self.apply_button.setEnabled(bool(self._decisions))
        self.summary.setPlainText(describe_preview(self._decisions, self._measurement.not_judged))

    # --- the decision ------------------------------------------------------------------

    def apply(self) -> None:
        """Store what the preview shows."""
        if self._phase is not Phase.PREVIEW or not self._decisions:
            return
        self._phase = Phase.APPLYING
        self.form.setEnabled(False)
        self.apply_button.hide()
        self.summary.hide()
        self.close_button.setText("Stop")
        decisions, total = self._decisions, len(self._decisions)
        self.confirmed.emit(self.limits())
        self._run(
            total,
            lambda report: self._apply(decisions, report, lambda: self._stop),
            lambda summary: (
                f"{summary.done} / {total}: {summary.approved} approved, "
                f"{summary.rejected} marked for deletion"
            ),
        )

    # --- the worker thread -------------------------------------------------------------

    def _run(
        self, total: int, work: Callable[[Report], object], describe_progress: Callable[[Any], str]
    ) -> None:
        self.count_label.setText(f"0 / {total}")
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
        if self._phase in (Phase.MEASURING, Phase.APPLYING):
            self._stop = True
            self.close_button.setEnabled(False)
            return
        super().reject()

    def shutdown(self) -> None:
        """The application ends: stop and wait for the animation it is on."""
        self._stop = True
        self._pool.waitForDone()

    def _on_reported(self, done: int, text: str) -> None:
        self.progress.setValue(done)
        self.count_label.setText(text)

    def _on_ended(self, result: Measurement | Summary | None, error: str) -> None:
        was_measuring = self._phase is Phase.MEASURING
        if was_measuring and self._stop:
            self._phase = Phase.DONE
            super().reject()
            return
        self.summary.show()
        if isinstance(result, Measurement):
            self._phase = Phase.PREVIEW
            self._measurement = result
            self.progress.hide()
            self.count_label.setText("Nothing is changed yet.")
            self._show_preview()
            return
        self._phase = Phase.DONE
        self.apply_button.hide()
        self.close_button.setText("Close")
        self.close_button.setEnabled(True)
        self.close_button.setDefault(True)
        if result is None:
            self.count_label.setText(
                "Auto Approve failed. "
                + (
                    "Nothing is changed."
                    if was_measuring
                    else "Press Ctrl+R to see what is decided."
                )
            )
            self.summary.setPlainText(error)
            return
        self.progress.setValue(result.done)
        state = "Stopped" if result.stopped else "Done"
        self.count_label.setText(f"{state}: {result.done} of {self.progress.maximum()} animations")
        self.summary.setPlainText(describe(result, self._measurement.not_judged))
        self.done_with.emit(result)
