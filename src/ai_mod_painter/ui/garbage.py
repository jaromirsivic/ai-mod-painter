"""Garbage is collected in the main thread only.

Python collects garbage in whatever thread happens to create an object. When that is a worker while
the main thread is just destroying a window or a dialog, the collection comes across half destroyed
Qt objects and the application crashes. It is rare, but an export or a compression works for hours.
"""

from __future__ import annotations

import gc

from PySide6.QtCore import QObject, QTimer

INTERVAL_MS = 500


def collect_due() -> None:
    """Collect what Python would have collected by now. Call it in the main thread."""
    counts, limits = gc.get_count(), gc.get_threshold()
    for generation in (2, 1, 0):
        if counts[generation] > limits[generation] > 0:
            gc.collect(generation)
            return


class GarbageCollector(QObject):
    """Switches the automatic collection off and does it by a timer, as long as it lives."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        gc.disable()
        self.timer = QTimer(self)
        self.timer.timeout.connect(collect_due)
        self.timer.start(INTERVAL_MS)
