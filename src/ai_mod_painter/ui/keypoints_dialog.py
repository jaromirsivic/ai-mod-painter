"""Which keypoints Show Keypoints draws: one checkbox per keypoint name.

There is no OK: every change is reported at once with ``unticked_changed``, so the picture
behind the dialog follows. The dialog knows the names only from its caller.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class KeypointsDialog(QDialog):
    unticked_changed = Signal(object)  # frozenset[str], only names of this dialog

    def __init__(
        self, names: Sequence[str], unticked: Collection[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keypoints")
        self.setModal(True)
        self.resize(620, 570)

        self.boxes: list[QCheckBox] = []
        rows = QWidget()
        rows_layout = QVBoxLayout(rows)
        for name in names:
            box = QCheckBox(name)
            box.setChecked(name not in unticked)
            box.toggled.connect(self._report)
            rows_layout.addWidget(box)
            self.boxes.append(box)
        rows_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(rows)

        self.all_button = QPushButton("All")
        self.all_button.setToolTip("Tick every keypoint")
        self.all_button.clicked.connect(lambda: self._set_all(True))
        self.none_button = QPushButton("None")
        self.none_button.setToolTip("Untick every keypoint")
        self.none_button.clicked.connect(lambda: self._set_all(False))
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        for button in (self.all_button, self.none_button):
            button.setAutoDefault(False)  # Enter closes
        self.close_button.setDefault(True)

        buttons = QHBoxLayout()
        buttons.addWidget(self.all_button)
        buttons.addWidget(self.none_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addLayout(buttons)

    def unticked(self) -> frozenset[str]:
        return frozenset(box.text() for box in self.boxes if not box.isChecked())

    def _set_all(self, on: bool) -> None:
        """Tick or untick everything and report it once."""
        if all(box.isChecked() == on for box in self.boxes):
            return
        for box in self.boxes:
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self._report()

    def _report(self) -> None:
        self.unticked_changed.emit(self.unticked())
