"""The dialog of Export → Export…: where to and which of the listed animations.

What it shares with Compress, from the check of the aircraft models to Stop, is in
``animations_dialog.py``; the export itself is ``core/export.py``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QLineEdit, QPushButton, QSizePolicy, QWidget

from ai_mod_painter.core.export import (
    LOG_FILE,
    Summary,
    exported_names,
    free_bytes,
    target_problem,
)
from ai_mod_painter.core.export_index import index_problem
from ai_mod_painter.core.frame_pictures import DEPTH_QUALITY, MASK_QUALITY, PHOTO_QUALITY
from ai_mod_painter.ui.animations_dialog import (
    AnimationsDialog,
    Check,
    IsCancelled,
    Report,
    StrideBox,
    condition_row,
    count_text,
    quality_row,
    stride_row,
)


def describe(summary: Summary) -> str:
    lines = [text for text in (summary.problem, summary.viewer_problem) if text]
    lines += [f"Exported: {summary.exported}", f"Not exported: {len(summary.skipped)}"]
    if summary.skipped:
        lines += ["", *(f"{name}: {why}" for name, why in summary.skipped)]
    if summary.filled:
        lines += ["", f"Photos filled up to the whole size: {summary.filled}"]
        lines += [f"{name}: {what}" for name, what in summary.much_filled]
    return "\n".join(lines)


class ExportDialog(AnimationsDialog):
    confirmed = Signal(str, int)
    """The folder to export to and the stride of ``z.jxl``."""

    def __init__(
        self,
        target: str,
        stride: int,
        sources: Sequence[Path],
        check: Check,
        export: Callable[[Sequence[Path], Path, int, str, Report, IsCancelled], Summary],
        parent: QWidget | None = None,
    ) -> None:
        """``check`` and ``export`` are called on a worker thread.

        Nothing may be exported into the folders in ``sources``.
        """
        edit = QLineEdit(target)
        edit.setPlaceholderText("Folder to export to")
        edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        browse = QPushButton("…")
        browse.setAutoDefault(False)
        browse.setFixedWidth(36)
        self.stride = StrideBox(stride)
        rows = (
            ("Folder", (edit, browse)),
            quality_row("render-photo.png", PHOTO_QUALITY),
            quality_row("render.z.png", DEPTH_QUALITY),
            stride_row(self.stride),
            quality_row("Mask", MASK_QUALITY),
            condition_row(
                "Animation must have at least one tag", "Animations without a tag are not exported"
            ),
        )
        super().__init__("Export", rows, check, parent)
        self._sources, self._export = tuple(sources), export
        self._names: frozenset[str] = frozenset()
        """The animations in the target."""
        self._index_problem = ""
        self._title = ""
        self._chosen_stride = stride
        self.target, self.browse_button = edit, browse
        self.target.textChanged.connect(self._look_again)
        self.browse_button.clicked.connect(self.browse)
        self._look_again()

    def target_text(self) -> str:
        return self.target.text().strip()

    def browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose the folder to export to", self.target.text()
        )
        if chosen:
            self.target.setText(str(Path(chosen)))

    def _look_again(self) -> None:
        self._names = exported_names(self.target_text())
        self._index_problem = index_problem(self.target_text())
        self._update()

    def _problem(self) -> str:
        return target_problem(self.target_text(), self._sources) or self._index_problem

    def _info(self, chosen: Sequence[Path]) -> str:
        replaced = sum(1 for a in chosen if a.name.casefold() in self._names)
        info = f"{count_text(len(chosen))} to export"
        if replaced:
            info += f", {replaced} of the folders exist and will be deleted and made again"
        free = free_bytes(self.target_text())
        return info if free is None else f"{info}. Free space: {free / 1e9:.1f} GB"

    def _is_confirmed(self, chosen: Sequence[Path]) -> bool:
        first, last = self.first.value(), self.last.value()
        self._title = f"Animations {first} to {last} of the {len(self._animations)} listed"
        self._chosen_stride = self.stride.value()
        self.confirmed.emit(self.target_text(), self._chosen_stride)
        return True

    def _work(self, chosen: Sequence[Path], report: Report, is_cancelled: IsCancelled) -> Summary:
        target, stride = Path(self.target_text()), self._chosen_stride
        return self._export(chosen, target, stride, self._title, report, is_cancelled)

    def _describe_progress(self, summary: Summary, total: int) -> str:
        return (
            f"{summary.done} / {total}: {summary.exported} exported, "
            f"{len(summary.skipped)} not exported"
        )

    def _describe(self, summary: Summary) -> str:
        return describe(summary)

    def _end_note(self) -> str:
        return f" The list is also in {LOG_FILE}."
