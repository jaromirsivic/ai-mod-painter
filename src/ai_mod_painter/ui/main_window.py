"""The main window: menu, collapsible side panels, master bar, image view, status line.

Alt+S (:meth:`MainWindow.start_batch`) does S on every gray row of the page, one row at
a time, as the scans of the animations come back.

Show Keypoints and Show rectangle, each on its own, draw the scene of the keypoint slider's
frame over the image shown. The slider follows every newly shown frame; dragging it alone
changes only them. The names unticked in the dialog of the … button (``keypoints_dialog.py``)
are not drawn; they are saved at every change and hold for every aircraft. So are the polygons
made there; Show Keypoints draws them too, with their points as dots, ticked or not. A TicTac made
there is drawn instead of its two spheres. All of it can be saved there under names
(``core/keypoint_sets.py``).

Export → Export… writes a dataset of the animations listed (``export_dialog.py``), and Compress
turns their PNG images into JPEG XL (``compress_dialog.py``). Everything here works with both.
The + before the … opens a 3D model to which the user adds points (``custom_keypoints_dialog.py``).
They are drawn like the others until the application ends or another models folder is chosen.

While Show Keypoints is on and its slider is on the frame shown, the points can be moved and made
visible or hidden with the mouse (``ImageView.set_editable``). Every change is saved at once
(``core/manual_keypoints.py``); Ctrl+Z takes back those made since the frame was opened, and
Shift+R (↺ next to Show Keypoints) all of them.

F1 to F5 (the buttons in the bar) zoom to an aircraft of the frame shown, F1 to the nearest one,
F6 to all of them together, and do it again for every new frame while pressed. The mouse can
change the zoom until then.

Cycle in the layers panel shows the render and the photo by turns, a second each without the
keypoints and then half a second each with them (``CYCLE`` in ``core/layer_presets.py``). Both
images and the keypoints are made once for a frame; the timer only swaps them, so the frame counts
as shown all the time. C pauses it, and only then, with the keypoints on screen, can they be
changed. It goes on in the next animation, and nothing is left of it afterwards: Show Keypoints
and Show rectangle get back what they were.

1 to 9 switch the tags of the image shown on and off, 0 takes them all away (``core/tags.py``).
Unlike after D and S the animation stays selected: an image can get several.

The filter of the animation list (Filter, ``filter_dialog.py``) needs to know things about every
animation. ``FactsLoader`` reads them on a worker thread when the filter or its dialog asks for
them; until then the list is empty and shows how far it is. The filter is saved when it is
applied and holds again after a start.

Auto Approve (``auto_approve_dialog.py``) decides about every gray animation listed, on all pages,
without showing them (``core/auto_approve.py``); it says how many it would approve and mark, and
writes nothing before the user goes through with it. An animation that is no longer approved,
or marked for deletion, loses its prompt in the queue (``withdraw``).

The status line (``core/status.py``) gives the zoom, the field of view of the camera, the pixel
under the cursor and, when the frame shown has ``render.z.png`` (loaded even while hidden), its
distance from the camera, then the size of the rectangles that are drawn. The web viewer has the
same.

With the camera focus on (the checkbox in the bar) the composed image is refocused by the
same distances (``core/focus.py``) on a worker thread, one job at a time: first a quick
preview, then the full quality; only previews while a focus slider is dragged. A new frame
is shown once its first result is there, and playback waits for the full one. Keypoints
are drawn over it and stay sharp.

The aircraft mask (Mask in the layers panel, or M) is painted over the composed and refocused
image, so it stays sharp too (``core/frame_mask.py``). It exists only in memory. With Mask 2
it blinks: a timer shows the image by turns with it and without it.
"""

from __future__ import annotations

import copy
import json
import random
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRectF,
    QRunnable,
    QSettings,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QImage,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter import APP_NAME
from ai_mod_painter.core.animation_filter import (
    AnimationFilter,
    dump_filter,
    dump_saved,
    load_filter,
    load_saved,
)
from ai_mod_painter.core.auto_approve import (
    Measurement,
    Summary,
    apply_decisions,
    dump_limits,
    load_limits,
    measure_animations,
)
from ai_mod_painter.core.compositor import compose, needed_paths, straight_color
from ai_mod_painter.core.compress import Summary as CompressSummary
from ai_mod_painter.core.compress import compress_animations
from ai_mod_painter.core.custom_keypoints import without_custom
from ai_mod_painter.core.depth import (
    DEFAULT_STRIDE,
    distance_cm,
    distances_m,
    enlarged,
    is_reduced,
)
from ai_mod_painter.core.export import ModelCheck, check_models, export_animations
from ai_mod_painter.core.export import Summary as ExportSummary
from ai_mod_painter.core.focus import refocus
from ai_mod_painter.core.frame_mask import frame_mask, mask_paths
from ai_mod_painter.core.image_cache import ImageCache
from ai_mod_painter.core.keypoint_polygons import (
    Shape,
    TicTac,
    dump_polygons,
    load_polygons,
    polygon_names,
)
from ai_mod_painter.core.keypoint_sets import KeypointSet, dump_sets, load_sets
from ai_mod_painter.core.keypoints import (
    SCENE_FILE,
    Box,
    Dot,
    KeypointError,
    KeypointLibrary,
    Sphere,
    aircraft_boxes,
    camera_fov,
    project,
    project_polygons,
    project_tic_tacs,
    read_scene,
    read_weather_time,
    scene_frames,
)
from ai_mod_painter.core.layer_presets import (
    AIRCRAFT_LAYER,
    CYCLE,
    DEPTH_LAYER,
    MASK_LAYER,
    PHOTO_LAYER,
    RENDER_LAYER,
    SMALL_DEPTH_LAYER,
    CyclePhase,
    cycle_layers,
    cycle_phase,
    default_preset,
    image_key,
    image_of,
    is_compressed,
    is_depth,
    keep_states,
    next_cycle_phase,
    only_layer,
    pictures_of,
    with_flags_of,
)
from ai_mod_painter.core.layer_state import LayerState
from ai_mod_painter.core.library import Animation, Frame, scan_animation
from ai_mod_painter.core.manual_keypoints import (
    Key,
    Manual,
    ManualError,
    ManualPoint,
    read_manual,
    write_manual,
)
from ai_mod_painter.core.prompt_colors import color_of
from ai_mod_painter.core.prompt_queue import (
    PROMPTS_DIR,
    QUEUE_DIR,
    SOURCE_LAYER,
    UTC_PLACEHOLDER,
    add_prompt,
    first_source_frame,
    format_utc,
    list_prompts,
    pick_season_prompt,
    prompt_folder,
    why_no_source,
    withdraw,
)
from ai_mod_painter.core.prompt_scene import prompt_scene
from ai_mod_painter.core.resolution import describe_sizes, image_sizes, is_uniform
from ai_mod_painter.core.review import delete_folder, prompt_marks
from ai_mod_painter.core.status import (
    LONGEST_PIXEL,
    following,
    format_boxes,
    format_fov,
    format_pixel,
    format_pixel_distance,
    format_zoom,
)
from ai_mod_painter.core.tags import animation_tags
from ai_mod_painter.ui.animation_panel import AnimationPanel
from ai_mod_painter.ui.auto_approve_dialog import AutoApproveDialog
from ai_mod_painter.ui.compress_dialog import CompressDialog
from ai_mod_painter.ui.custom_keypoints_dialog import CustomKeypointsDialog
from ai_mod_painter.ui.export_dialog import ExportDialog
from ai_mod_painter.ui.facts_loader import FactsLoader
from ai_mod_painter.ui.filter_dialog import FilterDialog
from ai_mod_painter.ui.image_view import ImageView, Polygon
from ai_mod_painter.ui.keypoints_dialog import KeypointsDialog
from ai_mod_painter.ui.layers_panel import CYCLE_MODE, DEFAULT_MODE, LayersPanel
from ai_mod_painter.ui.master_bar import ADD_TIP, AIRCRAFT_BUTTONS, ALL_AIRCRAFT, MasterBar

ERROR_COLOR = "#c0392b"
INFO_COLOR = "#2e9e4f"

CUSTOM_DIALOG_SIZE = 0.85
"""The part of the window the 3D model of Custom keypoints takes at first."""
AIRCRAFT_MARGIN = 0.1
"""The part of the image area kept free on each side of an aircraft zoomed to."""
AIRCRAFT_KEYS = [Qt.Key(Qt.Key.Key_F1 + i) for i in range(AIRCRAFT_BUTTONS)]

FPS = 10
FRAME_INTERVAL_MS = 1000 // FPS
MASK_BLINK_MS = 500
"""How long Mask 2 shows the mask, and then the image without it."""
CYCLE_PLAIN_MS = 1000
CYCLE_KEYPOINTS_MS = 500
"""How long a phase of Cycle lasts without and with the keypoints."""
PREFETCH_IDLE = 3  # frames on each side of the current one
PREFETCH_PLAYING = 12  # frames ahead while playing (wraps around)


WHOLE = ""
"""The key of the image of all visible layers, where Cycle has one for each of its layers."""


def _nothing() -> None:
    """A key that does nothing, and does not reach the widget with the focus either: a combo box
    would jump to the item beginning with it."""


class _TaskSignals(QObject):
    done = Signal(int, object, object)  # token, result, error


class _Task(QRunnable):
    def __init__(self, token: int, fn: Callable[[], object], signals: _TaskSignals) -> None:
        super().__init__()
        self._token = token
        self._fn = fn
        self._signals = signals

    def run(self) -> None:
        try:
            result, error = self._fn(), None
        except Exception as exc:  # reported on the GUI thread
            result, error = None, exc
        self._signals.done.emit(self._token, result, error)


class SOutcome(NamedTuple):
    """What S did: approved the animation, and queued a prompt for it."""

    approved: bool
    queued: bool


@dataclass
class _Batch:
    """Alt+S in progress: the gray rows still to do on ``page``, and the counts."""

    page: int
    todo: list[Path]
    waiting: Path | None = None
    """The row selected, until S is done on it."""
    done: int = 0
    approved: int = 0
    queued: int = 0
    without_prompt: list[str] = field(default_factory=list)

    def counts(self) -> str:
        return f"(approved {self.approved}, queued {self.queued})"


def _scan(path: Path) -> tuple[Animation, dict, list[tuple[str, Path]]]:
    """Worker thread: the animation, the sizes of all its images, its frames with scenes."""
    animation = scan_animation(path)
    # The small depth image is meant to have another size.
    sizes = image_sizes(animation, without=(SMALL_DEPTH_LAYER,))
    return animation, sizes, scene_frames(path)


def _read_names(text: str) -> frozenset[str]:
    """A saved JSON list of names; anything else gives none."""
    try:
        names = json.loads(text)
    except ValueError:
        return frozenset()
    return (
        frozenset(n for n in names if isinstance(n, str))
        if isinstance(names, list)
        else frozenset()
    )


class ElidedLabel(QLabel):
    """A label that gives way in a narrow window: its text then ends with an ellipsis."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumWidth(1)  # instead of the width of the text

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        text, width = self.text(), self.contentsRect().width()
        if self.fontMetrics().horizontalAdvance(text) <= width:
            super().paintEvent(event)
            return
        text = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, width)
        QPainter(self).drawText(self.contentsRect(), self.alignment(), text)


@dataclass
class _Cycle:
    """Cycle is on: where it is, and what to go back to."""

    states: list[LayerState]
    """The layers before it."""
    keypoints: bool
    rectangle: bool
    """Whether Show Keypoints and Show rectangle were pressed."""
    phase: int = 0
    """The index in ``CYCLE``; a frame without its image shows the other one instead."""
    paused: bool = False
    fresh: bool = True
    """Its first image is not on screen yet: the time starts with it."""


class _Focused(NamedTuple):
    """What a focus job made: the images, and the distances to use again for the next one."""

    images: dict[str, QImage]
    made_of: tuple
    """The ``cacheKey`` of the depth image and the size of the images."""
    distances: np.ndarray


class _Mask(NamedTuple):
    """The aircraft mask made last, what it was made of, and its note for the status line."""

    made_of: tuple
    image: QImage
    note: str


class MainWindow(QMainWindow):
    animation_loaded = Signal()
    animation_failed = Signal(str)
    frame_shown = Signal(int)

    def __init__(
        self,
        settings: QSettings | None = None,
        cache: ImageCache | None = None,
        prompts_dir: Path = PROMPTS_DIR,
        queue_dir: Path = QUEUE_DIR,
        rng: random.Random | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        """``cache_dir`` keeps what the filter knows about the animations; ``None``: nothing."""
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self._settings = settings if settings is not None else QSettings()
        self._prompts_dir = Path(prompts_dir)
        self._prompt_name = ""
        """The prompt chosen last; kept while an animation without prompts is open."""
        self._queue_dir = Path(queue_dir)
        self._rng = rng if rng is not None else random.Random()
        self.cache = cache if cache is not None else ImageCache(parent=self)
        self.cache.image_loaded.connect(self._on_image_loaded)

        self._animation: Animation | None = None
        self._index = 0
        self._shown_index: int | None = None
        self._image: QImage | None = None
        self._composed: dict[str, QImage] = {}
        """The layers of the current frame drawn together (``WHOLE``), before the camera focus. In
        Cycle an image for each of its layers. All have the same size."""
        self._finished: dict[str, QImage] = {}
        """The same of the frame shown, after the camera focus."""
        self._cycle: _Cycle | None = None
        self._cycle_timer = QTimer(self)
        self._cycle_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._cycle_timer.setSingleShot(True)  # every phase starts it for its own time
        self._cycle_timer.timeout.connect(self._on_cycle_tick)
        self._focus_token = 0
        """Changes with every composed image; results of earlier ones are dropped."""
        self._focus_running = False
        self._focus_preview = False
        """The running job is a preview."""
        self._focus_next: bool | None = None
        """Start another job after the running one: a preview (True) or the full quality."""
        self._focus_distances: tuple[tuple, np.ndarray] | None = None
        """The distances computed last, with what they were made of (``_Focused``)."""
        self._enlarged: tuple[tuple, QImage] | None = None
        """The reduced depth image drawn last in the whole size, with what it was made of."""
        self._focus_pool = QThreadPool(self)
        self._focus_pool.setMaxThreadCount(1)
        self._focus_signals = _TaskSignals(self)
        self._focus_signals.done.connect(self._on_focused)
        self._mask: QImage | None = None
        """The aircraft mask over the current frame, while Mask is on."""
        self._last_mask: _Mask | None = None
        self._unmasked: tuple[QImage, QImage | None] | None = None
        """The image on screen without its mask, and that mask."""
        self._mask_off = False
        """Mask 2 is in the half of its blinking without the mask."""
        self._blink_timer = QTimer(self)
        self._blink_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._blink_timer.setInterval(MASK_BLINK_MS)
        self._blink_timer.timeout.connect(self._on_blink)
        self._notes: dict[str, str] = {}
        """What the status line says about the filter, the keypoints, the focus and the mask."""
        self._fit_pending = False
        self._aircraft_boxes: list[Box] = []
        """The rectangles of the aircraft in the frame shown, nearest first (F1 to F5; F6: all)."""
        self._zoomed_frame: Path | None = None
        """The frame the zoom was last set for; another one zooms to its aircraft again."""
        self._keypoint_library: KeypointLibrary | None = None
        self._unticked_keypoints: frozenset[str] = frozenset()
        """The names Show Keypoints leaves out; saved, so a new name is drawn."""
        self._polygons: tuple[Shape, ...] = ()
        self._saved_keypoints: dict[str, KeypointSet] = {}
        self._keypoints_dialog: KeypointsDialog | None = None
        self._custom_dialog: CustomKeypointsDialog | None = None
        self._export_dialog: ExportDialog | None = None
        self._compress_dialog: CompressDialog | None = None
        self._filter = AnimationFilter()
        self._saved_filters: dict[str, AnimationFilter] = {}
        self._filter_dialog: FilterDialog | None = None
        self._filter_waits = False
        """The list is to be filtered when the running load is done."""
        self._auto_approve_dialog: AutoApproveDialog | None = None
        self._withdraw_failed = False
        """The last rejected animation still has its prompt in the queue."""
        self._facts = FactsLoader(cache_dir, self)
        self._facts.progress.connect(self._on_facts_progress)
        self._facts.finished.connect(self._on_facts_loaded)
        self._scene_frames: list[tuple[str, Path]] = []
        """Every frame folder of the open animation with ``scene.json``, images or not."""
        self._keypoint_index: int | None = None
        """The frame of ``_scene_frames`` whose keypoints are drawn (the keypoint slider)."""
        self._keypoint_follows: Path | None = None
        """The shown frame the keypoint slider last followed; a new one moves it again."""
        self._edit_folder: Path | None = None
        """The frame folder whose keypoints the mouse and Ctrl+Z change, if any."""
        self._edit_size: tuple[int, int] | None = None
        """The ``image_size`` of a new file there."""
        self._manual: Manual | None = None
        """Its changed points as saved; ``None`` while they cannot be changed."""
        self._moving: Manual | None = None
        """The same with the points being dragged, which are not saved yet."""
        self._undo: list[Manual] = []
        self._overlay: tuple[list, ...] = ([], [])
        """What ``ImageView.set_keypoints`` draws for the frame; Cycle hides it by turns."""
        self._boxes: list[Box] = []
        """The rectangles of the aircraft whose keypoints are drawn, also while not drawn."""
        self._scan_token = 0
        self._scan_pool = QThreadPool(self)
        self._scan_pool.setMaxThreadCount(1)
        self._scan_signals = _TaskSignals(self)
        self._scan_signals.done.connect(self._on_scanned)
        self._loading = False
        """A scan of the selected animation is on its way."""
        self._batch: _Batch | None = None
        self._batch_selecting = False
        self.animation_loaded.connect(self._on_batch_loaded)
        self.animation_failed.connect(self._on_batch_failed)

        self._build_widgets()
        self._build_menus()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)  # coarse timers drift to ~9 fps
        self._timer.setInterval(FRAME_INTERVAL_MS)
        self._timer.timeout.connect(self._on_tick)

        self._restore_settings()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # --- construction ------------------------------------------------------------------

    def _build_widgets(self) -> None:
        self.animations = AnimationPanel()
        self.animations.root_opened.connect(self._on_root_opened)
        self.animations.error.connect(self._show_error)
        self.animations.animation_selected.connect(self._on_animation_selected)
        self.animations.compress_clicked.connect(self.compress)
        self.animations.delete_clicked.connect(self.delete_marked)
        self.animations.auto_approve_clicked.connect(self.auto_approve)
        self.animations.reviews_loaded.connect(self._show_undecided)
        self.animations.rejected.connect(self._on_rejected)
        self.animations.models_folder_changed.connect(self._on_models_folder_changed)
        self.animations.keypoints_toggled.connect(self._on_keypoints_toggled)
        self.animations.rectangle_toggled.connect(self._on_rectangle_toggled)
        self.animations.select_keypoints_clicked.connect(self.select_keypoints)
        self.animations.reset_keypoints_clicked.connect(self.reset_keypoints)
        self.animations.add_keypoints_clicked.connect(self.add_custom_keypoints)
        self.animations.filter_clicked.connect(self.choose_filter)

        self.master = MasterBar()
        self.master.frame_changed.connect(self.set_frame)
        self.master.keypoint_frame_changed.connect(self._on_keypoint_frame_changed)
        self.master.play_toggled.connect(self._on_play_toggled)
        self.master.prompt_changed.connect(self._on_prompt_changed)
        self.master.add_clicked.connect(self.add_prompt)
        self.master.focus_toggled.connect(self._on_focus_toggled)
        self.master.focus_changed.connect(self._on_focus_changed)
        self.master.aircraft_changed.connect(self._zoom_to_aircraft)

        self.view = ImageView()
        self.view.zoom_changed.connect(self._on_zoom_changed)
        self.view.hover_changed.connect(self._on_hover_changed)
        self.view.dots_moved.connect(self._on_dots_moved)
        self.view.menu_requested.connect(self._on_keypoint_menu)

        self.zoom_label = QLabel()
        self.fov_label = QLabel()
        self.pixel_label = QLabel()
        width = self.pixel_label.fontMetrics().horizontalAdvance(LONGEST_PIXEL)
        self.pixel_label.setMinimumWidth(width)
        self.box_label = ElidedLabel()
        self.message_label = QLabel()
        status = QHBoxLayout()
        status.setContentsMargins(6, 2, 6, 2)
        status.setSpacing(0)
        for label in (self.zoom_label, self.fov_label, self.pixel_label, self.box_label):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            status.addWidget(label)
        status.addSpacing(16)
        status.addWidget(self.message_label, 1)
        status_bar = QWidget()
        status_bar.setLayout(status)
        status_bar.setObjectName("statusLine")

        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)
        center_layout.addWidget(self.master)
        center_layout.addWidget(self.view, 1)
        center_layout.addWidget(status_bar)

        self.layers = LayersPanel()
        self.layers.changed.connect(self._on_layers_changed)
        self.layers.default_requested.connect(self.apply_default_preset)
        self.layers.custom_requested.connect(self._leave_cycle_for_custom)
        self.layers.cycle_requested.connect(self.start_cycle)
        self.layers.mask_toggled.connect(self._on_mask_toggled)
        self.layers.mask_mode_changed.connect(self._restart_blinking)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.animations)
        self.splitter.addWidget(center)
        self.splitter.addWidget(self.layers)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([280, 900, 260])
        self.splitter.splitterMoved.connect(self._sync_panel_actions)
        self.setCentralWidget(self.splitter)
        self._on_zoom_changed(self.view.zoom())

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        open_action = QAction("&Open folder…", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self.animations.browse)
        file_menu.addAction(open_action)
        reload_action = QAction("&Reload", self)
        reload_action.setShortcut(QKeySequence("Ctrl+R"))  # F5 is aircraft 5
        reload_action.triggered.connect(self.reload)
        file_menu.addAction(reload_action)
        file_menu.addSeparator()
        exit_action = QAction("E&xit", self)
        exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        export_menu = self.menuBar().addMenu("&Export")
        self.export_action = QAction("&Export…", self)
        self.export_action.triggered.connect(self.export)
        export_menu.addAction(self.export_action)

        view_menu = self.menuBar().addMenu("&View")
        self.show_animations_action = QAction("Show &animations panel", self)
        self.show_animations_action.setCheckable(True)
        self.show_animations_action.setChecked(True)
        self.show_animations_action.toggled.connect(
            lambda on: self.set_panel_visible(self.animations, on)
        )
        self.show_layers_action = QAction("Show &layers panel", self)
        self.show_layers_action.setCheckable(True)
        self.show_layers_action.setChecked(True)
        self.show_layers_action.toggled.connect(lambda on: self.set_panel_visible(self.layers, on))
        view_menu.addAction(self.show_animations_action)
        view_menu.addAction(self.show_layers_action)
        view_menu.addSeparator()
        fit_action = QAction("Zoom to &fit", self)
        fit_action.setShortcut(QKeySequence(Qt.Key.Key_F))
        fit_action.triggered.connect(self.view.fit)
        actual_action = QAction("&100 %", self)
        actual_action.setShortcut(QKeySequence("Ctrl+1"))  # 1 is a tag
        actual_action.triggered.connect(self.view.actual_size)
        view_menu.addAction(fit_action)
        view_menu.addAction(actual_action)

        play_menu = self.menuBar().addMenu("&Playback")
        self.play_action = QAction("&Play / Stop", self)
        self.play_action.setShortcut(QKeySequence(Qt.Key.Key_Space))
        self.play_action.triggered.connect(self.toggle_play)
        play_menu.addAction(self.play_action)
        prev_action = QAction("P&revious frame", self)
        prev_action.setShortcut(QKeySequence(Qt.Key.Key_Comma))
        prev_action.triggered.connect(lambda: self.step(-1))
        next_action = QAction("&Next frame", self)
        next_action.setShortcut(QKeySequence(Qt.Key.Key_Period))
        next_action.triggered.connect(lambda: self.step(1))
        play_menu.addAction(prev_action)
        play_menu.addAction(next_action)

        self.master.left_toggle.setChecked(True)
        self.master.right_toggle.setChecked(True)
        self.master.left_toggle.toggled.connect(self.show_animations_action.setChecked)
        self.master.right_toggle.toggled.connect(self.show_layers_action.setChecked)
        self.show_animations_action.toggled.connect(self.master.left_toggle.setChecked)
        self.show_layers_action.toggled.connect(self.master.right_toggle.setChecked)

    # --- panels ------------------------------------------------------------------------

    def set_panel_visible(self, panel: QWidget, visible: bool) -> None:
        index = self.splitter.indexOf(panel)
        if visible:
            panel.show()
            sizes = self.splitter.sizes()
            if sizes[index] == 0:
                sizes[index] = 260
                self.splitter.setSizes(sizes)
        else:
            panel.hide()

    def panel_visible(self, panel: QWidget) -> bool:
        return panel.isVisibleTo(self) and self.splitter.sizes()[self.splitter.indexOf(panel)] > 0

    def _sync_panel_actions(self, *_args) -> None:
        sizes = self.splitter.sizes()
        for panel, action in (
            (self.animations, self.show_animations_action),
            (self.layers, self.show_layers_action),
        ):
            shown = sizes[self.splitter.indexOf(panel)] > 0
            if action.isChecked() != shown:
                action.blockSignals(True)
                action.setChecked(shown)
                action.blockSignals(False)
                toggle = (
                    self.master.left_toggle
                    if panel is self.animations
                    else self.master.right_toggle
                )
                toggle.blockSignals(True)
                toggle.setChecked(shown)
                toggle.blockSignals(False)
                if not shown:
                    panel.hide()

    # --- root and animation ------------------------------------------------------------

    def open_root(self, root: Path) -> bool:
        return self.animations.open_root(Path(root))

    def _on_root_opened(self, root: Path) -> None:
        self.cancel_batch()
        self._settings.setValue("root", str(root))
        self._close_animation()
        self.message_label.setText("")
        if self._filter_dialog is not None:  # it lists the values of the folder before
            self._filter_dialog.close()
        self._facts.set_root(root)
        self._filter_waits = False
        if not self.animations.all_animations:
            self.view.set_message("No animation folders in this folder")
        else:
            self.view.set_message("Choose an animation on the left")
        if self._filter.is_active():
            self._apply_filter()

    def _close_animation(self) -> None:
        self.stop()
        self._scan_token += 1
        self._loading = False
        self._animation = None
        self._index = 0
        self._shown_index = None
        self._image = None
        self._drop_focus()
        self._drop_mask()
        self._scene_frames = []
        self._keypoint_index = None
        self._keypoint_follows = None
        self.master.set_frames([])
        self.master.set_keypoint_frames([])
        self.layers.set_layers([])
        self.layers.set_size_warning(None)
        self.view.set_image(None)
        self._update_aircraft()
        self.load_prompts()
        self._update_keypoints()
        self._update_status()
        self.master.set_focus_available(False)
        self._update_add_button()

    def open_animation(self, path: Path) -> None:
        """Scan the animation on a worker thread, then show it.

        Playback keeps running. The frame number stays when the new animation has that
        many frames, else it is the first frame.
        """
        self._scan_token += 1
        token = self._scan_token
        self._loading = True
        self.view.set_message(f"Loading {Path(path).name}…")
        self._scan_pool.start(_Task(token, lambda: _scan(Path(path)), self._scan_signals))

    def reload(self) -> None:
        """Ctrl+R: list the root again and rescan the open animation (new frames and files)."""
        self.cancel_batch()
        self.animations.reload_root()
        self._check_facts()
        self._rescan_open()
        self.load_prompts()

    def delete_marked(self) -> None:
        """Delete Selected: after a confirmation, permanently delete the marked animations.

        Their prompts leave the queue first. Does nothing until the marks of all are read.
        """
        if not self.animations.are_reviews_loaded():
            return
        self.cancel_batch()
        marked = self.animations.marked_animations()
        hidden = self.animations.hidden_marked_count()
        if not marked or not self._confirm_delete(len(marked), hidden):
            return
        if self._animation is not None and self._animation.path in marked:
            self._close_animation()
            self.view.set_message("Choose an animation on the left")
        failed = []
        for path in marked:
            try:
                withdraw(path, self._queue_dir)
                delete_folder(path)
            except OSError as error:
                failed.append(f"{path.name} ({error.strerror or error})")
        self.animations.reload_root(refilter=False)
        if not self._facts.is_loading():
            self._facts.outdate()  # there may be new animations
        if failed:
            self._show_error("Cannot delete " + ", ".join(failed))
        else:
            count = len(marked)
            self._show_info(f"Deleted {count} animation folder{'s' if count != 1 else ''}")

    def _confirm_delete(self, count: int, hidden: int) -> bool:
        folders = f"{count} animation folder{'s' if count != 1 else ''}"
        kept = f"\n\nThe filter hides {hidden} more marked; they are not deleted." if hidden else ""
        answer = QMessageBox.question(
            self,
            "Delete Selected",
            f"Permanently delete {folders}?\n\nThis cannot be undone.{kept}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _rescan_open(self) -> None:
        """Read the open animation again, unless another one was selected and so replaces it."""
        selected = self.animations.selected_animation()
        if self._animation is not None and selected in (None, self._animation.path):
            self._scan_token += 1
            token = self._scan_token
            self._loading = True
            path = self._animation.path
            self._scan_pool.start(_Task(token, lambda: _scan(path), self._scan_signals))

    def _on_scanned(self, token: int, result: tuple | None, error: Exception | None) -> None:
        if token != self._scan_token:
            return
        self._loading = False
        if error is not None or result is None:
            self._close_animation()
            self._show_error(f"Cannot read the animation: {error}")
            self.view.set_message("Cannot read this animation")
            self.animation_failed.emit(f"cannot read the animation: {error}")
            return

        animation, sizes, scenes = result
        reloading = self._animation is not None and self._animation.path == animation.path
        previous_frame = (
            self._animation.frames[self._index].name
            if reloading and self._animation.frames
            else None
        )
        previous_index = self._index

        self._animation = animation
        self.message_label.setText("")
        preset = default_preset(animation.layers)
        if reloading:
            self._set_layer_states(keep_states(self.layers.states(), preset))
            if self._cycle is not None:
                self._cycle.states = keep_states(self._cycle.states, preset)
        else:
            self._set_layer_states(preset)
            if self._cycle is None:
                self.layers.set_mode(DEFAULT_MODE)
            else:
                self._cycle.states = preset
                self._cycle.fresh = True
                if not self._cycle.paused:
                    self._cycle.phase = 0
        self.master.set_frames([f.name for f in animation.frames])
        self._scene_frames = scenes
        self._keypoint_index = None
        self._keypoint_follows = None
        self.master.set_keypoint_frames([name for name, _path in scenes])
        self.load_prompts()
        self.layers.set_size_warning(None if is_uniform(sizes) else describe_sizes(sizes))
        self._shown_index = None

        if not animation.frames:
            self.stop()
            self._image = None
            self._drop_focus()
            self._drop_mask()
            self.view.set_image(None)
            self._update_aircraft()
            self._update_keypoints()
            self.view.set_message("No images in this animation")
            self._update_status()
            self.master.set_focus_available(False)
            self._update_add_button()
            self.animation_loaded.emit()
            return

        index = 0
        if reloading:
            names = [f.name for f in animation.frames]
            if previous_frame in names:
                index = names.index(previous_frame)
        elif 0 <= previous_index < len(animation.frames):
            index = previous_index
        self._fit_pending = not reloading
        self.view.set_message("")
        self._index = -1
        self.set_frame(index)
        self.animation_loaded.emit()

    @property
    def animation(self) -> Animation | None:
        return self._animation

    def _set_layer_states(self, states: list[LayerState]) -> None:
        assert self._animation is not None
        counts = {layer.key: layer.frame_count for layer in self._animation.layers}
        self.layers.set_layers(states, counts, len(self._animation.frames))

    def apply_default_preset(self) -> None:
        """Choosing Default in the layers combo: the preset again for the open animation."""
        self._end_cycle()
        self.layers.set_mode(DEFAULT_MODE)
        if self._animation is None:
            return
        self._set_layer_states(default_preset(self._animation.layers))
        self._on_layers_changed()

    # --- cycle -------------------------------------------------------------------------

    def start_cycle(self) -> None:
        """Choosing Cycle in the layers combo, also again: from its first phase."""
        self._end_cycle()
        self._cycle = _Cycle(
            self.layers.states(),
            self.animations.is_keypoints_on(),
            self.animations.is_rectangle_on(),
        )
        self.layers.set_mode(CYCLE_MODE)
        self.animations.set_overlays(keypoints=False, rectangle=False, enabled=False)
        self.master.set_keypoints_on(True)
        if not (self._cycle.keypoints or self._cycle.rectangle):
            self._keypoint_follows = None  # as when one of them is switched on
        self._update_editing()
        self._on_layers_changed()

    def _end_cycle(self) -> None:
        """Give the buttons back what they were; the caller says which layers to show."""
        cycle, self._cycle = self._cycle, None
        if cycle is None:
            return
        self._cycle_timer.stop()
        self.layers.set_cycle_paused(False)
        self.layers.show_states(cycle.states)
        self.animations.set_overlays(cycle.keypoints, cycle.rectangle, enabled=True)
        self.master.set_keypoints_on(cycle.keypoints or cycle.rectangle)
        self._set_note("cycle", "")

    def _leave_cycle_for_custom(self) -> None:
        """Choosing Custom in the layers combo: the layers as they were before Cycle."""
        if self._cycle is not None:
            states = self._cycle.states
            self._end_cycle()
            if self._animation is not None:
                self._set_layer_states(states)
            self._on_layers_changed()

    def toggle_cycle_pause(self) -> None:
        """C: stop Cycle where it is, or let it go on. Does nothing without Cycle."""
        cycle = self._cycle
        if cycle is None:
            return
        cycle.paused = not cycle.paused
        self.layers.set_cycle_paused(cycle.paused)
        if cycle.paused:
            self._cycle_timer.stop()
        else:
            self.view.select(frozenset())
            if not cycle.fresh:
                self._start_phase_timer()
            if self._moving is not None:  # the points being dragged go back
                self._moving = None
                self._update_keypoints()
        self._update_editing()

    def _start_phase_timer(self) -> None:
        with_keypoints = CYCLE[self._cycle.phase].keypoints
        self._cycle_timer.start(CYCLE_KEYPOINTS_MS if with_keypoints else CYCLE_PLAIN_MS)

    def _phase(self) -> CyclePhase | None:
        """What Cycle shows of the frame on screen; ``None`` without any of its images."""
        if self._cycle is None or self._animation is None or self._shown_index is None:
            return None
        frame = self._animation.frames[self._shown_index]
        number = cycle_phase(frame, self._cycle.phase)
        if number is None:
            return None
        return replace(CYCLE[number], layer=image_key(frame, CYCLE[number].layer))

    def _on_cycle_tick(self) -> None:
        """The next phase of the frame on screen, also while another one is still decoding."""
        if self._cycle is None:
            return
        frame = number = None
        if self._animation is not None and self._shown_index is not None:
            frame = self._animation.frames[self._shown_index]
            number = cycle_phase(frame, self._cycle.phase)
        if number is None:  # nothing to change now: look again after the same time
            self._start_phase_timer()
            return
        self._cycle.phase = next_cycle_phase(frame, number)
        self._start_phase_timer()
        self._show_phase()
        if self._unmasked is not None:  # with its own mask: that of the next frame may be made
            self._unmasked = (self._image_to_show(), self._unmasked[1])
            self._draw_image()
        self._draw_overlay()
        self._update_status()

    def _show_phase(self) -> None:
        """The eyes and Show Keypoints as the phase of the frame on screen has them."""
        if self._cycle is None:
            return
        phase, states = self._phase(), self.layers.states()
        if phase is not None:
            states = only_layer(states, phase.layer)
            note = ""
        else:
            states = with_flags_of(states, default_preset(self._animation.layers))
            frame = self._animation.frames[self._shown_index]
            note = f"Cycle: neither {PHOTO_LAYER} nor {RENDER_LAYER} in {frame.name}"
        self.layers.show_states(states)
        self.animations.set_overlays(
            keypoints=phase is not None and phase.keypoints, rectangle=False, enabled=False
        )
        self._set_note("cycle", note)

    def _stacks(self, frame: Frame, states: list[LayerState]) -> dict[str, list[LayerState]]:
        """The images to make of a frame: what each is called and the layers it is made of."""
        if self._cycle is None:
            return {WHOLE: states}
        layers = cycle_layers(frame)
        if not layers:
            return {WHOLE: with_flags_of(states, default_preset(self._animation.layers))}
        return {layer: only_layer(states, layer) for layer in layers}

    def _image_to_show(self) -> QImage | None:
        phase = self._phase()
        return self._finished.get(phase.layer if phase is not None else WHOLE)

    # --- Auto Approve ------------------------------------------------------------------

    def auto_approve(self) -> None:
        """The Auto Approve button: the dialog that decides about all gray animations listed.

        It shows the result first; the limits are remembered when the user goes through with it.
        """
        if self.animations.root is None:
            return
        models = self.animations.models_folder
        if models is None:
            self._ask_for_models_folder("Auto Approve")
            return
        self.cancel_batch()

        def measure_all(animations, report, is_cancelled) -> Measurement:
            return measure_animations(animations, models, report, is_cancelled)

        def apply_all(decisions, report, is_cancelled) -> Summary:
            return apply_decisions(
                decisions,
                models,
                self._prompts_dir,
                self._queue_dir,
                self._rng,
                report,
                is_cancelled,
            )

        limits = load_limits(self._settings.value("auto_approve", "", type=str))
        dialog = AutoApproveDialog(limits, measure_all, apply_all, self)
        dialog.confirmed.connect(
            lambda chosen: self._settings.setValue("auto_approve", dump_limits(chosen))
        )
        dialog.done_with.connect(self._on_auto_approved)
        dialog.finished.connect(self._on_auto_approve_closed)
        self._auto_approve_dialog = dialog
        self._show_undecided()
        dialog.open()

    def _show_undecided(self) -> None:
        """Tell the dialog which animations there are, once that is known."""
        if self._auto_approve_dialog is not None:
            if self.animations.are_reviews_loaded() and not self._filter_waits:
                self._auto_approve_dialog.set_animations(self.animations.undecided_animations())

    def _on_auto_approved(self, summary: Summary) -> None:
        self.animations.show_reviews(summary.reviews)
        self._update_marks()

    def _on_auto_approve_closed(self) -> None:
        if self._auto_approve_dialog is not None:
            self._auto_approve_dialog.deleteLater()
            self._auto_approve_dialog = None

    # --- export and compress -----------------------------------------------------------

    def export(self) -> None:
        """Export → Export…: the dialog that writes the animations listed into another folder."""
        sources = self._sources_for("Export")
        if sources is None:
            return
        root, models = sources
        custom, sets = copy.deepcopy(self._keypoint_library.custom), dict(self._saved_keypoints)

        def export_all(animations, target, stride, title, report, is_cancelled) -> ExportSummary:
            return export_animations(
                animations,
                target,
                models,
                custom,
                sets,
                report,
                is_cancelled,
                f"{title} in {root}",
                stride=stride,
            )

        def keep(folder: str, stride: int) -> None:
            self._settings.setValue("export_folder", folder)
            self._settings.setValue("depth_stride", stride)

        target = self._settings.value("export_folder", "", type=str)
        check = self._model_check(models)
        dialog = ExportDialog(target, self._stride(), sources, check, export_all, self)
        dialog.confirmed.connect(keep)
        dialog.finished.connect(self._on_export_closed)
        self._export_dialog = dialog
        self._show_listed()
        dialog.open()

    def compress(self) -> None:
        """The Compress button: the dialog that turns the PNG images of the animations listed into
        JPEG XL and deletes them."""
        sources = self._sources_for("Compress")
        if sources is None:
            return
        root, models = sources

        def compress_all(animations, stride, report, is_cancelled) -> CompressSummary:
            return compress_animations(
                animations, models, self._queue_dir, report, is_cancelled, stride=stride
            )

        check = self._model_check(models)
        dialog = CompressDialog(root, self._stride(), check, compress_all, self)
        dialog.confirmed.connect(lambda stride: self._settings.setValue("depth_stride", stride))
        dialog.ended.connect(self._on_compressed)
        dialog.finished.connect(self._on_compress_closed)
        self._compress_dialog = dialog
        self._show_listed()
        dialog.open()

    def _stride(self) -> int:
        """That of ``z.jxl``, the same for both: then Export can copy what Compress made."""
        return self._settings.value("depth_stride", DEFAULT_STRIDE, type=int)

    def _sources_for(self, what: str) -> tuple[Path, Path] | None:
        """The folders with the animations and the models, or say which one is missing."""
        root, models = self.animations.root, self.animations.models_folder
        if root is None:
            self._show_error(f"{what}: open a folder with animations first")
            return None
        if models is None or self._keypoint_library is None:
            self._ask_for_models_folder(what)
            return None
        self.cancel_batch()
        self.stop()
        return root, models

    @staticmethod
    def _model_check(models: Path) -> Callable[..., ModelCheck]:
        return lambda animations, report, is_cancelled: check_models(
            animations, models, report, is_cancelled
        )

    def _show_listed(self) -> None:
        """Tell the open dialog which animations are listed, once the filter knows."""
        for dialog in (self._export_dialog, self._compress_dialog):
            if dialog is not None and not self._filter_waits:
                dialog.set_animations(self.animations.animations)

    def _on_compressed(self) -> None:
        """The open animation may have other images now."""
        self.cache.clear()
        self._rescan_open()

    def _on_export_closed(self) -> None:
        if self._export_dialog is not None:
            self._export_dialog.deleteLater()
            self._export_dialog = None

    def _on_compress_closed(self) -> None:
        if self._compress_dialog is not None:
            self._compress_dialog.deleteLater()
            self._compress_dialog = None

    # --- filter ------------------------------------------------------------------------

    def choose_filter(self) -> None:
        """The Filter button: the dialog that picks which animations are listed."""
        if self.animations.root is None:
            return
        self.cancel_batch()
        can_measure = self.animations.models_folder is not None
        dialog = FilterDialog(self._filter, self._saved_filters, can_measure, self)
        dialog.applied.connect(self.set_filter)
        dialog.saved_changed.connect(self._on_saved_filters_changed)
        dialog.sizes_needed.connect(lambda: self._load_facts(sizes=True))
        dialog.finished.connect(self._on_filter_dialog_closed)
        self._filter_dialog = dialog
        self._show_facts()
        self._load_facts(self._filter.needs_sizes())
        dialog.open()

    def set_filter(self, chosen: AnimationFilter) -> None:
        self._settings.setValue("filter", dump_filter(chosen))
        self._filter = chosen
        self.cancel_batch()
        self._apply_filter()

    def _apply_filter(self) -> None:
        """List what fits the filter, now or when everything it needs is read."""
        chosen, facts = self._filter, self._facts
        self._set_note("filter", "")
        active = chosen.is_active()
        self.animations.set_filter((lambda p: chosen.matches(facts.facts(p))) if active else None)
        self._filter_waits = chosen.needs_files() and self._load_facts(chosen.needs_sizes())
        if self._filter_waits:
            self.animations.show_progress(0, len(self.animations.all_animations))
        else:
            self._refilter()

    def _refilter(self) -> None:
        self._filter_waits = False
        self.animations.refilter()
        if self._filter.is_active() and not self.animations.animations:
            note = "No animation matches the filter"
            if self._filter.needs_sizes() and self.animations.models_folder is None:
                note += ": the size needs the folder with aircraft models"
            self._set_note("filter", note)
        else:
            self._set_note("filter", "")
        self._show_undecided()
        self._show_listed()

    def _load_facts(self, sizes: bool) -> bool:
        """Read what is not known yet; ``False`` when that is nothing."""
        animations = self.animations.all_animations
        started = self._facts.load(animations, sizes)
        if started and self._filter_dialog is not None:
            self._filter_dialog.set_progress(0, len(animations))
        return started

    def _check_facts(self) -> None:
        """After a reload: read again what changed, and filter by it."""
        self._facts.outdate()
        if self._filter.needs_files():
            self._filter_waits = self._load_facts(self._filter.needs_sizes())

    def _on_facts_progress(self, done: int, total: int) -> None:
        if self._filter_waits:
            self.animations.show_progress(done, total)
        if self._filter_dialog is not None:
            self._filter_dialog.set_progress(done, total)

    def _on_facts_loaded(self) -> None:
        self._show_facts()
        if self._filter_waits:
            self._refilter()

    def _show_facts(self) -> None:
        if self._filter_dialog is not None:
            facts = self._facts.facts
            self._filter_dialog.set_facts([facts(p) for p in self.animations.all_animations])

    def _on_saved_filters_changed(self, saved: dict[str, AnimationFilter]) -> None:
        self._saved_filters = saved
        self._settings.setValue("saved_filters", dump_saved(saved))

    def _on_filter_dialog_closed(self) -> None:
        if self._filter_dialog is not None:
            self._filter_dialog.deleteLater()
            self._filter_dialog = None

    # --- keypoints ---------------------------------------------------------------------

    def _on_models_folder_changed(self, folder: Path | None) -> None:
        self._facts.set_models_folder(folder)
        if self._filter.needs_sizes() and self.animations.root is not None:
            self._apply_filter()
        self._settings.setValue("models_folder", str(folder) if folder is not None else "")
        self._keypoint_library = KeypointLibrary(folder) if folder is not None else None
        if self._keypoints_dialog is not None:  # it lists the names of the folder before
            self._keypoints_dialog.close()
        self._update_keypoints()
        self._update_aircraft()
        if self.master.aircraft() is not None:
            self._zoom_to_aircraft()
        if self.layers.mask_button.isChecked():  # the models give the centres of the aircraft
            self._on_layers_changed()

    def _on_keypoints_toggled(self, on: bool) -> None:
        button, other_on = self.animations.keypoints_button, self.animations.is_rectangle_on()
        self._on_overlay_toggled("Show Keypoints", button, on, other_on)

    def _on_rectangle_toggled(self, on: bool) -> None:
        button, other_on = self.animations.rectangle_button, self.animations.is_keypoints_on()
        self._on_overlay_toggled("Show rectangle", button, on, other_on)

    def _on_overlay_toggled(
        self, title: str, button: QPushButton, on: bool, other_on: bool
    ) -> None:
        """Show Keypoints or Show rectangle: without a models folder it asks and stays off.

        The keypoint slider serves both. The first one switched on puts it on the frame shown.
        """
        if on and self._keypoint_library is None:
            button.blockSignals(True)
            button.setChecked(False)
            button.blockSignals(False)
            self._ask_for_models_folder(title)
            return
        self.master.set_keypoints_on(on or other_on)
        if on and not other_on:
            self._follow_shown_frame()
        self._update_keypoints()

    def _click_overlay(self, button: QPushButton) -> None:
        """K and R: like a click on the button, which Cycle does not take either."""
        if self._cycle is None:
            button.click()

    def _ask_for_models_folder(self, title: str) -> None:
        QMessageBox.information(
            self,
            title,
            "Choose the folder with the aircraft models first.\n\n"
            "Use the … button next to “Folder with aircraft models”.",
        )

    def select_keypoints(self) -> None:
        """Open the dialog with every keypoint name in the models folder and the polygons.

        It stays open next to the main window; asked for again it comes to the front.
        """
        if self._keypoints_dialog is not None:
            self._keypoints_dialog.raise_()
            self._keypoints_dialog.activateWindow()
            return
        library = self._keypoint_library
        if library is None:
            self._ask_for_models_folder("Keypoints")
            return
        names = library.names()
        if not names:
            QMessageBox.information(
                self, "Keypoints", f"No aircraft model with keypoints in\n{library.models_dir}"
            )
            return
        dialog = KeypointsDialog(
            names,
            self._unticked_keypoints,
            self._polygons,
            self._saved_keypoints,
            self,
            library.spheres(),
            library.names_by_model(),
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.unticked_changed.connect(self._set_unticked_keypoints)
        dialog.polygons_changed.connect(self._set_polygons)
        dialog.saved_changed.connect(self._on_saved_keypoints_changed)
        dialog.finished.connect(self._on_keypoints_dialog_closed)
        self._keypoints_dialog = dialog
        dialog.show()

    def _on_keypoints_dialog_closed(self) -> None:
        self._keypoints_dialog = None

    def add_custom_keypoints(self) -> None:
        """Open the 3D models, on the main aircraft of the frame shown, to add keypoints to them."""
        library = self._keypoint_library
        if library is None:
            self._ask_for_models_folder("Custom keypoints")
            return
        if not library.models_with_surface():
            text = f"No aircraft model with keypoints and a surface in\n{library.models_dir}"
            QMessageBox.information(self, "Custom keypoints", text)
            return
        dialog = CustomKeypointsDialog(library, self._main_model(), self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.resize(self.size() * CUSTOM_DIALOG_SIZE)
        dialog.changed.connect(self._update_keypoints)
        dialog.finished.connect(self._on_custom_dialog_closed)
        self._custom_dialog = dialog
        self.view.set_custom_blinking(False)
        dialog.show()

    def _on_custom_dialog_closed(self) -> None:
        self._custom_dialog = None
        self.view.set_custom_blinking(True)
        library = self._keypoint_library
        if self._keypoints_dialog is not None and library is not None:
            self._keypoints_dialog.set_names(
                library.names(), library.spheres(), library.names_by_model()
            )

    def _main_model(self) -> str | None:
        """The model of the main aircraft in the frame shown, or of the first one."""
        if self._animation is None or self._shown_index is None:
            return None
        try:
            scene = read_scene(self._animation.frames[self._shown_index].path)
        except KeypointError:
            return None
        if scene is None or not scene.aircraft:
            return None
        return scene.aircraft[scene.main or 0].model_id

    def _on_saved_keypoints_changed(self, saved: dict[str, KeypointSet]) -> None:
        self._saved_keypoints = saved
        self._settings.setValue("saved_keypoints", dump_sets(saved))

    def _set_polygons(self, polygons: tuple[Shape, ...]) -> None:
        self._polygons = polygons
        self._settings.setValue("keypoint_polygons", dump_polygons(polygons))
        self._update_keypoints()

    def _set_unticked_keypoints(self, names: frozenset[str]) -> None:
        self._unticked_keypoints = names
        # As JSON: QSettings does not give back a list of no or one item as a list.
        self._settings.setValue("unticked_keypoints", json.dumps(sorted(without_custom(names))))
        self._update_keypoints()

    def _follow_shown_frame(self) -> None:
        """Put the keypoint slider on the frame shown; without its scene, draw nothing."""
        if self._animation is None or self._shown_index is None:
            return
        frame = self._animation.frames[self._shown_index]
        self._keypoint_follows = frame.path
        names = [name for name, _path in self._scene_frames]
        if frame.name in names:
            self._keypoint_index = names.index(frame.name)
            self.master.set_keypoint_frame(self._keypoint_index)
        else:
            self._keypoint_index = None  # the slider stays where it was

    def _on_keypoint_frame_changed(self, index: int) -> None:
        """The keypoint slider dragged: keypoints of that frame, the image stays."""
        self._keypoint_index = index if 0 <= index < len(self._scene_frames) else None
        self._update_keypoints()

    def _update_keypoints(self) -> None:
        """Draw the keypoints, polygons, TicTacs and rectangles of the keypoint slider's frame.

        The polygons, TicTacs and spheres of all aircraft are drawn from the farthest to the
        nearest. Problems go to the status line. In Cycle the keypoints are made in every phase.
        """
        message = ""
        dots: list = []
        shapes: list[Polygon | Sphere] = []
        boxes: list = []
        labels: list = []
        image = self._image
        library = self._keypoint_library
        self._set_edit_folder(self._frame_to_edit())
        self._manual = None
        self._boxes = []
        keypoints_on = self._are_keypoints_wanted()
        rectangle_on = self.animations.is_rectangle_on()
        if self._cycle is not None and keypoints_on and library is None and image is not None:
            message = "Keypoints: no folder with aircraft models"
        if (
            (keypoints_on or rectangle_on)
            and library is not None
            and image is not None
            and self._animation is not None
            and self._shown_index is not None
        ):
            if self._keypoint_index is None:
                name, path = self._animation.frames[self._shown_index].name, None
            else:
                name, path = self._scene_frames[self._keypoint_index]
            try:
                scene = read_scene(path) if path is not None else None
                if scene is None:
                    message = f"Keypoints: no scene.json in {name}"
                else:
                    size = (image.width(), image.height())
                    unticked = self._unticked_keypoints
                    pinned = polygon_names(self._polygons)
                    saved, problem = self._read_manual(path, scene.image_size or size)
                    if problem:
                        self._moving = None  # it could not be saved: show it where it was
                    manual = (self._moving or saved).points_in(size)
                    pairs = [s.spheres for s in self._polygons if isinstance(s, TicTac)]
                    tic_tacs, joined = project_tic_tacs(scene, library, size, pairs, manual)
                    projection = project(
                        scene, library, size, keypoints_on, unticked, pinned, manual, joined
                    )
                    if keypoints_on:
                        dots, labels = projection.dots, projection.labels
                        names = [s.points for s in self._polygons if not isinstance(s, TicTac)]
                        areas = iter(project_polygons(scene, library, size, names, manual))
                        tic_tac_areas = iter(tic_tacs)
                        polygons = [
                            Polygon(area, QColor(shape.line), QColor(shape.fill))
                            for shape in self._polygons
                            for area in next(tic_tac_areas if isinstance(shape, TicTac) else areas)
                        ]
                        # At the same distance they keep this order.
                        shapes = sorted(
                            [*polygons, *projection.spheres],
                            key=lambda shape: shape.distance,
                            reverse=True,
                        )
                    self._boxes = projection.boxes
                    if rectangle_on:
                        boxes = projection.boxes
                    if path == self._edit_folder and not problem:
                        if any(dot.key is not None for dot in dots):
                            self._manual = saved
                            self._edit_size = scene.image_size or size
                    notes = [*projection.notes, problem] if problem else projection.notes
                    if notes:
                        message = "Keypoints: " + "; ".join(notes)
                    elif keypoints_on and unticked and not (dots or labels or shapes):
                        if unticked.issuperset(library.names()):
                            message = "Keypoints: none is ticked (the … next to Show Keypoints)"
            except KeypointError as error:
                message = f"Keypoints: {error}"
        self._overlay = (dots, shapes, boxes, labels)
        self._draw_overlay()
        sizes = ""
        if boxes and image is not None:
            sizes = format_boxes(boxes, (image.width(), image.height()))
        self.box_label.setText(following(sizes))
        self.box_label.setToolTip(sizes)
        self._set_note("keypoints", message)
        self._update_editing()

    def _are_keypoints_wanted(self) -> bool:
        """Show Keypoints is on, or Cycle shows them by turns."""
        if self._cycle is not None:
            return self._phase() is not None
        return self.animations.is_keypoints_on()

    def _draw_overlay(self) -> None:
        phase = self._phase()
        if self._cycle is not None and (phase is None or not phase.keypoints):
            self.view.set_keypoints([], [])
        else:
            self.view.set_keypoints(*self._overlay)

    # --- keypoints changed by hand -----------------------------------------------------

    @staticmethod
    def _read_manual(folder: Path, size: tuple[int, int]) -> tuple[Manual, str]:
        """The changed points of a frame, or none and what is wrong with their file."""
        try:
            return read_manual(folder, size), ""
        except (ManualError, OSError) as error:
            return Manual(size), str(error)

    def _frame_to_edit(self) -> Path | None:
        """The frame shown, when Show Keypoints draws the points of just this one.

        Cycle keeps it in every phase, and with it what Ctrl+Z takes back.
        """
        if (
            not self._are_keypoints_wanted()
            or self._keypoint_library is None
            or self._animation is None
            or self._shown_index is None
            or self._keypoint_index is None
        ):
            return None
        name, path = self._scene_frames[self._keypoint_index]
        return path if name == self._animation.frames[self._shown_index].name else None

    def _set_edit_folder(self, folder: Path | None) -> None:
        """Another frame: Ctrl+Z must not change points that are not on screen."""
        if folder != self._edit_folder:
            self._edit_folder = folder
            self._undo.clear()
            self._moving = None
            self.view.set_editable(False)
            self.view.select(frozenset())

    def _can_edit(self) -> bool:
        if self._manual is None or self.is_playing():
            return False
        if self._cycle is None:
            return True
        phase = self._phase()
        return self._cycle.paused and phase is not None and phase.keypoints

    def _update_editing(self) -> None:
        on = self._can_edit()
        if not on:
            self._moving = None
        if self.view.is_editable() != on:
            self.view.set_editable(on)
        self.animations.reset_keypoints_button.setEnabled(on and bool(self._manual.points))

    def _on_dots_moved(self, moved: list[Dot], finished: bool) -> None:
        if not self._can_edit() or self._image is None:
            return
        size = (self._image.width(), self._image.height())
        points = {
            dot.key: ManualPoint(dot.x, dot.y, None if dot.hidden is None else not dot.hidden)
            for dot in moved
        }
        if finished:
            self._change_manual(lambda manual: manual.with_points(points, size))
        else:
            self._moving = self._manual.with_points(points, size)
            self._update_keypoints()

    def _set_keypoints_visible(self, keys: frozenset[Key], visible: bool) -> None:
        if self._image is None:
            return
        size = (self._image.width(), self._image.height())
        points = {
            dot.key: ManualPoint(dot.x, dot.y, visible)
            for dot in self.view.dots()
            if dot.key in keys
        }
        self._change_manual(lambda manual: manual.with_points(points, size))

    def _keypoint_menu(self, keys: frozenset[Key]) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Visible", lambda: self._set_keypoints_visible(keys, True))
        menu.addAction("Hidden", lambda: self._set_keypoints_visible(keys, False))
        menu.addSeparator()
        reset = menu.addAction(
            "Reset", lambda: self._change_manual(lambda manual: manual.without(keys))
        )
        reset.setEnabled(self._manual is not None and not keys.isdisjoint(self._manual.points))
        return menu

    def _on_keypoint_menu(self, keys: frozenset[Key], where: QPoint) -> None:
        if self._can_edit():
            menu = self._keypoint_menu(keys)
            menu.exec(where)
            menu.deleteLater()

    def select_all_keypoints(self) -> None:
        """Ctrl+A: the points drawn of every aircraft with a part in the image, also those of its
        points that lie beside it."""
        if not self._can_edit() or self._image is None:
            return
        size = (self._image.width(), self._image.height())
        inside = {box.aircraft_id for box in self._boxes if box.reaches_into(size)}
        keys = {dot.key for dot in self.view.dots() if dot.key is not None}
        self.view.select(frozenset(key for key in keys if key[0] in inside))

    def reset_keypoints(self) -> None:
        """Shift+R: ask, then take back every manual change in the frame shown."""
        folder = self._edit_folder
        if not self._can_edit() or not self._manual.points:
            return
        count = len(self._manual.points)
        answer = QMessageBox.question(
            self,
            "Reset Keypoints",
            f"Reset all manual changes of keypoints in {folder.name}?"
            f" ({count} keypoint{'s' if count != 1 else ''})",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes and folder == self._edit_folder:
            self._change_manual(lambda manual: manual.without(manual.points))

    def undo_keypoints(self) -> None:
        """Ctrl+Z: the points as they were before the last change of the frame shown."""
        if self._undo and self._can_edit() and self._moving is None:
            before = self._undo[-1]
            if self._save_manual(lambda _manual: before) is not None:
                self._undo.pop()

    def _change_manual(self, change: Callable[[Manual], Manual]) -> None:
        before = self._save_manual(change)
        if before is not None:
            self._undo.append(before)

    def _save_manual(self, change: Callable[[Manual], Manual]) -> Manual | None:
        """Change the points of the frame shown and save them.

        Returns those before, or ``None`` when nothing changed or could be saved. The file is
        read again, so that one written meanwhile by something else is not lost.
        """
        self._moving = None
        before, problem = None, ""
        if self._can_edit():
            try:
                before = read_manual(self._edit_folder, self._edit_size)
                after = change(before)
                if after == before:
                    before = None
                else:
                    write_manual(self._edit_folder, after)
                    self.animations.update_keypoint_badge(self._edit_folder.parent)
            except (ManualError, OSError) as error:
                before, problem = None, f"Cannot save the keypoints: {error}"
        self._update_keypoints()
        if problem:
            self._show_error(problem)
        return before

    # --- zoom to an aircraft -----------------------------------------------------------

    def _update_aircraft(self) -> None:
        """Find the aircraft in the frame shown and enable their buttons."""
        self._aircraft_boxes = []
        library, image = self._keypoint_library, self._image
        if library is not None and image is not None and self._shown_index is not None:
            try:
                scene = read_scene(self._animation.frames[self._shown_index].path)
                if scene is not None:
                    size = (image.width(), image.height())
                    self._aircraft_boxes = aircraft_boxes(scene, library, size)
            except KeypointError:
                pass  # no aircraft to zoom to; Show Keypoints and Show rectangle say why
        self.master.set_aircraft_count(len(self._aircraft_boxes))

    def _zoom_to_aircraft(self) -> None:
        """Zoom to the chosen aircraft, or to the rectangle around all of them.

        Without a choice, or when the frame does not have it: to the whole image.
        """
        number = self.master.aircraft()
        if number is None:
            boxes = []
        elif number == ALL_AIRCRAFT:
            boxes = self._aircraft_boxes
        else:
            boxes = self._aircraft_boxes[number - 1 : number]
        if not boxes:
            self.view.fit()
            return
        rect = QRectF(
            QPointF(min(box.left for box in boxes), min(box.top for box in boxes)),
            QPointF(max(box.right for box in boxes), max(box.bottom for box in boxes)),
        )
        self.view.fit_rect(rect, AIRCRAFT_MARGIN)

    # --- frames ------------------------------------------------------------------------

    @property
    def frame_index(self) -> int:
        return self._index

    @property
    def shown_index(self) -> int | None:
        return self._shown_index

    @property
    def image(self) -> QImage | None:
        """The composed image on screen."""
        return self._image

    def set_frame(self, index: int) -> None:
        if self._animation is None or not self._animation.frames:
            return
        index = min(max(index, 0), len(self._animation.frames) - 1)
        if index == self._index and self._shown_index == index:
            return
        self._index = index
        self.master.set_frame(index)
        self.master.set_focus_available(self._current_depth() is not None)
        self._update_add_button()
        self._refresh()

    def step(self, delta: int) -> None:
        if self._animation is None or not self._animation.frames:
            return
        self.set_frame((self._index + delta) % len(self._animation.frames))

    def step_keypoints(self, delta: int) -> None:
        """← and →: the keypoints of the frame before or after, over the same image.

        Hidden ones are shown first, on the frame of the image, but not in Cycle, which shows and
        hides them itself.
        """
        if not self.animations.is_keypoints_on():
            self._click_overlay(self.animations.keypoints_button)
            return
        slider = self.master.keypoint_slider
        slider.setValue(slider.value() + delta)

    def _refresh(self) -> None:
        """Show the current frame once its images are decoded; until then keep the old one."""
        if self._animation is None or not self._animation.frames:
            return
        frame = self._animation.frames[self._index]
        states = self.layers.states()
        self.layers.set_present(frame.files.keys())
        self._drop_focus()
        stacks = self._stacks(frame, states)
        needed = self._paths_of(frame, stacks)
        depth = image_of(frame, DEPTH_LAYER)  # for the status line, even when hidden
        extra = [depth] if depth is not None and depth not in needed else []
        masks = self._mask_paths(frame)
        self.cache.request(needed + extra + masks + self._prefetch_paths(states))
        wanted = (needed + extra if self.master.is_focus_on() else needed) + masks
        if any(not self.cache.is_ready(path) for path in wanted):
            return

        layer_image, layer_size = self._layer_sources(frame)
        images = {
            key: compose(frame, stack, layer_image, layer_size) for key, stack in stacks.items()
        }
        self._composed = {key: image for key, image in images.items() if image is not None}
        self._update_mask(frame)
        if self._composed and self.master.is_focus_on():
            if self.cache.get(depth) is not None:
                self._start_focus(preview=not self.is_playing())
                return  # shown when the result comes
            self._show_frame(self._composed)
            self._set_note("focus", f"Focus: cannot read {depth.name}")
            return
        self._show_frame(self._composed)

    def _layer_sources(
        self, frame: Frame
    ) -> tuple[Callable[[Path], QImage | None], Callable[[Path], QSize]]:
        """What ``compose`` draws of a frame: the images of the cache and their sizes, but a reduced
        depth image as if it were whole. The size of the canvas may come from it."""
        sizes = (self.cache.size_of(path) for path in pictures_of(frame))
        whole = next((size for size in sizes if size.isValid() and not size.isEmpty()), None)
        reduced = {
            path
            for key, path in frame.files.items()
            if whole is not None
            and is_depth(key)
            and (size := self.cache.size_of(path)).isValid()
            and is_reduced(size.toTuple(), whole.toTuple())
        }

        def layer_image(path: Path) -> QImage | None:
            image = self.cache.get(path)
            if path not in reduced or image is None:
                return image
            made_of = image.cacheKey(), whole.toTuple()
            if self._enlarged is None or self._enlarged[0] != made_of:
                self._enlarged = made_of, enlarged(image, whole.toTuple())
            return self._enlarged[1]

        def layer_size(path: Path) -> QSize:
            return whole if path in reduced else self.cache.size_of(path)

        return layer_image, layer_size

    @staticmethod
    def _paths_of(frame: Frame, stacks: dict[str, list[LayerState]]) -> list[Path]:
        paths = [path for stack in stacks.values() for path in needed_paths(frame, stack)]
        return list(dict.fromkeys(paths))

    def _show_frame(self, images: dict[str, QImage]) -> None:
        """Put the current frame on screen, with the mask over it."""
        frame = self._animation.frames[self._index]
        self._finished = images
        self._shown_index = self._index
        self._show_phase()
        image = self._image_to_show()
        self._show_image(image)
        if self._cycle is not None and self._cycle.fresh:
            self._cycle.fresh = False
            if not self._cycle.paused:
                self._start_phase_timer()
        self._update_aircraft()
        if image is not None:
            follow = self.master.aircraft() is not None and frame.path != self._zoomed_frame
            if self._fit_pending or follow:
                self._zoom_to_aircraft()
            self._fit_pending = False
            self._zoomed_frame = frame.path
        if frame.path != self._keypoint_follows:
            self._follow_shown_frame()
        self._update_keypoints()
        self._update_status()
        self.frame_shown.emit(self._index)

    def _prefetch_paths(self, states: list[LayerState]) -> list:
        assert self._animation is not None
        frames = self._animation.frames
        count = len(frames)
        if self.is_playing():
            offsets = list(range(1, min(PREFETCH_PLAYING, count - 1) + 1))
        else:
            offsets = []
            for distance in range(1, PREFETCH_IDLE + 1):
                offsets += [distance, -distance]
        paths = []
        seen = set()
        for offset in offsets:
            i = (self._index + offset) % count if self.is_playing() else self._index + offset
            if not 0 <= i < count or i in seen or i == self._index:
                continue
            seen.add(i)
            paths += self._paths_of(frames[i], self._stacks(frames[i], states))
            paths += self._mask_paths(frames[i])
            depth = image_of(frames[i], DEPTH_LAYER)
            if depth is not None and self.master.focus_check.isChecked():
                paths.append(depth)
        return paths

    def _on_image_loaded(self, path: Path) -> None:
        if self._animation is None or not self._animation.frames:
            return
        if path == self._depth_path():
            self._on_hover_changed(self.view.hover_point())
        if self._shown_index == self._index:
            return  # current frame already shown; this was a prefetch
        frame = self._animation.frames[self._index]
        if path in frame.files.values():
            self._refresh()

    def _on_layers_changed(self) -> None:
        if self._cycle is not None and self.layers.mode() != CYCLE_MODE:
            states = self.layers.states()  # what was on screen, with the change of the user
            self._end_cycle()
            self.layers.show_states(states)
        if self._animation is None:
            return
        self._shown_index = None
        self._refresh()

    # --- camera focus ------------------------------------------------------------------

    def _on_focus_toggled(self, _on: bool) -> None:
        self._on_layers_changed()

    def _on_focus_changed(self) -> None:
        """A focus slider moved or was released: the composed image again, refocused."""
        if self._composed and self.master.is_focus_on():
            self._start_focus(preview=True)

    def _drop_focus(self) -> None:
        """Forget the composed images; the result of a job still running is not shown."""
        self._composed = {}
        self._focus_token += 1
        self._focus_next = None
        self._set_note("focus", "")

    def _start_focus(self, preview: bool) -> None:
        """Refocus the composed images with the slider values of this moment.

        While a job runs, only the last request waits for it.
        """
        if self._focus_running:
            self._focus_next = preview
            return
        path = self._current_depth()
        depth = self.cache.get(path) if path is not None else None
        composed = self._composed
        if not composed:
            return
        if depth is None:  # dropped from the cache meanwhile: load it again
            self._on_layers_changed()
            return
        size = next(iter(composed.values())).size().toTuple()
        key = depth.cacheKey(), size
        known = self._focus_distances
        distances = known[1] if known is not None and known[0] == key else None
        focus, spread = self.master.focus_values()

        def job() -> _Focused:
            metres = distances if distances is not None else distances_m(depth, size)
            images = {
                layer: refocus(image, metres, focus, spread, preview)
                for layer, image in composed.items()
            }
            return _Focused(images, key, metres)

        self._focus_running = True
        self._focus_preview = preview
        self._focus_pool.start(_Task(self._focus_token, job, self._focus_signals))

    def _on_focused(self, token: int, result: _Focused | None, error: Exception | None) -> None:
        self._focus_running = False
        waiting, self._focus_next = self._focus_next, None
        if token == self._focus_token and self._composed:
            images = result.images if result is not None else self._composed
            if self._shown_index == self._index:
                self._finished = images
                self._show_image(self._image_to_show())
            else:
                self._show_frame(images)
            if result is not None:
                self._focus_distances = (result.made_of, result.distances)
            self._set_note("focus", f"Focus: {error}" if error is not None else "")
            if waiting is None and error is None and self._focus_preview:
                if not self.master.is_focus_dragged():
                    waiting = False
        if waiting is not None and self._composed and self.master.is_focus_on():
            self._start_focus(waiting)

    # --- aircraft mask -----------------------------------------------------------------

    def _on_mask_toggled(self, _on: bool) -> None:
        self._restart_blinking()
        self._on_layers_changed()

    def _drop_mask(self) -> None:
        self._mask = None
        self._last_mask = None
        self._unmasked = None
        self._set_note("mask", "")

    def _mask_paths(self, frame: Frame) -> list[Path]:
        """The images the mask of a frame is made of; none while Mask is off."""
        return mask_paths(frame) if self.layers.mask_button.isChecked() else []

    def _update_mask(self, frame: Frame) -> None:
        """Make the mask of the current frame (its images are decoded), or take it away."""
        if not self._composed or not self.layers.mask_button.isChecked():
            self._mask = None
            self._set_note("mask", "")
            return
        mask = frame_mask(frame, self._keypoint_library, self.cache.get)
        size = next(iter(self._composed.values())).size()
        made_of = (
            size.toTuple(),
            mask.image.cacheKey() if mask.image is not None else None,
            tuple((part.image.cacheKey(), part.color) for part in mask.parts),
            tuple(mask.notes),
        )
        if self._last_mask is None or self._last_mask.made_of != made_of:
            note = "Mask: " + "; ".join(mask.notes) if mask.notes else ""
            self._last_mask = _Mask(made_of, mask.draw(size), note)
        self._mask = self._last_mask.image
        self._set_note("mask", self._last_mask.note)

    def _show_image(self, image: QImage | None) -> None:
        """Put an image of the current frame on screen, with the mask over it."""
        self._unmasked = (image, self._mask) if image is not None else None
        self._draw_image()

    def _draw_image(self) -> None:
        image, mask = self._unmasked if self._unmasked is not None else (None, None)
        if image is not None and mask is not None and not self._mask_off:
            image = image.copy()
            painter = QPainter(image)
            painter.drawImage(0, 0, mask)
            painter.end()
        self._image = image
        self.view.set_image(image)

    def _restart_blinking(self) -> None:
        """Start with the mask shown; with Mask, or with the button released, stop."""
        if self.layers.is_mask_blinking():
            self._blink_timer.start()
        else:
            self._blink_timer.stop()
        self._set_mask_off(False)

    def _on_blink(self) -> None:
        self._set_mask_off(not self._mask_off)

    def _set_mask_off(self, off: bool) -> None:
        if off != self._mask_off:
            self._mask_off = off
            if self._unmasked is not None and self._unmasked[1] is not None:
                self._draw_image()

    # --- playback ----------------------------------------------------------------------

    def is_playing(self) -> bool:
        return self._timer.isActive()

    def toggle_play(self) -> None:
        self.master.set_playing(not self.master.is_playing())

    def play(self) -> None:
        self.master.set_playing(True)

    def stop(self) -> None:
        self.master.set_playing(False)

    def _on_play_toggled(self, playing: bool) -> None:
        if playing and self._animation is not None and self._animation.frames:
            self._timer.start()
        else:
            self._timer.stop()
            if self.master.is_playing():
                self.master.set_playing(False)
        if self._moving is not None:  # the points being dragged go back
            self._moving = None
            self._update_keypoints()
        self._update_editing()

    def _on_tick(self) -> None:
        if self._animation is None or not self._animation.frames:
            self.stop()
            return
        if self.master.slider.isSliderDown():
            return  # the user holds the slider: continue from there after release
        if self._shown_index != self._index:
            return  # the current frame is still decoding: hold it, never skip
        self.set_frame((self._index + 1) % len(self._animation.frames))

    # --- prompt queue ------------------------------------------------------------------

    def _prompt_folder(self) -> Path | None:
        """The city folder of the templates for the open animation (by its airport code)."""
        if self._animation is None:
            return None
        return prompt_folder(self._animation.name, self._prompts_dir)

    def load_prompts(self) -> None:
        """Fill the combo with the templates of the open animation's city folder."""
        folder = self._prompt_folder()
        self.master.set_prompts(list_prompts(folder) if folder else [], self._prompt_name)
        if folder is not None:
            tip = f"Prompt template from {folder}"
        elif self._animation is not None:
            tip = "No prompts: the animation folder's name has no known airport code"
        else:
            tip = "Prompt template for the open animation"
        self.master.prompt_combo.setToolTip(tip)
        self._update_marks()

    def _on_prompt_changed(self) -> None:
        template = self.master.selected_prompt()
        if template is not None:
            self._prompt_name = template.stem
        self._update_add_button()

    def _update_marks(self) -> None:
        """Marks above the slider: the last prompt of each frame, from the review log."""
        if self._animation is None:
            self.master.set_marks({})
            return
        index = {frame.name: i for i, frame in enumerate(self._animation.frames)}
        colors = self.master.prompt_colors()
        self.master.set_marks(
            {
                index[frame]: color_of(prompt, colors)
                for frame, prompt in prompt_marks(self._animation.path).items()
                if frame in index
            }
        )

    def _prompt_source(self) -> Path | None:
        """``render.png`` of the current frame, if the frame has one."""
        if self._animation is None or not 0 <= self._index < len(self._animation.frames):
            return None
        return self._animation.frames[self._index].files.get(SOURCE_LAYER)

    def _current_depth(self) -> Path | None:
        """``render.z.png`` of the current frame (shown or still loading), if it has one."""
        if self._animation is None or not 0 <= self._index < len(self._animation.frames):
            return None
        return image_of(self._animation.frames[self._index], DEPTH_LAYER)

    def _update_add_button(self) -> None:
        source = self._prompt_source()
        self.master.add_button.setEnabled(
            source is not None and self.master.selected_prompt() is not None
        )
        frames = self._animation.frames if self._animation is not None else []
        shown = frames[self._index : self._index + 1] if self._index >= 0 else []
        is_gone = any(is_compressed(frame) for frame in shown)
        self.master.add_button.setToolTip(
            f"No prompt can be added: {why_no_source(shown)}" if is_gone else ADD_TIP
        )

    def _weather_time(self) -> tuple[datetime | None, str]:
        """``weather_time`` of the current frame, or ``None`` and why there is none."""
        if self._animation is None or not 0 <= self._index < len(self._animation.frames):
            return None, "no frame"
        try:
            time = read_weather_time(self._animation.frames[self._index].path)
        except KeypointError as error:
            return None, str(error)
        if time is None:
            return None, f"no weather_time in this frame's {SCENE_FILE} for {UTC_PLACEHOLDER}"
        return time, ""

    def add_prompt(self, detail: str = "") -> bool:
        """Add: fill the chosen template for this frame's ``render.png`` into the queue.

        ``{UTC_TIME}`` is the frame's ``weather_time``; a frame without one gets no prompt.
        The queue file is also copied into the frame folder as ``prompt.md``, with the weather
        the template asks for beside it in ``custom_weather.json``.
        The prompt also says what ``prompt_scene`` knows of the scene; the message names what is
        missing there.
        ``detail`` is added to the message after a successful Add. Returns ``True`` when
        the prompt is in the queue.
        """
        source = self._prompt_source()
        template = self.master.selected_prompt()
        if source is None or template is None or self._animation is None:
            return False
        frame = self._animation.frames[self._index]
        utc_time, why = self._weather_time()
        if utc_time is None:
            self._show_error(f"Cannot add the prompt {template.stem}: {why}")
            return False
        try:
            scene, missing = prompt_scene(frame, self._keypoint_library)
            queued, problem = add_prompt(template, source, utc_time, self._queue_dir, scene)
        except (OSError, UnicodeDecodeError) as error:
            self._show_error(f"Cannot add the prompt {template.stem}: {error}")
            return False
        self._update_marks()
        where = f"{self._animation.name}/{frame.name}"
        if problem:
            self._show_error(f"Queued {template.stem} for {where} as {queued}, but {problem}")
            return True
        self._show_info(
            f"Queued {template.stem}{detail} for {where} at {format_utc(utc_time)} UTC as {queued}"
            + (f"; the prompt lacks: {missing}" if missing else "")
        )
        return True

    def _on_rejected(self, path: Path) -> None:
        """An animation lost its approval or got a deletion mark: its prompts leave the queue."""
        self._withdraw_failed = False
        try:
            withdraw(path, self._queue_dir)
        except OSError as error:
            self._withdraw_failed = True
            self._show_error(
                f"Cannot take the prompt of {path.name} out of the queue: {error.strerror or error}"
            )
        if self._animation is not None and self._animation.path == path:
            self._update_marks()

    def approve_and_add_random(self) -> SOutcome:
        """S: approve the animation (never un-approve), then Add a prompt for its season.

        The season at the animation's airport comes from ``weather_time`` in the frame's
        ``scene.json``; the prompt is a random one of the templates for that season,
        without rain outside winter (see ``season_prompts``). Without a weather time, or
        without a template for the season, it only approves. An animation that was approved
        and has a prompt gets no other one.

        Does nothing while the selected animation is still loading, so the prompt can
        never go to a frame of the animation shown before. The outcome says whether the
        animation is approved (also when no prompt could be added) and whether a prompt
        went into the queue.
        """
        if self._animation is None or self._loading:
            return SOutcome(approved=False, queued=False)
        if self.animations.selected_animation() != self._animation.path:
            return SOutcome(approved=False, queued=False)
        path = self._animation.path
        was_approved = self.animations.is_approved(path)
        if not self.animations.approve_selected():
            return SOutcome(approved=False, queued=False)
        only_approved = SOutcome(approved=True, queued=False)
        if was_approved and prompt_marks(path):
            self._show_info(f"{path.name} is approved and has a prompt already")
            return only_approved
        prompts = self.master.prompts()
        if not prompts:
            folder = self._prompt_folder()
            where = f"in {folder}" if folder else "for an animation without a known airport code"
            self._show_error(f"Approved; no prompts {where}")
            return only_approved
        if self._prompt_source() is None:
            why = why_no_source([self._animation.frames[self._index]])
            self._show_error(f"Approved; no prompt added: {why}")
            return only_approved
        weather_time, why = self._weather_time()
        if weather_time is None:
            self._show_error(f"Approved; no prompt added: {why}")
            return only_approved
        name = self._animation.name
        template, season = pick_season_prompt(name, weather_time, prompts, self._rng)
        if template is None:
            self._show_error(f"Approved; no prompt for {season} in {self._prompt_folder()}")
            return only_approved
        self.master.select_prompt(template)
        return SOutcome(approved=True, queued=self.add_prompt(f" ({season})"))

    def approve_add_and_next(self) -> None:
        """S: :meth:`approve_and_add_random`, then the next animation (as ↓)."""
        if self.approve_and_add_random().approved:
            self.animations.select_next(1)

    # --- Alt+S: S over the gray rows of the page ---------------------------------------

    @property
    def is_batch_running(self) -> bool:
        return self._batch is not None

    def start_batch(self) -> None:
        """Alt+S: S on every gray row of the page shown, top first.

        One row at a time: select it, wait until it is loaded, go to a frame with
        ``render.png`` (the frame shown when it has one, else the first such frame) and
        do what S does. It stops on a gray row without ``render.png`` in any frame (left
        selected and not approved) and on an error. After the last row it selects the
        first row of the next page and stops there. Rows approved without a prompt do not
        stop it; the final message names them. Does nothing while it runs already.
        """
        if self._batch is not None or self.animations.root is None:
            return
        self._batch = _Batch(
            page=self.animations.current_page,
            todo=self.animations.gray_animations(),
        )
        self._batch_step()

    def cancel_batch(self) -> None:
        """Stop Alt+S after the row it is on (Esc, another key, a click, a reload…)."""
        batch = self._batch
        if batch is None:
            return
        self._end_batch(f"cancelled {batch.counts()}", error=True)

    def _batch_step(self) -> None:
        batch = self._batch
        if batch is None:
            return
        if self.animations.current_page != batch.page:
            self._end_batch(f"cancelled, the page changed {batch.counts()}", error=True)
            return
        while batch.todo and not self.animations.is_gray(batch.todo[0]):
            batch.todo.pop(0)  # approved or marked by hand meanwhile
        if not batch.todo:
            self._finish_page(batch)
            return
        path = batch.todo[0]
        batch.waiting = path
        self._show_info(f"Alt+S: {batch.done + 1} / {batch.done + len(batch.todo)} rows…")
        self._batch_selecting = True
        try:
            self.animations.select_animation(path)
        finally:
            self._batch_selecting = False
        if self._loading:
            return  # its animation_loaded (or animation_failed) comes back here
        if self._animation is not None and self._animation.path == path:
            QTimer.singleShot(0, lambda: self._batch_process(batch))  # open already
        else:
            self.open_animation(path)  # selected already, but not open (a failed scan)

    def _on_batch_loaded(self) -> None:
        batch = self._batch
        if batch is not None and self._animation is not None:
            if self._animation.path == batch.waiting:
                QTimer.singleShot(0, lambda: self._batch_process(batch))

    def _on_batch_failed(self, message: str) -> None:
        batch = self._batch
        if batch is not None and batch.waiting is not None:
            self._end_batch(f"stopped at {batch.waiting.name}: {message} {batch.counts()}")

    def _batch_process(self, batch: _Batch) -> None:
        if batch is not self._batch or batch.waiting is None:
            return  # cancelled meanwhile
        animation = self._animation
        path = batch.waiting
        if animation is None or animation.path != path or self._loading:
            return  # another scan is on its way; its animation_loaded comes back here
        batch.waiting = None
        if not (
            0 <= self._index < len(animation.frames)
            and SOURCE_LAYER in animation.frames[self._index].files
        ):
            index = first_source_frame(animation)
            if index is None:
                self._end_batch(
                    f"stopped at {path.name}: {why_no_source(animation.frames)} {batch.counts()}"
                )
                return
            self.set_frame(index)
        outcome = self.approve_and_add_random()
        if not outcome.approved:
            self._end_batch(f"stopped at {path.name}: cannot approve it {batch.counts()}")
            return
        batch.todo.pop(0)
        batch.done += 1
        batch.approved += 1
        if outcome.queued:
            batch.queued += 1
        else:
            batch.without_prompt.append(path.name)
        QTimer.singleShot(0, self._batch_step)

    def _finish_page(self, batch: _Batch) -> None:
        self._batch_selecting = True
        try:
            moved = self.animations.select_first_of_next_page()
        finally:
            self._batch_selecting = False
        where = "next page" if moved else "last page done"
        self._end_batch(f"{where} {batch.counts()}", error=bool(batch.without_prompt))

    def _end_batch(self, message: str, error: bool = True) -> None:
        batch = self._batch
        self._batch = None
        text = f"Alt+S: {message}"
        if batch is not None and batch.without_prompt:
            text += "; without a prompt: " + ", ".join(batch.without_prompt)
        (self._show_error if error else self._show_info)(text)

    def _on_animation_selected(self, path: Path) -> None:
        """A row was selected: a click or a key (not Alt+S itself) stops Alt+S."""
        if not self._batch_selecting:
            self.cancel_batch()
        self.open_animation(path)

    def mark_and_next(self) -> None:
        """D: mark or unmark the selected animation for deletion, then the next one."""
        if self.animations.selected_animation() is not None:
            self._withdraw_failed = False
            self.animations.toggle_marked_selected()
            if not self._withdraw_failed:  # else the message would be gone at once
                self.animations.select_next(1)

    def select_next_marked(self, delta: int) -> None:
        """Ctrl+↑ / Ctrl+↓: the previous / next animation marked for deletion, if any."""
        if not self.animations.are_reviews_loaded():  # it could skip one not read yet
            self._show_info("Still reading which animations are marked for deletion")
            return
        self.animations.select_next_marked(delta)

    def toggle_tag(self, tag: int | None) -> None:
        """1 to 9: give the image shown a tag or take it away again; 0 (``None``): take all
        away. The animation stays selected, so that more tags can follow."""
        path = self.animations.selected_animation()
        if path is None:
            return
        animation = self._animation
        if (
            self._loading
            or animation is None
            or animation.path != path
            or (animation.frames and self._shown_index is None)
        ):
            self._show_error(f"{path.name} is still loading: no tag written")
            return
        if not animation.frames:
            self._show_error(f"No image to tag in {path.name}")
            return
        frame = animation.frames[self._shown_index]
        tags = self.animations.toggle_tag(frame.path, tag)
        if tags is None:
            return
        self._facts.set_tags(path, animation_tags(path))
        what = f"Tags {', '.join(map(str, sorted(tags)))}" if tags else "No tags"
        self._show_info(f"{what}: {frame.name}")

    def toggle_aircraft_layer(self) -> None:
        """Ctrl+Space: show or hide ``render_aircraft.png``, like a click on its eye.

        Does nothing when the frame shown now has no such image.
        """
        if self._animation is None or not 0 <= self._index < len(self._animation.frames):
            return
        files = self._animation.frames[self._index].files
        if AIRCRAFT_LAYER in files:
            self.layers.toggle_visible(AIRCRAFT_LAYER)
        elif MASK_LAYER in files:
            self._show_info(f"No {AIRCRAFT_LAYER}, the animation is compressed; M shows the mask")

    # --- keys ----------------------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Window-wide keys: arrows, D, S, M, K, R, C, 0 to 9, F1 to F6, Alt+S, Shift+R, Ctrl+A,
        Ctrl+Z, Ctrl+↑, Ctrl+↓ and Ctrl+Space, whatever widget has the focus. A is taken too, and
        does nothing.

        Text fields keep the arrows (also with Ctrl), letters, Ctrl+A and Ctrl+Z; popups and
        dialogs are left alone. While Alt+S runs, Esc and these keys only stop it.
        """
        if event.type() != QEvent.Type.KeyPress or not isinstance(watched, QWidget):
            return False
        if watched.window() is not self or QApplication.activePopupWidget() is not None:
            return False
        assert isinstance(event, QKeyEvent)
        if self._batch is not None and self._cancels_batch(event):
            if not self._is_batch_key(event):
                self.cancel_batch()
            return True
        # The focus widget, not ``watched``: a key a text field ignores (↑ / ↓) travels on
        # to its parents and must not move the list from there.
        in_text_field = isinstance(QApplication.focusWidget(), QLineEdit)
        action = self._key_action(event, in_text_field)
        if action is None:
            return False
        action()
        return True

    @staticmethod
    def _is_batch_key(event: QKeyEvent) -> bool:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        return event.key() == Qt.Key.Key_S and modifiers == Qt.KeyboardModifier.AltModifier

    @staticmethod
    def _digit(event: QKeyEvent) -> int | None:
        """The digit of the key pressed.

        On Windows also of a key in the top row that types something else, such as + ě š é
        on a Czech keyboard: its virtual key code is the digit in every layout.
        """
        for code in (event.key(), event.nativeVirtualKey() if sys.platform == "win32" else 0):
            if ord("0") <= code <= ord("9"):
                return code - ord("0")
        return None

    def _cancels_batch(self, event: QKeyEvent) -> bool:
        """While Alt+S runs: Esc and the window keys stop it (and do nothing else)."""
        if event.key() == Qt.Key.Key_Escape:
            return True
        return self._key_action(event, in_text_field=False) not in (None, _nothing)

    def _key_action(self, event: QKeyEvent, in_text_field: bool) -> Callable[[], None] | None:
        key = event.key()
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if key == Qt.Key.Key_Space and modifiers == Qt.KeyboardModifier.ControlModifier:
            return self.toggle_aircraft_layer
        if self._is_batch_key(event):
            return self.start_batch
        if key == Qt.Key.Key_Z and modifiers == Qt.KeyboardModifier.ControlModifier:
            return None if in_text_field else self.undo_keypoints
        if key == Qt.Key.Key_A and modifiers == Qt.KeyboardModifier.ControlModifier:
            return None if in_text_field else self.select_all_keypoints
        if (
            key in (Qt.Key.Key_Up, Qt.Key.Key_Down)
            and modifiers == Qt.KeyboardModifier.ControlModifier
        ):
            delta = 1 if key == Qt.Key.Key_Down else -1
            return None if in_text_field else lambda: self.select_next_marked(delta)
        if key == Qt.Key.Key_A and modifiers == Qt.KeyboardModifier.ShiftModifier:
            return None if in_text_field else _nothing
        if key == Qt.Key.Key_R and modifiers == Qt.KeyboardModifier.ShiftModifier:
            return None if in_text_field else self.reset_keypoints
        digit = self._digit(event)
        if digit == 1 and modifiers == Qt.KeyboardModifier.ControlModifier:
            return self.view.actual_size  # where the menu's shortcut would need Shift
        if (
            digit is not None
            and not in_text_field
            and modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier)
        ):
            if event.isAutoRepeat():  # held down: one press, not on and off
                return lambda: None
            return lambda: self.toggle_tag(digit or None)
        if modifiers != Qt.KeyboardModifier.NoModifier:
            return None
        if key in AIRCRAFT_KEYS:
            if event.isAutoRepeat():  # held down: one press, not on and off
                return lambda: None
            return lambda: self.master.toggle_aircraft(AIRCRAFT_KEYS.index(key) + 1)
        if in_text_field:
            return None
        overlays = {
            Qt.Key.Key_K: self.animations.keypoints_button,
            Qt.Key.Key_R: self.animations.rectangle_button,
        }
        if key in overlays:
            if event.isAutoRepeat():  # held down: one press, not on and off
                return _nothing
            return lambda: self._click_overlay(overlays[key])
        return {
            Qt.Key.Key_Up: lambda: self.animations.select_next(-1),
            Qt.Key.Key_Down: lambda: self.animations.select_next(1),
            Qt.Key.Key_Left: lambda: self.step_keypoints(-1),
            Qt.Key.Key_Right: lambda: self.step_keypoints(1),
            Qt.Key.Key_A: _nothing,
            Qt.Key.Key_C: _nothing if event.isAutoRepeat() else self.toggle_cycle_pause,
            Qt.Key.Key_D: self.mark_and_next,
            Qt.Key.Key_S: self.approve_add_and_next,
            Qt.Key.Key_M: self.layers.mask_button.toggle,
        }.get(key)

    # --- status ------------------------------------------------------------------------

    def _update_status(self) -> None:
        fov = None
        if self._image is not None and self._animation is not None:
            fov = camera_fov(self._animation.frames[self._index].path)
        self.fov_label.setText(following(format_fov(fov)) if fov is not None else "")
        self._on_hover_changed(self.view.hover_point())

    def _on_zoom_changed(self, zoom: float) -> None:
        self.zoom_label.setText(format_zoom(zoom))

    def _on_hover_changed(self, point: QPoint | None) -> None:
        image = self._image
        if point is None or image is None or not image.rect().contains(point):
            self.pixel_label.setText("")
            return
        color = straight_color(image, point.x(), point.y())
        text = format_pixel(point.x(), point.y(), color.getRgb())
        distance = self._distance_at(point.x(), point.y())
        self.pixel_label.setText(following(text) + following(distance))

    def _depth_path(self) -> Path | None:
        """``render.z.png`` of the frame shown, when it has one."""
        if self._animation is None or self._shown_index is None:
            return None
        return image_of(self._animation.frames[self._shown_index], DEPTH_LAYER)

    def _distance_at(self, x: int, y: int) -> str:
        """``distance 2177.29 m from camera`` at a point of the shown image, or ``""``."""
        path = self._depth_path()
        depth = self.cache.get(path) if path is not None else None
        image = self._image
        if depth is None or depth.isNull() or image is None:
            return ""
        return format_pixel_distance(distance_cm(depth, x, y, image.size().toTuple()))

    def _set_note(self, about: str, note: str) -> None:
        """Show a note next to those about other things, or take an earlier one away.

        Taking it away never touches another message shown meanwhile.
        """
        before = " · ".join(self._notes.values())
        if note:
            self._notes[about] = note
        else:
            self._notes.pop(about, None)
        text = " · ".join(self._notes.values())
        if note or (text != before and self.message_label.text() == before):
            self._show_error(text)

    def _show_error(self, message: str) -> None:
        self.message_label.setStyleSheet(f"color: {ERROR_COLOR};")
        self.message_label.setText(message)

    def _show_info(self, message: str) -> None:
        self.message_label.setStyleSheet(f"color: {INFO_COLOR};")
        self.message_label.setText(message)

    # --- settings ----------------------------------------------------------------------

    def _restore_settings(self) -> None:
        geometry = self._settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1440, 900)
        splitter = self._settings.value("splitter")
        if splitter is not None:
            self.splitter.restoreState(splitter)
        self.show_animations_action.setChecked(
            self._settings.value("show_animations", True, type=bool)
        )
        self.show_layers_action.setChecked(self._settings.value("show_layers", True, type=bool))
        self._prompt_name = self._settings.value("prompt", "", type=str)
        self._unticked_keypoints = _read_names(
            self._settings.value("unticked_keypoints", "", type=str)
        )
        self._polygons = load_polygons(self._settings.value("keypoint_polygons", "", type=str))
        self._saved_keypoints = load_sets(self._settings.value("saved_keypoints", "", type=str))
        self._filter = load_filter(self._settings.value("filter", "", type=str))
        self._saved_filters = load_saved(self._settings.value("saved_filters", "", type=str))
        models = self._settings.value("models_folder", "", type=str)
        if models and Path(models).is_dir():
            self.animations.set_models_folder(Path(models))

    def restore_root(self) -> None:
        root = self._settings.value("root", "", type=str)
        if root and Path(root).is_dir():
            self.open_root(Path(root))
        else:
            self.view.set_message("Open a folder with animations (File → Open folder…)")

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self.stop()
        self._cycle_timer.stop()
        if self._keypoints_dialog is not None:
            self._keypoints_dialog.close()
        if self._auto_approve_dialog is not None:
            self._auto_approve_dialog.shutdown()
        if self._export_dialog is not None:
            self._export_dialog.shutdown()
        if self._compress_dialog is not None:
            self._compress_dialog.shutdown()
        self.animations.shutdown()
        self._facts.shutdown()
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("splitter", self.splitter.saveState())
        self._settings.setValue("show_animations", self.show_animations_action.isChecked())
        self._settings.setValue("show_layers", self.show_layers_action.isChecked())
        self._settings.setValue("prompt", self._prompt_name)
        self._scan_pool.clear()
        self._scan_pool.waitForDone()
        self._focus_pool.waitForDone()
        self.cache.shutdown()
        super().closeEvent(event)
