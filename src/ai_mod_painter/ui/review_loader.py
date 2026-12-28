"""Reads the decisions about all animations (``core/review.py``) on a worker thread.

Thousands of small files take seconds the first time. A new load stops the one before. A decision
made while it runs is newer than what the load may have read, so it wins.
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ai_mod_painter.core.review import Review, read_review

READERS = 8
CHUNK = 200
"""How many are read between two checks for a newer load."""


class _Load(QRunnable):
    def __init__(self, loader: ReviewLoader, token: int, animations: list[Path]) -> None:
        super().__init__()
        self._loader, self._token, self._animations = loader, token, animations

    def run(self) -> None:
        self._loader.work(self._token, self._animations)


class ReviewLoader(QObject):
    finished = Signal(object)  # dict[Path, Review]
    _done = Signal(int, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._token = 0
        self._loading = False
        self._changed: dict[Path, Review] = {}
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._done.connect(self._on_done)

    def is_loading(self) -> bool:
        return self._loading

    def load(self, animations: Sequence[Path]) -> None:
        self._token += 1
        self._loading = True
        self._changed = {}
        self._pool.start(_Load(self, self._token, list(animations)))

    def changed(self, animation: Path, review: Review) -> None:
        if self._loading:
            self._changed[animation] = review

    def shutdown(self) -> None:
        self._token += 1
        self._loading = False
        self._pool.waitForDone()

    def _on_done(self, token: int, reviews: dict[Path, Review]) -> None:
        if token == self._token:
            self._loading = False
            self.finished.emit({**reviews, **self._changed})

    def work(self, token: int, animations: list[Path]) -> None:
        """On the worker thread."""
        reviews: dict[Path, Review] = {}
        with ThreadPoolExecutor(READERS) as readers:
            for start in range(0, len(animations), CHUNK):
                if token != self._token:
                    return
                chunk = animations[start : start + CHUNK]
                reviews.update(zip(chunk, readers.map(read_review, chunk), strict=True))
        self._done.emit(token, reviews)
