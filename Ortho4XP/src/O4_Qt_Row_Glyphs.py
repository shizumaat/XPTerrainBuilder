"""The side column's icon-button glyphs, drawn here as our own vector
equivalents of the Mac app's SF Symbols (the symbols themselves are
licensed for Apple platforms only, so none of their artwork is used).

Each is a ``QIcon`` from :func:`O4_Qt_Icon_Button.vector_icon`, painted
at the size and pixel ratio of each use in the palette's button text:

==========================  =====================================
Qt                          Mac (``PackRowButtons`` and the pane)
==========================  =====================================
:func:`leaf_icon`           ``leaf`` (undo the pack's 3D trees)
:func:`gauge_icon`          ``gauge.with.dots.needle.67percent`` /
                            ``…33percent`` (Optimise / its Undo)
:func:`sliders_icon`        ``slider.horizontal.3`` (Adjust…)
:func:`revert_icon`         ``arrow.uturn.backward.circle`` (Revert)
:func:`star_icon`           ``star`` / ``star.fill`` (Favorite)
:func:`reveal_icon`         ``arrow.up.forward.app`` (reveal path)
:func:`warning_icon`        ``exclamationmark.triangle``
:func:`info_icon`           ``info.circle`` / ``info.circle.fill``
==========================  =====================================
"""
from __future__ import annotations

import math

from O4_Qt_Icon_Button import ink, stroke_pen, vector_icon

# The Mac app's favorite yellow (``FavoriteStar.color``).
from O4_Qt_Map_Favorite import STAR_COLOR
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainterPath, QPalette, QPolygonF
from PySide6.QtWidgets import QApplication

__all__ = ["gauge_icon", "info_icon", "leaf_icon", "reveal_icon", "revert_icon",
           "sliders_icon", "star_icon", "warning_icon"]


def _circle(painter, s, inset=1.2):
    painter.drawEllipse(QRectF(inset, inset, s - 2 * inset, s - 2 * inset))


def leaf_icon():
    """A leaf pointing up-right, its midrib down to the stalk."""
    def draw(painter, s, mode):
        path = QPainterPath(QPointF(s * 0.18, s * 0.82))
        path.cubicTo(QPointF(s * 0.10, s * 0.35), QPointF(s * 0.45, s * 0.12),
                     QPointF(s * 0.86, s * 0.14))
        path.cubicTo(QPointF(s * 0.88, s * 0.55), QPointF(s * 0.65, s * 0.90),
                     QPointF(s * 0.18, s * 0.82))
        painter.drawPath(path)
        painter.drawLine(QPointF(s * 0.12, s * 0.90), QPointF(s * 0.62, s * 0.40))
    return vector_icon(draw)


def gauge_icon(level: float):
    """A dial: an arc of dots and a needle at ``level`` (0 left … 1
    right); Optimise shows it high, its Undo low."""
    def draw(painter, s, mode):
        centre = QPointF(s / 2.0, s * 0.70)
        radius = s * 0.46
        painter.drawArc(QRectF(centre.x() - radius, centre.y() - radius,
                               2 * radius, 2 * radius), 0, 180 * 16)
        painter.drawLine(QPointF(centre.x() - radius, centre.y()),
                         QPointF(centre.x() + radius, centre.y()))
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(ink(mode))
        for step in range(5):
            angle = math.pi * (1 - step / 4.0)
            dot = QPointF(centre.x() + 0.72 * radius * math.cos(angle),
                          centre.y() - 0.72 * radius * math.sin(angle))
            painter.drawEllipse(dot, s * 0.035, s * 0.035)
        painter.drawEllipse(centre, s * 0.07, s * 0.07)
        painter.restore()
        angle = math.pi * (1 - level)
        painter.drawLine(centre, QPointF(
            centre.x() + 0.62 * radius * math.cos(angle),
            centre.y() - 0.62 * radius * math.sin(angle)))
    return vector_icon(draw)


def sliders_icon():
    """Three horizontal tracks, each with its knob at another place."""
    def draw(painter, s, mode):
        for (row, knob) in ((0.25, 0.68), (0.50, 0.32), (0.75, 0.55)):
            y = s * row
            painter.drawLine(QPointF(s * 0.10, y), QPointF(s * 0.90, y))
            painter.save()
            painter.setBrush(ink(mode))
            painter.drawEllipse(QPointF(s * knob, y), s * 0.09, s * 0.09)
            painter.restore()
    return vector_icon(draw)


def revert_icon():
    """A circle holding a U-turn arrow back to the left."""
    def draw(painter, s, mode):
        _circle(painter, s)
        path = QPainterPath(QPointF(s * 0.34, s * 0.40))
        path.lineTo(QPointF(s * 0.58, s * 0.40))
        path.arcTo(QRectF(s * 0.46, s * 0.40, s * 0.24, s * 0.24), 90, -180)
        path.lineTo(QPointF(s * 0.40, s * 0.64))
        painter.drawPath(path)
        tip = QPointF(s * 0.30, s * 0.40)
        painter.drawLine(tip, QPointF(s * 0.40, s * 0.31))
        painter.drawLine(tip, QPointF(s * 0.40, s * 0.49))
    return vector_icon(draw)


def _star_polygon(s):
    centre, outer, inner = QPointF(s / 2.0, s * 0.53), s * 0.46, s * 0.19
    points = []
    for index in range(10):
        radius = outer if index % 2 == 0 else inner
        angle = -math.pi / 2 + index * math.pi / 5
        points.append(QPointF(centre.x() + radius * math.cos(angle),
                              centre.y() + radius * math.sin(angle)))
    return QPolygonF(points)


def star_icon(filled: bool):
    """A five-pointed star: outlined, or filled in the favorite yellow."""
    def draw(painter, s, mode):
        if filled:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(STAR_COLOR) if mode != QIcon.Disabled
                             else ink(mode))
        painter.drawPolygon(_star_polygon(s))
    return vector_icon(draw)


def reveal_icon():
    """A rounded square open at its top right, an arrow leaving it."""
    def draw(painter, s, mode):
        path = QPainterPath(QPointF(s * 0.50, s * 0.14))
        path.lineTo(QPointF(s * 0.28, s * 0.14))
        path.arcTo(QRectF(s * 0.12, s * 0.14, s * 0.24, s * 0.24), 90, 90)
        path.lineTo(QPointF(s * 0.12, s * 0.72))
        path.arcTo(QRectF(s * 0.12, s * 0.64, s * 0.24, s * 0.24), 180, 90)
        path.lineTo(QPointF(s * 0.72, s * 0.88))
        path.arcTo(QRectF(s * 0.64, s * 0.64, s * 0.24, s * 0.24), 270, 90)
        path.lineTo(QPointF(s * 0.88, s * 0.50))
        painter.drawPath(path)
        head = QPointF(s * 0.86, s * 0.14)
        painter.drawLine(QPointF(s * 0.44, s * 0.56), head)
        painter.drawLine(head, QPointF(s * 0.60, s * 0.14))
        painter.drawLine(head, QPointF(s * 0.86, s * 0.40))
    return vector_icon(draw)


def warning_icon():
    """A rounded triangle with an exclamation mark."""
    def draw(painter, s, mode):
        painter.drawPolygon(QPolygonF([QPointF(s * 0.50, s * 0.10),
                                       QPointF(s * 0.92, s * 0.86),
                                       QPointF(s * 0.08, s * 0.86)]))
        painter.drawLine(QPointF(s * 0.50, s * 0.38), QPointF(s * 0.50, s * 0.60))
        painter.drawPoint(QPointF(s * 0.50, s * 0.73))
    return vector_icon(draw)


def info_icon(filled: bool):
    """A circle with an "i": outlined, or filled with the "i" cut out
    (the Build box's "What does this do?" while its words show)."""
    def draw(painter, s, mode):
        if filled:
            painter.setBrush(ink(mode))
        _circle(painter, s)
        pen = stroke_pen(mode, s, 1.5)
        if filled:
            pen.setColor(QApplication.palette().color(QPalette.Base))
        painter.setPen(pen)
        painter.drawLine(QPointF(s * 0.50, s * 0.46), QPointF(s * 0.50, s * 0.72))
        painter.drawPoint(QPointF(s * 0.50, s * 0.30))
    return vector_icon(draw)
