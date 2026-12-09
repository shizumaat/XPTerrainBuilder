"""Settings' two detail controls (issue #1985), Qt side.

* :class:`AirportDetailRow` — General's **Detail** choice under the preset
  cards: None / ICAO airports / All airports / Only these
  (``O4_Airport_Detail``), with Custom shown while no choice's keys all
  hold.  Only these (#2397) needs selected tiles and shows the airports
  button beside the combo: the tiles' airports, largest first, each
  checkable (``o4_engine.detail_airports``).  The Mac app's
  ``AirportDetailPicker`` (``SettingsDetailPickers.swift``).
* :class:`ImageryZoomRow` — Imagery's build zoom (moved from General):
  the :class:`O4_Qt_Detail_Combo.DetailCombo` with its label.  The Mac
  app's ``ImageryZoomPicker``.

Both are presentation only; the Settings window applies a choice.
"""

import O4_Airport_Detail as AIRPORT_DETAIL
import O4_Glossary as GLOSSARY
import O4_Qt_Theme as THEME
from o4_engine import detail_airports as DETAIL_AIRPORTS
from O4_Qt_Detail_Combo import DetailCombo
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

__all__ = ["AirportDetailRow", "ImageryZoomRow", "CUSTOM_KEY"]

#: The combo's data for the Custom entry (no choice holds).
CUSTOM_KEY = "custom"


#: The airports button's text with nothing checked yet.
AIRPORTS_TITLE = "Airports…"


class AirportDetailRow(QWidget):
    """Label, combo, the Only-these airports button and one-line summary;
    emits :attr:`chosen` (a choice key) when the user picks a choice and
    :attr:`airports_changed` (the new ``detail_airports`` value) when the
    user checks or unchecks an airport."""

    chosen = Signal(str)
    airports_changed = Signal(str)

    def __init__(self, parent=None, tiles=()):
        super().__init__(parent)
        self._tiles = [list(tile) for tile in tiles or ()]
        self._listed = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel(AIRPORT_DETAIL.TITLE))      # the Mac's: no colon
        self.combo = QComboBox()
        for key, title in AIRPORT_DETAIL.CHOICES:
            self.combo.addItem(title, key)
        # Only these names the selected tiles' airports: none selected,
        # nothing to name.
        only = self.combo.findData(AIRPORT_DETAIL.ONLY)
        self.combo.model().item(only).setEnabled(bool(self._tiles))
        self.combo.setToolTip(AIRPORT_DETAIL.SUMMARY)
        self.combo.activated.connect(self._activated)
        row.addWidget(self.combo)
        self.airports_button = QToolButton()
        self.airports_button.setPopupMode(QToolButton.InstantPopup)
        self.airports_button.setMenu(QMenu(self.airports_button))
        self.airports_button.setVisible(False)
        row.addWidget(self.airports_button)
        row.addStretch(1)
        layout.addLayout(row)
        summary = QLabel(AIRPORT_DETAIL.SUMMARY)
        summary.setWordWrap(True)
        THEME.caption(summary)
        layout.addWidget(summary)

    def current_key(self):
        return self.combo.currentData()

    def preselect(self):
        """The airports Only these starts with: each selected tile's
        largest (``o4_engine.detail_airports``)."""
        return DETAIL_AIRPORTS.detail_airports(self._tiles)["preselect"]

    def set_current(self, key, listed=""):
        """Show ``key``, or Custom for ``None``; ``listed`` is the
        ``detail_airports`` value the airports button checks."""
        self._listed = str(listed or "")
        self.airports_button.setVisible(key == AIRPORT_DETAIL.ONLY)
        if key == AIRPORT_DETAIL.ONLY:
            self._fill_airports()
        self.combo.blockSignals(True)
        custom = self.combo.findData(CUSTOM_KEY)
        if key is None:
            if custom < 0:
                self.combo.addItem(AIRPORT_DETAIL.CUSTOM_TITLE, CUSTOM_KEY)
                custom = self.combo.count() - 1
            self.combo.setCurrentIndex(custom)
        else:
            if custom >= 0:
                self.combo.removeItem(custom)
            self.combo.setCurrentIndex(self.combo.findData(key))
        self.combo.blockSignals(False)

    def _activated(self, index):
        key = self.combo.itemData(index)
        if key and key != CUSTOM_KEY:
            self.chosen.emit(key)

    def _fill_airports(self):
        reply = DETAIL_AIRPORTS.detail_airports(self._tiles, self._listed)
        checked = [row["code"] for row in reply["airports"] if row["checked"]]
        self.airports_button.setText(", ".join(checked) or AIRPORTS_TITLE)
        menu = self.airports_button.menu()
        menu.clear()
        for row in reply["airports"]:
            title = row["code"] + (" — %s" % row["name"] if row["name"] else "")
            if row["size"]:
                title += " (%s)" % row["size"]
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(row["checked"])
            # The last one checked stays: none would be no airport at all
            # (the Detail choice None says that).
            action.setEnabled(not (row["checked"] and len(checked) == 1))
            action.toggled.connect(
                lambda on, code=row["code"]: self._toggle(checked, code, on))

    def _toggle(self, checked, code, on):
        """The new value is the row's at once; the menu is rebuilt after
        the action that chose it has returned (it is one of the menu's
        own)."""
        value = DETAIL_AIRPORTS.detail_value(
            [c for c in checked if c != code] + ([code] if on else []))
        self._listed = value
        self.airports_changed.emit(value)
        QTimer.singleShot(0, self._fill_airports)


class ImageryZoomRow(QWidget):
    """Imagery's build-zoom row: its label and :attr:`combo`."""

    #: Words a settings search finds the row by.
    SEARCH_WORDS = "imagery detail zoom level zl build"

    def __init__(self, help_text, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(*THEME.margins(0, "tight", 0, "tight"))
        row.addWidget(QLabel(GLOSSARY.TERMS["imagery_detail"]))
        self.combo = DetailCombo(range(12, 22))
        self.combo.setToolTip(help_text)
        row.addWidget(self.combo)
        row.addStretch(1)

    def matches(self, query):
        return query in self.SEARCH_WORDS
