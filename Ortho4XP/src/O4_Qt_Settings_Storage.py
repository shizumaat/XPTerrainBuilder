"""Settings ▸ Storage ▸ Caches ▸ Details…: the data folder's sizes and
Clear buttons, as the Mac app shows them (#1724; its own window since
#2007; ``StorageSettingsView.swift``'s ``StorageSection``).  Settings ▸
Storage's data folder, disk budget and Caches line (RULINGS 2026-11-11k;
the Library pane's until then) read this section's scan (:attr:`StorageSection.scan_shown`,
``O4_Qt_Library_Storage``).

Every store of the data folder with the space deleting it frees and when
it was last used (``o4_engine.storage``), a Clear… button per cache, and
"Clear cache files not used for N days" across every cache.  The sharp
imagery near flown areas (#1992) is made low-res again, never deleted:
its row's action is "Make all low-res again…".  Built tiles,
patches and overlays are listed under Kept and never cleared here.  Every
clear asks first and names the space it frees (a whole cache: its measured
size; by age: a dry run).  The folder walks and deletions run on a daemon
thread; nothing is deleted while a build runs.

:func:`run_auto_clean` is the automatic cleanup the window runs at launch
and after each run (the two setting rows below this section; off by
default).
"""

import threading
import time

import O4_Imagery_OnDemand_Text as ONDEMAND_TEXT
import O4_Qt_Ask as ASK
import O4_Qt_Theme as THEME
import O4_Storage_Text as STORAGE_TEXT
from o4_engine import storage as STORAGE
from O4_Qt_Library import emit_from_thread, fmt_size
from O4_Qt_Settings_General import _row, _Section, _value
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

__all__ = ["StorageSection", "AGE_CHOICES", "run_auto_clean"]

#: "Clear cache files not used for": days (the Mac picker's choices)
AGE_CHOICES = (30, 60, 90, 180, 365)
BUSY = "A build is running; stop it or let it finish before deleting anything."
#: A shown scan older than this is measured again, quietly (#2029; the
#: Mac app's ``StorageModel.staleAfterSeconds``).
STALE_AFTER_S = 300.0
#: The one disk budget's setting (``storage_budget.SETTING``).
BUDGET_SETTING = "storage_budget_gb"


def _date(unix):
    return "—" if unix is None else time.strftime("%Y-%m-%d %H:%M",
                                                  time.localtime(unix))


def _age_label(days):
    return "1 year" if days >= 365 else "%d days" % days


def _older_message(preview):
    """The "Clear cache files not used for…" confirmation: what is
    deleted, and (#1992) the sharp imagery that is made low-res instead."""
    message = ("This deletes %d file(s) and frees %s. Built tiles and "
               "airport patches are kept."
               % (preview["files"], fmt_size(preview["freed_bytes"])))
    if preview.get("kinds", {}).get(STORAGE.ONDEMAND):
        message += " " + ONDEMAND_TEXT.OLDER_SHARP_NOTE
    return message


def run_auto_clean(busy, report):
    """The automatic cleanup on a daemon thread; ``report(sentence)`` gets
    one line when it freed anything.  Skipped while ``busy()``."""
    if busy():
        return

    def work():
        try:
            done = STORAGE.storage_auto_clean(abort=busy)
        except Exception:                   # a cleanup never fails the app
            return
        if done["ran"] and done["files"]:
            report("Storage cleanup freed %s in %d file(s) (logs/storage.log)."
                   % (fmt_size(done["freed_bytes"]), done["files"]))
        warning = STORAGE_TEXT.cleanup_warning(done)
        if warning:
            report(warning)
    threading.Thread(target=work, daemon=True, name="o4-storage-clean").start()


def _two_lines(title, note, warning=""):
    """A store row's rich text: its title, then a small secondary note
    and, when there is one, its warning in the error color."""
    if warning:
        note += "<br><span style='color: %s;'>%s</span>" % (
            THEME.role_css("error"), warning)
    return "%s<br><small style='color: %s;'>%s</small>" % (
        title, THEME.role_css("secondary"), note)

class StorageSection(_Section):
    """The Storage pane's sections above its two setting rows."""

    title = "Data Folder"
    loaded = Signal(object)
    #: Every scan shown (Settings ▸ Storage's rows follow it).
    scan_shown = Signal(object)
    cleared = Signal(object)
    previewed = Signal(object)
    low_res_previewed = Signal(object)

    def __init__(self, busy=lambda: False, parent=None):
        super().__init__(parent)
        self.busy = busy
        self._searchable("storage", "cache", "disk", "space", "clear",
                         *(store.label for store in STORAGE.STORES))
        self.folder_label = _value()
        _row(self.layout_, "Folder", self.folder_label)
        self.caches_label = _value()
        self.caches_label.setToolTip(STORAGE_TEXT.CACHES_HELP)
        _row(self.layout_, "Caches", self.caches_label)
        self.kept_label = _value()
        self.kept_label.setToolTip(STORAGE_TEXT.KEPT_HELP)
        _row(self.layout_, "Your tiles and patches", self.kept_label)
        # X-Plane's installed tiles, wherever they live (owner, 1.0.480).
        self.installed_label = _value()
        self.installed_label.setToolTip(STORAGE_TEXT.INSTALLED_HELP)
        _row(self.layout_, STORAGE_TEXT.INSTALLED_TITLE, self.installed_label)
        bar = QHBoxLayout()
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        bar.addWidget(self.refresh_btn)
        self.status_label = THEME.caption(_value())
        bar.addWidget(self.status_label, 1)
        self.layout_.addLayout(bar)

        self.rows = QWidget()
        self.rows_layout = QVBoxLayout(self.rows)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.layout_.addWidget(self.rows)
        self.age_combo = QComboBox()
        for days in AGE_CHOICES:
            self.age_combo.addItem(_age_label(days), days)
        self.age_combo.setCurrentIndex(AGE_CHOICES.index(90))
        self.older_btn = QPushButton("Clear…")
        self.older_btn.clicked.connect(self.ask_clear_older)
        _row(self.layout_, "Clear cache files not used for", self.age_combo,
             self.older_btn)
        self.clear_buttons = {}
        self.scan = None
        self._refreshing = False
        self._polling = False
        self.loaded.connect(self._on_loaded)
        self.cleared.connect(self._on_cleared)
        self.previewed.connect(self._on_previewed)
        self.low_res_previewed.connect(self._on_low_res_previewed)

    # -- threads -------------------------------------------------------
    def _run(self, work, signal):
        emit_from_thread(work, signal, "o4-qt-storage")

    def refresh(self):
        # A result already shown stays, with a quiet note (#2029).
        self.status_label.setText(STORAGE_TEXT.UPDATING if self.scan
                                  else "Measuring the data folder…")
        self.refresh_btn.setEnabled(False)
        self._refreshing = True
        self._run(STORAGE.storage_scan, self.loaded)

    def show_shared(self, refresh=None):
        """Settings ▸ Storage shown (#2029): the engine's background scan
        (``o4_engine.storage_shared``) at once; while its refresh runs,
        "Updating…" and a look every 2 s; a missing or old one is measured
        again (``refresh``: the caller's, default :meth:`refresh`)."""
        from o4_engine import storage_shared as SHARED
        if self._refreshing or self._polling:
            return
        refresh = refresh or self.refresh
        shared = SHARED.storage_scan_cached()
        if shared["scan"] is not None and shared["scan"] is not self.scan:
            self.set_scan(shared["scan"])
        if shared["updating"]:
            self.status_label.setText(STORAGE_TEXT.UPDATING)
            self._polling = True
            QTimer.singleShot(2000, lambda: self._poll_shared(refresh))
        elif shared["scan"] is None or (shared["age_s"] or 0) > STALE_AFTER_S:
            refresh()

    def _poll_shared(self, refresh):
        self._polling = False
        self.status_label.setText("")
        self.show_shared(refresh)

    def _on_loaded(self, result):
        self._refreshing = False
        self.refresh_btn.setEnabled(True)
        if isinstance(result, Exception):
            self.status_label.setText(str(result))
            return
        self.status_label.setText("")
        self.set_scan(result)

    def set_scan(self, scan):
        """Show one ``storage_scan`` result (tests call it directly)."""
        self.scan = scan
        self.folder_label.setText(scan["root"])
        self.caches_label.setText(fmt_size(scan["cache_bytes"]))
        self.kept_label.setText(fmt_size(scan["kept_bytes"]))
        self.installed_label.setText("<br>".join(STORAGE_TEXT.installed_lines(
            scan.get("installed") or {})))
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.clear_buttons = {}
        for heading, policy in (("Caches", STORAGE.CACHE), ("Kept", STORAGE.KEPT)):
            self.rows_layout.addWidget(_value("<b>%s</b>" % heading))
            for store in scan["stores"]:
                if store["policy"] == policy:
                    self.rows_layout.addWidget(self._store_row(store))
        self.scan_shown.emit(scan)

    def _store_row(self, store):
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        note, warning = store["note"], ""
        if store["kind"] == STORAGE.ONDEMAND:
            # The favorites, inside the budget (#1992 §7): their own line;
            # the warning when the tiles do not fit even low-res.
            note += "<br>" + ONDEMAND_TEXT.pins_line(
                store.get("pinned_bytes", 0), store.get("pinned_files", 0),
                store.get("core_files", 0)).replace("\n", "<br>")
            warning = STORAGE_TEXT.ondemand_warning(store)
        name = THEME.render(_value(), lambda: _two_lines(
            store["label"], note, warning))
        name.setToolTip(store["path"])
        line.addWidget(name, 1)
        line.addWidget(THEME.render(_value(), lambda: _two_lines(
            fmt_size(store["bytes"]), "Last used %s" % _date(store["last_used"]))))
        if store["kind"] == STORAGE.ONDEMAND:
            # Its clear is a downgrade, never a deletion (spec §6.3).
            button = QPushButton(ONDEMAND_TEXT.MAKE_LOW_RES_TITLE + "…")
            button.setEnabled(store["files"] > 0)
            button.clicked.connect(self.ask_make_low_res)
            line.addWidget(button)
            self.clear_buttons[store["kind"]] = button
        elif store["policy"] == STORAGE.CACHE:
            button = QPushButton("Clear…")
            button.setEnabled(store["files"] > 0)
            button.clicked.connect(lambda _c=False, s=store: self.ask_clear(s))
            line.addWidget(button)
            self.clear_buttons[store["kind"]] = button
        return row

    # -- clearing ------------------------------------------------------
    def confirm(self, title, message, action="Clear"):
        """Ask before deleting (a seam: tests answer without a modal);
        ``action`` names the button, as on the Mac."""
        return ASK.confirm(self, title, message, action, destructive=True)

    def ask_clear(self, store):
        if self.busy():
            self.status_label.setText(BUSY)
            return
        if self.confirm("Clear %s?" % store["label"],
                        "This frees up to %s. %s"
                        % (fmt_size(store["bytes"]), store["note"])):
            self._clear([store["kind"]], None)

    def ask_clear_all(self):
        """The Caches line's Clear…: every cache, its measured total."""
        if self.busy():
            self.status_label.setText(BUSY)
            return
        if self.scan and self.confirm(STORAGE_TEXT.CLEAR_ALL_TITLE,
                                      STORAGE_TEXT.clear_all_text(self.scan["cache_bytes"])):
            self._clear([], None)

    def apply_budget(self, gigabytes):
        """A budget confirmed (lowered below what is in use: asked by the
        caller, #2007): set it, then the automatic cleanup's budget hold
        (``storage_budget.hold``) clears to fit, caches first."""
        import O4_Settings_Model as SM
        SM.write_global({BUDGET_SETTING: str(float(gigabytes))})
        if self.busy():
            self.status_label.setText(BUSY)
            self.refresh()
            return
        self.status_label.setText("Fitting the new budget…")
        self._run(lambda: STORAGE.storage_auto_clean(abort=self.busy), self.cleared)

    def ask_clear_older(self):
        if self.busy():
            self.status_label.setText(BUSY)
            return
        days = self.age_combo.currentData()
        self.status_label.setText("Measuring what would go…")
        self._run(lambda: (days, STORAGE.storage_clear(
            older_than_days=days, dry_run=True)), self.previewed)

    def _on_previewed(self, result):
        if isinstance(result, Exception):
            self.status_label.setText(str(result))
            return
        days, preview = result
        self.status_label.setText("")
        if not preview["files"]:
            self.status_label.setText(
                "No cache file is older than %d days." % days)
            return
        if self.confirm("Clear cache files not used for %s?" % _age_label(days),
                        _older_message(preview)):
            self._clear([], days)

    # -- "Make all low-res again" (#1992 §7) ---------------------------
    def ask_make_low_res(self):
        """A dry run first, so the confirmation names the space freed."""
        if self.busy():
            self.status_label.setText(BUSY)
            return
        from o4_engine.imagery_ondemand import imagery_ondemand_downgrade_all
        self.status_label.setText("Measuring what would go…")
        self._run(lambda: imagery_ondemand_downgrade_all(dry_run=True),
                  self.low_res_previewed)

    def _on_low_res_previewed(self, result):
        if isinstance(result, Exception):
            self.status_label.setText(str(result))
            return
        self.status_label.setText("")
        if not result["downgraded"]:
            self.status_label.setText(ONDEMAND_TEXT.MAKE_LOW_RES_NONE)
            return
        if self.confirm(ONDEMAND_TEXT.MAKE_LOW_RES_TITLE + "?",
                        ONDEMAND_TEXT.make_low_res_message(
                            result["freed_bytes"], result["downgraded"]),
                        ONDEMAND_TEXT.MAKE_LOW_RES_TITLE):
            self._make_low_res()

    def _make_low_res(self):
        from o4_engine.imagery_ondemand import imagery_ondemand_downgrade_all
        self.status_label.setText("Making imagery low-res again…")

        def work():
            done = imagery_ondemand_downgrade_all(confirm=True)
            return {"freed_bytes": done["freed_bytes"],
                    "files": done["downgraded"], "stopped": done["stopped"]}
        self._run(work, self.cleared)

    def _clear(self, kinds, days):
        self.status_label.setText("Clearing…")
        self._run(lambda: STORAGE.storage_clear(
            kinds=kinds, older_than_days=days, confirm=True, abort=self.busy),
            self.cleared)

    def _on_cleared(self, result):
        if isinstance(result, Exception):
            self.status_label.setText(str(result))
            return
        self.status_label.setText(
            "Freed %s in %d file(s).%s" % (
                fmt_size(result["freed_bytes"]), result["files"],
                " A build started, so the rest was kept."
                if result["stopped"] else ""))
        self.refresh()
