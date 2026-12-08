"""The Favorite star on the Qt Build map (#2033; #1992, RULINGS 2026-11-10c
(1)): a five-pointed star in the TOP-RIGHT corner of every built tile's
square -- filled yellow on a favorite (``TileInfo.pinned``), outlined on
the others -- that a click toggles, as ``MapCanvasView.swift`` draws it
(``FavoriteStar``).

Sized in SCREEN points (11-20, a sixth of the square) and converted back
into scene units, like the mixed-imagery badge, so it stays legible at
every zoom.  Drawn, and clickable, only once the square is big enough to
carry it (:data:`MIN_SQUARE_PX`).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

__all__ = ["STAR_COLOR", "MIN_SQUARE_PX", "hit", "draw_star"]

STAR_COLOR = "#FFD60A"
#: Below this square size on screen the star is not drawn.
MIN_SQUARE_PX = 14.0


def _star_points(cx: float, cy: float, radius: float):
    """The ten corners of a five-pointed star centred on ``(cx, cy)``, the
    first point straight up (y grows downward)."""
    inner = radius * 0.45
    return [(cx + (radius if k % 2 == 0 else inner) * math.sin(k * math.pi / 5),
             cy - (radius if k % 2 == 0 else inner) * math.cos(k * math.pi / 5))
            for k in range(10)]


def _star_box(r, px: float, scale: float):
    """``(cx, cy, size)`` of the star in tile rect ``r`` (scene units), or
    None when the square (``px`` wide on screen; ``scale`` screen points
    per scene unit) is too small to carry it."""
    if px <= MIN_SQUARE_PX:
        return None
    size = min(max(px * 0.16, 11.0), 20.0) / max(scale, 1e-12)
    return r.right() - size * 0.7, r.top() + size * 0.7, size


def hit(r, px: float, scale: float, point) -> bool:
    """Does scene ``point`` fall on the star of tile rect ``r``?"""
    box = _star_box(r, px, scale)
    if box is None:
        return False
    cx, cy, size = box
    return abs(point.x() - cx) <= size * 0.7 and abs(point.y() - cy) <= size * 0.7


def draw_star(painter, r, px: float, scale: float, pinned: bool = True) -> None:
    """The star of tile rect ``r``: filled for a favorite, outlined
    otherwise -- one blit of a star rendered once per size and quarter-
    pixel offset (#2413: stroking a path through the scene's ZL19
    transform for each tile cost a fifth of a far-zoom frame)."""
    box = _star_box(r, px, scale)
    if box is None:
        return
    cx, cy, size = box
    unit = 1.0 / max(scale, 1e-12)
    side = round(size * scale) + 2 * _HALO_PX + 1
    # The star's corner in screen pixels (the view scrolls by whole
    # pixels): a whole-pixel corner for the blit and the quarter-pixel
    # remainder rendered into the sprite, so it lands 1:1, unresampled.
    (x, fx) = _split(cx * scale - side / 2)
    (y, fy) = _split(cy * scale - side / 2)
    device = painter.device()
    ratio = float(device.devicePixelRatioF()) if device is not None else 1.0
    smooth = bool(painter.renderHints() & QPainter.Antialiasing)
    sprite = _sprite(side, size * scale, fx, fy, pinned, ratio, smooth)
    painter.drawPixmap(QRectF(x * unit, y * unit, side * unit, side * unit),
                       sprite, QRectF(sprite.rect()))


#: Room around the star for its halo and outline (screen px).
_HALO_PX = 2
_SPRITES: dict = {}


def _split(value: float):
    """``(whole, quarter)``: ``value`` as a whole pixel plus its
    remainder rounded to a quarter pixel."""
    whole = math.floor(value)
    quarter = round((value - whole) * 4) / 4
    return (whole + 1, 0.0) if quarter >= 1.0 else (whole, quarter)


def _sprite(side: int, size_px: float, fx: float, fy: float, pinned: bool,
            ratio: float, smooth: bool) -> QPixmap:
    """The star, ``size_px`` across, centred ``(fx, fy)`` past the middle
    of a transparent ``side`` square, at pixel ratio ``ratio``,
    antialiased when the map's painter is (``smooth``)."""
    key = (side, round(size_px, 2), fx, fy, pinned, ratio, smooth)
    sprite = _SPRITES.get(key)
    if sprite is not None:
        return sprite
    sprite = QPixmap(math.ceil(side * ratio), math.ceil(side * ratio))
    sprite.setDevicePixelRatio(ratio)
    sprite.fill(Qt.transparent)
    painter = QPainter(sprite)
    painter.setRenderHint(QPainter.Antialiasing, smooth)
    _paint_star(painter, side / 2 + fx, side / 2 + fy, size_px, pinned)
    painter.end()
    if len(_SPRITES) > 256:
        _SPRITES.clear()
    _SPRITES[key] = sprite
    return sprite


def _paint_star(painter, cx: float, cy: float, size: float,
                pinned: bool) -> None:
    """The star itself, ``size`` across, in the painter's own units."""
    corners = _star_points(cx, cy, size * 0.5)
    path = QPainterPath()
    path.moveTo(QPointF(*corners[0]))
    for point in corners[1:]:
        path.lineTo(QPointF(*point))
    path.closeSubpath()
    if pinned:
        outline = QPen(QColor(15, 23, 32, 200))
        outline.setWidth(1)
        painter.setBrush(QColor(STAR_COLOR))
    else:
        # A dark halo under the yellow line, so it reads on any imagery.
        halo = QPen(QColor(15, 23, 32, 160))
        halo.setCosmetic(True)
        halo.setWidthF(3.0)
        painter.setPen(halo)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        outline = QPen(QColor(STAR_COLOR))
        outline.setWidthF(1.4)
    outline.setCosmetic(True)
    painter.setPen(outline)
    painter.drawPath(path)
