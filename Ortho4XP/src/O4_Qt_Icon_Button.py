"""Vector glyph icons and the one icon-button look of the Qt window
(owner 2026-12-08, Qt hotfix 1.0.618 round 3).

- :func:`vector_icon` — a ``QIcon`` whose glyph is PAINTED at the size
  and device pixel ratio each use asks for (1x, 1.25x, 2x …), never a
  bitmap scaled up: the toolbar's first glyphs were "enlarged low res
  versions … overly thick and blurry".  The ink is the palette's button
  text, read when painted, so light and dark both follow the platform.
- :class:`IconButton` — an icon-only push button: the platform's own
  push button (no style sheet), square, as tall as the platform's text
  push buttons, with an accessible name and a tooltip.  Rows of them
  (the Modified airports row, the tile pane's star and reveal) are rows
  of small equal square buttons in the same style as every text button.
"""
from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
)

__all__ = ["FlatButton", "IconButton", "ICON_PT", "ink", "stroke_pen", "vector_icon"]

#: An icon button's glyph size, in points (the platform's small icon).
ICON_PT = 16


def ink(mode=QIcon.Normal):
    """The glyphs' colour: the palette's button text, greyed when the
    icon is drawn for a disabled control."""
    group = QPalette.Disabled if mode == QIcon.Disabled else QPalette.Active
    return QApplication.palette().color(group, QPalette.ButtonText)


def stroke_pen(mode, size, weight=1.0) -> QPen:
    """A round-capped pen of the glyph family's thin stroke (about a
    point at 16 pt, as a regular-weight system symbol)."""
    pen = QPen(ink(mode), weight * size / 14.0)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


class _VectorEngine(QIconEngine):
    """Paints ``draw(painter, size, mode)`` into whatever rect and pixel
    ratio the icon is asked for."""

    def __init__(self, draw):
        super().__init__()
        self._draw = draw

    def clone(self):
        return _VectorEngine(self._draw)

    def paint(self, painter, rect, mode, state):
        side = min(rect.width(), rect.height())
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(rect.x() + (rect.width() - side) / 2.0,
                          rect.y() + (rect.height() - side) / 2.0)
        painter.setPen(stroke_pen(mode, side))
        painter.setBrush(Qt.NoBrush)
        self._draw(painter, float(side), mode)
        painter.restore()

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):  # noqa: N802 (Qt API)
        pixmap = QPixmap(max(1, round(size.width() * scale)),
                         max(1, round(size.height() * scale)))
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, QRect(0, 0, size.width(), size.height()),
                   mode, state)
        painter.end()
        return pixmap


def vector_icon(draw) -> QIcon:
    """An icon painted by ``draw(painter, size, mode)`` in a ``size``-point
    square, the painter's pen already the family's thin ink stroke."""
    return QIcon(_VectorEngine(draw))


class IconButton(QPushButton):
    """An icon-only push button in the platform's push-button style:
    square, as tall as a text push button beside it (module doc)."""

    def __init__(self, icon, name, tooltip="", parent=None):
        super().__init__(parent)
        self.setIcon(icon)
        self.setIconSize(QSize(ICON_PT, ICON_PT))
        self.setAccessibleName(name)
        self.setToolTip(tooltip or name)
        self.setAutoDefault(False)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):                          # noqa: N802 (Qt API)
        """A text push button's height; a width that makes the DRAWN
        bezel square: a Mac push button's widget rect carries a focus
        ring inset above its bezel and as much below it (plus its
        shadow), which the bezel does not fill."""
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.icon, option.text = QIcon(), "X"
        text = self.fontMetrics().size(Qt.TextShowMnemonic, "X")
        style = self.style()
        height = style.sizeFromContents(
            QStyle.CT_PushButton, option, text, self).height()
        option.rect = QRect(0, 0, height, height)
        drawn = style.subElementRect(QStyle.SE_PushButtonLayoutItem, option, self)
        bezel = height - 2 * drawn.y() if drawn.isValid() else height
        return QSize(max(bezel, drawn.height()), height)

    def minimumSizeHint(self):                   # noqa: N802 (Qt API)
        return self.sizeHint()


class FlatButton(QPushButton):
    """The platform's borderless button (a flat push button): disclosure
    toggles, the "i" beside a switch, a row's stop sign — the Mac app's
    ``.borderless`` buttons.  Never an auto-raised tool button outside a
    toolbar: the Mac style draws those as square bevels with a stroke
    (owner 2026-12-08: "Why are there different button styles …")."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setFlat(True)
        self.setAutoDefault(False)
        # Its own width at the start of its line, as a borderless
        # control sits; never stretched with its words centred.
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):                          # noqa: N802 (Qt API)
        """Its content and a little room: a borderless button has no
        bezel, so never the push button's minimum width ("ⓘ" beside a
        switch took the switch's words' room)."""
        hint = super().sizeHint()
        content = self.fontMetrics().horizontalAdvance(self.text())
        if not self.icon().isNull():
            content += self.iconSize().width() + (4 if self.text() else 0)
        return QSize(min(hint.width(), content + 12), hint.height())

    def minimumSizeHint(self):                   # noqa: N802 (Qt API)
        return self.sizeHint()

    def paint_options(self):
        """The bezel's and the label's style options.  Never drawn
        checked: windows11 fills a checked button with the accent and
        writes on it in the accent's text colour, which a flat button
        left as white words on no fill (the triangle or the icon shows
        the state, as the Mac's borderless toggles do).  The label's
        rect reaches past the button's sides, centred on it, so a style
        that insets its label more than :meth:`sizeHint`'s room never
        clips a letter ("Advancec"): the words fit the button."""
        bevel = QStyleOptionButton()
        self.initStyleOption(bevel)
        bevel.state &= ~QStyle.State_On
        label = QStyleOptionButton(bevel)
        # The words in the window's own text colour, named outright:
        # windows11 writes a label in ITS scheme's colour unless the
        # palette sets ButtonText, and its scheme is a guess where the
        # platform reports none (offscreen: white words on a light
        # window, nothing visible).
        for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
            label.palette.setBrush(group, QPalette.ButtonText,
                                   label.palette.brush(group, QPalette.ButtonText))
        slack = self.width()
        label.rect = self.rect().adjusted(-slack, 0, slack, 0)
        return bevel, label

    def paintEvent(self, event):                 # noqa: N802 (Qt API)
        bevel, label = self.paint_options()
        painter = QStylePainter(self)
        painter.drawControl(QStyle.CE_PushButtonBevel, bevel)
        painter.drawControl(QStyle.CE_PushButtonLabel, label)
        if bevel.state & QStyle.State_HasFocus:
            focus = QStyleOptionButton(bevel)
            focus.rect = self.style().subElementRect(
                QStyle.SE_PushButtonFocusRect, bevel, self)
            painter.drawPrimitive(QStyle.PE_FrameFocusRect, focus)
