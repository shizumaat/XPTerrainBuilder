"""The Settings window's "Selected Overrides" listings (Qt hotfix 1.0.618
rounds 5-6; the Mac app's ``OverridesPane`` and ``CategoryPane``,
``SettingsView.swift``).

With tiles selected, a setting the selection overrides is listed TWICE,
as on the Mac: in its category, where it always is, and in an overrides
listing with a circled revert button beside its control (the Mac's
``ConfigItemRow(showsRevert: true)``).  A Qt widget has one parent, so
the listing holds a TWIN of the row: a second row of the same setting,
which the window keeps showing the same value and whose edits go through
the same path.  "Reset All to Global" reverts every row the listing
shows; neither it nor a row's revert asks first (the Mac's
``revertTileOverrides``).

- :class:`OverridesSection` — a listing: per group a header and its
  twins, then Reset All to Global.  A category pane has one group
  titled "Selected Overrides"; the Selected Overrides pane has one group
  per category, titled with the category.

The window decides WHICH settings are overridden and makes the twins;
this module lays them out.
"""
from __future__ import annotations

import O4_Qt_Row_Glyphs as GLYPHS
from O4_Qt_Icon_Button import ICON_PT, FlatButton
import O4_Qt_Theme as THEME
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

__all__ = ["OverridesSection", "revert_button", "section_header",
           "REVERT_HELP", "RESET_ALL_TEXT", "SECTION_TITLE"]

#: The Mac labels (``SettingsView.swift``: Label, Section, Button).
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


def section_header(title: str) -> QWidget:
    """A bold section title over a hairline (the sheet's section look);
    ``.label`` is the title."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(*THEME.margins(0, "group", 0, 0))
    lay.setSpacing(THEME.space("line"))
    label = QLabel("<b>%s</b>" % title)
    label.setTextFormat(Qt.RichText)
    lay.addWidget(label)
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: palette(mid);")
    lay.addWidget(line)
    box.label = label
    return box


class OverridesSection(QWidget):
    """Groups of overridden-setting twins, then Reset All to Global;
    hidden while it lists nothing."""

    reset_all = Signal(list)                 # setting names

    def __init__(self, make_twin, sync_twin, parent=None):
        super().__init__(parent)
        self._make_twin = make_twin          # name -> row
        self._sync_twin = sync_twin          # row -> None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(THEME.space("line"))
        self._body = QVBoxLayout()
        self._body.setContentsMargins(0, 0, 0, 0)
        self._body.setSpacing(THEME.space("line"))
        lay.addLayout(self._body)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(*THEME.margins("related", "tight", "related", "tight"))
        self.reset_all_button = QPushButton(RESET_ALL_TEXT)
        self.reset_all_button.setAutoDefault(False)
        self.reset_all_button.clicked.connect(
            lambda: self.reset_all.emit(self.names()))
        buttons.addWidget(self.reset_all_button)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        self._groups = ()
        self._widgets = []
        self.twins = {}                      # name -> row
        self.titles = []
        self.setVisible(False)

    def names(self) -> list:
        return [name for _title, names in self._groups for name in names]

    def show_groups(self, groups):
        """List ``groups`` — ``[(title, [setting names]), ...]``; the same
        listing again only re-reads its twins' values."""
        groups = tuple((title, tuple(names)) for title, names in groups
                       if names)
        if groups != self._groups:
            self._rebuild(groups)
        for twin in self.twins.values():
            self._sync_twin(twin)
        self.setVisible(bool(groups))

    def _rebuild(self, groups):
        for widget in self._widgets:
            self._body.removeWidget(widget)
            widget.hide()
            widget.deleteLater()      # a twin may be emitting right now
        self._widgets, self.twins, self.titles = [], {}, []
        for title, names in groups:
            header = section_header(title)
            self._body.addWidget(header)
            self._widgets.append(header)
            self.titles.append(title)
            for name in names:
                twin = self._make_twin(name)
                twin.revert_button.setVisible(True)
                self._body.addWidget(twin)
                self._widgets.append(twin)
                self.twins[name] = twin
        self._groups = groups
