from __future__ import annotations

import gc
import weakref

from ai_mod_painter.ui.garbage import GarbageCollector, collect_due


class Loop:
    def __init__(self):
        self.itself = self


def test_garbage_is_collected_by_the_timer_only(qtbot):
    gc.enable()
    collector = GarbageCollector()
    assert not gc.isenabled()  # the tests run so too, see conftest.py
    lost = weakref.ref(Loop())
    kept = [[] for _ in range(3 * gc.get_threshold()[0])]
    assert lost() is not None
    qtbot.waitUntil(lambda: lost() is None, timeout=5000)
    assert kept
    collector.timer.stop()


def test_nothing_is_collected_before_it_is_due():
    gc.collect()
    lost = weakref.ref(Loop())
    collect_due()
    assert lost() is not None
    gc.collect()
    assert lost() is None
