"""The Settings window's sidebar (Qt hotfix 1.0.618 round 6; the Mac
app's ``SettingsView`` sidebar, ``SettingsView.swift``).

Top to bottom, as on the Mac: the search field, then the list — General,
Selected Overrides (only while the selected tiles override something),
the "Engine" section header, and the engine categories.  A non-empty
search replaces the pane with the search results and keeps the list's
selection, as the Mac's does.

The panes are named by key: :data:`GENERAL`, :data:`OVERRIDES`, or a
category key of ``O4_Settings_Model.CATEGORIES``.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

__all__ = ["SettingsSidebar", "GENERAL", "OVERRIDES", "ENGINE_SECTION",
           "SEARCH_PLACEHOLDER"]

GENERAL = "general"
OVERRIDES = "overrides"
#: The Mac's labels (``SettingsView.swift``).
GENERAL_TITLE = "General"
OVERRIDES_TITLE = "Selected Overrides"
ENGINE_SECTION = "Engine"
SEARCH_PLACEHOLDER = "Search settings"
#: The Mac column's ideal width (``navigationSplitViewColumnWidth``).
WIDTH = 230


class SettingsSidebar(QWidget):
    """Search field over the pane list."""

    pane_changed = Signal(str)               # pane key
    query_changed = Signal(str)

    def __init__(self, categories, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.query_changed)
        lay.addWidget(self.search_edit)
        self.category_list = QListWidget()
        self._keys = []
        self._add(GENERAL_TITLE, GENERAL)
        self._add(OVERRIDES_TITLE, OVERRIDES).setHidden(True)
        header = self._add(ENGINE_SECTION, None)
        header.setFlags(Qt.NoItemFlags)       # a section title: never chosen
        font = header.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 0.85)
        header.setFont(font)
        for key, title in categories:
            if key != GENERAL:
                self._add(title, key)
        self.category_list.currentRowChanged.connect(self._row_changed)
        lay.addWidget(self.category_list, 1)
        self.setFixedWidth(WIDTH)

    def _add(self, title, key):
        item = QListWidgetItem(title, self.category_list)
        self._keys.append(key)
        return item

    def query(self) -> str:
        return self.search_edit.text().strip().lower()

    def current_key(self):
        row = self.category_list.currentRow()
        return self._keys[row] if 0 <= row < len(self._keys) else None

    def row_of(self, key) -> int:
        return self._keys.index(key)

    def select(self, key):
        self.category_list.setCurrentRow(self.row_of(key))

    def overrides_shown(self) -> bool:
        return not self.category_list.item(self.row_of(OVERRIDES)).isHidden()

    def set_overrides_shown(self, shown):
        """Show or hide the Selected Overrides entry; leaving it hidden
        while chosen falls back to General (the Mac's detail does)."""
        self.category_list.item(self.row_of(OVERRIDES)).setHidden(not shown)
        if not shown and self.current_key() == OVERRIDES:
            self.select(GENERAL)

    def _row_changed(self, row):
        key = self._keys[row] if 0 <= row < len(self._keys) else None
        if key is not None:
            self.pane_changed.emit(key)
