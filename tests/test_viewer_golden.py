from __future__ import annotations

import json
import math
import re

import pytest

from ai_mod_painter.core import export_viewer
from ai_mod_painter.ui.image_view import ImageView
from ai_mod_painter.ui.main_window import AIRCRAFT_MARGIN
from tests.viewer_golden import GOLDEN, make

PAGE = export_viewer.VIEWER_SOURCE / export_viewer.PAGE


def differs(one, other, where="") -> str:
    """Where two values are not the same; the last digits may differ on another computer."""
    if isinstance(one, float) or isinstance(other, float):
        same = isinstance(one, int | float) and isinstance(other, int | float)
        return "" if same and math.isclose(one, other, rel_tol=1e-7, abs_tol=1e-7) else where
    if isinstance(one, dict) and isinstance(other, dict) and one.keys() == other.keys():
        return next((d for k in one if (d := differs(one[k], other[k], f"{where}.{k}"))), "")
    if isinstance(one, list) and isinstance(other, list) and len(one) == len(other):
        pairs = enumerate(zip(one, other, strict=True))
        return next((d for i, (a, b) in pairs if (d := differs(a, b, f"{where}[{i}]"))), "")
    return "" if one == other else where or "."


def test_the_viewer_is_tested_with_what_the_application_computes():
    now = json.loads(json.dumps(make()))
    saved = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert differs(now, saved) == "", "see tests/viewer_golden.py"


@pytest.mark.parametrize(
    ("rectangle", "zoom", "centre"),
    # The same numbers are in viewer-src/tests/view.test.ts.
    [
        ((499, 525, 1249, 941), 800 / 750, (874, 733)),
        ((-9000, 100, 900, 300), 800 / 4244, (-1222, 200)),
    ],
)
def test_the_viewer_zooms_like_f6(qtbot, rectangle, zoom, centre):
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QImage

    view = ImageView()
    qtbot.addWidget(view)
    view.resize(1000, 600)
    view.show()
    view.set_image(QImage(1672, 941, QImage.Format.Format_RGB32))
    size = view.viewport().size()
    left, top, right, bottom = rectangle
    view.fit_rect(QRectF(QPointF(left, top), QPointF(right, bottom)), AIRCRAFT_MARGIN)
    assert (size.width(), size.height()) == (1000, 600)
    assert view.zoom() == pytest.approx(zoom)
    assert (view._centre().x(), view._centre().y()) == pytest.approx(centre, abs=1)


def test_the_built_page_opens_from_a_folder():
    """Browsers run no modules and nothing from the internet there."""
    page = PAGE.read_text(encoding="utf-8")
    used = re.findall(r'(?:src|href)="([^"]+)"', page)
    assert sorted(used) == ["viewer/css/viewer.css", "viewer/img/icon.svg", "viewer/js/viewer.js"]
    assert all((PAGE.parent / name).is_file() for name in used)
    assert 'type="module"' not in page
