"""The dialog of the Compress button: which of the listed animations to turn into JPEG XL.

What it shares with Export, from the check of the aircraft models to Stop, is in
``animations_dialog.py``; the work itself is ``core/compress.py``. It deletes the PNG images, so the
dialog asks once more before it starts.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMessageBox, QWidget

from ai_mod_painter.core.compress import Summary
from ai_mod_painter.core.export import free_bytes
from ai_mod_painter.core.frame_pictures import (
    DEPTH_QUALITY,
    MASK_QUALITY,
    PHOTO_QUALITY,
    RENDER_QUALITY,
)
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


def time_left(seconds: float) -> str:
    """``about 3 h 20 min left``."""
    minutes = round(seconds / 60)
    if minutes < 1:
        return "less than a minute left"
    hours, minutes = divmod(minutes, 60)
    return f"about {hours} h {minutes} min left" if hours else f"about {minutes} min left"


def describe(summary: Summary) -> str:
    lines = [summary.problem] if summary.problem else []
    lines += [
        f"Compressed: {summary.compressed}, saved {summary.saved / 1e9:z.2f} GB",
        f"Compressed already: {summary.before}",
        f"Without render-photo.png, left as they are: {len(summary.without_photo)}",
        f"Not compressed for another reason: {len(summary.skipped)}",
    ]
    if summary.skipped:
        lines += ["", *(f"{name}: {why}" for name, why in summary.skipped)]
    if summary.without_photo:
        lines += ["", "Without render-photo.png:", *summary.without_photo]
    return "\n".join(lines)


class CompressDialog(AnimationsDialog):
    confirmed = Signal(int)
    """The stride of ``z.jxl``."""

    def __init__(
        self,
        root: Path,
        stride: int,
        check: Check,
        compress: Callable[[Sequence[Path], int, Report, IsCancelled], Summary],
        parent: QWidget | None = None,
    ) -> None:
        """``check`` and ``compress`` are called on a worker thread."""
        self.stride = StrideBox(stride)
        rows = (
            quality_row("render-photo.png", PHOTO_QUALITY),
            quality_row("render.png", RENDER_QUALITY),
            quality_row("render.z.png", DEPTH_QUALITY),
            stride_row(self.stride),
            quality_row("Mask", MASK_QUALITY),
            condition_row(
                "File render-photo.png must exist", "Animations without it are left as they are"
            ),
        )
        super().__init__("Compress", rows, check, parent)
        self._root, self._compress = root, compress
        self._started = 0.0
        self._chosen_stride = stride
        self._update()

    def _info(self, chosen: Sequence[Path]) -> str:
        info = f"{count_text(len(chosen))} to compress"
        free = free_bytes(str(self._root))
        return info if free is None else f"{info}. Free space: {free / 1e9:.1f} GB"

    def _is_confirmed(self, chosen: Sequence[Path]) -> bool:
        answer = QMessageBox.question(
            self,
            "Compress",
            f"Compress {count_text(len(chosen))} and permanently delete their PNG images?\n\n"
            "This cannot be undone. The render stays only as a lossy render.jxl, the images of "
            "the scene and of single aircraft are gone, and no prompt can be added for these "
            "animations any more. Animations without render-photo.png are left as they are.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        self._chosen_stride = self.stride.value()
        self.confirmed.emit(self._chosen_stride)
        return True

    def _work(self, chosen: Sequence[Path], report: Report, is_cancelled: IsCancelled) -> Summary:
        self._started = monotonic()
        return self._compress(chosen, self._chosen_stride, report, is_cancelled)

    def _describe_progress(self, summary: Summary, total: int) -> str:
        others = summary.done - summary.compressed
        left = (monotonic() - self._started) / summary.done * (total - summary.done)
        return (
            f"{summary.done} / {total}: {summary.compressed} compressed, {others} left as they "
            f"are, {time_left(left)}"
        )

    def _describe(self, summary: Summary) -> str:
        return describe(summary)
