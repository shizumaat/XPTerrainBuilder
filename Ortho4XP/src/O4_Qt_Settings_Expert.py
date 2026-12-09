"""A Settings category's Expert disclosure (Qt hotfix 1.0.618 round 6;
the Mac app's ``ExpertSection``, ``SettingsView.swift``, issue #823).

"▸ Expert (n)", collapsed until opened, and under the category's Expert
rows the Mac's footer.  The toggle is the platform's borderless button
with a disclosure triangle (the window's "▸ Advanced" look).  The window
collapses it whenever its category is shown again (the Mac's
``.id(category.key)`` gives each showing a fresh, collapsed section).
"""
from __future__ import annotations

import O4_Qt_Theme as THEME
from O4_Qt_Icon_Button import FlatButton
from O4_Qt_Widgets import wrap_and_never_widen
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel

__all__ = ["ExpertToggle", "expert_footer", "FOOTER_TEXT"]

#: The Mac section's footer.
FOOTER_TEXT = "Technical tuning. The recommended values suit most builds."


class ExpertToggle(FlatButton):
    """The disclosure: "▸ Expert (n)" closed, "▾ Expert (n)" open."""

    expanded_changed = Signal(bool)

    def __init__(self, title, count, parent=None):
        super().__init__(parent=parent)
        self._words = "%s (%d)" % (title, count)
        self.setCheckable(True)
        self._show(False)
        self.toggled.connect(self._toggled)

    def is_expanded(self) -> bool:
        return self.isChecked()

    def collapse(self):
        """Closed again, quietly (a fresh showing of its category)."""
        self.blockSignals(True)
        self.setChecked(False)
        self.blockSignals(False)
        self._show(False)

    def _show(self, on):
        self.setText(("▾ " if on else "▸ ") + self._words)

    def _toggled(self, on):
        self._show(on)
        self.expanded_changed.emit(on)


def expert_footer() -> QLabel:
    """The caption under the Expert rows."""
    label = QLabel(FOOTER_TEXT)
    wrap_and_never_widen(label)
    THEME.caption(label)
    label.setContentsMargins(*THEME.margins("related", 0, 0, "tight"))
    return label
