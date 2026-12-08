"""A package save in the Qt window (#2407; Mac: ``TilePackageRunView``).

The save runs on a worker thread with a ``tile_bundle.progress`` reporter
while a progress dialog shows what it reads and writes, with Cancel; then
"Saved <name> (N MB)" with the platform's Reveal button, or the engine's
sentence saying why it was not saved.  A cancelled save says so in the
log.  The words are the Mac app's (``O4TilePackageCopy``).
"""
from __future__ import annotations

import threading
import typing as _t

import O4_Reveal as REVEAL
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QMessageBox, QProgressDialog
from tile_bundle import progress as PROGRESS

__all__ = ["EXPORTING", "READING", "WRITING", "CANCEL", "CANCELLING",
           "FAILED_TITLE", "saved_text", "run"]

EXPORTING = "Exporting package…"
READING = "Reading the tile's data"
WRITING = "Writing the package"
CANCEL = "Cancel"
CANCELLING = "Cancelling…"
FAILED_TITLE = "The package was not saved"
_STEPS = 1000
_POLL_MS = 100


def saved_text(name: str, size: int) -> str:
    """``Saved XPTerrainBuilder_+52-002.xptb (288.0 MB)``."""
    return "Saved %s (%.1f MB)" % (name, size / 1e6)


def _progress_line(figures: dict) -> str:
    """``Writing the package: 120.0 MB of 300.0 MB (250 of 504 files)``."""
    return "%s: %.1f MB of %.1f MB (%d of %d files)" % (
        READING if figures["phase"] == PROGRESS.READING else WRITING,
        figures["done"] / 1e6, figures["total"] / 1e6,
        figures["files_done"], figures["files_total"])


def _fraction(figures: dict) -> float:
    """Reading is the first fifth of the bar, writing the rest (Mac:
    ``O4PackageProgress.fraction``)."""
    part = min(1.0, figures["done"] / figures["total"]) if figures["total"] else 0.0
    return 0.2 * part if figures["phase"] == PROGRESS.READING else 0.2 + 0.8 * part


def run(window, name: str, save: _t.Callable[[], dict]) -> dict | None:
    """Run ``save`` (a package save) beside a progress dialog; the save's
    result, or None when it failed or was cancelled (each said)."""
    stop, latest, outcome = threading.Event(), {}, {}

    def work() -> None:
        reporter = PROGRESS.Reporter(lambda **kw: latest.update(kw), stop)
        try:
            with PROGRESS.reporting(reporter):
                outcome["done"] = save()
        except (ValueError, OSError) as error:   # BundleRefused is a ValueError
            outcome["error"] = str(error)

    dialog = QProgressDialog("%s\n%s" % (EXPORTING, name), CANCEL, 0, _STEPS, window)
    dialog.setWindowTitle(EXPORTING)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.canceled.connect(lambda: (stop.set(), dialog.setLabelText(CANCELLING)))
    worker = threading.Thread(target=work, daemon=True, name="o4-package-save")
    loop, timer = QEventLoop(), QTimer()

    def poll() -> None:
        if latest and not stop.is_set():
            figures = dict(latest)
            dialog.setValue(int(_fraction(figures) * _STEPS))
            dialog.setLabelText("%s\n%s\n%s" % (EXPORTING, name, _progress_line(figures)))
        if not worker.is_alive():
            loop.quit()
    timer.timeout.connect(poll)
    worker.start()
    timer.start(_POLL_MS)
    dialog.show()
    loop.exec()
    timer.stop()
    dialog.close()
    return _ended(window, outcome)


def _ended(window, outcome: dict) -> dict | None:
    if "done" in outcome:
        _saved_box(window, outcome["done"])
        return outcome["done"]
    error = outcome.get("error", "")
    if error == PROGRESS.CANCELLED:
        print(error)
    else:
        _failed_box(window, error or FAILED_TITLE)
    return None


def _failed_box(window, why: str) -> None:
    """Why the package was not saved (a seam for tests)."""
    QMessageBox.warning(window, FAILED_TITLE, why)


def _saved_box(window, done: dict) -> None:
    """"Saved <name> (N MB)" with the platform's Reveal button (a seam for
    tests)."""
    box = QMessageBox(QMessageBox.Information, EXPORTING.rstrip("…"),
                      saved_text(done["path"].replace("\\", "/").rsplit("/", 1)[-1],
                                 done["bytes"]), parent=window)
    if done.get("warning"):
        box.setInformativeText(done["warning"])
    reveal = box.addButton(REVEAL.menu_label(), QMessageBox.ActionRole)
    box.addButton(QMessageBox.Ok)
    box.exec()
    if box.clickedButton() is reveal:
        try:
            REVEAL.reveal(done["path"], or_folder=True)
        except OSError as error:
            QMessageBox.warning(window, REVEAL.menu_label(), str(error))

