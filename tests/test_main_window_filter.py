from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QMessageBox

from ai_mod_painter.core import animation_index
from ai_mod_painter.core.animation_filter import AnimationFilter
from ai_mod_painter.core.tag_expression import TagExpression
from ai_mod_painter.core.tags import toggle_tag
from ai_mod_painter.ui import animation_panel
from ai_mod_painter.ui.main_window import MainWindow
from tests.scenes import flight_scene, write_jet

BIG, SMALL = "Airbus A380-861", "Cessna 182"
NAMES = [
    "01-EGLL-approach",
    "02-EGLL-takeoff",
    "03-LKPR-approach",
    "04-LKPR-flyby",
    "05-plain",
]


def airports(*codes):
    return AnimationFilter(airports=frozenset(codes))


def tags(text):
    return AnimationFilter(tags=TagExpression(text))


@pytest.fixture
def make_window(qtbot, settings, tmp_path):
    windows = []

    def make():
        window = MainWindow(
            settings=QSettings(settings.fileName(), QSettings.Format.IniFormat),
            prompts_dir=tmp_path / "prompts",
            queue_dir=tmp_path / "queue",
            cache_dir=tmp_path / "cache",
        )
        qtbot.addWidget(window)
        window.show()
        windows.append(window)
        return window

    yield make
    for window in windows:
        window.close()


@pytest.fixture
def window(make_window):
    return make_window()


@pytest.fixture
def root(make_tree):
    scenes = [
        flight_scene((BIG, 0, 10), time="2020-02-10T09:30+01:00"),
        flight_scene((SMALL, 0, 40), time="2020-07-10T09:30+01:00"),
        flight_scene((SMALL, 0, 20), (BIG, 0, 10), time="2020-02-10T18:00+01:00"),
        flight_scene((BIG, 0, 80), time="2020-03-10T08:00+01:00"),
    ]
    spec = {f"{name}/f/render.png": {"size": (40, 20)} for name in NAMES}
    spec |= {f"{n}/f/scene.json": s for n, s in zip(NAMES, scenes, strict=False)}
    return make_tree(spec)


def listed(window):
    return [int(path.name[:2]) for path in window.animations.animations]


def use(qtbot, window, chosen):
    window.set_filter(chosen)
    settle(qtbot, window)


def settle(qtbot, window):
    qtbot.waitUntil(lambda: not window._filter_waits, timeout=5000)


def opened(qtbot, window, number):
    qtbot.waitUntil(
        lambda: window.animation is not None and window.animation.name == NAMES[number - 1],
        timeout=5000,
    )
    qtbot.waitUntil(lambda: window.shown_index == 0, timeout=5000)


def filled(window):
    """Whether the funnel is full: its middle is drawn."""
    image = window.animations.filter_button.icon().pixmap(64, 64).toImage()
    return image.pixelColor(image.width() // 2, image.height() // 4).alpha() > 128


def test_the_button_needs_a_folder_and_shows_whether_a_filter_is_on(qtbot, window, root):
    button = window.animations.filter_button
    assert button.text() == "Filter" and not button.isEnabled() and not filled(window)
    window.open_root(root)
    assert button.isEnabled() and "Every animation" in button.toolTip()
    use(qtbot, window, airports("EGLL"))
    assert filled(window) and "is filtered" in button.toolTip()
    assert window.animations._page_label.text() == "/ 1 · 2 of 5"
    use(qtbot, window, AnimationFilter())
    assert not filled(window) and listed(window) == [1, 2, 3, 4, 5]
    assert window.animations._page_label.text() == "/ 1 · 5 animations"


@pytest.mark.parametrize(
    ("used", "found"),
    [
        ({"airports": frozenset({"LKPR"})}, [3, 4]),
        ({"flights": frozenset({"approach"})}, [1, 3]),
        ({"main": frozenset({BIG})}, [1, 4]),
        ({"aircraft": frozenset({BIG})}, [1, 3, 4]),
        ({"aircraft": frozenset({BIG, SMALL})}, [3]),
        ({"counts": frozenset({1})}, [1, 2, 4]),
        ({"min_width": 13}, [1, 3]),
        ({"tags": TagExpression("none")}, [1, 2, 3, 4, 5]),
        ({"days": ((2, 1), (3, 31)), "hours": ((8, 0), (10, 0))}, [1, 4]),
    ],
)
def test_the_list_shows_what_fits(qtbot, window, root, tmp_path, used, found):
    window.animations.set_models_folder(write_jet(tmp_path / "models"))
    window.open_root(root)
    use(qtbot, window, AnimationFilter(**used))
    assert listed(window) == found


def test_the_dialog_applies_and_the_filter_holds_after_a_start(qtbot, make_window, root):
    window = make_window()
    window.open_root(root)
    window.animations.filter_button.click()
    dialog = window._filter_dialog
    assert dialog.isVisible() and dialog.isModal()
    qtbot.waitUntil(lambda: dialog.count_label.text() == "Matches 5 of 5", timeout=5000)
    dialog.main.boxes[BIG].click()
    assert dialog.count_label.text() == "Matches 2 of 5" and listed(window) == [1, 2, 3, 4, 5]
    dialog.cancel_button.click()
    assert window._filter_dialog is None and listed(window) == [1, 2, 3, 4, 5]

    window.choose_filter()
    window._filter_dialog.main.boxes[BIG].click()
    window._filter_dialog.apply_button.click()
    settle(qtbot, window)
    assert listed(window) == [1, 4]
    window._on_saved_filters_changed({"big": window._filter})
    window.close()

    again = make_window()
    again.restore_root()
    settle(qtbot, again)
    assert listed(again) == [1, 4] and filled(again) and again.animation is None
    again.choose_filter()
    dialog = again._filter_dialog
    assert dialog.main.chosen() == {BIG} and dialog.saved_row.combo.currentText() == "big"


def test_a_minimum_size_typed_in_the_dialog_measures(qtbot, window, root, tmp_path):
    window.animations.set_models_folder(write_jet(tmp_path / "models"))
    window.open_root(root)
    window.choose_filter()
    dialog = window._filter_dialog
    qtbot.waitUntil(lambda: dialog.count_label.text() == "Matches 5 of 5", timeout=5000)
    dialog.width_box.setValue(13)
    assert dialog.count_label.text() == "Reading the animations… 0 / 5"
    qtbot.waitUntil(lambda: dialog.count_label.text() == "Matches 2 of 5", timeout=5000)


def test_the_list_is_empty_until_everything_is_read(qtbot, window, root, monkeypatch):
    window.open_root(root)
    window.set_filter(tags("none"))
    assert listed(window) == [] and window.animations._page_label.text() == "filtering… 0 / 5"
    assert "No animation" not in window.message_label.text()
    window.set_filter(airports("LKPR"))  # needs nothing: at once
    assert listed(window) == [3, 4]


def test_another_folder_while_the_first_is_read(qtbot, window, root, make_tree, tmp_path):
    other = make_tree({"99-EGLL-flyby/f/a.png": None}, root=tmp_path / "other")
    window.open_root(root)
    window.set_filter(tags("none"))
    window.open_root(other)
    settle(qtbot, window)
    qtbot.wait(50)
    assert listed(window) == [99]


def test_the_open_animation_stays_when_it_fits_or_the_first_one_opens(
    qtbot, window, root, monkeypatch
):
    monkeypatch.setattr(animation_panel, "PAGE_SIZE", 1)
    window.open_root(root)
    window.animations.set_page(2)
    window.animations.select_row(0)
    opened(qtbot, window, 3)
    use(qtbot, window, airports("LKPR"))
    assert window.animations.selected_animation().name == NAMES[2] and listed(window) == [3, 4]
    window.animations.select_next(1)  # the pages are those of the filtered list
    assert window.animations.selected_animation().name == NAMES[3]
    assert not window.animations.has_next_page()
    use(qtbot, window, airports("EGLL"))
    opened(qtbot, window, 1)
    use(qtbot, window, AnimationFilter())
    assert window.animations.selected_animation().name == NAMES[0]


def test_nothing_fits(qtbot, window, root):
    window.open_root(root)
    use(qtbot, window, airports("OMDB"))
    assert listed(window) == [] and window.message_label.text() == "No animation matches the filter"
    use(qtbot, window, AnimationFilter(min_width=5))
    assert "folder with aircraft models" in window.message_label.text()
    use(qtbot, window, airports("LKPR"))
    assert window.message_label.text() == ""


def test_a_new_tag_leaves_the_row_until_the_filter_is_asked_again(qtbot, window, root):
    for name in NAMES[:3]:
        toggle_tag(root / name / "f", 1)
    window.open_root(root)
    use(qtbot, window, tags("1"))
    window.animations.select_row(0)
    opened(qtbot, window, 1)
    window.layers.list_widget.setFocus()
    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_7)
    use(qtbot, window, tags("1"))
    assert listed(window) == [1, 2, 3]  # it has both
    window.layers.list_widget.setFocus()
    qtbot.keyClick(window.layers.list_widget, Qt.Key.Key_1)
    assert listed(window) == [1, 2, 3]
    assert window.animations.selected_animation().name == NAMES[0]
    use(qtbot, window, tags("1"))
    assert listed(window) == [2, 3]
    use(qtbot, window, tags("7 and not 1"))
    assert listed(window) == [1]

    toggle_tag(root / NAMES[4] / "f", 7)  # by another program
    window.reload()
    settle(qtbot, window)
    assert listed(window) == [1, 5]


def test_delete_selected_leaves_the_marked_ones_the_filter_hides(qtbot, window, root, monkeypatch):
    asked = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *a: asked.append(a[2]) or QMessageBox.StandardButton.Yes,
    )
    window.open_root(root)
    qtbot.waitUntil(window.animations.are_reviews_loaded, timeout=5000)
    for name in NAMES[1:4]:
        window.animations.toggle_marked(root / name)
    use(qtbot, window, airports("LKPR"))
    window.animations.toggle_marked(root / NAMES[2])  # not that one after all
    assert window.animations.delete_button.text() == "Delete Selected (1)"
    window.delete_marked()
    assert "1 animation folder?" in asked[0] and "hides 1 more" in asked[0]
    assert not (root / NAMES[3]).exists() and (root / NAMES[1]).exists()
    assert listed(window) == [3]
    use(qtbot, window, AnimationFilter())
    assert listed(window) == [1, 2, 3, 5]
    assert window.animations.marked_animations() == [root / NAMES[1]]


def test_the_second_start_reads_only_what_changed(qtbot, make_window, root, monkeypatch):
    window = make_window()
    window.open_root(root)
    use(qtbot, window, AnimationFilter(main=frozenset({SMALL})))
    window.close()
    read, real = [], animation_index._read
    monkeypatch.setattr(animation_index, "_read", lambda p: read.append(p.name) or real(p))
    again = make_window()
    again.restore_root()
    settle(qtbot, again)
    assert listed(again) == [2, 3] and read == [NAMES[4]]  # it has no scene to go by
