"""Settings' "Inset providers" picker (``airport_elevation_providers``,
#2395): "Auto (best available)" plus one checkable entry per airport inset
provider covering the selected tiles, in the ladder's order.

The rows come from the engine module the Mac app asks through JSONL
(``o4_engine.inset_providers``); the value written is its
``providers_value``: every provider checked is ``auto``, otherwise the
checked codes.  The last checked provider cannot be unchecked (none is
"High-resolution airport elevation: Off").  Mac twin:
``Sources/XPTerrainBuilder/InsetProvidersPicker.swift``.
"""
from __future__ import annotations

from o4_engine import inset_providers as INSETS
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QMenu, QToolButton

AUTO_TITLE = "Auto (best available)"
#: The closed button's text while the selected tiles disagree.
MIXED_TITLE = "—"


class InsetProvidersPicker(QToolButton):
    """A drop-down button whose menu is the provider checklist."""

    changed = Signal()
    #: The closed button's widths (the menu opens at its own width).
    MAX_HINT_WIDTH = 240
    MIN_WIDTH = 56

    def __init__(self, tiles=(), parent=None):
        super().__init__(parent)
        self._tiles = [tuple(tile) for tile in tiles or ()]
        self._value = INSETS.AUTO
        self._rows = []
        self.setPopupMode(QToolButton.InstantPopup)
        self.setMenu(QMenu(self))
        self.set_value(INSETS.AUTO)

    # -- the row's value API (``_SettingRow``) ---------------------------
    def value(self):
        return self._value

    def set_value(self, text):
        self._value = str(text or INSETS.AUTO).strip() or INSETS.AUTO
        reply = INSETS.inset_providers(self._tiles, self._value)
        self._rows = reply["providers"]
        self.setText(AUTO_TITLE if reply["auto"] else ", ".join(
            row["label"] for row in self._rows if row["checked"]) or self._value)
        self._fill_menu(reply["auto"])

    def set_mixed(self):
        self.setText(MIXED_TITLE)

    # -- size: a long checked list never widens the row -----------------
    def sizeHint(self):
        hint = super().sizeHint()
        hint.setWidth(min(hint.width(), self.MAX_HINT_WIDTH))
        return hint

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setWidth(min(hint.width(), self.MIN_WIDTH))
        return hint

    # -- the menu ----------------------------------------------------------
    def _fill_menu(self, auto):
        menu = self.menu()
        menu.clear()
        action = menu.addAction(AUTO_TITLE)
        action.setCheckable(True)
        action.setChecked(auto)
        action.triggered.connect(lambda *_: self._choose(INSETS.AUTO))
        menu.addSeparator()
        checked = [row["code"] for row in self._rows if row["checked"]]
        listed = [row["code"] for row in self._rows]
        for row in self._rows:
            action = menu.addAction(row["label"])
            action.setCheckable(True)
            action.setChecked(row["checked"])
            action.setEnabled(not (row["checked"] and len(checked) == 1))
            action.toggled.connect(
                lambda on, code=row["code"]: self._choose(INSETS.providers_value(
                    [c for c in checked if c != code] + ([code] if on else []),
                    listed)))

    def _choose(self, value):
        """The value is the row's at once; the menu is rebuilt after the
        action that chose it has returned (it is one of the menu's own)."""
        self._value = value
        self.changed.emit()
        QTimer.singleShot(0, lambda: self.set_value(value))
