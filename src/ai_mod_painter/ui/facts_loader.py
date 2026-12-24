"""Reads the facts of the animations (``core/animation_index.py``) on a worker thread.

One load at a time. A new one stops the one before; what that has read is kept. The facts it
gives stay those of the last finished load until the next one is done.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ai_mod_painter.core.animation_filter import AnimationFacts
from ai_mod_painter.core.animation_index import (
    Facts,
    forget_sizes,
    load_facts,
    name_facts,
    save_facts,
    update_facts,
)
from ai_mod_painter.core.keypoints import KeypointLibrary
from ai_mod_painter.core.tags import Tags


class _Load(QRunnable):
    def __init__(self, loader: FactsLoader, token: int, animations: list[Path], sizes: bool):
        super().__init__()
        self._loader, self._token = loader, token
        self._animations, self._sizes = animations, sizes
        self._root, self._models = loader.root, loader.models_folder

    def run(self) -> None:
        self._loader.work(self._token, self._animations, self._sizes, self._root, self._models)


class FactsLoader(QObject):
    progress = Signal(int, int)
    """How many animations are read, of how many."""
    finished = Signal()

    _reported = Signal(int, int, int)
    _done = Signal(int, object)

    def __init__(self, cache_dir: Path | None, parent: QObject | None = None) -> None:
        """Without ``cache_dir`` nothing is kept for the next start."""
        super().__init__(parent)
        self._cache_dir = cache_dir
        self.root: Path | None = None
        self.models_folder: Path | None = None
        self._facts: Facts = {}
        self._token = 0
        self._loading: bool | None = None
        """Whether the running load measures; ``None`` when none runs."""
        self._loaded: bool | None = None
        """Whether the last finished load measured; ``None``: load again."""
        self._retagged: dict[Path, Tags] = {}
        """The tags changed while a load runs, which may have read the ones before."""
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._reported.connect(self._on_reported)
        self._done.connect(self._on_done)
        # Of the worker thread:
        self._read_root: Path | None = None
        self._read: Facts = {}
        self._read_models = ""

    # --- GUI thread --------------------------------------------------------------------

    def set_root(self, root: Path) -> None:
        self._stop()
        self.root = Path(root)
        self._facts = {}
        self._loaded = None

    def set_models_folder(self, folder: Path | None) -> None:
        if folder != self.models_folder:
            if self._loading:
                self._stop()
            self.models_folder = folder
            self._loaded = False if self._loaded else self._loaded
            forget_sizes(self._facts)

    def outdate(self) -> None:
        """The files may have changed: the next ``load`` checks them again."""
        self._stop()
        self._loaded = None

    def is_loading(self) -> bool:
        return self._loading is not None

    def is_loaded(self, sizes: bool) -> bool:
        return self._loaded is not None and (self._loaded or not sizes)

    def load(self, animations: Sequence[Path], sizes: bool) -> bool:
        """Start reading, if need be. ``False`` when everything is there already."""
        sizes = sizes and self.models_folder is not None
        if self._loading is not None and (self._loading or not sizes):
            return True
        if self._loading is None and self.is_loaded(sizes):
            return False
        self._stop()
        self._loading = sizes
        self._pool.start(_Load(self, self._token, list(animations), sizes))
        return True

    def facts(self, animation: Path) -> AnimationFacts:
        """What is known now; before the first load only what the name says."""
        return self._facts.get(animation) or name_facts(animation)

    def set_tags(self, animation: Path, tags: Tags) -> None:
        if self._loading is not None:
            self._retagged[animation] = tags
        if animation in self._facts:
            self._facts[animation] = replace(self._facts[animation], tags=tags)

    def shutdown(self) -> None:
        self._stop()
        self._pool.waitForDone()

    def _stop(self) -> None:
        self._token += 1
        self._loading = None
        self._retagged = {}

    def _on_reported(self, token: int, done: int, total: int) -> None:
        if token == self._token:
            self.progress.emit(done, total)

    def _on_done(self, token: int, facts: Facts) -> None:
        if token != self._token:
            return
        for animation, tags in self._retagged.items():
            if animation in facts:
                facts[animation] = replace(facts[animation], tags=tags)
        self._facts, self._loaded = facts, self._loading
        self._loading, self._retagged = None, {}
        self.finished.emit()

    # --- worker thread -----------------------------------------------------------------

    def work(
        self, token: int, animations: list[Path], sizes: bool, root: Path, models: Path | None
    ) -> None:
        library = KeypointLibrary(models) if models is not None else None
        state = library.state() if library is not None else ""
        if root != self._read_root:
            self._read = load_facts(self._cache_dir, root, state) if self._cache_dir else {}
            self._read_root, self._read_models = root, state
        elif state != self._read_models:
            forget_sizes(self._read)
            self._read_models = state
        before = dict(self._read)
        wanted = set(animations)
        self._read = {path: facts for path, facts in self._read.items() if path in wanted}
        complete = update_facts(
            animations,
            self._read,
            library if sizes else None,
            report=lambda done: self._reported.emit(token, done, len(animations)),
            is_cancelled=lambda: token != self._token,
        )
        if self._cache_dir is not None and self._read != before:
            try:
                save_facts(self._cache_dir, root, state, self._read)
            except OSError:
                pass  # only slower the next time
        if complete:
            self._done.emit(token, dict(self._read))
