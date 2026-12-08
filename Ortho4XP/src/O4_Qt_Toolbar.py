"""The Qt window's toolbar controls drawn like the Mac app's (#2413).

The Mac toolbar (``MapMainView.swift`` ``toolbarContent``) is the layout;
these are the Qt controls that have to LOOK like it on every platform
style (Fusion on Linux, windows11 on Windows, macOS):

- :func:`glyph_pixmap` — a transparent square at the screen's pixel ratio,
  the canvas of every hand-painted glyph here and in ``O4_Qt_GUI``.
- :class:`FilterButton` — the map's Filter menu behind the standard filter
  glyph (Mac: ``MapFilterMenu``'s ``line.3.horizontal.decrease.circle``,
  filled while an item is off), never a bare "Filter" word.
- :func:`decorate_search_field` — a magnifier and a clear button in the
  search field (Mac: ``NSSearchField``).
- :func:`settings_button` — the gear that opens Settings (Qt only: Windows
  and Linux have no application menu; owner #2413).
- :data:`SEGMENTED_QSS` — the bordered segmented look of the Build · Fly
  switch (Mac: ``Picker(...).pickerStyle(.segmented)``).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QLineEdit, QToolButton

__all__ = ["FilterButton", "SEGMENTED_QSS", "decorate_search_field",
           "glyph_pixmap", "settings_button"]

#: The toolbar glyphs' size, in points (the Mac toolbar's SF Symbols),
#: and the button around one: fixed, so no platform style makes the
#: toolbar taller than its fields.
GLYPH_PT = 18
GLYPH_BUTTON = QSize(30, 26)
#: The search field's width range (its placeholder decides within it).
SEARCH_MIN_PX = 220
SEARCH_MAX_PX = 380

#: Build · Fly as one bordered control: the segments share their borders
#: and only the outer corners are round; the chosen one is filled.
SEGMENTED_QSS = (
    "QToolButton { border: 1px solid palette(mid); background: palette(button);"
    " color: palette(button-text); padding: 2px 14px; min-width: 36px; }"
    "QToolButton:hover:!checked { background: palette(midlight); }"
    "QToolButton:checked { background: palette(highlight);"
    " color: palette(highlighted-text); border-color: palette(highlight); }"
    "QToolButton#segmentFirst { border-top-left-radius: 6px;"
    " border-bottom-left-radius: 6px; }"
    "QToolButton#segmentLast { border-left: none; border-top-right-radius: 6px;"
    " border-bottom-right-radius: 6px; }")

#: The menu arrow of an InstantPopup button: the glyph says "menu".
_NO_MENU_ARROW = "QToolButton::menu-indicator { image: none; width: 0px; }"


def glyph_pixmap(size):
    """A transparent square pixmap at the screen's device pixel ratio.

    The painter that follows still works in logical points; only the
    backing store is denser, which is what keeps a hand-painted glyph
    crisp on a HiDPI display instead of being upscaled from 16 pixels.
    """
    app = QApplication.instance()
    ratio = float(app.devicePixelRatio()) if app is not None else 1.0
    pixmap = QPixmap(max(1, int(round(size * ratio))),
                     max(1, int(round(size * ratio))))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    return pixmap


def _ink():
    """The glyphs' colour: the platform's button text (light or dark)."""
    return QApplication.palette().color(QPalette.ButtonText)


def _painter(pixmap, width=1.5):
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(_ink(), width)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    return painter


def filter_icon(filtering=False, size=GLYPH_PT):
    """Three lines narrowing downwards in a circle; a filled disc (the
    lines knocked out) while the filter hides something."""
    pixmap = glyph_pixmap(size)
    painter = _painter(pixmap)
    radius = size / 2.0 - 1.0
    centre = QPointF(size / 2.0, size / 2.0)
    if filtering:
        painter.setBrush(_ink())
    painter.drawEllipse(centre, radius, radius)
    if filtering:
        painter.setPen(_knockout_pen())
    for (row, half) in ((-0.30, 0.50), (0.0, 0.33), (0.30, 0.16)):
        y = centre.y() + row * radius
        painter.drawLine(QPointF(centre.x() - half * radius, y),
                         QPointF(centre.x() + half * radius, y))
    painter.end()
    return QIcon(pixmap)


def _knockout_pen():
    pen = QPen(QApplication.palette().color(QPalette.Button), 1.6)
    pen.setCapStyle(Qt.RoundCap)
    return pen


def search_icon(size=14):
    """A magnifier: a ring and its handle down to the right."""
    pixmap = glyph_pixmap(size)
    painter = _painter(pixmap, 1.6)
    radius = size * 0.30
    centre = QPointF(size * 0.42, size * 0.42)
    painter.drawEllipse(centre, radius, radius)
    start = centre + QPointF(radius * 0.72, radius * 0.72)
    painter.drawLine(start, QPointF(size * 0.88, size * 0.88))
    painter.end()
    return QIcon(pixmap)


def settings_icon(size=GLYPH_PT):
    """A gear: eight teeth round a ring with a hole."""
    pixmap = glyph_pixmap(size)
    painter = _painter(pixmap, 1.4)
    c = size / 2.0
    (outer, inner) = (size * 0.46, size * 0.34)
    gear = QPainterPath()
    for index in range(32):
        # Four steps per tooth: up, across, down, along the root.
        angle = math.radians(index * 360.0 / 32 - 5.6)
        radius = outer if index % 4 in (1, 2) else inner
        point = QPointF(c + radius * math.cos(angle), c + radius * math.sin(angle))
        if index:
            gear.lineTo(point)
        else:
            gear.moveTo(point)
    gear.closeSubpath()
    painter.drawPath(gear)
    painter.drawEllipse(QPointF(c, c), size * 0.14, size * 0.14)
    painter.end()
    return QIcon(pixmap)


class FilterButton(QToolButton):
    """The Filter menu's toolbar button: the filter glyph, its menu on a
    click, the glyph filled while :meth:`set_filtering` is on."""

    def __init__(self, menu, parent=None):
        super().__init__(parent)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.setIconSize(QSize(GLYPH_PT, GLYPH_PT))
        self.setFixedSize(GLYPH_BUTTON)
        self.setText("Filter")                 # its accessible name
        self.setAccessibleName("Filter")
        self.setToolTip(menu.toolTip())
        self.setAutoRaise(True)
        self.setStyleSheet(_NO_MENU_ARROW)
        self._filtering = False
        self.setIcon(filter_icon(False))

    def filtering(self) -> bool:
        return self._filtering

    def set_filtering(self, filtering):
        self._filtering = bool(filtering)
        self.setIcon(filter_icon(self._filtering))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.PaletteChange:
            self.setIcon(filter_icon(self._filtering))


def decorate_search_field(edit: QLineEdit):
    """The magnifier leading the field and a clear button trailing it; a
    fixed width that shows the whole placeholder in the platform's font
    (Mac: 220 pt, which its smaller system font fills the same)."""
    edit.addAction(search_icon(), QLineEdit.LeadingPosition)
    edit.setClearButtonEnabled(True)
    text = edit.fontMetrics().horizontalAdvance(edit.placeholderText())
    edit.setFixedWidth(max(SEARCH_MIN_PX, min(SEARCH_MAX_PX, text + 72)))
    return edit


def settings_button(open_settings, parent=None):
    """The gear opening Settings.  ``open_settings`` is called with no
    argument: Qt's ``clicked(bool)`` must never reach a slot whose first
    parameter means something else (``MainWindow.open_settings(tiles)``,
    #2412)."""
    button = QToolButton(parent)
    button.setIcon(settings_icon())
    button.setIconSize(QSize(GLYPH_PT, GLYPH_PT))
    button.setFixedSize(GLYPH_BUTTON)
    button.setText("Settings")
    button.setAccessibleName("Settings")
    button.setToolTip("Settings")
    button.setAutoRaise(True)
    button.clicked.connect(lambda _checked=False: open_settings())
    return button
