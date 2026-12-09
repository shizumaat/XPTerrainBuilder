"""The Qt window's toolbar controls drawn like the Mac app's (#2413).

The Mac toolbar (``MapMainView.swift`` ``toolbarContent``) is the layout;
these are the Qt controls that have to LOOK like it on every platform
style (Fusion on Linux, windows11 on Windows, macOS):

- :func:`glyph_pixmap` — a transparent square at the screen's pixel ratio,
  the canvas of the hand-painted row glyphs in ``O4_Qt_GUI``.
- :class:`GlyphButton` — the one look of every glyph button on the
  toolbar: a bordered button of Build · Fly's frame, its glyph a vector
  icon (``O4_Qt_Icon_Button.vector_icon``) at :data:`GLYPH_PT`, thin
  strokes painted at the screen's pixel ratio (owner 2026-12-08: the
  glyphs looked "enlarged low res … thick and blurry" on bare buttons).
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

from O4_Qt_Icon_Button import ink, vector_icon
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QStyle,
    QStyleOptionFrame,
    QStyleOptionToolButton,
    QStylePainter,
    QToolButton,
)

__all__ = ["BUTTON_QSS", "FilterButton", "SEGMENTED_QSS",
           "decorate_search_field", "GlyphButton", "glyph_pixmap",
           "field_inset", "match_heights",
           "sidebar_icon"]

#: The toolbar glyphs' size, in points (the Mac toolbar's SF Symbols);
#: every glyph button on the toolbar shows its glyph at this size.
GLYPH_PT = 16
#: The search field's narrowest width; its placeholder decides above it
#: (measured from the style, again on every font change: View ▸ Bigger
#: Text and the platform font must never clip it).
SEARCH_MIN_PX = 220

#: The toolbar's bordered button look (Build · Fly's segments and the
#: Filter and side-panel buttons, owner 2026-12-08: "Like the build/fly
#: control … regular size icons on actual buttons").  Palette roles only.
_FRAME_QSS = (
    "QToolButton { border: 1px solid palette(mid); background: palette(button);"
    " color: palette(button-text); padding: 2px %s; }"
    "QToolButton:hover:!checked { background: palette(midlight); }")
#: Build · Fly as one bordered control: the segments share their borders
#: and only the outer corners are round; the chosen one is filled.
SEGMENTED_QSS = (
    _FRAME_QSS % "14px" + "QToolButton { min-width: 36px; }"
    "QToolButton:checked { background: palette(highlight);"
    " color: palette(highlighted-text); border-color: palette(highlight); }"
    "QToolButton#segmentFirst { border-top-left-radius: 6px;"
    " border-bottom-left-radius: 6px; }"
    "QToolButton#segmentLast { border-left: none; border-top-right-radius: 6px;"
    " border-bottom-right-radius: 6px; }")
#: One glyph button of the same frame: every corner round, the menu
#: arrow (Filter) inside its right edge.
BUTTON_QSS = (
    _FRAME_QSS % "8px" + "QToolButton { border-radius: 6px; }"
    "QToolButton:pressed { background: palette(midlight); }"
    "QToolButton[popupMode=\"2\"] { padding-right: 16px; }"
    "QToolButton::menu-indicator { subcontrol-origin: padding;"
    " subcontrol-position: center right; right: 5px;"
    " width: 7px; height: 7px; }")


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


def filter_icon(filtering=False):
    """Three lines narrowing downwards in a circle; a filled disc (the
    lines knocked out) while the filter hides something."""
    def draw(painter, size, mode):
        radius = size / 2.0 - 1.0
        centre = QPointF(size / 2.0, size / 2.0)
        if filtering:
            painter.setBrush(ink(mode))
        painter.drawEllipse(centre, radius, radius)
        if filtering:
            pen = QPen(painter.pen())
            pen.setColor(QApplication.palette().color(QPalette.Button))
            painter.setPen(pen)
        for (row, half) in ((-0.32, 0.52), (0.0, 0.34), (0.32, 0.16)):
            y = centre.y() + row * radius
            painter.drawLine(QPointF(centre.x() - half * radius, y),
                             QPointF(centre.x() + half * radius, y))
    return vector_icon(draw)


def sidebar_icon():
    """A window outline with its right-hand column ruled off (Mac:
    ``sidebar.trailing``)."""
    def draw(painter, size, mode):
        box = QRectF(1.0, size * 0.17, size - 2.0, size * 0.66)
        painter.drawRoundedRect(box, size * 0.14, size * 0.14)
        x = box.right() - box.width() * 0.34
        painter.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
    return vector_icon(draw)


def search_icon():
    """A magnifier: a ring and its handle down to the right."""
    def draw(painter, size, mode):
        radius = size * 0.30
        centre = QPointF(size * 0.42, size * 0.42)
        painter.drawEllipse(centre, radius, radius)
        start = centre + QPointF(radius * 0.72, radius * 0.72)
        painter.drawLine(start, QPointF(size * 0.88, size * 0.88))
    return vector_icon(draw)


class GlyphButton(QToolButton):
    """The toolbar's glyph button: a bordered button of Build · Fly's
    frame (:data:`BUTTON_QSS`), its glyph a vector icon at
    :data:`GLYPH_PT` painted at the screen's pixel ratio; ``name`` is its
    accessible name.  A checkable one (the side-panel switch) is drawn
    like its siblings, never pressed in: the panel itself shows the
    state, as the Mac toolbar's toggle does."""

    def __init__(self, icon, name, parent=None):
        super().__init__(parent)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.setStyleSheet(BUTTON_QSS)
        self.setIconSize(QSize(GLYPH_PT, GLYPH_PT))
        self.setText(name)
        self.setAccessibleName(name)
        self.setIcon(icon)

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
        super().__init__(filter_icon(), "Filter", parent)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolTip(menu.toolTip())

    def filtering(self) -> bool:
        return self._filtering

    def set_filtering(self, filtering):
        self._filtering = bool(filtering)
        self.setIcon(filter_icon(self._filtering))


def _base_style_name(widget) -> str:
    style = widget.style()
    base = getattr(style, "baseStyle", None)
    return ((base() if base is not None else style).name() or "").lower()


def field_alphas(height=26, rows=4) -> list:
    """The alpha of a text field's panel at its middle column, row by
    row from the top: as the style draws it (``PE_PanelLineEdit``)."""
    edit = QLineEdit()
    edit.resize(80, height)
    option = QStyleOptionFrame()
    option.initFrom(edit)
    option.rect = edit.rect()
    option.lineWidth = edit.style().pixelMetric(
        QStyle.PM_DefaultFrameWidth, option, edit)
    image = QImage(80, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    edit.style().drawPrimitive(QStyle.PE_PanelLineEdit, option, painter, edit)
    painter.end()
    return [image.pixelColor(40, row).alpha() for row in range(rows)]


def field_inset(height=26) -> int:
    """The rows a text field's frame is drawn inside its rect, top and
    bottom alike (windows11: one; Fusion: none).  The Mac style draws
    its fields to their edges on screen (a drawn one misreports), so
    none there."""
    if _base_style_name(QLineEdit()) == "macos":
        return 0
    for row, alpha in enumerate(field_alphas(height, height // 2)):
        if alpha > 40:
            return row
    return 0


def match_heights(*widgets) -> None:
    """One DRAWN height for the toolbar's controls (owner 2026-12-08):
    Build · Fly and the glyph buttons draw their frame to their edges,
    a text field and a pop-up inside :func:`field_inset`; those two are
    made that much taller, so every frame is drawn the tallest size
    hint's height in every style."""
    height = max(w.sizeHint().height() for w in widgets)
    inset = field_inset(height)
    for widget in widgets:
        fields = (QLineEdit, QComboBox)
        widget.setFixedHeight(
            height + (2 * inset if isinstance(widget, fields) else 0))


def decorate_search_field(edit: QLineEdit):
    """The magnifier leading the field and a clear button trailing it; a
    fixed width that shows the whole placeholder in the field's font
    (Mac: 220 pt, which its smaller system font fills the same), kept on
    every font or style change."""
    edit.addAction(search_icon(), QLineEdit.LeadingPosition)
    edit.setClearButtonEnabled(True)
    edit.installEventFilter(_SearchFit(edit))
    _fit_search_field(edit)
    return edit


def _search_field_width(edit: QLineEdit) -> int:
    """The width that shows ``edit``'s whole placeholder between its
    magnifier and clear button: the style's line-edit frame around the
    text, plus both side buttons (Qt's side widget: icon + 6 px, and a
    quarter icon of margin) and the cursor margins."""
    style = edit.style()
    icon = style.pixelMetric(QStyle.PM_SmallIconSize, None, edit)
    side = icon + 6 + icon // 4
    metrics = edit.fontMetrics()
    text = metrics.horizontalAdvance(edit.placeholderText())
    margins = edit.textMargins()
    option = QStyleOptionFrame()
    edit.initStyleOption(option)
    framed = style.sizeFromContents(
        QStyle.CT_LineEdit, option,
        QSize(text + 4 + margins.left() + margins.right(), metrics.height()),
        edit).width()
    return max(SEARCH_MIN_PX, framed + 2 * side)


def _fit_search_field(edit: QLineEdit) -> None:
    """Give ``edit`` :func:`_search_field_width`."""
    width = _search_field_width(edit)
    if edit.width() != width or edit.minimumWidth() != width:
        edit.setFixedWidth(width)


class _SearchFit(QObject):
    def eventFilter(self, watched, event):       # noqa: N802 (Qt API)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange,
                            QEvent.Show):
            _fit_search_field(watched)
        return False
