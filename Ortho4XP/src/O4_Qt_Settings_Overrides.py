"""The Settings window's "Selected Overrides" section (Qt hotfix 1.0.618
round 5; the Mac app's ``CategoryPane``/``OverridesPane``,
``SettingsView.swift``).

With tiles selected, a setting the selection overrides leaves its place
in its category and sits in this section at the top of the sheet, with a
circled revert button beside its control (the Mac's
``arrow.uturn.backward.circle``, a borderless button); reverting it puts
it back in its place.  "Reset All to Global" reverts every row the
section shows.  Rows elsewhere carry no revert button: there is nothing
to revert on a row that inherits.

- :class:`RowSlot` — a row's home in its category: it holds the row
  while the row is not in the overrides section.
- :class:`OverridesSection` — the header, the moved rows and the
  Reset All to Global button.

The window decides WHICH rows are overridden; this module only moves
them (layout).
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import O4_Qt_Row_Glyphs as GLYPHS
from O4_Qt_Icon_Button import ICON_PT, FlatButton

__all__ = ["OverridesSection", "RowSlot", "revert_button", "REVERT_HELP",
           "RESET_ALL_TEXT", "SECTION_TITLE"]

#: The Mac labels (``SettingsView.swift``: Section, Button).
SECTION_TITLE = "Selected Overrides"
RESET_ALL_TEXT = "Reset All to Global"
REVERT_HELP = "Revert to the global value"


def revert_button() -> FlatButton:
    """A row's revert button: the circled U-turn glyph, borderless, at the
    icon size, sized by its own hint (never a fixed box that clips it)."""
    button = FlatButton()
    button.setIcon(GLYPHS.revert_icon())
    button.setIconSize(QSize(ICON_PT, ICON_PT))
    button.setAccessibleName(REVERT_HELP)
    button.setToolTip(REVERT_HELP)
    button.setVisible(False)
    return button


class RowSlot(QWidget):
    """A settings row's place in its category."""

    def __init__(self, row, parent=None):
        super().__init__(parent)
        self.row = row
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.take_back()

    @property
    def scope_tag(self):
        """The row's tag (the window's width clamp reads it)."""
        return self.row.scope_tag

    def holds_row(self) -> bool:
        return self.row.parentWidget() is self

    def take_back(self):
        """The row home again, without its revert button."""
        if not self.holds_row():
            self._layout.addWidget(self.row)
        self.row.revert_button.setVisible(False)

    def release(self):
        """Let the overrides section take the row; the empty slot hides."""
        self._layout.removeWidget(self.row)
        self.setVisible(False)


class OverridesSection(QWidget):
    """The header, the overridden rows (in settings order) and the
    Reset All to Global button; hidden while it holds no row."""

    reset_all = Signal(list)                 # setting names

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        header = QLabel("<b>%s</b>" % SECTION_TITLE)
        header.setTextFormat(Qt.RichText)
        header.setContentsMargins(0, 14, 0, 2)
        lay.addWidget(header)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: palette(mid);")
        lay.addWidget(line)
        self._rows_layout = QVBoxLayout()
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(2)
        lay.addLayout(self._rows_layout)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(6, 4, 6, 4)
        self.reset_all_button = QPushButton(RESET_ALL_TEXT)
        self.reset_all_button.setAutoDefault(False)
        self.reset_all_button.clicked.connect(
            lambda: self.reset_all.emit(self.names()))
        buttons.addWidget(self.reset_all_button)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        self._rows = []
        self.setVisible(False)

    def names(self) -> list:
        return [row.setting.name for row in self._rows]

    def show_rows(self, rows, slots):
        """Hold exactly ``rows`` (in that order); every other row goes
        back to its slot."""
        keep = set(map(id, rows))
        for row in self._rows:
            self._rows_layout.removeWidget(row)
            if id(row) not in keep:
                slots[row.setting.name].take_back()
        for row in rows:
            slot = slots[row.setting.name]
            if slot.holds_row():
                slot.release()
            self._rows_layout.addWidget(row)
            row.revert_button.setVisible(True)
            row.setVisible(True)
        self._rows = list(rows)
        self.setVisible(bool(rows))
