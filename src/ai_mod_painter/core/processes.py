"""Shares the animations of a long job among processes: for Export and Compress.

Both are plain Python or run one encoder per picture, so threads would not help.
"""

from __future__ import annotations

import multiprocessing
import os
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Any

MAX_WORKERS = 16


def default_workers() -> int:
    """Half of the logical processors, so that the computer can still be used."""
    return max(1, min(MAX_WORKERS, (os.cpu_count() or 2) // 2))


def share(
    animations: Sequence[Path],
    work: Callable[[Path], Any],
    start: Callable[..., None],
    start_args: tuple,
    workers: int,
    add: Callable[[int, Any], None],
    must_stop: Callable[[], bool],
) -> None:
    """Call ``work`` for the animations in ``workers`` processes, ``start`` first in each of them.

    ``add`` gets the number of an animation and what ``work`` returned, in the order they end. Only
    a few animations wait in the queue; after ``must_stop`` those being worked on are finished.
    Raises ``BrokenProcessPool`` when a process ends unexpectedly.
    """
    # Not forked: the application has threads. The same on every system.
    context = multiprocessing.get_context("spawn")
    waiting = iter(enumerate(animations))
    running: dict[Future, int] = {}
    with ProcessPoolExecutor(workers, context, start, start_args) as pool:
        while True:
            if must_stop():
                for future in [f for f in running if f.cancel()]:
                    del running[future]
            else:
                while len(running) < 2 * workers:
                    number, animation = next(waiting, (-1, None))
                    if animation is None:
                        break
                    running[pool.submit(work, animation)] = number
            if not running:
                return
            finished, _others = wait(running, timeout=0.2, return_when=FIRST_COMPLETED)
            for future in finished:
                add(running.pop(future), future.result())
