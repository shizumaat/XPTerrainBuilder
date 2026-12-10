"""The Build panel's run list (issues #1556, #1537; RULINGS 2026-10-28n).

One native item view, two collapsible sections: Activity -- live, failed
and stopped rows -- then Completed, the built tiles, collapsed to its
count ("Completed (12)") until the user opens it onto the compact rows
(#1542); the choice holds for the session.  The view's own selection
model is the map's tile selection: the style draws the highlight, and a
selection the user makes here goes to the map (``selection_edited``,
``O4_Activity_Order.list_edit``).  A row is a widget the view hosts as
the item's index widget (title, bar, steps, status line and its stop /
resume button: no standard item paints those); its margins come from the
style's item-view metrics.  A selected row draws its bar itself
(``_emphasize_row``): a fill in the selection's text colour on a dark
translucent track.  The native bar's fill and track ARE the selection
colour, so on a selected row it vanished (owner 2026-11-17), and a
palette alone did not reach the macOS style's track (owner 2026-11-18,
"almost invisible"; the Mac app's ``ActivityProgressBar``).  The Mac app's twin is
``ActivitySections`` (``ActivitySections.swift``).
"""

import O4_Activity_Order as ACTORDER
from PySide6.QtCore import (
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QPersistentModelIndex,
    Qt,
    Signal,
)
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QProgressBar,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

__all__ = ["ActivityList", "completed_title", "row_margins"]

#: Extra space above and below a row's content (the Mac app's
#: ``SelectedRowStyle.rowVerticalPadding``, owner 2026-11-17).
ROW_EXTRA_V = 2


def completed_title(count):
    """The Completed section's title (the Mac app's ``completedTitle``)."""
    return "Completed (%d)" % count


def row_margins(style):
    """A row's contents margins ``(left, top, right, bottom)``: the
    style's own item-view text margins (QCommonStyle pads an item's text
    by the focus frame margin plus one)."""
    side = style.pixelMetric(QStyle.PM_FocusFrameHMargin) + 1
    top = style.pixelMetric(QStyle.PM_FocusFrameVMargin) + 1 + ROW_EXTRA_V
    return (side, top, side, top)


#: a selected row's bar: the fill (``%s``: the selection's text colour)
#: on a dark translucent track, whatever the accent colour is
EMPHASIZED_BAR_STYLE = (
    "QProgressBar { background: rgba(0, 0, 0, 72); border: none;"  # own color: on the selection
    " border-radius: 3px; }"
    "QProgressBar::chunk { background: %s; border-radius: 3px; }")


def _emphasize_row(row, selected):
    """Draw ``row``'s progress bars for a selected row or not: on a
    selected row the fill takes the selection's text colour (Qt's
    ``HighlightedText``, white on the accent) over a dark translucent
    track (:data:`EMPHASIZED_BAR_STYLE`), else the native bar."""
    for bar in row.findChildren(QProgressBar):
        if selected:
            text = row.palette().color(QPalette.Active,
                                       QPalette.HighlightedText)
            bar.setStyleSheet(EMPHASIZED_BAR_STYLE % text.name())
        else:
            bar.setStyleSheet("")
        bar.setProperty("emphasized", bool(selected))


class _Cell(QWidget):
    """Hosts one row widget as its item's index widget and keeps the
    item's size hint the row's, so the view lays the row out at its
    height as it grows or shrinks."""

    def __init__(self, item, row):
        super().__init__()
        self._item = item
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(row)
        row.show()
        self._fit()

    def row(self):
        """The hosted row widget, or None once :meth:`place` took it out
        for its next cell (#2393: a selection change while the list is
        relaid out reached a cell whose row had left)."""
        item = self.layout().itemAt(0)
        return item.widget() if item is not None else None

    def event(self, event):
        if event.type() == QEvent.LayoutRequest:
            self._fit()
        return super().event(event)

    def _fit(self):
        self._item.setSizeHint(0, self.sizeHint())

    # A click on the row that no control inside it took (a label ignores
    # it) is a click on the list's row, decided HERE on the press.  Left
    # to the view, a plain click on an already-selected row is deferred
    # to the release, and on Windows that release never replaced the
    # selection (batch AK CI): the press, its release and a double click
    # all stop at the cell, so the view never acts on half a click.
    def mousePressEvent(self, event):
        view = self._view()
        if (view is not None and event.button() == Qt.LeftButton
                and self._item.flags() & Qt.ItemIsSelectable):
            view.row_clicked(self._item, event.modifiers())
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        event.accept()

    def _view(self):
        widget = self.parentWidget()
        while widget is not None and not isinstance(widget, ActivityList):
            widget = widget.parentWidget()
        return widget


class ActivityList(QTreeWidget):
    """The two sections' rows in one tree: the section headers are
    top-level items (not selectable), each tile's row a child."""

    #: The user changed the selection: the set of tiles now selected.
    selection_edited = Signal(object)
    #: Emitted with the new expanded state when Completed is toggled.
    completed_expanded_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setColumnCount(1)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setExpandsOnDoubleClick(False)
        self.activity_item = self._section("Activity")
        self.completed_item = self._section(completed_title(0))
        self.activity_item.setExpanded(True)
        self.completed_item.setHidden(True)
        self._items = {}   # tile -> its row's item
        self._cores = []   # background core rows (#2039), under the tiles
        self._core_items = []
        self._completed_tiles = 0
        self._shown = set()   # what the list last showed selected
        self._syncing = False
        self._anchor = None   # the row a Shift-click ranges from
        self.itemSelectionChanged.connect(self._selection_changed)
        self.itemExpanded.connect(lambda item: self._toggled(item, True))
        self.itemCollapsed.connect(lambda item: self._toggled(item, False))

    def _section(self, title):
        item = QTreeWidgetItem([title])
        item.setFlags(Qt.ItemIsEnabled)
        font = item.font(0)
        font.setBold(True)
        item.setFont(0, font)
        self.addTopLevelItem(item)
        return item

    # ── sections ──────────────────────────────────────────────────────
    def sections(self):
        """The section items, top to bottom."""
        return [self.topLevelItem(i) for i in range(self.topLevelItemCount())]

    def set_activity_shown(self, shown):
        self.activity_item.setHidden(not shown)

    def set_completed_count(self, count):
        """``count`` built tiles; the finished core rows (#2052) count too."""
        self._completed_tiles = count
        self._show_completed_count()

    def _show_completed_count(self):
        count = self._completed_tiles + sum(
            1 for row in self._cores if not row.running)
        self.completed_item.setText(0, completed_title(count))
        self.completed_item.setHidden(count == 0)

    def completed_expanded(self):
        return self.completed_item.isExpanded()

    def set_completed_expanded(self, expanded):
        self.completed_item.setExpanded(bool(expanded))

    def _toggled(self, item, expanded):
        if item is self.completed_item:
            self.completed_expanded_changed.emit(expanded)

    # ── rows ──────────────────────────────────────────────────────────
    def section_tiles(self, section):
        """The tiles of ``section``'s rows (``O4_Activity_Order.ACTIVITY``
        or ``COMPLETED``), top to bottom."""
        parent = (self.completed_item if section == ACTORDER.COMPLETED
                  else self.activity_item)
        children = [parent.child(i) for i in range(parent.childCount())]
        return [tile for child in children
                for tile, item in self._items.items() if item is child]

    def place(self, placed, rows, selected):
        """Lay ``rows`` (tile -> row widget) out as ``placed`` -- ``(tile,
        section)`` pairs in the list's order -- and show ``selected``."""
        kept = [id(row) for row in rows.values()]
        for item in self._items.values():
            cell = self.itemWidget(item, 0)
            row = cell.row() if cell is not None else None
            if row is not None and id(row) in kept:
                row.setParent(None)   # the row outlives its cell
        self._detach_cores()
        self._syncing = True
        try:
            self.activity_item.takeChildren()
            self.completed_item.takeChildren()
            self._items = {}
            for tile, section in placed:
                parent = (self.completed_item if section == ACTORDER.COMPLETED
                          else self.activity_item)
                item = QTreeWidgetItem()
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                parent.addChild(item)
                self.setItemWidget(item, 0, _Cell(item, rows[tile]))
                self._items[tile] = item
        finally:
            self._syncing = False
        self._attach_cores()
        self.show_selected(selected)

    def place_cores(self, rows):
        """Show ``rows`` -- the background core sharpenings' row widgets
        (``O4_Qt_Core_Rows.CoreRow``, #2039), in order -- a running one at
        the foot of Activity, a finished one (done, failed, stopped) at the
        foot of Completed (#2052), so the queue shows only live work.  They
        are not selectable: the selection stays the map's tiles."""
        self._detach_cores()
        self._cores = list(rows)
        self._attach_cores()

    def core_rows(self):
        return list(self._cores)

    def _detach_cores(self):
        for item in self._core_items:
            cell = self.itemWidget(item, 0)
            row = cell.row() if cell is not None else None
            if row is not None:
                row.setParent(None)   # the row outlives its cell
            parent = item.parent()
            if parent is not None:
                parent.removeChild(item)
        self._core_items = []

    def _attach_cores(self):
        for row in self._cores:
            item = QTreeWidgetItem()
            item.setFlags(Qt.ItemIsEnabled)
            parent = (self.activity_item if row.running
                      else self.completed_item)
            parent.addChild(item)
            self.setItemWidget(item, 0, _Cell(item, row))
            self._core_items.append(item)
        self._show_completed_count()

    # ── selection ─────────────────────────────────────────────────────
    def selected_tiles(self):
        return {tile for tile, item in self._items.items() if item.isSelected()}

    def show_selected(self, selected):
        """Show the map selection (``O4_Activity_Order.shown_selected``)
        without reporting it back as an edit."""
        shown = ACTORDER.shown_selected(list(self._items), selected)
        self._syncing = True
        try:
            for tile, item in self._items.items():
                item.setSelected(tile in shown)
        finally:
            self._syncing = False
        self._shown = shown
        self._emphasize_selected()

    def row_clicked(self, item, modifiers):
        """A click on ``item``'s row, as the view's ExtendedSelection takes
        it: a plain click selects that row alone, ⌘/Ctrl toggles it, Shift
        selects from the current row to it within its section."""
        model, index = self.selectionModel(), self.indexFromItem(item)
        rows = QItemSelectionModel.Rows
        anchor = self._anchor
        if (modifiers & Qt.ShiftModifier and anchor is not None
                and anchor.isValid() and anchor.parent() == index.parent()):
            model.select(QItemSelection(self.model().index(anchor.row(), 0,
                                                           anchor.parent()),
                                        index),
                         QItemSelectionModel.ClearAndSelect | rows)
            model.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
            return
        self._anchor = QPersistentModelIndex(index)
        flag = (QItemSelectionModel.Toggle if modifiers & Qt.ControlModifier
                else QItemSelectionModel.ClearAndSelect)
        model.setCurrentIndex(index, flag | rows)

    def shown(self):
        """What the list showed selected before the user's edit."""
        return set(self._shown)

    def _emphasize_selected(self):
        for item in self._items.values():
            cell = self.itemWidget(item, 0)
            row = cell.row() if cell is not None else None
            if row is not None:
                _emphasize_row(row, item.isSelected())

    def _selection_changed(self):
        self._emphasize_selected()
        if self._syncing:
            return
        new = self.selected_tiles()
        if new != self.shown():
            self.selection_edited.emit(new)
