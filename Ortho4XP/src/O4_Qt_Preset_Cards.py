"""The three settings preset cards of the Qt app (#822).

One row of cards (``O4_Settings_Presets.PRESETS``) with a "Current: …"
line; the Settings window and the first-run wizard both show it.  The
widget only displays and reports a click: the caller applies the preset
(``chosen`` carries its key) and tells the row what is current
(:meth:`PresetCards.set_current`).
"""

from __future__ import annotations

import O4_Qt_Theme as THEME
import O4_Settings_Presets as PRESETS
from O4_Qt_Widgets import never_widen, wrap_and_never_widen
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

__all__ = ["PresetCards"]


def _card() -> QFrame:
    """A card the style draws (its own border and corners: 4 px on
    Windows 11, spec 4.6); a border style sheet made Qt draw it instead."""
    card = QFrame()
    card.setObjectName("presetCard")
    card.setFrameShape(QFrame.StyledPanel)
    card.setFrameShadow(QFrame.Plain)
    return card


class PresetCards(QWidget):
    """A titled row of preset cards; ``chosen(key)`` fires on Use."""

    chosen = Signal(str)

    #: The width the row's preferred HEIGHT is measured at.  Every card
    #: label wraps with Ignored horizontal policy, so the plain hint
    #: wraps them at the row's narrowest width — three columns a few
    #: words wide, ~670 px tall with a 1.5x (Windows) font — and that
    #: height alone took the Settings window's default size past a
    #: 720 px screen.  The row is never laid out that narrow.
    PREFERRED_WIDTH = 600

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        title = THEME.heading(QLabel(PRESETS.SECTION_TITLE))
        head.addWidget(title)
        head.addStretch(1)
        self.status_label = QLabel("")
        THEME.tint(self.status_label, "secondary")
        head.addWidget(self.status_label)
        root.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(THEME.space("related"))
        self.cards = {}    # preset key -> QFrame
        self.buttons = {}  # preset key -> QPushButton
        self.titles = {}   # preset key -> QLabel
        for entry in PRESETS.PRESETS:
            card = _card()
            lay = QVBoxLayout(card)
            lay.setContentsMargins(THEME.space("label"), THEME.space("related"),
                                   THEME.space("label"), THEME.space("related"))
            title_label = wrap_and_never_widen(
                THEME.heading(QLabel(entry.title)))
            lay.addWidget(title_label)
            summary = wrap_and_never_widen(QLabel(entry.summary))
            lay.addWidget(summary)
            cost = wrap_and_never_widen(QLabel(entry.cost))
            THEME.caption(cost)
            lay.addWidget(cost)
            lay.addStretch(1)
            button = QPushButton("Use")
            never_widen(button)
            button.setToolTip("Use the %s settings" % entry.title)
            button.clicked.connect(
                lambda _checked=False, key=entry.key: self.chosen.emit(key))
            lay.addWidget(button)
            row.addWidget(card, 1)
            self.cards[entry.key] = card
            self.buttons[entry.key] = button
            self.titles[entry.key] = title_label
        root.addLayout(row)
        self.note_label = wrap_and_never_widen(QLabel(PRESETS.SECTION_NOTE))
        THEME.caption(self.note_label)
        root.addWidget(self.note_label)
        self.current_key = None

    def sizeHint(self):
        hint = super().sizeHint()
        if self.hasHeightForWidth():
            hint.setHeight(self.heightForWidth(
                max(hint.width(), self.PREFERRED_WIDTH)))
        return hint

    def set_note(self, text: str) -> None:
        """The line under the cards: what a Use applies to (the defaults
        for new tiles, or the selected tiles, #1549)."""
        self.note_label.setText(text)

    def set_current(self, current: dict) -> None:
        """Mark the preset ``current`` matches (its title in the accent,
        the Mac's accent ring; its Use off); "Custom" when none."""
        entry = PRESETS.matching_preset(current)
        self.current_key = entry.key if entry else None
        self.status_label.setText(PRESETS.status_text(current))
        for key in self.cards:
            THEME.tint(self.titles[key],
                       "accent" if key == self.current_key else None)
            self.buttons[key].setEnabled(key != self.current_key)
