"""The tiles table (#824; Library mode's from RULINGS 2026-11-10j until
11k retired the mode).  PARKED (owner 2026-11-11T15:35Z: the developer
tools of 11k (3) wait): no window shows it until its home is ruled; the
code stays.  Every built tile with its size, zoom level, imagery source,
built date, graded airports, modified packs and the "In X-Plane" switch,
its total, and the actions on the selection under it.  The caches are
Settings ▸ Storage's Caches line (``O4_Qt_Library_Storage``).

The Qt face of :mod:`o4_engine.library` — the Mac app's ``LibraryView``
drives the same functions through the engine's ``library_*`` commands.
Folder walks run on a daemon thread; results come back through a queued
signal (never touch widgets from a worker thread).  A tile built by
another tool is read-only: it can be linked into X-Plane or out of it,
never rebuilt or deleted.  Deleting and freeing space ask first.
"Export Library Bundle…" and "Import Library Bundle…" carry a built tile
to another installation (#1699 phase 1, ``tile_bundle``; the Mac app's
Library has the same two buttons).  The "Patch library" box and "Publish
patch…" are the shared patch library (#1699 phase 2,
``O4_Qt_Patch_Library``; the Mac app's ``PatchLibraryView``); its future
home places the box.
"""

import threading
import time

import O4_Imagery_OnDemand_Text as ONDEMAND_TEXT
import O4_Qt_Ask as ASK
import O4_Qt_Imagery_OnDemand as QTONDEMAND
import O4_Qt_Patch_Library as PATCHLIB
import O4_Scenery_Links as LINKS
import O4_World_State_Text as WORLD_TEXT
from o4_engine import library as LIB
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from tile_bundle.export import BUNDLE_SUFFIX

#: (header, row key) of the table's columns, left to right — the Mac
#: app's LibraryView shows the same columns in the same order.
COLUMNS = (
    ("Tile", "tile"),
    ("Size", "size_bytes"),
    ("ZL", "zl"),
    ("Imagery", "provider"),
    ("Built", "built"),
    ("Airports", "airports"),
    ("Packs modified", "packs_modified"),
    ("In X-Plane", "in_xplane"),
    ("Built by", "built_by"),
    # What the World pack draws there (#2024).
    (WORLD_TEXT.COLUMN_TITLE, "world"),
)
SIZE_COLUMN = 1
IN_XPLANE_COLUMN = 7


def emit_from_thread(work, signal, name):
    """``work()`` on a daemon thread named ``name``; its result (or the
    exception, shown and never raised on a thread) is emitted on
    ``signal`` (Settings > Storage uses it too).  A window closed before
    the work finished drops the result."""
    def run():
        try:
            result = work()
        except Exception as error:
            result = error
        try:
            signal.emit(result)
        except RuntimeError:                # its widget is gone
            pass
    threading.Thread(target=run, daemon=True, name=name).start()


def fmt_size(nbytes):
    """``1.5 GB`` — the main window's size format."""
    value = float(nbytes or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return "%.1f %s" % (value, unit)
        value /= 1024


def _cell(row, key):
    """``(text, sort value)`` of one cell."""
    value = row.get(key)
    if key == "size_bytes":
        return fmt_size(value), value or 0
    if key == "built":
        text = time.strftime("%Y-%m-%d %H:%M", time.localtime(value)) if value else "—"
        return text, value or 0
    if key == "zl":
        return ("" if value is None else str(value)), value or 0
    if key == "airports":
        return ", ".join(value), len(value)
    if key == "packs_modified":
        return ", ".join(p["pack_name"] for p in value), len(value)
    if key == "in_xplane":
        return "", int(bool(value))
    if key == "built_by":
        text = "XPTerrainBuilder" if value == LIB.BUILT_HERE else "Other tool (read-only)"
        return text, text
    if key == "world":
        text = WORLD_TEXT.cell_text(value)
        return text, text
    return str(value or ""), str(value or "")


def _exported_text(tile: str, done: dict) -> str:
    """The status line of a Library export, with the engine's warning for
    a package built from a source whose terms do not allow sharing it
    (owner 2026-11-12; Mac: ``LibraryView.exportBundle``)."""
    text = "Exported %s (%s)." % (tile, fmt_size(done["bytes"]))
    return text + (" " + done["warning"] if done.get("warning") else "")


class _Item(QTableWidgetItem):
    """A cell that sorts by its value, not its text (sizes, dates)."""

    def __init__(self, text, sort_value):
        super().__init__(text)
        self.sort_value = sort_value

    def __lt__(self, other):
        try:
            return self.sort_value < other.sort_value
        except (AttributeError, TypeError):
            return super().__lt__(other)


class LibraryTilesSection(QWidget):
    """What is built, and how much space it and the caches take."""

    loaded = Signal(object)
    done = Signal(str)
    pinned = Signal(object)

    def __init__(self, parent, working_dir, scenery_dir, building=lambda: False,
                 on_rebuild=None, on_changed=None, restore_pack=None,
                 scanned=None):
        super().__init__(parent)
        # ``scanned(working_dir)``: the map's last scan of the tiles
        # (``EngineSession.scanned_tiles``), so the folders are read once.
        self._scanned = scanned
        self.working_dir = working_dir
        self.scenery_dir = scenery_dir
        self._building = building
        self._on_rebuild = on_rebuild
        self._on_changed = on_changed
        self._restore_pack = restore_pack
        self.rows = []
        # Per row (``self.rows`` index): its cells' text, lower-cased, for
        # the search (built once per scan, not per keystroke).
        self._search_text = []
        self.tiles_bytes = 0

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search tiles, airports, imagery")
        self.search_edit.textChanged.connect(self._apply_filter)
        top.addWidget(self.search_edit, 1)
        self.tiles_total_label = QLabel("—")
        top.addWidget(self.tiles_total_label)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Read the tiles folder again")
        self.refresh_btn.clicked.connect(self.refresh)
        top.addWidget(self.refresh_btn)
        layout.addLayout(top)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([h for h, _k in COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        self.table.itemChanged.connect(self._on_item_changed)
        # The tile's menu (#1992 §7): its Favorite, as the Mac Library's.
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._tile_menu)
        layout.addWidget(self.table, 1)

        # One row under the table (it spans the map's width).
        actions = QHBoxLayout()
        self.install_btn = QPushButton("Install")
        self.install_btn.clicked.connect(lambda: self._set_installed(True))
        self.uninstall_btn = QPushButton("Uninstall")
        self.uninstall_btn.clicked.connect(lambda: self._set_installed(False))
        self.rebuild_btn = QPushButton("Rebuild")
        self.rebuild_btn.clicked.connect(self._rebuild)
        self.delete_btn = QPushButton("Delete…")
        self.delete_btn.clicked.connect(self._delete)
        self.restore_btn = QPushButton("Restore Originals…")
        self.restore_btn.setToolTip(
            "Put back the original object files of the custom packs these "
            "tiles' builds modified")
        self.restore_btn.clicked.connect(self._restore_originals)
        self.export_btn = QPushButton("Export Library Bundle…")
        self.export_btn.setToolTip(
            "Write this tile's mesh, masks and solved airports to a bundle "
            "another installation can import")
        self.export_btn.clicked.connect(self._export_bundle)
        self.import_btn = QPushButton("Import Library Bundle…")
        self.import_btn.setToolTip(
            "Import a tile bundle: the tile's next build needs only your "
            "imagery")
        self.import_btn.clicked.connect(self._import_bundle)
        self.publish_btn = QPushButton("Publish Patch…")
        self.publish_btn.setToolTip(
            "Share one airport's solved patch of this tile in the patch library")
        self.publish_btn.clicked.connect(self._publish_patch)
        self.pin_btn = QPushButton(ONDEMAND_TEXT.PIN_TITLE)
        self.pin_btn.setToolTip(ONDEMAND_TEXT.PIN_HELP)
        self.pin_btn.clicked.connect(self._toggle_pin)
        for button in (self.install_btn, self.uninstall_btn, self.rebuild_btn,
                       self.delete_btn, self.restore_btn, self.export_btn,
                       self.import_btn, self.publish_btn, self.pin_btn):
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        # Not laid out here: the table's home places it (parked, 11k).
        self.patch_box = PATCHLIB.PatchLibraryBox(working_dir, building)

        self.loaded.connect(self._on_loaded)
        self.done.connect(self._on_done)
        self.pinned.connect(self._on_pinned)
        self._sync_buttons()

    # ── loading ──────────────────────────────────────────────────────────
    def _run(self, work, signal):
        emit_from_thread(work, signal, "o4-qt-library")

    def refresh(self):
        self.status_label.setText("Reading tiles…")
        self.refresh_btn.setEnabled(False)
        infos = self._scanned(self.working_dir) if self._scanned else None
        self._run(lambda: LIB.library_scan(self.working_dir, self.scenery_dir,
                                           caches=False, infos=infos),
                  self.loaded)
        self.patch_box.check()

    def _on_loaded(self, result):
        self.refresh_btn.setEnabled(True)
        if isinstance(result, Exception):
            self.status_label.setText(str(result))
            return
        self.set_library(result)

    def set_library(self, result):
        """Show one ``library_scan`` result (tests call it directly)."""
        self.rows = list(result["tiles"])
        self.tiles_bytes = result["tiles_bytes"]
        self._search_text = []
        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            texts = []
            for c, (_header, key) in enumerate(COLUMNS):
                text, sort_value = _cell(row, key)
                if key == "tile" and row.get("pinned"):
                    text = "%s · %s" % (text, ONDEMAND_TEXT.PINNED_BADGE)
                texts.append(text)
                item = _Item(text, sort_value)
                item.setData(Qt.UserRole, r)
                if key == "in_xplane":
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if row["in_xplane"] else Qt.Unchecked)
                if row["read_only"]:
                    item.setToolTip("Built by another tool: listed read-only, "
                                    "never rebuilt or deleted here.")
                self.table.setItem(r, c, item)
            self._search_text.append(" ".join(texts).lower())
        self.table.setSortingEnabled(True)
        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)
        self.tiles_total_label.setText("%s in %d tile%s" % (
            fmt_size(self.tiles_bytes), len(self.rows),
            "" if len(self.rows) == 1 else "s"))
        self.status_label.setText("")
        self._apply_filter()
        self._sync_buttons()

    # ── table ────────────────────────────────────────────────────────────
    def _row_of(self, table_row):
        item = self.table.item(table_row, 0)
        return self.rows[item.data(Qt.UserRole)] if item is not None else None

    def selected_rows(self):
        indexes = sorted(i.row() for i in self.table.selectionModel().selectedRows())
        return [row for row in (self._row_of(i) for i in indexes) if row is not None]

    def visible_tiles(self):
        """The tile keys in table order, hidden rows left out."""
        return [self._row_of(i)["tile"] for i in range(self.table.rowCount())
                if not self.table.isRowHidden(i)]

    def _apply_filter(self):
        needle = self.search_edit.text().strip().lower()
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            text = self._search_text[item.data(Qt.UserRole)] if item is not None else ""
            self.table.setRowHidden(i, bool(needle) and needle not in text)

    def _sync_buttons(self):
        rows = self.selected_rows()
        busy = bool(self._building())
        writable = bool(rows) and not any(r["read_only"] for r in rows)
        self.install_btn.setEnabled(bool(rows))
        self.uninstall_btn.setEnabled(bool(rows))
        self.rebuild_btn.setEnabled(writable and self._on_rebuild is not None)
        self.delete_btn.setEnabled(writable and not busy)
        self.restore_btn.setEnabled(
            not busy and any(r["packs_modified"] for r in rows))
        self.export_btn.setEnabled(len(rows) == 1 and writable and not busy)
        self.import_btn.setEnabled(not busy)
        self.publish_btn.setEnabled(len(rows) == 1 and writable and not busy
                                    and bool(rows[0]["airports"]))
        pin = self._pin_target()
        # A Favorite is set a build running or not (#2033).
        self.pin_btn.setEnabled(pin is not None)
        self.pin_btn.setText(ONDEMAND_TEXT.UNPIN_TITLE
                             if pin is not None and pin.get("pinned")
                             else ONDEMAND_TEXT.PIN_TITLE)

    # ── pins (#1992 §7) ─────────────────────────────────────────────────
    def _pin_target(self):
        """The one selected tile that can be a Favorite (any tile this app
        built, #2033), else None."""
        rows = self.selected_rows()
        if len(rows) != 1 or rows[0]["read_only"]:
            return None
        return rows[0]

    def _tile_menu(self, point):
        row = self._pin_target()
        if row is None:
            return
        menu = QMenu(self)
        action = menu.addAction(ONDEMAND_TEXT.UNPIN_TITLE if row.get("pinned")
                                else ONDEMAND_TEXT.PIN_TITLE)
        action.triggered.connect(self._toggle_pin)
        menu.popup(self.table.viewport().mapToGlobal(point))

    def _toggle_pin(self):
        row = self._pin_target()
        if row is None:
            return
        self.status_label.setText("Adding to Favorites…" if not row.get("pinned")
                                  else "Removing from Favorites…")
        QTONDEMAND.pin_tile(row["lat"], row["lon"], not row.get("pinned"),
                            self.pinned, busy=self._building,
                            working_dir=self.working_dir)

    def _on_pinned(self, result):
        if isinstance(result, Exception):
            self.status_label.setText(str(result))
            return
        self.done.emit(ONDEMAND_TEXT.pin_done(result))

    def _on_item_changed(self, item):
        if item.column() != IN_XPLANE_COLUMN:
            return
        row = self.rows[item.data(Qt.UserRole)]
        wanted = item.checkState() == Qt.Checked
        if wanted != row["in_xplane"]:
            self._link([row], wanted)

    # ── actions ──────────────────────────────────────────────────────────
    def _link(self, rows, install):
        errors = []
        for row in rows:
            try:
                if install:
                    LINKS.install(row["lat"], row["lon"], row["build_dir"], self.scenery_dir)
                else:
                    LINKS.uninstall(row["lat"], row["lon"], row["build_dir"], self.scenery_dir)
            except (OSError, ValueError) as error:
                errors.append("%s: %s" % (row["tile"], error))
        if errors:
            QMessageBox.warning(self, "Install in X-Plane", "\n".join(errors))
        self._changed()

    def _set_installed(self, install):
        self._link(self.selected_rows(), install)

    def _rebuild(self):
        rows = [r for r in self.selected_rows() if not r["read_only"]]
        if rows and self._on_rebuild is not None:
            self._on_rebuild([(r["lat"], r["lon"]) for r in rows])

    def _delete(self):
        rows = self.selected_rows()
        if not rows or any(r["read_only"] for r in rows):
            return
        packs = sorted({p["pack_name"] for r in rows for p in r["packs_modified"]})
        text = ("Delete %d tile%s (%s)? Their folders are deleted and they are "
                "taken out of X-Plane. Your airport patches and the download "
                "caches stay." % (len(rows), "" if len(rows) == 1 else "s",
                                  fmt_size(sum(r["size_bytes"] for r in rows))))
        if packs:
            text += ("\n\nThese custom packs stay modified for the deleted "
                     "ground: %s. Use Restore originals first to put them "
                     "back." % ", ".join(packs))
        if not self.confirm("Delete %d tile(s)?" % len(rows), text, "Delete"):
            return
        tiles = [[r["lat"], r["lon"]] for r in rows]
        self.status_label.setText("Deleting…")
        self._run(lambda: "Deleted %d tile(s), freed %s." % (
            len(tiles), fmt_size(LIB.library_delete(
                tiles, self.working_dir, self.scenery_dir, confirm=True)["freed_bytes"])),
            self.done)

    def _restore_originals(self):
        packs = {p["pack_path"]: p for r in self.selected_rows()
                 for p in r["packs_modified"]}
        if not packs or self._restore_pack is None:
            return
        names = ", ".join(sorted(p["pack_name"] for p in packs.values()))
        if not self.confirm("Restore originals?",
                            "Put back the original object files of %s." % names,
                            "Restore"):
            return

        def work():
            for path in sorted(packs):
                self._restore_pack(path)
            return "Restored %d pack%s." % (len(packs), "" if len(packs) == 1 else "s")
        self._run(work, self.done)

    def _export_bundle(self):
        rows = self.selected_rows()
        if len(rows) != 1 or rows[0]["read_only"]:
            return
        folder = self.choose_folder("Export library bundle")
        if not folder:
            return
        row = rows[0]
        self.status_label.setText("Exporting %s…" % row["tile"])
        self._run(lambda: _exported_text(row["tile"], LIB.library_export_bundle(
            row["lat"], row["lon"], self.working_dir, folder)), self.done)

    def _import_bundle(self):
        path = self.choose_bundle("Import library bundle")
        if not path:
            return
        self.status_label.setText("Importing…")
        self._run(lambda: "Imported %s. Build it to add your imagery." % (
            LIB.library_import_bundle(path, self.working_dir)["tile"]),
            self.done)

    def _publish_patch(self):
        rows = self.selected_rows()
        if len(rows) == 1 and not rows[0]["read_only"] and rows[0]["airports"]:
            self.publish_dialog(rows[0]).exec()

    def publish_dialog(self, row):
        """The Publish patch dialog for ``row`` (a seam: tests open it
        without a modal)."""
        return PATCHLIB.PublishPatchDialog(self, row, self.working_dir)

    def choose_folder(self, title):
        """The folder to export into (a seam: tests answer without a modal)."""
        return QFileDialog.getExistingDirectory(self, title)

    def choose_bundle(self, title):
        """The bundle to import (a seam: tests answer without a modal)."""
        path, _filter = QFileDialog.getOpenFileName(
            self, title, "", "Tile bundles (*%s)" % BUNDLE_SUFFIX)
        return path

    def _on_done(self, result):
        self.status_label.setText(str(result))
        self._changed()

    def _changed(self):
        if self._on_changed is not None:
            self._on_changed()
        self.refresh()

    def confirm(self, title, text, action):
        """Ask first (a seam: tests answer without a modal)."""
        return ASK.confirm(self, title, text, action,
                           destructive=action == "Delete")

