"""Left panel: root folder path, Reload / Auto Approve / Delete Selected, the models folder and
Show Keypoints, the filter, the animations, the pager.

Animations are listed 100 per page. Each row has a thumbs-up icon (approve: the row
turns green and ``ai-mod-config.json`` is written into the animation folder) and, as the
last item, a trash icon (mark for deletion: the row turns red, nothing is deleted until
Delete Selected). Rows are gray otherwise (``gray_animations``: what Alt+S goes
through). Both icons are switches and the last one wins: marking an approved row takes
the approval back, approving a marked row removes the mark. Both decisions are kept in that file.
``ReviewLoader`` reads those of all animations after a folder is opened or reloaded; until then
Delete Selected is off. ``rejected`` tells that an animation lost its approval or got a mark, so
that its prompt can be taken out of the queue.

Left of the icons stand the tags of the animation's image (keys 1 to 9, see ``core/tags.py``);
the more there are, the shorter is the name. Left of them stands a filled **K** when a keypoint
was changed by hand in any frame of the animation (``core/manual_keypoints.py``).

Auto Approve asks for the dialog that decides about all gray animations listed, on every page
(``auto_approve_dialog.py``).

Filter, next to Show rectangle, asks for the dialog that picks which animations are listed
(``filter_dialog.py``); its funnel is full while a filter is on. The panel only gets a function
that tells which ones fit (``set_filter``): everything here, from the pages to Delete Selected,
then works with those. The list changes with ``refilter`` and Reload, never by itself, so a
row stays when its new tags no longer fit.

The models folder (the aircraft models with their keypoint files) has its own path box
and **…** button. Show Keypoints is a toggle (off at every start): while it is on, the
main window draws the keypoints of the aircraft in the frame. The **…** next to it asks for
the dialog that picks which ones and makes polygons and TicTacs
of them (``keypoints_dialog.py``), the **+** before it for the one that adds points to a model
(``custom_keypoints_dialog.py``). Show rectangle above it is a toggle of its own (off at every
start too): a rectangle around the keypoints of each aircraft, with or without the keypoints
themselves.

The pager under the list shows ``‹ [2] / 151 · 15007 animations ›``: the page number is a
field. A number and Enter jump to that page; Esc, a number outside the pages or leaving
the field put the current page back. Afterwards the focus goes to the list. A page the user goes
to opens its first animation, and so does a folder.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QEvent, QModelIndex, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QIcon,
    QIntValidator,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ai_mod_painter.core.library import PAGE_SIZE, list_animations, page, page_count
from ai_mod_painter.core.manual_keypoints import has_changes
from ai_mod_painter.core.review import Review, read_review, write_review
from ai_mod_painter.core.tags import Tags, TagsError, animation_tags, clear_tags, toggle_tag
from ai_mod_painter.ui.review_loader import ReviewLoader

PATH_ROLE = Qt.ItemDataRole.UserRole + 1
APPROVED_ROLE = Qt.ItemDataRole.UserRole + 2
MARKED_ROLE = Qt.ItemDataRole.UserRole + 3
TAGS_ROLE = Qt.ItemDataRole.UserRole + 4
KEYPOINTS_ROLE = Qt.ItemDataRole.UserRole + 5

ROW_HEIGHT = 26
ICON = 18
TRASH_RIGHT = 4  # gap between the trash icon and the row's right edge
ICON_GAP = 6
DIGIT = 9
"""The width a tag takes in its row."""
READERS = 8
"""Threads that read the files of a page: the first read of each takes some milliseconds."""

GRAY = QColor(128, 128, 128, 45)
GREEN = QColor(46, 160, 67, 120)
RED = QColor(210, 45, 45, 130)


def trash_rect(row: QRect) -> QRect:
    return QRect(row.right() - TRASH_RIGHT - ICON + 1, row.center().y() - ICON // 2, ICON, ICON)


def thumb_rect(row: QRect) -> QRect:
    trash = trash_rect(row)
    return QRect(trash.left() - ICON_GAP - ICON, trash.top(), ICON, ICON)


def tags_rect(row: QRect, count: int = 1) -> QRect:
    """The place of ``count`` tags; that of one stays free without any."""
    thumb = thumb_rect(row)
    width = ICON + DIGIT * max(0, count - 1)
    return QRect(thumb.left() - ICON_GAP - width, thumb.top(), width, ICON)


def keypoints_rect(row: QRect, count: int = 1) -> QRect:
    """The place of the K, left of ``count`` tags."""
    tags = tags_rect(row, count)
    return QRect(tags.left() - ICON_GAP - ICON, tags.top(), ICON, ICON)


def _thumb_path(r: QRectF) -> QPainterPath:
    """A thumbs-up drawn in a 16 x 16 box: the cuff on the left, the hand on the right."""

    def p(x: float, y: float) -> QPointF:
        return QPointF(r.left() + x * r.width() / 16, r.top() + y * r.height() / 16)

    path = QPainterPath()
    path.addRect(QRectF(p(0.5, 7), p(3.5, 15.5)))
    path.moveTo(p(5, 15.5))
    path.lineTo(p(5, 7.5))
    path.lineTo(p(8, 4.5))
    path.lineTo(p(8.8, 1))
    path.quadTo(p(11.5, 0.8), p(10.8, 4))
    path.lineTo(p(10.2, 6.5))
    path.lineTo(p(14.2, 6.5))
    path.quadTo(p(16, 6.6), p(15.6, 8.6))
    path.lineTo(p(14.4, 14.2))
    path.quadTo(p(14, 15.5), p(12.6, 15.5))
    path.closeSubpath()
    return path


def funnel_icon(color: QColor, full: bool) -> QIcon:
    """A funnel, filled or only its outline."""
    scale = 4  # sharp on every screen
    pixmap = QPixmap(16 * scale, 16 * scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(scale, scale)
    pen = QPen(color, 1.4)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(color if full else Qt.BrushStyle.NoBrush)
    corners = ((1.5, 2), (14.5, 2), (9.7, 8), (9.7, 12.4), (6.3, 14.4), (6.3, 8))
    painter.drawPolygon([QPointF(x, y) for x, y in corners])
    painter.end()
    return QIcon(pixmap)


def _trash_path(r: QRectF) -> QPainterPath:
    """A trash can drawn in a 16 x 16 box: handle, lid and a tapered body."""

    def p(x: float, y: float) -> QPointF:
        return QPointF(r.left() + x * r.width() / 16, r.top() + y * r.height() / 16)

    path = QPainterPath()
    path.addRect(QRectF(p(6, 1), p(10, 2.5)))
    path.addRect(QRectF(p(1.5, 2.5), p(14.5, 4.5)))
    path.moveTo(p(3, 5.5))
    path.lineTo(p(4, 15.5))
    path.lineTo(p(12, 15.5))
    path.lineTo(p(13, 5.5))
    path.closeSubpath()
    return path


def _badge_font(opt: QStyleOptionViewItem) -> QFont:
    font = QFont(opt.font)
    font.setPixelSize(12)
    font.setBold(True)
    return font


class _AnimationDelegate(QStyledItemDelegate):
    approve_clicked = Signal(QModelIndex)
    mark_clicked = Signal(QModelIndex)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        # Not the width of the name, which is shortened: a narrow panel must not scroll sideways.
        return QSize(6 * ICON, max(size.height(), ROW_HEIGHT))

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        approved = bool(index.data(APPROVED_ROLE))
        marked = bool(index.data(MARKED_ROLE))
        row = option.rect

        painter.save()
        painter.fillRect(row.adjusted(0, 1, 0, -1), RED if marked else GREEN if approved else GRAY)
        painter.restore()

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget else None
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        palette = opt.palette
        color = palette.highlightedText().color() if selected else palette.text().color()
        painter.setPen(color)
        trash = trash_rect(row)
        tags = index.data(TAGS_ROLE) or ()
        tags_place = tags_rect(row, len(tags))
        changed = bool(index.data(KEYPOINTS_ROLE))
        badge = keypoints_rect(row, len(tags))
        text_width = (badge if changed else tags_place).left() - row.left() - 10
        text_rect = QRect(row.left() + 6, row.top(), text_width, row.height())
        elided = opt.fontMetrics.elidedText(text, Qt.TextElideMode.ElideMiddle, text_rect.width())
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter.drawText(text_rect, align, elided)

        self._paint_icon(painter, _trash_path(QRectF(trash).adjusted(1, 1, -1, -1)), marked, opt)
        thumb = QRectF(thumb_rect(row)).adjusted(1, 1, -1, -1)
        self._paint_icon(painter, _thumb_path(thumb), approved, opt)
        if tags:
            self._paint_tags(painter, tags_place, tags, opt)
        if changed:
            self._paint_keypoints(painter, badge, opt)
        painter.restore()

    @staticmethod
    def _paint_keypoints(painter: QPainter, rect: QRect, opt) -> None:
        """A filled badge, so that it does not look like one of the tags."""
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(opt.palette.text().color())
        painter.drawRoundedRect(QRectF(rect).adjusted(1, 1, -1, -1), 4, 4)
        painter.setFont(_badge_font(opt))
        painter.setPen(opt.palette.base().color())
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "K")

    @staticmethod
    def _paint_tags(painter: QPainter, rect: QRect, tags: Iterable[int], opt) -> None:
        painter.setPen(QPen(opt.palette.text().color(), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(rect).adjusted(1, 1, -1, -1), 4, 4)
        painter.setFont(_badge_font(opt))
        first = rect.left() + (ICON - DIGIT) // 2
        for number, tag in enumerate(sorted(tags)):
            place = QRect(first + number * DIGIT, rect.top(), DIGIT, rect.height())
            painter.drawText(place, Qt.AlignmentFlag.AlignCenter, str(tag))

    @staticmethod
    def _paint_icon(painter: QPainter, path: QPainterPath, active: bool, opt) -> None:
        color = opt.palette.text().color()
        if active:
            painter.setPen(QPen(color, 1.2))
            painter.setBrush(color)
        else:
            color.setAlphaF(0.55)
            painter.setPen(QPen(color, 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def editorEvent(self, event: QEvent, model, option, index: QModelIndex) -> bool:  # noqa: N802
        if event.type() not in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
        ):
            return super().editorEvent(event, model, option, index)
        assert isinstance(event, QMouseEvent)
        if event.button() != Qt.MouseButton.LeftButton:
            return super().editorEvent(event, model, option, index)
        pos = event.position().toPoint()
        targets = (
            (thumb_rect(option.rect), self.approve_clicked),
            (trash_rect(option.rect), self.mark_clicked),
        )
        for rect, signal in targets:
            if rect.adjusted(-2, -2, 2, 2).contains(pos):
                if event.type() == QEvent.Type.MouseButtonRelease:
                    signal.emit(index)
                return True  # also swallow press / double click: the selection stays
        return super().editorEvent(event, model, option, index)


class PageEdit(QLineEdit):
    """The page number field: Enter submits, Esc and leaving the field cancel."""

    submitted = Signal()
    cancelled = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.submitted.emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.cancelled.emit()


class AnimationPanel(QWidget):
    root_opened = Signal(object)  # Path
    error = Signal(str)  # message for the status line
    animation_selected = Signal(object)  # Path
    reload_clicked = Signal()
    delete_clicked = Signal()
    auto_approve_clicked = Signal()
    rejected = Signal(object)  # Path
    reviews_loaded = Signal()
    models_folder_changed = Signal(object)  # Path or None
    keypoints_toggled = Signal(bool)
    select_keypoints_clicked = Signal()
    reset_keypoints_clicked = Signal()
    add_keypoints_clicked = Signal()
    rectangle_toggled = Signal(bool)
    filter_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._root: Path | None = None
        self._models_folder: Path | None = None
        self._all: list[Path] = []
        self._animations: list[Path] = []
        """Those of ``_all`` that the filter lets through; what the panel works with."""
        self._fits: Callable[[Path], bool] | None = None
        self._waiting_for: Path | None = None
        """The animation selected when the filter was set, until ``refilter``."""
        self._approved: set[Path] = set()
        self._marked: set[Path] = set()
        """What is known of the decisions; of all animations once ``are_reviews_loaded``."""
        self._reviews = ReviewLoader(self)
        self._reviews.finished.connect(self._on_reviews_loaded)
        self._page = 0

        self._path = QLineEdit()
        self._path.setPlaceholderText("Folder with animations…")
        self._path.setClearButtonEnabled(True)
        self._path.returnPressed.connect(self._on_path_entered)
        self._browse = QToolButton()
        self._browse.setText("…")
        self._browse.setToolTip("Choose the folder with animations")
        self._browse.clicked.connect(self.browse)

        path_row = QHBoxLayout()
        path_row.setSpacing(4)
        path_row.addWidget(self._path, 1)
        path_row.addWidget(self._browse)

        self.reload_button = QPushButton("Reload")
        self.reload_button.setToolTip("List the folder again and go to page 1")
        self.reload_button.clicked.connect(self.reload_clicked)
        self.auto_approve_button = QPushButton("Auto Approve")
        self.auto_approve_button.setToolTip(
            "Approve the gray animations whose aircraft are well inside the image,\n"
            "and mark the others for deletion"
        )
        self.auto_approve_button.clicked.connect(self.auto_approve_clicked)
        self.delete_button = QPushButton("Delete Selected")
        self.delete_button.setToolTip("Permanently delete the animations marked with the trash")
        self.delete_button.clicked.connect(self.delete_clicked)

        button_row = QHBoxLayout()
        button_row.setSpacing(4)
        button_row.addWidget(self.reload_button)
        button_row.addWidget(self.auto_approve_button)
        button_row.addWidget(self.delete_button)

        self._models_path = QLineEdit()
        self._models_path.setPlaceholderText("Folder with aircraft models…")
        self._models_path.setClearButtonEnabled(True)
        self._models_path.setToolTip(
            "The folder with one folder per aircraft model and its keypoints-simple.json"
        )
        self._models_path.returnPressed.connect(self._on_models_path_entered)
        self._models_browse = QToolButton()
        self._models_browse.setText("…")
        self._models_browse.setToolTip("Choose the folder with aircraft models")
        self._models_browse.clicked.connect(self.browse_models)

        models_row = QHBoxLayout()
        models_row.setSpacing(4)
        models_row.addWidget(self._models_path, 1)
        models_row.addWidget(self._models_browse)

        self.rectangle_button = QPushButton("Show rectangle (R)")
        self.rectangle_button.setCheckable(True)
        self.rectangle_button.setToolTip(
            "While pressed, the smallest rectangle around all keypoints of every aircraft:\n"
            "green = all of them are inside the image, yellow = some are not"
        )
        self.rectangle_button.toggled.connect(self.rectangle_toggled)

        self.filter_button = QPushButton("Filter")
        self.filter_button.clicked.connect(self.filter_clicked)

        rectangle_row = QHBoxLayout()
        rectangle_row.setSpacing(4)
        rectangle_row.addWidget(self.rectangle_button, 1)
        rectangle_row.addWidget(self.filter_button)

        self.keypoints_button = QPushButton("Show Keypoints (K)")
        self.keypoints_button.setCheckable(True)
        self.keypoints_button.setToolTip(
            "While pressed, the keypoints of every aircraft in the frame's scene.json are drawn:\n"
            "green = visible, orange = hidden by the aircraft, gray = not known,\n"
            "red = outside the image (zoom out to see it),\n"
            "blinking with violet = changed by hand.\n"
            "Drag a point, or a rectangle around several; the right button sets the visibility"
        )
        self.keypoints_button.toggled.connect(self.keypoints_toggled)
        self.reset_keypoints_button = QPushButton("↺")
        self.reset_keypoints_button.setToolTip(
            "Take back all manual changes of the keypoints in the frame shown (Shift+R)"
        )
        self.reset_keypoints_button.setFixedWidth(30)
        self.reset_keypoints_button.setEnabled(False)
        self.reset_keypoints_button.clicked.connect(self.reset_keypoints_clicked)
        self.add_keypoints_button = QPushButton("+")
        self.add_keypoints_button.setToolTip("Add keypoints of your own to the 3D model")
        self.add_keypoints_button.setFixedWidth(30)
        self.add_keypoints_button.clicked.connect(self.add_keypoints_clicked)
        self.select_keypoints_button = QPushButton("…")
        self.select_keypoints_button.setToolTip(
            "Choose which keypoints are drawn and make polygons and TicTacs of them"
        )
        self.select_keypoints_button.setFixedWidth(50)
        self.select_keypoints_button.clicked.connect(self.select_keypoints_clicked)

        keypoints_row = QHBoxLayout()
        keypoints_row.setSpacing(4)
        keypoints_row.addWidget(self.keypoints_button, 1)
        keypoints_row.addWidget(self.reset_keypoints_button)
        keypoints_row.addWidget(self.add_keypoints_button)
        keypoints_row.addWidget(self.select_keypoints_button)

        self._list = QListWidget()
        self._list.setUniformItemSizes(True)
        self._list.setMouseTracking(True)
        self._delegate = _AnimationDelegate(self._list)
        self._list.setItemDelegate(self._delegate)
        self._delegate.approve_clicked.connect(lambda index: self._on_approve_clicked(index))
        self._delegate.mark_clicked.connect(lambda index: self._on_mark_clicked(index))
        self._list.currentItemChanged.connect(self._on_current_changed)

        self._prev = QToolButton()
        self._prev.setText("‹")
        self._prev.setToolTip("Previous page")
        self._prev.clicked.connect(lambda: self.set_page(self._page - 1))
        self._next = QToolButton()
        self._next.setText("›")
        self._next.setToolTip("Next page")
        self._next.clicked.connect(lambda: self.set_page(self._page + 1))
        self.page_edit = PageEdit()
        self.page_edit.setToolTip("Type a page number and press Enter")
        self.page_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.page_edit.setFixedWidth(self.page_edit.fontMetrics().horizontalAdvance("0") * 5 + 12)
        self._page_validator = QIntValidator(1, 1, self.page_edit)
        self.page_edit.setValidator(self._page_validator)
        self.page_edit.submitted.connect(self._on_page_submitted)
        self.page_edit.cancelled.connect(self._on_page_cancelled)
        self._page_label = QLabel()

        pager = QHBoxLayout()
        pager.setSpacing(4)
        pager.addWidget(self._prev)
        pager.addStretch(1)
        pager.addWidget(QLabel("page"))
        pager.addWidget(self.page_edit)
        pager.addWidget(self._page_label)
        pager.addStretch(1)
        pager.addWidget(self._next)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        layout.addLayout(path_row)
        layout.addLayout(button_row)
        layout.addLayout(models_row)
        layout.addLayout(rectangle_row)
        layout.addLayout(keypoints_row)
        layout.addWidget(self._list, 1)
        layout.addLayout(pager)
        self._update_filter_button()
        self._update_pager()
        self._update_buttons()

    # --- state -------------------------------------------------------------------------

    @property
    def root(self) -> Path | None:
        return self._root

    @property
    def all_animations(self) -> list[Path]:
        """Every animation of the root, filtered out or not."""
        return list(self._all)

    @property
    def animations(self) -> list[Path]:
        """The animations listed, on every page."""
        return list(self._animations)

    @property
    def current_page(self) -> int:
        return self._page

    @property
    def list_widget(self) -> QListWidget:
        return self._list

    def page_total(self) -> int:
        return page_count(len(self._animations), PAGE_SIZE)

    def visible_animations(self) -> list[Path]:
        return [self._list.item(i).data(PATH_ROLE) for i in range(self._list.count())]

    def is_approved(self, path: Path) -> bool:
        item = self._item_of(path)
        return item is not None and bool(item.data(APPROVED_ROLE))

    def set_overlays(self, keypoints: bool, rectangle: bool, enabled: bool) -> None:
        """Press or release Show Keypoints and Show rectangle without telling anybody.

        Not ``enabled``, neither takes clicks; Show Keypoints still lights up when it is pressed.
        """
        for button, on in ((self.keypoints_button, keypoints), (self.rectangle_button, rectangle)):
            button.blockSignals(True)
            button.setChecked(on)
            button.blockSignals(False)
        self.rectangle_button.setEnabled(enabled)
        self.keypoints_button.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled
        )

    def is_keypoints_on(self) -> bool:
        return self.keypoints_button.isChecked()

    def is_rectangle_on(self) -> bool:
        return self.rectangle_button.isChecked()

    @property
    def models_folder(self) -> Path | None:
        return self._models_folder

    def is_marked(self, path: Path) -> bool:
        return Path(path) in self._marked

    def is_gray(self, path: Path) -> bool:
        """Neither approved nor marked for deletion (a row of this page only)."""
        item = self._item_of(path)
        return (
            item is not None
            and not bool(item.data(APPROVED_ROLE))
            and not bool(item.data(MARKED_ROLE))
        )

    def gray_animations(self) -> list[Path]:
        """The gray rows of this page, top first (what Alt+S goes through)."""
        return [path for path in self.visible_animations() if self.is_gray(path)]

    def are_reviews_loaded(self) -> bool:
        """Whether the decisions about the animations of every page are known."""
        return not self._reviews.is_loading()

    def undecided_animations(self) -> list[Path]:
        """The gray animations on all pages, in list order (what Auto Approve goes through)."""
        return [p for p in self._animations if p not in self._approved and p not in self._marked]

    def has_next_page(self) -> bool:
        return self._page < self.page_total() - 1

    def marked_animations(self) -> list[Path]:
        """The listed animations marked for deletion (on every page), in list order."""
        return [p for p in self._animations if p in self._marked]

    def hidden_marked_count(self) -> int:
        """How many animations marked for deletion the filter hides."""
        return len(self._marked) - len(self.marked_animations())

    # --- actions -----------------------------------------------------------------------

    def browse(self) -> None:
        start = str(self._root) if self._root else self._path.text()
        chosen = QFileDialog.getExistingDirectory(self, "Choose the folder with animations", start)
        if chosen:
            self.open_root(Path(chosen))

    def open_root(self, root: Path) -> bool:
        root = Path(root)
        self._path.setText(str(root))
        try:
            animations = list_animations(root)
        except OSError as error:
            self.error.emit(f"Cannot open {root}: {error.strerror or error}")
            return False
        self._root = root
        self._all = animations
        self._animations = [] if self._fits is not None else animations  # until ``refilter``
        self._waiting_for = None
        self._approved.clear()
        self._marked.clear()
        self._reviews.load(animations)
        self._page = 0
        self._fill()
        self.root_opened.emit(root)
        self.select_row(0)  # with a filter ``refilter`` does it
        return True

    def browse_models(self) -> None:
        start = str(self._models_folder) if self._models_folder else self._models_path.text()
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose the folder with aircraft models", start
        )
        if chosen:
            self.set_models_folder(Path(chosen))

    def set_models_folder(self, folder: Path | None) -> bool:
        """Use ``folder`` (``None``: none); a folder that does not exist is refused."""
        if folder is not None and not Path(folder).is_dir():
            self.error.emit(f"Cannot open the models folder {folder}: no such folder")
            self._models_path.setText(str(self._models_folder or ""))
            return False
        folder = Path(folder) if folder is not None else None
        self._models_path.setText(str(folder or ""))
        if folder != self._models_folder:
            self._models_folder = folder
            self.models_folder_changed.emit(folder)
        return True

    # --- filter ------------------------------------------------------------------------

    def is_filtered(self) -> bool:
        return self._fits is not None

    def set_filter(self, fits: Callable[[Path], bool] | None) -> None:
        """List only the animations that fit; the list is empty until ``refilter``."""
        selected = self.selected_animation()
        if selected is not None:
            self._waiting_for = selected
        self._fits = fits
        self._animations = []
        self._page = 0
        self._fill()
        self._update_filter_button()

    def refilter(self) -> None:
        """Ask again which animations fit.

        The selected one stays selected. Without one, or when it does not fit, the first one that
        does is selected (and so opened).
        """
        selected = self.selected_animation() or self._waiting_for
        self._waiting_for = None
        self._animations = self._filtered()
        if selected in self._animations:
            self._page = self._animations.index(selected) // PAGE_SIZE
            self._fill(select=selected)
            return
        self._page = 0
        self._fill()
        self.select_row(0)

    def show_progress(self, done: int, total: int) -> None:
        """In place of the pages, while the filter waits for what it needs to know."""
        self._page_label.setText(f"filtering… {done} / {total}")

    def _filtered(self) -> list[Path]:
        return [p for p in self._all if self._fits(p)] if self._fits is not None else self._all

    def _update_filter_button(self) -> None:
        on = self.is_filtered()
        color = self.palette().buttonText().color()
        self.filter_button.setIcon(funnel_icon(color, on))
        state = "The list is filtered" if on else "Every animation is listed"
        self.filter_button.setToolTip(f"Choose which animations are listed\n{state}")

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._update_filter_button()

    # --- reload ------------------------------------------------------------------------

    def reload_root(self, refilter: bool = True) -> None:
        """Ctrl+R: list the root again (new animations), keeping the page and selection.

        Without ``refilter`` a filtered list only loses the animations that are gone, and the
        decisions are not read again.
        """
        if self._root is None:
            return
        current = self.selected_animation()
        page_index = self._page
        try:
            self._all = list_animations(self._root)
        except OSError as error:
            self.error.emit(f"Cannot open {self._root}: {error.strerror or error}")
            return
        there = set(self._all)
        if refilter or self._fits is None:
            self._animations = self._filtered()
        else:
            self._animations = [p for p in self._animations if p in there]
        self._approved &= there
        self._marked &= there
        if refilter:
            self._reviews.load(self._all)
        self._page = min(page_index, self.page_total() - 1)
        self._fill(select=current)

    def reload_all(self) -> None:
        """The Reload button: list the root again and go to page 1.

        The selected one stays selected when it is there, else the first one is.
        """
        if self._root is None:
            return
        current = self.selected_animation()
        try:
            self._all = list_animations(self._root)
        except OSError as error:
            self.error.emit(f"Cannot open {self._root}: {error.strerror or error}")
            return
        self._animations = self._filtered()
        there = set(self._all)
        self._approved &= there
        self._marked &= there
        self._reviews.load(self._all)
        self._page = 0
        self._fill(select=current)
        if self.selected_animation() is None:
            self.select_row(0)

    def set_page(self, index: int) -> None:
        """Go to a page and select (and so open) its first animation."""
        if self._show_page(index):
            self.select_row(0)

    def _show_page(self, index: int) -> bool:
        """Go to a page with nothing selected; ``False`` when it is shown already."""
        index = min(max(index, 0), self.page_total() - 1)
        if index == self._page:
            return False
        self._page = index
        self._fill()
        return True

    def selected_animation(self) -> Path | None:
        item = self._list.currentItem()
        return item.data(PATH_ROLE) if item is not None else None

    def select_row(self, row: int) -> None:
        self._list.setCurrentRow(row)

    def select_animation(self, path: Path) -> bool:
        """Select the row of ``path`` on this page; ``False`` when it is not there."""
        item = self._item_of(path)
        if item is None:
            return False
        self._list.setCurrentItem(item)
        self._list.scrollToItem(item)
        return True

    def select_first_of_next_page(self) -> bool:
        """Go to the next page and select its first row; ``False`` on the last page."""
        if not self.has_next_page():
            return False
        self.set_page(self._page + 1)
        return True

    def toggle_approved(self, path: Path) -> None:
        """Thumbs-up / A: approve or un-approve; approving removes a deletion mark."""
        path = Path(path)
        item = self._item_of(path)
        if item is None:
            return
        approved = not bool(item.data(APPROVED_ROLE))
        if self._write_review(path, Review(approved=approved)) and not approved:
            self.rejected.emit(path)

    def approve(self, path: Path) -> bool:
        """S: approve (never take an approval back) and remove a deletion mark.

        An approved row is left as it is, so its file and time stay untouched. Returns
        ``False`` when the approval cannot be written or the row is not on this page.
        """
        path = Path(path)
        item = self._item_of(path)
        if item is None:
            return False
        return bool(item.data(APPROVED_ROLE)) or self._write_review(path, Review(approved=True))

    def toggle_marked(self, path: Path) -> None:
        """Trash / D: mark or unmark for deletion; marking takes an approval back."""
        path = Path(path)
        marked = not self.is_marked(path)
        if self._write_review(path, Review(marked=marked)) and marked:
            self.rejected.emit(path)

    def show_reviews(self, reviews: Mapping[Path, Review]) -> None:
        """Take over decisions that are stored already (by Auto Approve)."""
        for path, review in reviews.items():
            self._remember(path, review)
        for row in range(self._list.count()):
            item = self._list.item(row)
            review = reviews.get(item.data(PATH_ROLE))
            if review is not None:
                self._show_review(item, review)
        self._update_buttons()

    def toggle_tag(self, frame_folder: Path, tag: int | None) -> Tags | None:
        """0 to 9: switch a tag of the image in a frame folder (``None``: take all away).

        Returns the tags it has then, or ``None`` and reports why when that cannot be stored.
        """
        animation = Path(frame_folder).parent
        try:
            tags = clear_tags(frame_folder) if tag is None else toggle_tag(frame_folder, tag)
        except (OSError, TagsError) as error:
            reason = getattr(error, "strerror", None) or error
            self.error.emit(f"Cannot write the tags of {animation.name}: {reason}")
            return None
        item = self._item_of(animation)
        if item is not None:
            item.setData(TAGS_ROLE, animation_tags(animation))
        return tags

    def update_keypoint_badge(self, animation: Path) -> None:
        """The points of a frame changed: look whether the animation still has a changed one."""
        item = self._item_of(animation)
        if item is not None:
            item.setData(KEYPOINTS_ROLE, has_changes(animation))

    def approve_selected(self) -> bool:
        path = self.selected_animation()
        return path is not None and self.approve(path)

    def toggle_marked_selected(self) -> None:
        path = self.selected_animation()
        if path is not None:
            self.toggle_marked(path)

    def select_next(self, delta: int) -> None:
        """↑ / ↓: the previous / next animation, across pages, stopping at both ends.

        With no row selected, ↓ selects the first row of the page and ↑ the last.
        """
        count = self._list.count()
        if count == 0 or delta == 0:
            return
        row = self._list.currentRow()
        if row < 0:
            target = 0 if delta > 0 else count - 1
        else:
            target = row + delta
        if target < 0:
            if self._page == 0:
                return
            self._show_page(self._page - 1)
            target = self._list.count() - 1
        elif target >= count:
            if self._page >= self.page_total() - 1:
                return
            self._show_page(self._page + 1)
            target = 0
        self._list.setCurrentRow(target)
        self._list.scrollToItem(self._list.item(target))

    def select_next_marked(self, delta: int) -> None:
        """Ctrl+↑ / Ctrl+↓: the previous / next animation marked for deletion, across pages.

        Does nothing when there is none in that direction. With no row selected, it looks from
        the first row of the page down or from the last one up.
        """
        row = self._list.currentRow()
        if row < 0:
            row = -1 if delta > 0 else self._list.count()
        here = self._page * PAGE_SIZE + row
        ahead = self._animations[here + 1 :] if delta > 0 else self._animations[:here][::-1]
        target = next((path for path in ahead if path in self._marked), None)
        if target is None:
            return
        self._show_page(self._animations.index(target) // PAGE_SIZE)
        self.select_animation(target)

    # --- internals ---------------------------------------------------------------------

    def _write_review(self, path: Path, review: Review) -> bool:
        try:
            write_review(path, review)
        except OSError as error:
            self.error.emit(f"Cannot write the decision on {path.name}: {error.strerror or error}")
            return False
        self._remember(path, review)
        item = self._item_of(path)
        if item is not None:
            self._show_review(item, review)
        self._update_buttons()
        return True

    def _remember(self, path: Path, review: Review) -> None:
        self._reviews.changed(path, review)
        for known, value in ((self._approved, review.approved), (self._marked, review.marked)):
            if value:
                known.add(path)
            else:
                known.discard(path)

    @staticmethod
    def _show_review(item: QListWidgetItem, review: Review) -> None:
        item.setData(APPROVED_ROLE, review.approved)
        item.setData(MARKED_ROLE, review.marked)

    def _on_reviews_loaded(self, reviews: dict[Path, Review]) -> None:
        self._approved = {path for path, review in reviews.items() if review.approved}
        self._marked = {path for path, review in reviews.items() if review.marked}
        self._update_buttons()
        self.reviews_loaded.emit()

    def shutdown(self) -> None:
        self._reviews.shutdown()

    def _item_of(self, path: Path) -> QListWidgetItem | None:
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(PATH_ROLE) == Path(path):
                return item
        return None

    def _on_approve_clicked(self, index: QModelIndex) -> None:
        item = self._list.item(index.row())
        if item is not None:
            self.toggle_approved(item.data(PATH_ROLE))

    def _on_mark_clicked(self, index: QModelIndex) -> None:
        item = self._list.item(index.row())
        if item is not None:
            self.toggle_marked(item.data(PATH_ROLE))

    def _on_path_entered(self) -> None:
        text = self._path.text().strip().strip('"')
        if text:
            self.open_root(Path(text))

    def _on_models_path_entered(self) -> None:
        text = self._models_path.text().strip().strip('"')
        self.set_models_folder(Path(text) if text else None)

    def _fill(self, select: Path | None = None) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        paths = page(self._animations, self._page, PAGE_SIZE)
        with ThreadPoolExecutor(READERS) as readers:
            reviews = readers.map(read_review, paths)
            tagged = readers.map(animation_tags, paths)
            changes = readers.map(has_changes, paths)
        for path, review, tags, changed in zip(paths, reviews, tagged, changes, strict=True):
            self._remember(path, review)
            item = QListWidgetItem(path.name)
            item.setData(PATH_ROLE, path)
            self._show_review(item, review)
            item.setData(TAGS_ROLE, tags)
            item.setData(KEYPOINTS_ROLE, changed)
            item.setToolTip(str(path))
            self._list.addItem(item)
            if select is not None and path == select:
                self._list.setCurrentItem(item)
        self._list.blockSignals(False)
        self._update_pager()
        self._update_buttons()

    def _update_pager(self) -> None:
        total = len(self._animations)
        pages = self.page_total()
        self._page_validator.setTop(pages)
        self.page_edit.setText(str(self._page + 1))
        self.page_edit.setEnabled(self._root is not None)
        if self._fits is None:
            count = f"{total} animation{'s' if total != 1 else ''}"
        else:
            count = f"{total} of {len(self._all)}"
        self._page_label.setText(f"/ {pages} · {count}")
        self._prev.setEnabled(self._page > 0)
        self._next.setEnabled(self._page < pages - 1)

    def _on_page_submitted(self) -> None:
        """Enter in the page field: jump to that page (a number outside the pages: none)."""
        text = self.page_edit.text().strip()
        number = int(text) if text.isdigit() else 0
        if 1 <= number <= self.page_total():
            self.set_page(number - 1)
        self._update_pager()
        self._list.setFocus()

    def _on_page_cancelled(self) -> None:
        self._update_pager()
        if self.page_edit.hasFocus():
            self._list.setFocus()

    def _update_buttons(self) -> None:
        self.reload_button.setEnabled(self._root is not None)
        self.filter_button.setEnabled(self._root is not None)
        self.auto_approve_button.setEnabled(self._root is not None)
        count = len(self.marked_animations()) if self.are_reviews_loaded() else 0
        self.delete_button.setEnabled(count > 0)
        self.delete_button.setText(f"Delete Selected ({count})" if count else "Delete Selected")

    def _on_current_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if current is not None:
            self.animation_selected.emit(current.data(PATH_ROLE))
