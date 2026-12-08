"""The Qt window's toolbar controls drawn like the Mac app's (#2413).

The Mac toolbar (``MapMainView.swift`` ``toolbarContent``) is the layout;
these are the Qt controls that have to LOOK like it on every platform
style (Fusion on Linux, windows11 on Windows, macOS):

- :func:`glyph_pixmap` — a transparent square at the screen's pixel ratio,
  the canvas of every hand-painted glyph here and in ``O4_Qt_GUI``.
- :class:`GlyphButton` — the one look of every glyph button on
  the toolbar: the platform's own auto-raised tool button, the glyph at
  :data:`GLYPH_PT` (owner 2026-12-08T17:52Z: the filter glyph came out
  enlarged and the side-panel switch in another style).
- :class:`FilterButton` — the map's Filter menu behind the standard filter
  glyph (Mac: ``MapFilterMenu``'s ``line.3.horizontal.decrease.circle``,
  filled while an item is off), a menu button with the platform's
  drop-down arrow, never a bare "Filter" word.
- :func:`sidebar_icon` — the side-panel switch's glyph (Mac:
  ``sidebar.trailing``).
- :func:`decorate_search_field` — a magnifier and a clear button in the
  search field (Mac: ``NSSearchField``).
- :data:`SEGMENTED_QSS` — the bordered segmented look of the Build · Fly
  switch (Mac: ``Picker(...).pickerStyle(.segmented)``).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolButton,
)

__all__ = ["FilterButton", "SEGMENTED_QSS", "decorate_search_field",
           "GlyphButton", "glyph_pixmap", "sidebar_icon"]

#: The toolbar glyphs' size, in points (the Mac toolbar's SF Symbols);
#: every glyph button on the toolbar shows its glyph at this size.
GLYPH_PT = 16
#: Pixel ratios each glyph is painted at: the platform picks the one
#: for its screen instead of scaling one bitmap (which drew it blurred
#: and enlarged on a Retina Mac).
_GLYPH_RATIOS = (1.0, 2.0, 3.0)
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

def glyph_pixmap(size, ratio=None):
    """A transparent square pixmap at ``ratio`` (default: the screen's
    device pixel ratio).

    The painter that follows still works in logical points; only the
    backing store is denser, which is what keeps a hand-painted glyph
    crisp on a HiDPI display instead of being upscaled from 16 pixels.
    """
    if ratio is None:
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


def _pen(width=1.5):
    pen = QPen(_ink(), width)
    pen.setCapStyle(Qt.RoundCap)
    return pen


def _painter(pixmap, width=1.5):
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(_pen(width))
    return painter


def _glyph_icon(draw, size):
    """An icon holding ``draw(painter, size)`` at every ratio of
    :data:`_GLYPH_RATIOS`, so no platform scales one bitmap."""
    icon = QIcon()
    for ratio in _GLYPH_RATIOS:
        pixmap = glyph_pixmap(size, ratio)
        painter = _painter(pixmap)
        draw(painter, size)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def filter_icon(filtering=False, size=GLYPH_PT):
    """Three lines narrowing downwards in a circle; a filled disc (the
    lines knocked out) while the filter hides something."""
    def draw(painter, size):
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
    return _glyph_icon(draw, size)


def sidebar_icon(size=GLYPH_PT):
    """A window outline with its right-hand column ruled off (Mac:
    ``sidebar.trailing``)."""
    def draw(painter, size):
        inset = 1.5
        box = QRectF(inset, size * 0.17, size - 2 * inset, size * 0.66)
        painter.drawRoundedRect(box, 2.5, 2.5)
        x = box.right() - box.width() * 0.34
        painter.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
    return _glyph_icon(draw, size)


def _knockout_pen():
    pen = QPen(QApplication.palette().color(QPalette.Button), 1.6)
    pen.setCapStyle(Qt.RoundCap)
    return pen


def search_icon(size=14):
    """A magnifier: a ring and its handle down to the right."""
    def draw(painter, size):
        painter.setPen(_pen(1.6))
        radius = size * 0.30
        centre = QPointF(size * 0.42, size * 0.42)
        painter.drawEllipse(centre, radius, radius)
        start = centre + QPointF(radius * 0.72, radius * 0.72)
        painter.drawLine(start, QPointF(size * 0.88, size * 0.88))
    return _glyph_icon(draw, size)


class GlyphButton(QToolButton):
    """The toolbar's glyph-button look: the platform's own auto-raised
    tool button (no style sheet), the glyph ``paint()`` returns at
    :data:`GLYPH_PT`, repainted when the palette turns light or dark;
    ``name`` is its accessible name.  A checkable one (the side-panel
    switch) is drawn like its siblings, never pressed in: the panel
    itself shows the state, as the Mac toolbar's toggle does."""

    def __init__(self, paint, name, parent=None):
        super().__init__(parent)
        self._paint = paint
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.setAutoRaise(True)
        self.setIconSize(QSize(GLYPH_PT, GLYPH_PT))
        self.setText(name)
        self.setAccessibleName(name)
        self.setIcon(paint())

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.PaletteChange:
            self.setIcon(self._paint())

    def paintEvent(self, event):                 # noqa: N802 (Qt API)
        if not self.isChecked():
            super().paintEvent(event)
            return
        painter = QStylePainter(self)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.state &= ~QStyle.State_On
        painter.drawComplexControl(QStyle.CC_ToolButton, option)


class FilterButton(GlyphButton):
    """The Filter menu's toolbar button: the filter glyph and the
    platform's drop-down arrow, its menu on a click, the glyph filled
    while :meth:`set_filtering` is on."""

    def __init__(self, menu, parent=None):
        self._filtering = False
        super().__init__(lambda: filter_icon(self._filtering), "Filter",
                         parent)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolTip(menu.toolTip())

    def filtering(self) -> bool:
        return self._filtering

    def set_filtering(self, filtering):
        self._filtering = bool(filtering)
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
