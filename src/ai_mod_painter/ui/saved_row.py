"""The row of a dialog with what was saved under a name: a combo box, Save as… and Delete.

The dialog gives a function for what it shows now and calls ``show_current`` after every change;
the combo box then names the saved item equal to it, or none. Choosing a name only reports it
(``chosen``): the dialog shows the item and calls ``show_current``, also when it refuses. Saving
and deleting hold at once (``saved_changed``). The items are compared, never looked into. While
the dialog shows something that is no item (``None``), nothing can be saved.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)


class SavedRow(QWidget):
    chosen = Signal(object)  # the saved item
    saved_changed = Signal(object)  # dict[str, item]

    def __init__(
        self,
        title: str,
        what: str,
        label: str,
        placeholder: str,
        saved: Mapping[str, object],
        current: Callable[[], object | None],
    ) -> None:
        """``title`` is that of the dialog; ``what`` names an item in the questions."""
        super().__init__()
        self._title, self._what = title, what
        self._saved = dict(saved)
        self._current = current
        self._name: str | None = None
        self.combo = QComboBox()
        self.combo.setPlaceholderText(placeholder)
        self.combo.setMinimumWidth(240)
        self.combo.activated.connect(self._on_chosen)
        self.save_button = QPushButton("Save as…")
        self.save_button.clicked.connect(lambda: self._save())
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(lambda: self._delete())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(label))
        layout.addWidget(self.combo, 1)
        for button in (self.save_button, self.delete_button):
            button.setAutoDefault(False)
            layout.addWidget(button)

    def is_saved(self, item: object) -> bool:
        return item in self._saved.values()

    def show_current(self) -> None:
        """List the names; the one of an item equal to what the dialog shows is chosen."""
        item, name = self._current(), self._name
        if name not in self._saved or self._saved[name] != item:
            name = next((n for n, saved in self._saved.items() if saved == item), None)
        self._name = name
        self.combo.clear()
        self.combo.addItems(sorted(self._saved, key=str.casefold))
        self.combo.setCurrentIndex(
            self.combo.findText(name, Qt.MatchFlag.MatchExactly) if name is not None else -1
        )
        self.combo.setEnabled(bool(self._saved))
        self.save_button.setEnabled(item is not None)
        self.delete_button.setEnabled(name is not None)

    def _on_chosen(self, index: int) -> None:
        self._name = self.combo.itemText(index)
        self.chosen.emit(self._saved[self._name])

    def _save(self) -> None:
        name, accepted = QInputDialog.getText(
            self, f"Save {self._what}", "Name:", text=self._name or ""
        )
        name = name.strip()
        if not accepted or not name:
            return
        if name in self._saved and not self._ask(f"Replace the saved {self._what} “{name}”?"):
            return
        self._saved[name] = self._current()
        self._name = name
        self._report()

    def _delete(self) -> None:
        name = self._name
        if name is None or not self._ask(f"Delete the saved {self._what} “{name}”?"):
            return
        del self._saved[name]
        self._report()

    def _report(self) -> None:
        self.show_current()
        self.saved_changed.emit(dict(self._saved))

    def _ask(self, question: str) -> bool:
        return QMessageBox.question(self, self._title, question) == QMessageBox.StandardButton.Yes
