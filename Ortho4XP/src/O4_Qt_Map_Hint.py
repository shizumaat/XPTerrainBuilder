"""The first-visit hint over the Qt map (issue #828).

A small rounded bar at the top of the map -- a magnifier, "Search your
airport, or click its square on the map", and an arrow up and to the
right, at the toolbar's search field (it ends the toolbar, as on the
Mac) -- with a close button.  Whether it shows is :mod:`O4_Map_Guidance`'s rule
(shared with the macOS app); the window owns the stored state and calls
:meth:`MapHint.apply` with each event.  Mac twin:
``Sources/XPTerrainBuilder/MapHintOverlay.swift``.
"""

import O4_Map_Guidance as GUIDE
from PySide6.QtCore import QEvent, QPointF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton

__all__ = ["MapHint", "SEARCH_WHERE"]

#: The plate's text color (the hint is drawn over the map, both schemes).
TEXT_COLOR = "#F0F2F5"
#: Where the search field is (the arrow's tooltip; the Mac's words).
SEARCH_WHERE = "The search field is at the top right of the window"


def _magnifier(label: QLabel) -> QPixmap:
    """The Mac's ``magnifyingglass`` at the label's text height."""
    size = label.fontMetrics().height()
    ratio = label.devicePixelRatioF()
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(TEXT_COLOR)
    pen.setWidthF(size / 9.0)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    radius, centre = size * 0.28, QPointF(size * 0.42, size * 0.42)
    painter.drawEllipse(centre, radius, radius)
    painter.drawLine(centre + QPointF(radius * 0.72, radius * 0.72),
                     QPointF(size * 0.86, size * 0.86))
    painter.end()
    return pixmap


class MapHint(QFrame):
    """The hint bar, kept centred at the top of its parent (the map).

    :attr:`dismissed_changed` carries the new dismissed state whenever an
    event changes it, for the window to persist.
    """

    dismissed_changed = Signal(bool)

    def __init__(self, parent, dismissed: bool) -> None:
        super().__init__(parent)
        self.setObjectName("map_hint")
        self.setStyleSheet((
            "#map_hint { background: rgba(28, 30, 36, 225);"
            " border-radius: 14px; }"
            "#map_hint QLabel { color: %s; font-weight: 600; }"
            "#map_hint QToolButton { color: #C8CCD4; border: none; }")
            % TEXT_COLOR)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 6, 8, 6)
        layout.setSpacing(8)
        self.magnifier = QLabel()
        layout.addWidget(self.magnifier)
        self.label = QLabel(GUIDE.HINT_TEXT)
        layout.addWidget(self.label)
        self.magnifier.setPixmap(_magnifier(self.label))
        self.arrow = QLabel("↗")
        self.arrow.setToolTip(SEARCH_WHERE)
        layout.addWidget(self.arrow)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Hide this tip (Help ▸ %s brings it back)"
                         % GUIDE.SHOW_TIPS_TITLE)
        close.clicked.connect(lambda _c=False: self.apply(GUIDE.CLOSED))
        layout.addWidget(close)
        self.close_button = close
        self._dismissed = bool(dismissed)
        parent.installEventFilter(self)
        self.setVisible(not self._dismissed)
        self._place()

    @property
    def dismissed(self) -> bool:
        return self._dismissed

    def apply(self, event: str) -> None:
        """Feed one O4_Map_Guidance event; show or hide accordingly."""
        dismissed = GUIDE.dismissed_after(self._dismissed, event)
        changed = dismissed != self._dismissed
        self._dismissed = dismissed
        self.setVisible(not dismissed)
        if not dismissed:
            self.raise_()
            self._place()
        if changed:
            self.dismissed_changed.emit(dismissed)

    def _place(self) -> None:
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            self.move(max(0, (parent.width() - self.width()) // 2), 12)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self._place()
        return False
