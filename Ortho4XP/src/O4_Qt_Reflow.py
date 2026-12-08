"""Side-column content that reflows instead of clipping (#2413).

The side column is a scroll area that never scrolls sideways, so a
widget whose minimum is wider than the column is drawn past its right
edge.  Two pieces keep every row inside it:

- :class:`FlowLayout` — a row of buttons that wraps onto the next line
  when the column is narrower than the row (the Mac's ``ViewThatFits``
  / flowing ``HStack``): its minimum is its widest single item.
- :func:`stack_when_narrow` — a form puts each value under its label
  when the column is too narrow for both on one line (the values had
  room for a few characters and an ellipsis).
- :func:`hold_minimum_width` — a column's minimum follows its content's
  ``minimumSizeHint``, so the divider can never be dragged narrower
  than what the content can wrap to.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QFormLayout, QLayout, QStyle, QWidget

__all__ = ["FlowLayout", "hold_minimum_width", "stack_when_narrow"]

#: The width a form value needs beside its label before the form puts
#: values under their labels instead.
VALUE_MIN_PX = 170


class FlowLayout(QLayout):
    """Items left to right at their size hints, wrapping to a new line
    when the next one does not fit; height follows width."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._margins_y = {}
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):                     # noqa: N802 (Qt API)
        # Placed by its WIDGET rect: a Mac push button's layout-item rect
        # leaves out its focus-ring margin, and placing that rect at the
        # top of the row cut the margin off — QMacStyle then drew the
        # shortened button as a square bevel (owner 2026-12-08: "Rebuild
        # Tile" square with a stroke beside a rounded "Remove …").
        # The margin is gap enough between two lines of such buttons.
        widget = item.widget()
        if widget is not None:
            self._margins_y[id(item)] = max(
                0, widget.sizeHint().height() - item.sizeHint().height())
            widget.setAttribute(Qt.WA_LayoutUsesWidgetRect)
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):                     # noqa: N802 (Qt API)
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):                     # noqa: N802 (Qt API)
        if not 0 <= index < len(self._items):
            return None
        item = self._items.pop(index)
        self._margins_y.pop(id(item), None)
        return item

    def expandingDirections(self):               # noqa: N802 (Qt API)
        return Qt.Orientations(0)

    def hasHeightForWidth(self):                 # noqa: N802 (Qt API)
        return True

    def heightForWidth(self, width):             # noqa: N802 (Qt API)
        return self._place(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):                 # noqa: N802 (Qt API)
        super().setGeometry(rect)
        self._place(rect, apply=True)

    def sizeHint(self):                          # noqa: N802 (Qt API)
        """One line: every item side by side."""
        shown = self._shown()
        width = sum(i.sizeHint().width() for i in shown)
        width += self._spacing * max(0, len(shown) - 1)
        height = max((i.sizeHint().height() for i in shown), default=0)
        return QSize(width, height) + self._margins()

    def minimumSize(self):                       # noqa: N802 (Qt API)
        """The widest single item: every other item can wrap below it."""
        size = QSize()
        for item in self._shown():
            size = size.expandedTo(item.minimumSize())
        return size + self._margins()

    def _margins(self):
        m = self.contentsMargins()
        return QSize(m.left() + m.right(), m.top() + m.bottom())

    def _shown(self):
        return [i for i in self._items
                if i.widget() is None or not i.widget().isHidden()]

    def _place(self, rect, apply):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line, margin = area.x(), area.y(), 0, 0
        for item in self._shown():
            hint = item.sizeHint()
            width = min(hint.width(), area.width())
            if x > area.x() and x + width > area.right() + 1:
                gap = max(0, self._spacing - margin)
                x, y, line, margin = area.x(), y + line + gap, 0, 0
            margin = max(margin, self._margins_y.get(id(item), 0))
            if apply:
                item.setGeometry(QRect(QPoint(x, y), QSize(width, hint.height())))
            x += width + self._spacing
            line = max(line, hint.height())
        return y + line - rect.y() + m.bottom()


class _FormStacker(QObject):
    def __init__(self, widget, form, value_min):
        super().__init__(widget)
        self._form, self._value_min = form, value_min
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):       # noqa: N802 (Qt API)
        if event.type() == QEvent.Resize:
            self.apply(watched.contentsRect().width())
        return False

    def label_width(self) -> int:
        form, widest = self._form, 0
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.LabelRole)
            if item is not None and item.widget() is not None:
                widest = max(widest, item.widget().sizeHint().width())
        return widest

    def apply(self, width):
        m = self._form.contentsMargins()
        room = (width - m.left() - m.right() - self.label_width()
                - max(0, self._form.horizontalSpacing()))
        policy = (QFormLayout.WrapAllRows if room < self._value_min
                  else QFormLayout.WrapLongRows)
        if self._form.rowWrapPolicy() != policy:
            self._form.setRowWrapPolicy(policy)


def stack_when_narrow(widget: QWidget, form: QFormLayout,
                      value_min: int = VALUE_MIN_PX):
    """Put ``form``'s values under their labels while ``widget`` (the
    form's owner) leaves a value less than ``value_min`` beside its
    label; side by side again once it is wider."""
    return _FormStacker(widget, form, value_min)


class _MinimumWidthHolder(QObject):
    def __init__(self, column, scrolls, floor):
        super().__init__(column)
        self._column, self._scrolls, self._floor = column, scrolls, floor
        for scroll in scrolls:
            scroll.widget().installEventFilter(self)
        self.apply()

    def eventFilter(self, watched, event):       # noqa: N802 (Qt API)
        if event.type() in (QEvent.LayoutRequest, QEvent.FontChange,
                            QEvent.StyleChange, QEvent.Show):
            self.apply()
        return False

    def needed(self) -> int:
        """The widest content minimum, plus its scroll bar and frame."""
        widths = [self._floor]
        for scroll in self._scrolls:
            bar = scroll.style().pixelMetric(QStyle.PM_ScrollBarExtent)
            widths.append(scroll.widget().minimumSizeHint().width()
                          + bar + 2 * scroll.frameWidth())
        return max(widths)

    def apply(self):
        width = self.needed()
        if self._column.minimumWidth() != width:
            if self._column.maximumWidth() < width:
                self._column.setMaximumWidth(width)
            self._column.setMinimumWidth(width)


def hold_minimum_width(column: QWidget, scrolls, floor: int):
    """Keep ``column``'s minimum width at the widest minimum of the
    contents of ``scrolls`` (scroll areas inside it, their vertical bar
    included), never under ``floor``; re-read whenever a content's
    layout changes."""
    return _MinimumWidthHolder(column, tuple(scrolls), floor)
